"""What the solvers say about a feature model. Each resource is computed once per label.

The cheap solver goes first: one SAT model answers satisfiability and the core, dead, variant
and false-optional features in well under a second even on models with thousands of features.
Compiling a BDD, needed for counting and for the distribution of the configurations, may never
end, so it is done once for all the metrics that need it, in a process with a time limit. Z3 is
only used for models beyond the Boolean level, and has the same limit. The configurations of those
models are counted without a solver when `fm_counting` can, and enumerated when they are few.
"""
import asyncio
import logging
import math
import time
import warnings
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import z3
from factlabel import UNAVAILABLE, Context, Count
from flamapy.core.exceptions import OperationTimeout
from flamapy.core.isolation import IsolatedCall, processes_available, shares_memory
from flamapy.core.models.language_level import MajorLevel
from flamapy.metamodels.bdd_metamodel import MANIFEST as BDD_MANIFEST
from flamapy.metamodels.bdd_metamodel import operations as bdd_operations
from flamapy.metamodels.bdd_metamodel.transformations import FmToBDD
from flamapy.metamodels.fm_metamodel import operations as fm_operations
from flamapy.metamodels.fm_metamodel.models import FeatureModel, FeatureType
from flamapy.metamodels.pysat_metamodel import operations as sat_operations
from flamapy.metamodels.pysat_metamodel.transformations import FmToPysat
from flamapy.metamodels.z3_metamodel import operations as z3_operations
from flamapy.metamodels.z3_metamodel.operations.solving import has_solution
from flamapy.metamodels.z3_metamodel.operations.unlimited_values import UnlimitedValues
from flamapy.metamodels.z3_metamodel.transformations import FmToZ3

from .fm_counting import CannotCount, count_configurations
from .fm_reader import feature_models
from .fm_structure import language, structure

LOGGER = logging.getLogger(__name__)

# Configurations are only enumerated one by one when there are at most this many.
MAX_SAT_ENUMERATION = 1_000
MAX_Z3_ENUMERATION = 100_000  # stopped at the time limit
# Of Z3, for each configuration: in a browser, nothing else can stop it when one is too hard.
MAX_Z3_RESOURCES = 50_000_000
# The part of the time limit for the count without solver in a browser, where nothing else can be
# done at the same time.
COUNTING_SHARE_IN_BROWSER = 1 / 3
# There, for the Boolean models that are too large for a BDD: it seldom counts them if it takes more.
MAX_BOOLEAN_COUNTING_IN_BROWSER = 2.0  # seconds


@dataclass(frozen=True)
class Answers:
    """What a solver says about the model."""
    valid: bool
    core: list[str]
    dead: list[str]
    variant: list[str]
    false_optional: Any  # list[str], or UNAVAILABLE


@dataclass(frozen=True)
class TypedAnswers:
    """What Z3 says about the whole model. Each part is UNAVAILABLE if it took too long."""
    answers: Any  # Answers
    bounds: Any   # the values that each typed feature may take: dict[str, dict[str, Any]]


@dataclass(frozen=True)
class Space:
    """The configurations, considering the values of the typed features."""
    configurations: Count
    unbounded: Any = field(default_factory=list)  # list[str], or UNAVAILABLE


def _answers(features: list[str], valid: bool, backbone: dict[str, list[str]],
             false_optional: Any) -> Answers:
    not_variant = {*backbone['core'], *backbone['dead']}
    return Answers(valid, backbone['core'], backbone['dead'],
                   [f for f in features if f not in not_variant], false_optional)


@feature_models.resource
async def is_boolean(context: Context) -> bool:
    return (await context.get(language)).major == MajorLevel.BOOLEAN


@feature_models.resource
async def cnf(context: Context) -> Any:
    with warnings.catch_warnings():
        # It warns that the typed constraints are left out: that is what Z3 is used for.
        warnings.simplefilter('ignore', UserWarning)
        return FmToPysat(context.model).transform()


@feature_models.resource
async def sat(context: Context) -> Answers:
    """The Boolean part of the model: the whole model, if it has no types."""
    await context.report(40, 'SAT analysis')
    features = [f.name for f in (await context.get(structure)).features]
    sat_model = await context.get(cnf)
    return _answers(features, *(
        operation().execute(sat_model).get_result()
        for operation in (sat_operations.PySATSatisfiable, sat_operations.PySATBackbone,
                          sat_operations.PySATFalseOptionalFeatures)))


@feature_models.resource
async def bdd(context: Context) -> Any:
    """The results of `bdd_metrics`."""
    answers = await context.get(sat)
    if not answers.valid:
        return UNAVAILABLE
    await context.report(50, 'BDD analysis')
    if not processes_available():
        # Nothing can stop the compilation in a browser: do not start one that may not end.
        n_features = len((await context.get(structure)).features)
        if BDD_MANIFEST.transformation_cost_at(n_features) > context.time_limit * 1000:
            context.out_of_time = True
            LOGGER.warning('The feature model is too large to build its BDD in the browser.')
            return UNAVAILABLE
    return await run_limited(context, 50, 'BDD analysis', bdd_metrics, context.model)


@feature_models.resource
async def boolean_configurations(context: Context) -> Count:
    answers, bdd_results = await context.get(sat), await context.get(bdd)
    if not answers.valid:
        return Count(0)
    if bdd_results is not UNAVAILABLE:
        return Count(bdd_results['configurations'])
    estimation = (fm_operations.FMEstimatedConfigurationsNumber()
                  .execute(context.model).get_result())
    if not context.model.get_constraints():
        return Count(estimation)
    if estimation <= MAX_SAT_ENUMERATION:
        return Count(sat_operations.PySATConfigurationsNumber()
                     .execute(await context.get(cnf)).get_result())
    if await context.get(is_boolean):
        exact = await context.get(exact_configurations)
        if exact is not UNAVAILABLE:
            return Count(exact)
    # The estimation ignores the constraints, but not even without them there are more
    # configurations than combinations of the variant features.
    return Count(min(estimation, 2 ** len(answers.variant)), '≤')


@feature_models.resource
async def exact_configurations(context: Context) -> Any:
    """The number of configurations of the whole model without a solver, or UNAVAILABLE."""
    seconds = context.time_left
    if not processes_available():
        seconds *= COUNTING_SHARE_IN_BROWSER
        if await context.get(is_boolean):
            seconds = min(seconds, MAX_BOOLEAN_COUNTING_IN_BROWSER)
    exact = await run_limited(context, 50, 'Counting configurations', exact_count, context.model,
                              seconds)
    return UNAVAILABLE if exact is None else exact


@feature_models.resource
async def z3_source(context: Context) -> Any:
    """What the tasks of Z3 receive: the translated model, or the feature model where the
    objects of Z3 cannot be shared with other processes (Windows)."""
    if processes_available() and not shares_memory():
        return context.model
    return FmToZ3(context.model).transform()


@feature_models.resource
async def smt(context: Context) -> Any:
    """The TypedAnswers of the whole model, with its types and arithmetic constraints."""
    if await context.get(is_boolean):
        return UNAVAILABLE
    await context.report(45, 'SMT transformation')
    features = [f.name for f in (await context.get(structure)).features]
    source = await context.get(z3_source)
    # At the same time as the BDD and the count: all of them have the same time limit.
    _, _, fixed, false_optional, bounds = await asyncio.gather(
        context.get(bdd), context.get(exact_configurations), *(
        run_limited(context, 50, 'SMT analysis', task, source)
        for task in (z3_validity, z3_false_optional, z3_bounds)))
    return TypedAnswers(
        UNAVAILABLE if fixed is UNAVAILABLE else _answers(features, *fixed, false_optional), bounds)


@feature_models.resource
async def answers(context: Context) -> Any:
    """Those that consider the most of the model.

    When Z3 cannot give them in time, those of the Boolean part do not replace them: they could
    be false in the whole model."""
    if await context.get(is_boolean):
        return await context.get(sat)
    return (await context.get(smt)).answers


@feature_models.resource
async def space(context: Context) -> Space:
    if await context.get(is_boolean):
        return Space(await context.get(boolean_configurations))
    boolean, typed, exact = await asyncio.gather(*(
        context.get(resource) for resource in (boolean_configurations, smt, exact_configurations)))
    unbounded = [f.name for f in context.model.get_features()
                 if f.is_multifeature() and -1 in (f.feature_cardinality.min,
                                                   f.feature_cardinality.max)]
    if exact is not UNAVAILABLE:  # then all the types have limits
        return Space(Count(math.inf if unbounded and exact else exact), unbounded)
    bounds = UNAVAILABLE
    if typed is not UNAVAILABLE:
        if typed.answers is not UNAVAILABLE and not typed.answers.valid:
            return Space(Count(0))
        bounds = typed.bounds
    if bounds is UNAVAILABLE:  # there may be more unbounded features than those above
        return Space(Count(math.inf) if unbounded else replace(boolean, approximation='≈'),
                     UNAVAILABLE)
    unbounded += [f for f, b in bounds.items() if not b['bounded'] and f not in unbounded]
    if unbounded:
        return Space(Count(math.inf), unbounded)
    return Space(await _enumerate_configurations(context, boolean.value, bounds))


async def _enumerate_configurations(context: Context, boolean: int,
                                    bounds: dict[str, dict[str, Any]]) -> Count:
    """The exact number if there are few configurations, else an estimate from the domains.

    The estimate looks at the values of the types and not only at the Boolean configurations:
    a model with a single Boolean configuration may have millions of values to enumerate.
    """
    estimation = Count(estimate_configurations(boolean, bounds), '≈')
    if estimation.value > MAX_Z3_ENUMERATION:
        return estimation
    exact = await run_limited(context, 90, 'Counting configurations', z3_count,
                              await context.get(z3_source), context.time_left)
    return estimation if exact is UNAVAILABLE else Count(exact)


def estimate_configurations(boolean: int, bounds: dict[str, dict[str, Any]]) -> int:
    """Every Boolean configuration with every value of the integer features."""
    total = boolean
    for bound in bounds.values():
        if bound['feature_type'] == FeatureType.INTEGER.name:
            total *= int(bound['max']) - int(bound['min']) + 1
    return total


def _ask_z3(source: Any, *operations: Any) -> list[Any]:
    z3_model = FmToZ3(source).transform() if isinstance(source, FeatureModel) else source
    return [operation().execute(z3_model).get_result() for operation in operations]


# The tasks of Z3. They only return plain data, to cross processes.

def z3_validity(source: Any) -> list[Any]:
    return _ask_z3(source, z3_operations.Z3Satisfiable, z3_operations.Z3Backbone)


def z3_false_optional(source: Any) -> list[str]:
    return _ask_z3(source, z3_operations.Z3FalseOptionalFeatures)[0]


def z3_bounds(source: Any) -> dict[str, dict[str, Any]]:
    return _ask_z3(source, z3_operations.Z3AllFeatureBounds)[0]


def z3_count(source: Any, seconds: float) -> int:
    """As Z3ConfigurationsNumber, but it stops at the time limit also without processes."""
    deadline = time.monotonic() + seconds
    model = FmToZ3(source).transform() if isinstance(source, FeatureModel) else source
    solver = z3.Solver(ctx=model.ctx)
    if not processes_available():
        solver.set('rlimit', MAX_Z3_RESOURCES)
    solver.add(model.constraints)
    unlimited = UnlimitedValues(model.constraints, list(model.features.values()), model.ctx)
    unlimited.check()  # it raises an error if there are infinite configurations
    # The variables that make two configurations different.
    variables = [v for f in model.features.values() for v in (f.sel, f.val) if v is not None]
    count = 0
    while has_solution(solver):
        if time.monotonic() > deadline:
            raise OperationTimeout(f'there are more than {count} configurations.')
        count += 1
        solution = solver.model()
        unlimited.check_solution(solution)
        solver.add(z3.Or([v != solution.evaluate(v, model_completion=True) for v in variables]))
    return count


def exact_count(model: FeatureModel, seconds: float) -> Any:
    """None if the model has something that cannot be counted without a solver."""
    try:
        return count_configurations(model, seconds)
    except CannotCount as reason:
        LOGGER.info('%s', reason)
        return None


def bdd_metrics(model: FeatureModel) -> dict[str, Any]:
    """Every metric that needs a BDD, compiled once. Only plain data, to cross processes."""
    bdd_model = FmToBDD(model).transform()
    probabilities = (
        bdd_operations.BDDFeatureInclusionProbability().execute(bdd_model).get_result())
    distribution = bdd_operations.BDDProductDistribution().execute(bdd_model)
    return {
        'configurations': (
            bdd_operations.BDDConfigurationsNumber().execute(bdd_model).get_result()),
        'unique': list(bdd_operations.BDDUniqueFeatures().execute(bdd_model).get_result()),
        'pure_optional': [f for f, probability in probabilities.items() if probability == 0.5],
        'homogeneity': bdd_operations.BDDHomogeneity().execute(bdd_model).get_result(),
        'statistics': distribution.descriptive_statistics(),
    }


async def run_limited(context: Context, percentage: int, detail: str,
                      task: Callable[..., Any], *args: Any) -> Any:
    """The result of the task, or UNAVAILABLE if it fails or reaches the time limit: the label
    is completed without it. The time limit is for the whole analysis of the model.

    The task runs in another process, that also stops when this coroutine is cancelled, while
    this one reports that it goes on and can do other things. In a browser there are no
    processes: the task runs here, without limit.
    """
    await context.report(percentage, detail)
    try:
        if not processes_available():
            return task(*args)
        return await _run_in_process(context, percentage, detail, task, *args)
    except Exception as error:
        context.out_of_time |= isinstance(error, OperationTimeout)
        LOGGER.warning('%s: %s: %s', detail, type(error).__name__, error)
        return UNAVAILABLE


async def _run_in_process(context: Context, percentage: int, detail: str,
                          task: Callable[..., Any], *args: Any) -> Any:
    left = context.time_left
    if left <= 0:
        raise OperationTimeout('there was no time left.')
    call = IsolatedCall(task, *args, timeout=None if math.isinf(left) else left, label=detail)
    limit = '' if math.isinf(left) else f', at most {left:.0f} s'
    start = time.monotonic()
    reported = 0
    pause = 0.001  # it grows, not to delay the small models nor to waste time with the others
    try:
        while not call.poll(0):
            await asyncio.sleep(pause)
            pause = min(pause * 2, 0.05)
            elapsed = int(time.monotonic() - start)
            if elapsed > reported:
                reported = elapsed
                await context.report(percentage, f'{detail} ({elapsed} s{limit})')
        return call.result()
    finally:
        call.kill()

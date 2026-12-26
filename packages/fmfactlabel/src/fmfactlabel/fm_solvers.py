"""What the solvers say about a feature model. Each resource is computed once per label.

The cheap solver goes first: one SAT model answers satisfiability and the core, dead, variant
and false-optional features in well under a second even on models with thousands of features.
Compiling a BDD, needed for counting and for the distribution of the configurations, may never
end, so it is done once for all the metrics that need it, in a process with a time limit. Z3 is
only used for models beyond the Boolean level, and has the same limit. The configurations of those
models are counted without a solver when `fm_counting` can, which also gives the core, dead, variant
and false-optional features: then Z3 is not needed. Z3 enumerates them when they are few.

The light label only uses SAT, and that count for a moment: neither a BDD nor Z3.
"""
import asyncio
import logging
import math
import time
import warnings
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any, Callable, Optional

import z3
from factlabel import UNAVAILABLE, Context, Count
from flamapy.core.exceptions import OperationTimeout
from flamapy.core.isolation import IsolatedCall, processes_available, shares_memory
from flamapy.core.models.language_level import MajorLevel
from flamapy.metamodels.bdd_metamodel import MANIFEST as BDD_MANIFEST
from flamapy.metamodels.bdd_metamodel import operations as bdd_operations
from flamapy.metamodels.bdd_metamodel.operations.bdd_product_distribution import (
    descriptive_statistics)
from flamapy.metamodels.bdd_metamodel.transformations import FmToBDD
from flamapy.metamodels.fm_metamodel import operations as fm_operations
from flamapy.metamodels.fm_metamodel.models import FeatureModel, FeatureType
from flamapy.metamodels.pysat_metamodel import operations as sat_operations
from flamapy.metamodels.pysat_metamodel.transformations import FmToPysat
from flamapy.metamodels.z3_metamodel import operations as z3_operations
from flamapy.metamodels.z3_metamodel.operations.solving import has_solution
from flamapy.metamodels.z3_metamodel.operations.unlimited_values import UnlimitedValues
from flamapy.metamodels.z3_metamodel.transformations import FmToZ3

from .fm_counting import CannotCount, ExactCounter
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
# The count without solver starts before Z3, that is not needed if it ends by then.
HEAD_START = 0.5  # seconds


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
class Exact:
    """The configurations of the whole model, with the values of its types and all its
    constraints. What took too long is None."""
    configurations: int
    of_feature: Optional[dict[str, int]] = None  # those that select each one
    by_size: Optional[list[int]] = None          # those with 0, 1, 2... selected features


@dataclass(frozen=True)
class Commonality:
    """How the features are distributed among the configurations."""
    unique: list[str]         # in a single configuration
    pure_optional: list[str]  # in half of them
    homogeneity: float
    statistics: Any           # of the number of features: dict[str, float], or UNAVAILABLE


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
async def is_logical(context: Context) -> bool:
    """Whether the Boolean part is the whole model: there are no other values nor constraints."""
    return await context.get(is_boolean) or (
        all(f.feature_type == FeatureType.BOOLEAN for f in context.model.get_features())
        and all(c.is_logical for c in (await context.get(structure)).constraints))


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
    if context.light:
        return UNAVAILABLE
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
    return await run_limited(context, 50, 'BDD analysis', bdd_metrics, context.model,
                             await context.get(is_logical))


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
            return Count(exact.configurations)
    # The estimation ignores the constraints, but not even without them there are more
    # configurations than combinations of the variant features.
    return Count(min(estimation, 2 ** len(answers.variant)), '≤')


@feature_models.resource
async def exact_configurations(context: Context) -> Any:
    """The Exact of the whole model, or UNAVAILABLE."""
    boolean = await context.get(is_boolean)
    seconds = context.time_left * 0.95  # what it has when they end is still useful
    if context.light:
        seconds = context.time_limit  # what was done before was quick
    elif not processes_available():
        seconds *= COUNTING_SHARE_IN_BROWSER
        if boolean:
            seconds = min(seconds, MAX_BOOLEAN_COUNTING_IN_BROWSER)
    # For a Boolean model, SAT has already said what the features are.
    exact = await run_limited(context, 50, 'Counting configurations', exact_count, context.model,
                              seconds, not boolean, not boolean and not context.light)
    if exact is UNAVAILABLE or exact is None:
        return UNAVAILABLE
    context.out_of_time |= not boolean and exact.by_size is None
    return exact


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
    if context.light:
        exact = await context.get(exact_configurations)
        if exact is UNAVAILABLE or exact.of_feature is None:
            return TypedAnswers(UNAVAILABLE, UNAVAILABLE)
        return TypedAnswers(_answers_of(context.model, exact, exact.of_feature), {})
    # At the same time: all of them have the same time limit.
    others = [asyncio.ensure_future(context.get(bdd))]
    counting = asyncio.ensure_future(context.get(exact_configurations))
    try:
        await asyncio.wait({counting}, timeout=HEAD_START if processes_available() else None)
        if not counting.done():
            others.append(asyncio.ensure_future(_typed_answers(context)))
        exact = await counting
        if exact is not UNAVAILABLE and exact.of_feature is not None:
            return TypedAnswers(_answers_of(context.model, exact, exact.of_feature), {})
        return await (others[1] if len(others) > 1 else _typed_answers(context))
    finally:
        # Z3, if it is not needed; and everything, if the analysis is cancelled.
        unneeded = others[1:]
        if asyncio.current_task().cancelling():
            unneeded = [*others, counting]
        for task in unneeded:
            task.cancel()
        await asyncio.gather(*unneeded, return_exceptions=True)


def _answers_of(model: FeatureModel, exact: Exact, of_feature: dict[str, int]) -> Answers:
    total = exact.configurations
    return _answers(
        list(of_feature), total > 0,
        {'core': [f for f, n in of_feature.items() if n == total and total],
         'dead': [f for f, n in of_feature.items() if not n]},
        # Those that are in all the configurations of their parent.
        [f.name for f in model.get_features() if not f.is_root() and not f.is_mandatory()
         and of_feature[f.name] == of_feature[f.get_parent().name]])


async def _typed_answers(context: Context) -> TypedAnswers:
    """Those of Z3."""
    await context.report(45, 'SMT transformation')
    features = [f.name for f in (await context.get(structure)).features]
    source = await context.get(z3_source)
    fixed, false_optional, bounds = await asyncio.gather(*(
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
        infinite = unbounded and exact.configurations
        return Space(Count(math.inf if infinite else exact.configurations), unbounded)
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
    enumerated = await context.get(enumeration)
    return Space(Count(estimate_configurations(boolean.value, bounds), '≈')
                 if enumerated is UNAVAILABLE else Count(enumerated.configurations))


@feature_models.resource
async def enumeration(context: Context) -> Any:
    """The Exact of a model that cannot be counted without a solver, if it has few configurations.
    Otherwise, UNAVAILABLE.

    The estimate looks at the values of the types and not only at the Boolean configurations:
    a model with a single Boolean configuration may have millions of values to enumerate.
    """
    boolean, typed = await context.get(boolean_configurations), await context.get(smt)
    if typed is UNAVAILABLE or typed.bounds is UNAVAILABLE or not all(
            bound['bounded'] for bound in typed.bounds.values()):
        return UNAVAILABLE
    if estimate_configurations(boolean.value, typed.bounds) > MAX_Z3_ENUMERATION:
        return UNAVAILABLE
    return await run_limited(context, 90, 'Counting configurations', z3_enumeration,
                             await context.get(z3_source), context.time_left)


@feature_models.resource
async def commonality(context: Context) -> Any:
    """The Commonality of the whole model, or UNAVAILABLE."""
    if not await context.get(is_boolean):
        exact = await context.get(exact_configurations)
        if exact is UNAVAILABLE:
            exact = await context.get(enumeration)
        if exact is not UNAVAILABLE:
            return _commonality_of(exact)
    if not await context.get(is_logical):
        return UNAVAILABLE  # the BDD would ignore the values or some constraints
    results = await context.get(bdd)
    return UNAVAILABLE if results is UNAVAILABLE else results['commonality']


@feature_models.resource
async def size_statistics(context: Context) -> Any:
    result = await context.get(commonality)
    return UNAVAILABLE if result is UNAVAILABLE else result.statistics


def _commonality_of(exact: Exact) -> Any:
    total, of_feature = exact.configurations, exact.of_feature
    if not total or of_feature is None:
        return UNAVAILABLE
    return Commonality(
        unique=[f for f, n in of_feature.items() if n == 1],
        pure_optional=[f for f, n in of_feature.items() if 2 * n == total],
        homogeneity=float(Fraction(sum(of_feature.values()), total * len(of_feature))),
        statistics=(UNAVAILABLE if exact.by_size is None
                    else descriptive_statistics(exact.by_size)))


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


def z3_enumeration(source: Any, seconds: float) -> Exact:
    """As Z3Configurations, but it does not keep them, it stops at the time limit also without
    processes, and the
    time for each configuration does not grow with those already found: instead of forbidding them
    one by one, the values of each variable are tried in turn."""
    deadline = time.monotonic() + seconds
    model = FmToZ3(source).transform() if isinstance(source, FeatureModel) else source
    unlimited = UnlimitedValues(model.constraints, list(model.features.values()), model.ctx)
    unlimited.check()  # it raises an error if there are infinite configurations

    def new_solver(constraints: list[Any]) -> z3.Solver:
        solver = z3.Solver(ctx=model.ctx)
        if not processes_available():
            solver.set('rlimit', MAX_Z3_RESOURCES)
        solver.add(constraints)
        return solver

    solver = new_solver(model.constraints)
    of_feature = dict.fromkeys(model.features, 0)
    by_size = [0] * (len(of_feature) + 1)
    if not has_solution(solver):
        return Exact(0, of_feature, by_size)
    # The variables that make two configurations different.
    variables = [v for f in model.features.values() for v in (f.sel, f.val) if v is not None]
    # To look for infinite values in the solutions, they must have all the variables.
    selections = {f.sel.get_id(): name for name, f in model.features.items()}
    selected: list[str] = []  # in the configuration that is being decided
    has_reals = any(f.ftype == FeatureType.REAL for f in model.features.values())
    if not has_reals:
        fixed = _fixed_values(solver, variables)
        variables = [v for v in variables if v.get_id() not in fixed]
        selected += [selections[i] for i, (_, value) in fixed.items()
                     if i in selections and z3.is_true(value)]
        solver = new_solver([z3.simplify(z3.substitute(c, *fixed.values()))
                             for c in model.constraints])
        has_solution(solver)
    count = 0

    def explore(depth: int, solution: Any) -> None:
        """Count the configurations with the values already decided. That is one of them."""
        nonlocal count
        if time.monotonic() > deadline:
            raise OperationTimeout(f'there are more than {count} configurations.')
        if depth == len(variables):
            if has_reals:
                unlimited.check_solution(solution)
            count += 1
            by_size[len(selected)] += 1
            for name in selected:
                of_feature[name] += 1
            return
        variable = variables[depth]
        solver.push()
        while True:
            value = solution.evaluate(variable, model_completion=True)
            solver.push()
            solver.add(variable == value)
            is_selected = variable.get_id() in selections and z3.is_true(value)
            if is_selected:
                selected.append(selections[variable.get_id()])
            explore(depth + 1, solution)
            if is_selected:
                selected.pop()
            solver.pop()
            solver.add(variable != value)
            if not has_solution(solver):
                break
            solution = solver.model()
        solver.pop()

    explore(0, solver.model())
    return Exact(count, of_feature, by_size)


def _fixed_values(solver: Any, variables: list[Any]) -> dict[int, tuple[Any, Any]]:
    """The variables that have the same value in all the solutions, by their identifier. The
    solver has just found one."""
    solution = solver.model()
    values = {v.get_id(): (v, solution.evaluate(v, model_completion=True)) for v in variables}
    pending, fixed = list(values.values()), {}
    while pending:
        variable, value = pending.pop()
        if has_solution(solver, variable != value):
            other = solver.model()
            pending = [(v, x) for v, x in pending
                       if z3.eq(other.evaluate(v, model_completion=True), x)]
        else:
            fixed[variable.get_id()] = (variable, value)
    return fixed


def exact_count(model: FeatureModel, seconds: float, with_features: bool,
                with_sizes: bool = True) -> Optional[Exact]:
    """None if the model has something that cannot be counted without a solver."""
    try:
        counter = ExactCounter(model, seconds)
        configurations = counter.count()
    except CannotCount as reason:
        LOGGER.info('%s', reason)
        return None
    of_feature = by_size = None
    try:
        if with_features:
            of_feature = counter.count_with_each_feature()
        if with_sizes:
            by_size = counter.count_by_size()
    except OperationTimeout as reason:
        LOGGER.warning('%s', reason)
    return Exact(configurations, of_feature, by_size)


def bdd_metrics(model: FeatureModel, with_commonality: bool) -> dict[str, Any]:
    """Every metric that needs a BDD, compiled once. Only plain data, to cross processes."""
    bdd_model = FmToBDD(model).transform()
    results = {'configurations': (
        bdd_operations.BDDConfigurationsNumber().execute(bdd_model).get_result())}
    if with_commonality:
        probabilities = (
            bdd_operations.BDDFeatureInclusionProbability().execute(bdd_model).get_result())
        distribution = bdd_operations.BDDProductDistribution().execute(bdd_model)
        results['commonality'] = Commonality(
            unique=list(bdd_operations.BDDUniqueFeatures().execute(bdd_model).get_result()),
            pure_optional=[f for f, probability in probabilities.items() if probability == 0.5],
            homogeneity=bdd_operations.BDDHomogeneity().execute(bdd_model).get_result(),
            statistics=distribution.descriptive_statistics())
    return results


async def run_limited(context: Context, percentage: int, detail: str,
                      task: Callable[..., Any], *args: Any) -> Any:
    """The result of the task, or UNAVAILABLE if it fails or reaches the time limit: the label
    is completed without it. The time limit is for the whole analysis of the model.

    The task runs in another process, that also stops when this coroutine is cancelled, while
    this one reports that it goes on and can do other things. In a browser there are no
    processes: the task runs here, without limit. So do those of a light label, that are short.
    """
    await context.report(percentage, detail)
    try:
        if context.light or not processes_available():
            return task(*args)
        return await _run_in_process(context, percentage, detail, task, *args)
    except Exception as error:
        context.out_of_time |= isinstance(error, OperationTimeout)
        LOGGER.log(logging.INFO if context.light else logging.WARNING, '%s: %s: %s', detail, type(error).__name__, error)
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

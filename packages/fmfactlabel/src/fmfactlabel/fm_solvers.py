"""What the solvers say about a feature model. Each resource is computed once per label.

The cheap solver goes first: one SAT model answers satisfiability and the core, dead, variant
and false-optional features in well under a second even on models with thousands of features.
Compiling a BDD, needed for counting and for the distribution of the configurations, may never
end, so it is done once for all the metrics that need it, in a process with a time limit. Z3 is
only used for models beyond the Boolean level.
"""
import logging
import math
import os
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from factlabel import UNAVAILABLE, Context, Count
from flamapy.core.exceptions import FlamaException
from flamapy.core.isolation import IsolatedCall, processes_available
from flamapy.core.models.language_level import MajorLevel
from flamapy.metamodels.bdd_metamodel import MANIFEST as BDD_MANIFEST
from flamapy.metamodels.bdd_metamodel import operations as bdd_operations
from flamapy.metamodels.bdd_metamodel.transformations import FmToBDD
from flamapy.metamodels.fm_metamodel import operations as fm_operations
from flamapy.metamodels.fm_metamodel.models import FeatureModel, FeatureType
from flamapy.metamodels.pysat_metamodel import operations as sat_operations
from flamapy.metamodels.pysat_metamodel.transformations import FmToPysat
from flamapy.metamodels.z3_metamodel import operations as z3_operations
from flamapy.metamodels.z3_metamodel.transformations import FmToZ3

from .fm_reader import feature_models
from .fm_structure import structure

LOGGER = logging.getLogger(__name__)

# Seconds that each expensive step (the BDD, counting with Z3) may take before the label is
# completed without it.
DEFAULT_TIMEOUT = 30.0
# Configurations are only enumerated one by one when there are at most this many.
MAX_SAT_ENUMERATION = 1_000
MAX_Z3_ENUMERATION = 100_000  # stopped at the time limit
MAX_Z3_ENUMERATION_IN_BROWSER = 1_000  # nothing can stop it


@dataclass(frozen=True)
class Answers:
    """What a solver says about the model."""
    solver_model: Any
    valid: bool
    core: list[str]
    dead: list[str]
    variant: list[str]
    false_optional: list[str]


@dataclass(frozen=True)
class Space:
    """The configurations, considering the values of the typed features."""
    configurations: Count
    unbounded: list[str] = field(default_factory=list)


def _answers(solver_model: Any, features: list[str], satisfiable: Any, backbone: Any,
             false_optional: Any) -> Answers:
    def ask(operation: Any) -> Any:
        return operation().execute(solver_model).get_result()
    valid, fixed = ask(satisfiable), ask(backbone)
    not_variant = {*fixed['core'], *fixed['dead']}
    return Answers(solver_model, valid, fixed['core'], fixed['dead'],
                   [f for f in features if f not in not_variant], ask(false_optional))


def is_boolean(model: FeatureModel) -> bool:
    return model.language_level().major == MajorLevel.BOOLEAN


@feature_models.resource
async def sat(context: Context) -> Answers:
    """The Boolean part of the model: the whole model, if it has no types."""
    await context.report(40, 'SAT analysis')
    features = [f.name for f in (await context.get(structure)).features]
    return _answers(FmToPysat(context.model).transform(), features,
                    sat_operations.PySATSatisfiable, sat_operations.PySATBackbone,
                    sat_operations.PySATFalseOptionalFeatures)


@feature_models.resource
async def bdd(context: Context) -> Any:
    """The results of `bdd_metrics`."""
    answers = await context.get(sat)
    if context.light or not answers.valid:
        return UNAVAILABLE
    await context.report(50, 'BDD analysis')
    if not processes_available():
        # Nothing can stop the compilation in a browser: do not start one that may not end.
        n_features = len((await context.get(structure)).features)
        if BDD_MANIFEST.transformation_cost_at(n_features) > time_limit() * 1000:
            LOGGER.warning('The feature model is too large to build its BDD in the browser.')
            return UNAVAILABLE
    try:
        return await run_limited(context, 50, 'BDD analysis', bdd_metrics, context.model)
    except Exception as error:  # the label is completed without these metrics
        LOGGER.warning('No BDD metrics: %s: %s', type(error).__name__, error)
        return UNAVAILABLE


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
                     .execute(answers.solver_model).get_result())
    # The estimation ignores the constraints, but not even without them there are more
    # configurations than combinations of the variant features.
    return Count(min(estimation, 2 ** len(answers.variant)), '≤')


@feature_models.resource
async def smt(context: Context) -> Any:
    """The whole model, with its types and arithmetic constraints."""
    if context.light or is_boolean(context.model):
        return UNAVAILABLE
    await context.get(bdd)  # first, only for the order of the progress
    await context.report(80, 'SMT transformation')
    features = [f.name for f in (await context.get(structure)).features]
    z3_model = FmToZ3(context.model).transform()
    await context.report(85, 'SMT analysis')
    return _answers(z3_model, features, z3_operations.Z3Satisfiable, z3_operations.Z3Backbone,
                    z3_operations.Z3FalseOptionalFeatures)


@feature_models.resource
async def answers(context: Context) -> Answers:
    """Those of the solver that considers the most of the model."""
    typed = await context.get(smt)
    return await context.get(sat) if typed is UNAVAILABLE else typed


@feature_models.resource
async def space(context: Context) -> Space:
    boolean, typed = await context.get(boolean_configurations), await context.get(smt)
    if is_boolean(context.model):
        return Space(boolean)
    unbounded = [f.name for f in context.model.get_features()
                 if f.is_multifeature() and -1 in (f.feature_cardinality.min,
                                                   f.feature_cardinality.max)]
    bounds: dict[str, dict[str, Any]] = {}
    if typed is not UNAVAILABLE:
        if not typed.valid:
            return Space(Count(0))
        bounds = z3_operations.Z3AllFeatureBounds().execute(typed.solver_model).get_result()
        unbounded += [f for f, b in bounds.items() if not b['bounded'] and f not in unbounded]
    if unbounded:
        return Space(Count(math.inf), unbounded)
    if typed is UNAVAILABLE:
        return Space(replace(boolean, approximation='≈'))
    return Space(await _count_configurations(context, typed.solver_model, boolean.value, bounds))


async def _count_configurations(context: Context, z3_model: Any, boolean: int,
                                bounds: dict[str, dict[str, Any]]) -> Count:
    """The exact number if there are few configurations, else an estimate from the domains.

    The estimate looks at the values of the types and not only at the Boolean configurations:
    a model with a single Boolean configuration may have millions of values to enumerate.
    """
    estimation = Count(estimate_configurations(boolean, bounds), '≈')
    in_browser = not processes_available()
    if estimation.value > (MAX_Z3_ENUMERATION_IN_BROWSER if in_browser else MAX_Z3_ENUMERATION):
        return estimation
    if in_browser and any(b['feature_type'] != FeatureType.INTEGER.name for b in bounds.values()):
        return estimation  # the other domains may be infinite, and nothing could stop it
    try:
        return Count(await run_limited(context, 90, 'Counting configurations',
                                       count_with_z3, z3_model))
    except FlamaException as error:
        LOGGER.warning('The number of configurations is an estimation: %s', error)
        return estimation


def estimate_configurations(boolean: int, bounds: dict[str, dict[str, Any]]) -> int:
    """Every Boolean configuration with every value of the integer features."""
    total = boolean
    for bound in bounds.values():
        if bound['feature_type'] == FeatureType.INTEGER.name:
            total *= int(bound['max']) - int(bound['min']) + 1
    return total


def count_with_z3(z3_model: Any) -> int:
    return z3_operations.Z3ConfigurationsNumber().execute(z3_model).get_result()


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


def time_limit() -> float:
    """The FMFACTLABEL_TIMEOUT environment variable, in seconds, or DEFAULT_TIMEOUT."""
    return float(os.environ.get('FMFACTLABEL_TIMEOUT', DEFAULT_TIMEOUT))


async def run_limited(context: Context, percentage: int, detail: str,
                      task: Callable[..., Any], *args: Any) -> Any:
    """Run the task in a process that is stopped at the time limit, reporting that it goes on.

    In a browser there are no processes: the task runs here, without limit.
    """
    if not processes_available():
        await context.report(percentage, detail)
        return task(*args)
    limit = time_limit()
    call = IsolatedCall(task, *args, timeout=limit, label=detail)
    start = time.monotonic()
    reported = 0
    try:
        while not call.poll(0.02):
            elapsed = int(time.monotonic() - start)
            if elapsed > reported:
                reported = elapsed
                await context.report(percentage, f'{detail} ({elapsed} s, at most {limit:g} s)')
        return call.result()
    finally:
        call.kill()

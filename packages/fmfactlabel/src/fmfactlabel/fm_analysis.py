from typing import Any

from factlabel import UNAVAILABLE, Count, Percentage

from . import fm_solvers as solvers
from .fm_metrics import features
from .fm_reader import feature_models
from .fm_solvers import (Answers, Commonality, Space, TypedAnswers, answers, commonality, is_boolean,
                         sat, size_statistics, smt, space)
from .fm_structure import Structure, structure


def _variability(answers: Answers, configurations: Count, combinations: int) -> Percentage:
    """The share of the combinations of features that are configurations.

    The combinations do not consider the values of the typed features, so neither do the
    configurations: otherwise the result could be of millions."""
    return Percentage((configurations.value if answers.valid else 0) / combinations)


@feature_models.analysis(
    'Satisfiable (valid)',
    'A feature model is satisfiable (valid, not void) if it represents at least one '
    'configuration.',
    needs=[answers], light=True)
def valid(x: Answers) -> bool:
    return x.valid


@feature_models.analysis(
    'Core features',
    "Features that are part of all the configurations (aka 'common features').",
    ratio_of=features, needs=[answers], light=True)
def core_features(x: Answers) -> list[str]:
    return x.core


@feature_models.analysis(
    'False-optional features',
    'Features included in all possible configurations although not being modelled as '
    'mandatory. The ratio is based on the total number of features.',
    parent=core_features, ratio_of=features, needs=[answers], light=True)
def false_optional_features(x: Answers) -> Any:
    return x.false_optional


@feature_models.analysis(
    'Dead features',
    'Features that cannot appear in any configuration.',
    ratio_of=features, needs=[answers], light=True)
def dead_features(x: Answers) -> list[str]:
    return x.dead


@feature_models.analysis(
    'Variant features',
    'Features that appear only in some configurations (i.e., features that are neither core'
    ' nor dead).',
    ratio_of=features, needs=[answers], light=True)
def variant_features(x: Answers) -> list[str]:
    return x.variant


@feature_models.analysis(
    'Unique features',
    'Features that appear in exactly one configuration. The ratio is based on the total '
    'number of features.',
    parent=variant_features, ratio_of=features, needs=[commonality])
def unique_features(x: Commonality) -> list[str]:
    return x.unique


@feature_models.analysis(
    'Pure optional features',
    'Feature with 0.5 (50%) probability of being selected in a valid configuration (i.e., '
    'their selection is unconstrained). The ratio is based on the total number of features.',
    parent=variant_features, ratio_of=features, needs=[commonality])
def pure_optional_features(x: Commonality) -> list[str]:
    return x.pure_optional


@feature_models.analysis(
    'Configurations',
    'Number of configurations represented by the feature model. This considers Non-Boolean '
    'features and multifeatures. If <=, >=, or ~ is shown, the number represents an '
    'estimation.',
    needs=[space], light=True)
def configurations(x: Space) -> Count:
    return x.configurations


@feature_models.analysis(
    'Boolean configurations',
    'Number of configurations represented by the feature model considering all features as '
    'Boolean features. If <= is shown, the number represents an upper estimation bound.',
    parent=configurations, needs=[is_boolean, solvers.boolean_configurations], light=True)
def boolean_configurations(boolean_model: bool, configurations: Count) -> Any:
    return UNAVAILABLE if boolean_model else configurations


@feature_models.analysis(
    'Unbounded features',
    'Features that can take infinite (unbounded) values and lead to infinite configuration '
    'spaces. The ratio is based on the total number of features.',
    parent=configurations, ratio_of=features, needs=[space, smt], light=True)
def unbounded_features(x: Space, _: TypedAnswers) -> Any:
    return x.unbounded


@feature_models.analysis(
    'Total variability',
    'The total variability measures the flexibility of the SPL considering all features.',
    needs=[answers, solvers.boolean_configurations, structure], light=True)
def total_variability(x: Answers, configurations: Count, s: Structure) -> Percentage:
    # Without the empty combination: the root is in every configuration.
    return _variability(x, configurations, 2 ** len(s.features) - 1)


@feature_models.analysis(
    'Partial variability',
    'The partial variability measures the flexibility of the SPL considering only variant '
    'features.',
    needs=[answers, solvers.boolean_configurations, sat], light=True)
def partial_variability(x: Answers, configurations: Count, boolean: Answers) -> Percentage:
    # FLAME also defines it over 2^n - 1, but here the empty combination counts: a configuration
    # may have no variant feature, only the core ones. Without it, n free features would give
    # more than 100%.
    if not boolean.variant:
        return Percentage(0)
    return _variability(x, configurations, 2 ** len(boolean.variant))


@feature_models.analysis(
    'Homogeneity',
    'The homogeneity measures how similar are the configurations of the SPL.',
    needs=[commonality])
def homogeneity(x: Commonality) -> Percentage:
    return Percentage(x.homogeneity)


@feature_models.analysis(
    'Configuration distribution',
    'Number of configurations having a given number of features.',
    needs=[size_statistics])
def product_distribution(statistics: dict[str, Any]) -> None:
    return None  # only the title of the metrics below


@feature_models.analysis(
    'Mean',
    'Mean number of features occurring in configurations.',
    parent=product_distribution, needs=[size_statistics])
def pd_mean(statistics: dict[str, Any]) -> float:
    return statistics['Mean']


@feature_models.analysis(
    'Standard deviation',
    'Standard deviation of number of features in configurations.',
    parent=product_distribution, needs=[size_statistics])
def pd_std(statistics: dict[str, Any]) -> float:
    return statistics['Standard deviation']


@feature_models.analysis(
    'Median',
    'Median number of features in configurations.',
    parent=product_distribution, needs=[size_statistics])
def pd_median(statistics: dict[str, Any]) -> float:
    return statistics['Median']


@feature_models.analysis(
    'Median absolute deviation',
    'Median absolute deviation number of features in configurations.',
    parent=product_distribution, needs=[size_statistics])
def pd_mad(statistics: dict[str, Any]) -> float:
    return statistics['Median absolute deviation']


@feature_models.analysis(
    'Mode',
    'Most frequently occurring number of features for a configuration.',
    parent=product_distribution, needs=[size_statistics])
def pd_mode(statistics: dict[str, Any]) -> float:
    return statistics['Mode']


@feature_models.analysis(
    'Min',
    'Number of features in the smallest configuration.',
    parent=product_distribution, needs=[size_statistics])
def pd_min(statistics: dict[str, Any]) -> float:
    return statistics['Min']


@feature_models.analysis(
    'Max',
    'Number of features in the largest configuration.',
    parent=product_distribution, needs=[size_statistics])
def pd_max(statistics: dict[str, Any]) -> float:
    return statistics['Max']


@feature_models.analysis(
    'Range',
    'Range of number of features in configurations.',
    parent=product_distribution, needs=[size_statistics])
def pd_range(statistics: dict[str, Any]) -> float:
    return statistics['Range']

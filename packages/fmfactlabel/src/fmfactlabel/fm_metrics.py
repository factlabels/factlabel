from statistics import mean
from typing import Collection, Optional

from flamapy.metamodels.fm_metamodel.models import FeatureType, Relation

from .fm_reader import feature_models
from .fm_structure import Structure, structure


def _mean(numbers: Collection[int]) -> float:
    return mean(numbers) if numbers else 0


def _group_type(relation: Relation) -> Optional[str]:
    if not relation.is_group():
        return None
    if relation.is_or():
        return 'or'
    if relation.is_alternative():
        return 'alternative'
    return 'mutex' if relation.is_mutex() else 'cardinality'


@feature_models.metric(
    'Features',
    'Set of features in the feature model.',
    needs=[structure])
def features(s: Structure) -> list[str]:
    return [f.name for f in s.features]


@feature_models.metric(
    'Abstract features',
    'Features used to structure the feature model that, however, do not have any impact at '
    'implementation level.',
    parent=features, needs=[structure])
def abstract_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.is_abstract]


@feature_models.metric(
    'Abstract leaf features',
    'Abstract and leaf features.',
    parent=abstract_features, needs=[structure])
def abstract_leaf_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.is_abstract and not f.get_relations()]


@feature_models.metric(
    'Abstract compound features',
    'Abstract and compound features.',
    parent=abstract_features, needs=[structure])
def abstract_compound_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.is_abstract and f.get_relations()]


@feature_models.metric(
    'Concrete features',
    'Features that are mapped to at least one implementation artifact.',
    parent=features, needs=[structure])
def concrete_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if not f.is_abstract]


@feature_models.metric(
    'Concrete leaf features',
    'Concrete and leaf features.',
    parent=concrete_features, needs=[structure])
def concrete_leaf_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if not f.is_abstract and not f.get_relations()]


@feature_models.metric(
    'Concrete compound features',
    'Concrete and compound features.',
    parent=concrete_features, needs=[structure])
def concrete_compound_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if not f.is_abstract and f.get_relations()]


@feature_models.metric(
    'Compound features',
    'Features that have subfeatures.',
    parent=features, needs=[structure])
def compound_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.get_relations()]


@feature_models.metric(
    'Leaf features',
    "Features that have not subfeatures (aka 'primitive features' or 'terminal features').",
    parent=features, needs=[structure])
def leaf_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if not f.get_relations()]


@feature_models.metric(
    'Root feature',
    'The root of the feature model.',
    parent=features, needs=[structure])
def root_feature(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.is_root()]


@feature_models.metric(
    'Top features',
    'Features that are first descendants of the root.',
    parent=root_feature, ratio_of=features, needs=[structure])
def top_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.parent is not None and f.parent.is_root()]


@feature_models.metric(
    'Solitary features',
    'Features that are not grouped in a feature group, without the root feature. They are '
    'either mandatory or optional.',
    parent=features, needs=[structure])
def solitary_features(s: Structure) -> list[str]:
    return [r.children[0].name for r in s.relations if r.is_mandatory() or r.is_optional()]


@feature_models.metric(
    'Mandatory features',
    'Features marked as mandatory that need to be selected if its parent is selected.',
    parent=solitary_features, needs=[structure])
def mandatory_features(s: Structure) -> list[str]:
    return [r.children[0].name for r in s.relations if r.is_mandatory()]


@feature_models.metric(
    'Optional features',
    'Feature marked as optional.',
    parent=solitary_features, needs=[structure])
def optional_features(s: Structure) -> list[str]:
    return [r.children[0].name for r in s.relations if r.is_optional()]


@feature_models.metric(
    'Grouped features',
    'Features that occurs in a feature group.',
    parent=features, needs=[structure])
def grouped_features(s: Structure) -> list[str]:
    grouped = {child.name for r in s.relations if r.is_group() for child in r.children}
    return [f.name for f in s.features if f.name in grouped]


@feature_models.metric(
    'Typed features',
    'Non-Boolean features its selection require to provide a value (e.g., a number, a '
    'string,...',
    parent=features, needs=[structure])
def typed_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.feature_type != FeatureType.BOOLEAN]


@feature_models.metric(
    'Numerical features',
    'Features with a Integer or Real type.',
    parent=typed_features, ratio_of=features, needs=[structure])
def numerical_features(s: Structure) -> list[str]:
    return [f.name for f in s.features
            if f.feature_type in (FeatureType.INTEGER, FeatureType.REAL)]


@feature_models.metric(
    'Integer features',
    'Features with a Integer type.',
    parent=numerical_features, ratio_of=features, needs=[structure])
def integer_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.feature_type == FeatureType.INTEGER]


@feature_models.metric(
    'Real features',
    'Features with a Real type.',
    parent=numerical_features, ratio_of=features, needs=[structure])
def real_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.feature_type == FeatureType.REAL]


@feature_models.metric(
    'String features',
    'Features with a String type.',
    parent=typed_features, ratio_of=features, needs=[structure])
def string_features(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.feature_type == FeatureType.STRING]


@feature_models.metric(
    'Multi-features',
    "Features with cardinalities (aka 'clonable features')",
    parent=features, needs=[structure])
def multi_features(s: Structure) -> list[str]:
    return [f.name for f in s.features
            if (f.feature_cardinality.min, f.feature_cardinality.max) != (1, 1)]


@feature_models.metric(
    'Tree relationships',
    'Relationships between a feature and its subfeatures. Each feature group is a single '
    'relationship.',
    needs=[structure])
def tree_relationships(s: Structure) -> list[str]:
    return [str(r) for r in s.relations]


@feature_models.metric(
    'Feature groups',
    'Features that express a choice over the grouped features in a group.',
    parent=tree_relationships, needs=[structure])
def feature_groups(s: Structure) -> list[str]:
    return [str(r) for r in s.relations if r.is_group()]


@feature_models.metric(
    'Alternative groups',
    'Feature groups that require the selection of just one child (i.e., [1..1] '
    'cardinality).',
    parent=feature_groups, needs=[structure])
def alternative_groups(s: Structure) -> list[str]:
    return [str(r) for r in s.relations if _group_type(r) == 'alternative']


@feature_models.metric(
    'Or groups',
    'Feature groups that require the selection of at least one child (i.e., [1..*] '
    'cardinality).',
    parent=feature_groups, needs=[structure])
def or_groups(s: Structure) -> list[str]:
    return [str(r) for r in s.relations if _group_type(r) == 'or']


@feature_models.metric(
    'Mutex groups',
    'Feature groups that require the selection of zero or just one child (i.e., [0..1] '
    'cardinality).',
    parent=feature_groups, needs=[structure])
def mutex_groups(s: Structure) -> list[str]:
    return [str(r) for r in s.relations if _group_type(r) == 'mutex']


@feature_models.metric(
    'Cardinality groups',
    'Feature groups with arbitraty cardinality [a..b] that require the selection of an '
    'minimum and a maximum number of children.',
    parent=feature_groups, needs=[structure])
def cardinality_groups(s: Structure) -> list[str]:
    return [str(r) for r in s.relations if _group_type(r) == 'cardinality']


@feature_models.metric(
    'Depth of tree',
    'Number of features of the longest path from the root to the leaf features.',
    needs=[structure])
def depth_tree(s: Structure) -> int:
    return max(s.leaf_depths)


@feature_models.metric(
    'Mean depth of tree',
    'Number of features of the mean path from the root to the leaf features.',
    parent=depth_tree, needs=[structure])
def mean_depth_tree(s: Structure) -> float:
    return mean(s.leaf_depths)


@feature_models.metric(
    'Branching factor',
    "Average number of children per non-leaf feature (aka 'Ratio of Variability').",
    needs=[structure])
def branching_factor(s: Structure) -> float:
    return _mean([n for n in s.children if n])


@feature_models.metric(
    'Min children per feature',
    'Minimal number of children per non-leaf feature.',
    parent=branching_factor, needs=[structure])
def min_children_per_feature(s: Structure) -> Optional[int]:
    return min((n for n in s.children if n), default=None)


@feature_models.metric(
    'Max children per feature',
    'Maximal number of children per feature.',
    parent=branching_factor, needs=[structure])
def max_children_per_feature(s: Structure) -> int:
    return max(s.children)


@feature_models.metric(
    'Avg children per feature',
    'Average number of children per feature.',
    parent=branching_factor, needs=[structure])
def avg_children_per_feature(s: Structure) -> float:
    return _mean(s.children)


@feature_models.metric(
    'Cross-tree constraints',
    'Textual cross-tree constraints.',
    needs=[structure])
def cross_tree_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints]


@feature_models.metric(
    'Logical constraints',
    'Constraints with only logical operators.',
    parent=cross_tree_constraints, needs=[structure])
def logical_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.is_logical]


@feature_models.metric(
    'Single feature constraints',
    'Constraints with a single feature or negated feature.',
    parent=logical_constraints, needs=[structure])
def single_feature_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'single']


@feature_models.metric(
    'Simple constraints',
    'Requires and Excludes constraints.',
    parent=logical_constraints, needs=[structure])
def simple_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind in ('requires', 'excludes')]


@feature_models.metric(
    'Requires constraints',
    'Constraints modeling that the activation of a feature f1 implies the activation of a '
    'feature f2.',
    parent=simple_constraints, needs=[structure])
def requires_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'requires']


@feature_models.metric(
    'Excludes constraints',
    'Constraints modeling that two features are mutually exclusive and cannot be activated '
    'together.',
    parent=simple_constraints, needs=[structure])
def excludes_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'excludes']


@feature_models.metric(
    'Complex constraints',
    'Constraints in arbitrary propositional logic formulae.',
    parent=logical_constraints, needs=[structure])
def complex_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind in ('pseudo-complex', 'strict-complex')]


@feature_models.metric(
    'Pseudo-complex constraints',
    'Constraints that are convertible to a set of simple constraints.',
    parent=complex_constraints, needs=[structure])
def pseudo_complex_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'pseudo-complex']


@feature_models.metric(
    'Strict-complex constraints',
    'Constraints that cannot be converted to a set of simple constraints.',
    parent=complex_constraints, needs=[structure])
def strict_complex_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'strict-complex']


@feature_models.metric(
    'Arithmetic constraints',
    'Constraints with at least one arithmetic operator.',
    parent=cross_tree_constraints, needs=[structure])
def arithmetic_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'arithmetic']


@feature_models.metric(
    'Aggregation constraints',
    'Constraints with at least one aggregation operator.',
    parent=cross_tree_constraints, needs=[structure])
def aggregation_constraints(s: Structure) -> list[str]:
    return [c.text for c in s.constraints if c.kind == 'aggregation']


@feature_models.metric(
    'Features in constraints',
    "Features involved in cross-tree constraints. The ratio to the total number of features"
    " is called 'Extra constraint representativeness (ECR)'.",
    parent=cross_tree_constraints, ratio_of=features, needs=[structure])
def features_in_constraints(s: Structure) -> list[str]:
    return sorted(s.constraints_per_feature)


@feature_models.metric(
    'Min features per constraint',
    'The minimal number of features involved per cross-tree constraint.',
    parent=features_in_constraints, needs=[structure])
def min_features_per_constraint(s: Structure) -> int:
    return min((len(c.features) for c in s.constraints), default=0)


@feature_models.metric(
    'Max features per constraint',
    'The maximal number of features involved per cross-tree constraint.',
    parent=features_in_constraints, needs=[structure])
def max_features_per_constraint(s: Structure) -> int:
    return max((len(c.features) for c in s.constraints), default=0)


@feature_models.metric(
    'Avg features per constraint',
    'The average number of features involved per cross-tree constraint.',
    parent=features_in_constraints, needs=[structure])
def avg_features_per_constraint(s: Structure) -> float:
    return _mean([len(c.features) for c in s.constraints])


@feature_models.metric(
    'Avg constraints per feature',
    'The average number of constraints per feature.',
    parent=cross_tree_constraints, needs=[structure])
def avg_constraints_per_feature(s: Structure) -> float:
    return _mean(s.constraints_per_feature.values())


@feature_models.metric(
    'Min constraints per feature',
    'The minimal number of constraints per feature.',
    parent=cross_tree_constraints, needs=[structure])
def min_constraints_per_feature(s: Structure) -> int:
    return min(s.constraints_per_feature.values(), default=0)


@feature_models.metric(
    'Max constraints per feature',
    'The maximal number of constraints per feature.',
    parent=cross_tree_constraints, needs=[structure])
def max_constraints_per_feature(s: Structure) -> int:
    return max(s.constraints_per_feature.values(), default=0)


@feature_models.metric(
    'Attributes',
    'Features attributes in the model (i.e., number of distinct attributes).',
    needs=[structure])
def feature_attributes(s: Structure) -> list[str]:
    return sorted({a.name for f in s.features for a in f.get_attributes()})


@feature_models.metric(
    'Features with attributes',
    'Features that contain some attributes defined in the model.',
    parent=feature_attributes, ratio_of=features, needs=[structure])
def features_with_attributes(s: Structure) -> list[str]:
    return [f.name for f in s.features if f.get_attributes()]


@feature_models.metric(
    'Min attributes per feature',
    'The minimal number of attributes in a feature.',
    parent=feature_attributes, needs=[structure])
def min_attributes_per_feature(s: Structure) -> int:
    return min(s.attributes)


@feature_models.metric(
    'Max attributes per feature',
    'The maximal number of attributes in a feature.',
    parent=feature_attributes, needs=[structure])
def max_attributes_per_feature(s: Structure) -> int:
    return max(s.attributes)


@feature_models.metric(
    'Avg attributes per feature',
    'Average number of attributes in features.',
    parent=feature_attributes, needs=[structure])
def avg_attributes_per_feature(s: Structure) -> float:
    return _mean(s.attributes)


@feature_models.metric(
    'Avg attributes per feature w. attributes',
    'Average number of attributes in features with attributes.',
    parent=feature_attributes, needs=[structure])
def avg_attributes_per_feature_with_attributes(s: Structure) -> float:
    return _mean([n for n in s.attributes if n])

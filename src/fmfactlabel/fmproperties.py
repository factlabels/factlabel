from enum import Enum
from typing import Type

from factlabel import Property, ModelCatalog


class FMModelCatalog(ModelCatalog):

    @property
    def metadata(self) -> Type[Enum]:
        return FMMetadata

    @property
    def structural_metrics(self) -> Type[Enum]:
        return FMStructuralMetrics

    @property
    def semantic_metrics(self) -> Type[Enum]:
        return FMSemanticMetrics


class FMMetadata(Enum):
    NAME = Property('Name', 'Name of the feature model.')
    DESCRIPTION = Property('Description', 'Description of the feature model.')
    AUTHOR = Property('Author', 'Author of the feature model')
    YEAR = Property('Year', 'Year of creation of the feature model')
    REFERENCE = Property('Reference', 'Main paper for reference or DOI of the feature model')
    TAGS = Property('Tags', 'Tags or keywords that identify the feature model.')
    DOMAIN = Property('Domain', 'Domain of the feature model.')
    LANGUAGE_LEVEL = Property('Language level', 'Language level of the feature model.')


class FMStructuralMetrics(Enum):
    FEATURES = Property('Features', 'Set of features in the feature model.')
    ABSTRACT_FEATURES = Property('Abstract features', 'Features used to structure the feature model that, however, do not have any impact at implementation level.', FEATURES)
    ABSTRACT_COMPOUND_FEATURES = Property('Abstract compound features', "Abstract and compound features.", ABSTRACT_FEATURES)
    ABSTRACT_LEAF_FEATURES = Property('Abstract leaf features', "Abstract and leaf features.", ABSTRACT_FEATURES)
    CONCRETE_FEATURES = Property('Concrete features', 'Features that are mapped to at least one implementation artifact.', FEATURES)
    CONCRETE_COMPOUND_FEATURES = Property('Concrete compound features', "Concrete and compound features.", CONCRETE_FEATURES)
    CONCRETE_LEAF_FEATURES = Property('Concrete leaf features', "Concrete and leaf features.", CONCRETE_FEATURES)
    
    ROOT_FEATURE = Property('Root feature', 'The root of the feature model.', FEATURES)
    TOP_FEATURES = Property('Top features', 'Features that are first descendants of the root.', FEATURES)
    COMPOUND_FEATURES = Property('Compound features', "Features that have subfeatures.", FEATURES)
    LEAF_FEATURES = Property('Leaf features', "Features that have not subfeatures (aka 'primitive features' or 'terminal features').", FEATURES)
    GROUPED_FEATURES = Property('Grouped features', 'Features that occurs in a feature group.', FEATURES)
    SOLITARY_FEATURES = Property('Solitary features', 'Features that are not grouped in a feature group.', FEATURES)

    BOOLEAN_FEATURES = Property('Boolean features', 'Pure Boolean features (i.e., features with a Boolean type)', FEATURES)
    TYPED_FEATURES = Property('Typed features', 'Non-Boolean features its selection require to provide a value (e.g., a number, a string,...', FEATURES)
    NUMERICAL_FEATURES = Property('Numerical features', 'Features with a Integer or Real type.', TYPED_FEATURES)
    INTEGER_FEATURES = Property('Integer features', 'Features with a Integer type.', NUMERICAL_FEATURES)
    REAL_FEATURES = Property('Real features', 'Features with a Real type.', NUMERICAL_FEATURES)
    STRING_FEATURES = Property('String features', 'Features with a String type.', TYPED_FEATURES)
    MULTI_FEATURES = Property('Multi-features', "Features with cardinalities (aka 'clonable features')", FEATURES)

    TREE_RELATIONSHIPS = Property('Tree relationships', 'Number of relationships (edges) of the feature model.')
    MANDATORY_FEATURES = Property('Mandatory features', 'Features marked as mandatory that need to be selected if its parent is selected.', TREE_RELATIONSHIPS)
    OPTIONAL_FEATURES = Property('Optional features', 'Feature marked as optional.', TREE_RELATIONSHIPS)
    FEATURE_GROUPS = Property('Feature groups', 'Features that express a choice over the grouped features in a group.', TREE_RELATIONSHIPS)
    ALTERNATIVE_GROUPS = Property('Alternative groups', "Feature groups that require the selection of just one child (i.e., [1..1] cardinality).", FEATURE_GROUPS)
    OR_GROUPS = Property('Or groups', "Feature groups that require the selection of at least one child (i.e., [1..*] cardinality).", FEATURE_GROUPS)
    MUTEX_GROUPS = Property('Mutex groups', "Feature groups that require the selection of zero or just one child (i.e., [0..1] cardinality).", FEATURE_GROUPS)
    CARDINALITY_GROUPS = Property('Cardinality groups', "Feature groups with arbitraty cardinality [a..b] that require the selection of an minimum and a maximum number of children.", FEATURE_GROUPS)
    
    DEPTH_TREE = Property('Depth of tree', 'Number of features of the longest path from the root to the leaf features.')
    MEAN_DEPTH_TREE = Property('Mean depth of tree', 'Number of features of the mean path from the root to the leaf features.', DEPTH_TREE)
    
    BRANCHING_FACTOR = Property('Branching factor', "Average number of children per non-leaf feature (aka 'Ratio of Variability').")  # Also 'Avg children per feature'
    MIN_CHILDREN_PER_FEATURE = Property('Min children per feature', 'Minimal number of children per non-leaf feature.', BRANCHING_FACTOR)
    MAX_CHILDREN_PER_FEATURE = Property('Max children per feature', 'Maximal number of children per feature.', BRANCHING_FACTOR)
    AVG_CHILDREN_PER_FEATURE = Property('Avg children per feature', "Average number of children per feature.", BRANCHING_FACTOR)
    
    CROSS_TREE_CONSTRAINTS = Property('Cross-tree constraints', 'Textual cross-tree constraints.')
    LOGICAL_CONSTRAINTS = Property('Logical constraints', 'Constraints with only logical operators.', CROSS_TREE_CONSTRAINTS)
    SINGLE_FEATURE_CONSTRAINTS = Property('Single feature constraints', 'Constraints with a single feature or negated feature.', LOGICAL_CONSTRAINTS)
    SIMPLE_CONSTRAINTS = Property('Simple constraints', 'Requires and Excludes constraints.', LOGICAL_CONSTRAINTS)  # Requires and excludes
    REQUIRES_CONSTRAINTS = Property('Requires constraints', 'Constraints modeling that the activation of a feature f1 implies the activation of a feature f2.', SIMPLE_CONSTRAINTS)
    EXCLUDES_CONSTRAINTS = Property('Excludes constraints', 'Constraints modeling that two features are mutually exclusive and cannot be activated together.', SIMPLE_CONSTRAINTS)
    COMPLEX_CONSTRAINTS = Property('Complex constraints', 'Constraints in arbitrary propositional logic formulae.', LOGICAL_CONSTRAINTS)  # Prop logic constraints (aka advanced constraints)
    PSEUDO_COMPLEX_CONSTRAINTS = Property('Pseudo-complex constraints', 'Constraints that are convertible to a set of simple constraints.', COMPLEX_CONSTRAINTS)
    STRICT_COMPLEX_CONSTRAINTS = Property('Strict-complex constraints', 'Constraints that cannot be converted to a set of simple constraints.', COMPLEX_CONSTRAINTS)
    ARITHMETIC_CONSTRAINTS = Property('Arithmetic constraints', 'Constraints with at least one arithmetic operator.', CROSS_TREE_CONSTRAINTS)
    AGGREGATION_CONSTRAINTS = Property('Aggregation constraints', 'Constraints with at least one aggregation operator.', CROSS_TREE_CONSTRAINTS)
    
    EXTRA_CONSTRAINT_REPRESENTATIVENESS = Property('Features in constraints', "Features involved in cross-tree constraints. The ratio to the total number of features is called 'Extra constraint representativeness (ECR)'.", FEATURES)
    MIN_FEATURES_PER_CONSTRAINT = Property('Min features per constraint', "The minimal number of features involved per cross-tree constraint.", EXTRA_CONSTRAINT_REPRESENTATIVENESS)
    MAX_FEATURES_PER_CONSTRAINT = Property('Max features per constraint', "The maximal number of features involved per cross-tree constraint.", EXTRA_CONSTRAINT_REPRESENTATIVENESS)
    AVG_FEATURES_PER_CONSTRAINT = Property('Avg features per constraint', "The average number of features involved per cross-tree constraint.", EXTRA_CONSTRAINT_REPRESENTATIVENESS)

    MIN_CONSTRAINTS_PER_FEATURE = Property('Min constraints per feature', 'The minimal number of constraints per feature.', CROSS_TREE_CONSTRAINTS)
    MAX_CONSTRAINTS_PER_FEATURE = Property('Max constraints per feature', 'The maximal number of constraints per feature.', CROSS_TREE_CONSTRAINTS)
    AVG_CONSTRAINTS_PER_FEATURE = Property('Avg constraints per feature', 'The average number of constraints per feature.', CROSS_TREE_CONSTRAINTS) 

    FEATURE_ATTRIBUTES = Property('Attributes', 'Features attributes in the model (i.e., number of distinct attributes).')
    FEATURES_WITH_ATTRIBUTES = Property('Features with attributes', 'Features that contain some attributes defined in the model.', FEATURES)
    MIN_ATTRIBUTES_PER_FEATURE = Property('Min attributes per feature', 'The minimal number of attributes in a feature.', FEATURE_ATTRIBUTES)
    MAX_ATTRIBUTES_PER_FEATURE = Property('Max attributes per feature', 'The maximal number of attributes in a feature.', FEATURE_ATTRIBUTES)
    AVG_ATTRIBUTES_PER_FEATURE = Property('Avg attributes per feature', 'Average number of attributes in features.', FEATURE_ATTRIBUTES)
    AVG_ATTRIBUTES_PER_FEATURE_WITH_ATTRIBUTES = Property('Avg attributes per feature w. attributes', 'Average number of attributes in features with attributes.', FEATURE_ATTRIBUTES)
    
    
class FMSemanticMetrics(Enum):
    SATISFIABLE = Property('Satisfiable (valid)', 'A feature model is satisfiable (valid, not void) if it represents at least one configuration.')
    CORE_FEATURES = Property('Core features', "Features that are part of all the configurations (aka 'common features').")
    FALSE_OPTIONAL_FEATURES = Property('False-optional features', "Features included in all possible configurations although not being modelled as mandatory. The ratio is based on the total number of features.", CORE_FEATURES)
    DEAD_FEATURES = Property('Dead features', 'Features that cannot appear in any configuration.')
    VARIANT_FEATURES = Property('Variant features', "Features that appear only in some configurations (i.e., features that are neither core nor dead, aka 'real optional features').")
    UNIQUE_FEATURES = Property('Unique features', 'Features that appear in exactly one configuration. The ratio is based on the total number of features.', VARIANT_FEATURES)
    PURE_OPTIONAL_FEATURES = Property('Pure optional features', 'Feature with 0.5 (50%) probability of being selected in a valid configuration (i.e., their selection is unconstrained). The ratio is based on the total number of features.', VARIANT_FEATURES)
    
    CONFIGURATIONS = Property('Configurations', 'Number of configurations represented by the feature model. This considers Non-Boolean features and multifeatures. If <=, >=, or ~ is shown, the number represents an estimation.')
    BOOLEAN_CONFIGURATIONS = Property('Boolean configurations', 'Number of configurations represented by the feature model considering all features as Boolean features. If <= is shown, the number represents an upper estimation bound.', CONFIGURATIONS)
    UNBOUNDED_FEATURES = Property('Unbounded features', 'Features that can take infinite (unbounded) values and lead to infinite configuration spaces. The ratio is based on the total number of features.', CONFIGURATIONS)
    TOTAL_VARIABILITY = Property('Total variability', 'The total variability measures the flexibility of the SPL considering all features.')
    PARTIAL_VARIABILITY = Property('Partial variability', 'The partial variability measures the flexibility of the SPL considering only variant features.')
    HOMOGENEITY = Property('Homogeneity', 'The homogeneity measures how similar are the configurations of the SPL.')
    PRODUCT_DISTRIBUTION = Property('Configuration distribution', 'Number of configurations having a given number of features.')
    PD_MODE = Property('Mode', 'Most frequently occurring number of features for a configuration.', PRODUCT_DISTRIBUTION)
    PD_MIN = Property('Min', 'Number of features in the smallest configuration.', PRODUCT_DISTRIBUTION)
    PD_MAX = Property('Max', 'Number of features in the largest configuration.', PRODUCT_DISTRIBUTION)
    PD_RANGE = Property('Range', 'Range of number of features in configurations.', PRODUCT_DISTRIBUTION)
    PD_MEAN = Property('Mean', 'Mean number of features occurring in configurations.', PRODUCT_DISTRIBUTION)
    PD_STD = Property('Standard deviation', 'Standard deviation of number of features in configurations.', PRODUCT_DISTRIBUTION)
    PD_MEDIAN = Property('Median', 'Median number of features in configurations.', PRODUCT_DISTRIBUTION)
    PD_MAD = Property('Median absolute deviation', 'Median absolute deviation number of features in configurations.', PRODUCT_DISTRIBUTION)
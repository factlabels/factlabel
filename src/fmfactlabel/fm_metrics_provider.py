from abc import abstractmethod
from collections import defaultdict
from enum import Enum
import statistics
from typing import Any, Callable, Optional

from flamapy.metamodels.fm_metamodel.models import FeatureModel, Feature
from flamapy.metamodels.fm_metamodel.operations import FMLanguageLevel, LanguageLevel
from flamapy.metamodels.fm_metamodel.transformations import UVLReader


from factlabel import ProgressSignal, MetricProvider, PropertyEntry, PropertyMeasure
from fm_characterization.fmfactlabel.fm_properties import FMProperties
from fm_metamodel.flamapy.metamodels.fm_metamodel.models.feature_model import FeatureType
from fmfactlabel import FMMetadata, FMStructuralMetrics, FMSemanticMetrics, ModelCatalog, FMModelCatalog


class FMMetricProvider(MetricProvider[FeatureModel]):

    def __init__(self, on_progress: Optional[Callable[[ProgressSignal], None]] = None, custom_metadata: Optional[dict[str, Any]] = None) -> None:
        super().__init__(on_progress)
        self.custom_metadata: dict[str, Any] = custom_metadata or {}

    @property
    def catalog(self) -> ModelCatalog:
        return FMModelCatalog
        
    async def load_model(self, model_path: str) -> FeatureModel:
        return UVLReader().transform(model_path)

    async def compute_metadata(self, model: FeatureModel) -> list[PropertyEntry]:
        meta = self.catalog.metadata
        results = []
        mapping = {
            meta.NAME: self.custom_metadata.get('name', model.root.name),
            meta.DESCRIPTION: self.custom_metadata.get('description'),
            meta.AUTHOR: self.custom_metadata.get('author'),
            meta.YEAR: self.custom_metadata.get('year'),
            meta.REFERENCE: self.custom_metadata.get('reference'),
            meta.TAGS: self.custom_metadata.get('tags'),
            meta.DOMAIN: self.custom_metadata.get('domain'),
        }
        for prop_enum, value in mapping.items():
            results.append(PropertyEntry(property=prop_enum.property, value=value))
        # Compute language level
        lang_level = self._get_language_level(model)
        minor_levels = ', '.join(level.name.capitalize().replace('_', ' ') for level in lang_level.minors)
        minor_levels = f' ({minor_levels})' if minor_levels else ''
        lang_level_str = f"{lang_level.major.name.capitalize()}{minor_levels}"
        results.append(PropertyEntry(property=meta.LANGUAGE_LEVEL.property, value=lang_level_str))

        return results

    async def compute_structural_metrics(self, model: FeatureModel) -> list[PropertyEntry]:
        raw_metrics = self._traverse_model_metrics(model)
        measures_dict = {
            prop_enum.property: PropertyMeasure(prop_enum.property, raw_metrics.get(prop_enum.value))
            for prop_enum in self.catalog.Structural
        }
        for measure in measures_dict.values():
            measure.set_ratio(measures_dict)
        
        # return [measures_dict[p.property] for p in self.catalog.Structural]  # Guarantees the order of the metrics as defined in the catalog
        return list(measures_dict.values())

    async def compute_semantic_metrics(self, model: FeatureModel) -> list[PropertyEntry]:
        ...

    def _get_language_level(self, model: FeatureModel) -> LanguageLevel:
        return FMLanguageLevel().execute(model).get_result()
    
    def _traverse_model_metrics(self, model: FeatureModel) -> dict[str, Any]:
        metrics = self._initialize_metrics_dict()
        if model.root:
            self._run_traverse_feature_metrics(model.root, metrics)
        self._run_traverse_constraints_metrics(model, metrics)
        self._post_process_metrics(metrics)
        return metrics
    
    def _initialize_metrics_dict(self) -> dict[str, Any]:
        metrics = {prop.value: [] for prop in self.catalog.Structural}
        
        metrics.update({
            'Branches': 0,
            'Children': 0,
            FMStructuralMetrics.MIN_CHILDREN_PER_FEATURE.value: None,
            FMStructuralMetrics.MAX_CHILDREN_PER_FEATURE.value: 0,
            FMStructuralMetrics.DEPTH_TREE.value: 0,
            FMStructuralMetrics.FEATURE_ATTRIBUTES.value: set(),
            FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value: set(),
            FMStructuralMetrics.AVG_CONSTRAINTS_PER_FEATURE.value: defaultdict(int)
        })
        return metrics
    
    def _run_traverse_feature_metrics(self, root: Feature, metrics: dict[str, Any]) -> None:
        # Stack for iterative traversal: (feature, current depth)
        stack: list[tuple[Feature, int]] = [(root, 0)]
        
        while stack:
            feature, depth = stack.pop()
            
            if feature is None:
                continue

            # Feature Registration and Basic Hierarchy
            metrics[FMStructuralMetrics.FEATURES.value].append(feature.name)
            if feature.parent is None:
                metrics[FMStructuralMetrics.ROOT_FEATURE.value].append(feature.name)
                metrics[FMStructuralMetrics.SOLITARY_FEATURES.value].append(feature.name)
            elif feature.parent.is_root():
                metrics[FMStructuralMetrics.TOP_FEATURES.value].append(feature.name)
            if feature.parent is not None and not feature.parent.is_group():
                metrics[FMStructuralMetrics.SOLITARY_FEATURES.value].append(feature.name)
            # Features types
            if feature.feature_cardinality.min != 1 or feature.feature_cardinality.max != 1:
                metrics[FMStructuralMetrics.MULTI_FEATURES.value].append(feature.name)
            if feature.feature_type != FeatureType.BOOLEAN:
                metrics[FMStructuralMetrics.TYPED_FEATURES.value].append(feature.name)
                if feature.feature_type == FeatureType.INTEGER:
                    metrics[FMStructuralMetrics.INTEGER_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.NUMERICAL_FEATURES.value].append(feature.name)
                elif feature.feature_type == FeatureType.REAL:
                    metrics[FMStructuralMetrics.REAL_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.NUMERICAL_FEATURES.value].append(feature.name)
                elif feature.feature_type == FeatureType.STRING:
                    metrics[FMStructuralMetrics.STRING_FEATURES.value].append(feature.name)
            # Attributes
            attributes = feature.get_attributes()
            metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE.value].append(len(attributes))
            if attributes:
                metrics[FMStructuralMetrics.FEATURES_WITH_ATTRIBUTES.value].append(feature.name)
                metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE_WITH_ATTRIBUTES.value].append(len(attributes))
                for attribute in attributes:
                    metrics[FMStructuralMetrics.FEATURE_ATTRIBUTES.value].add(attribute.name)

            # 3. Relations and Descendants
            relations = feature.get_relations()
            n_children = 0
            
            if relations:
                metrics[FMStructuralMetrics.COMPOUND_FEATURES.value].append(feature.name)
                metrics['Branches'] += 1
                
                # Concrete vs Abstract classification
                if feature.is_abstract:
                    metrics[FMStructuralMetrics.ABSTRACT_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.ABSTRACT_COMPOUND_FEATURES.value].append(feature.name)
                else:
                    metrics[FMStructuralMetrics.CONCRETE_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.CONCRETE_COMPOUND_FEATURES.value].append(feature.name)

                for rel in relations:
                    metrics[FMStructuralMetrics.TREE_RELATIONSHIPS.value].append(str(rel))
                    
                    # Group Management and Children Logic
                    if rel.is_group():
                        metrics[FMStructuralMetrics.FEATURE_GROUPS.value].append(str(rel))
                        if rel.is_or():
                            metrics[FMStructuralMetrics.OR_GROUPS.value].append(str(rel))
                        elif rel.is_alternative():
                            metrics[FMStructuralMetrics.ALTERNATIVE_GROUPS.value].append(str(rel))
                        elif rel.is_mutex():
                            metrics[FMStructuralMetrics.MUTEX_GROUPS.value].append(str(rel))
                        else:
                            metrics[FMStructuralMetrics.CARDINALITY_GROUPS.value].append(str(rel))
                        for child in reversed(rel.children):
                            metrics[FMStructuralMetrics.GROUPED_FEATURES.value].append(child.name)
                            stack.append((child, depth + 1))
                        n_children += len(rel.children)
                    else:
                        # Single Relationships (Mandatory/Optional)
                        prop = (FMStructuralMetrics.MANDATORY_FEATURES if rel.is_mandatory() 
                                else FMStructuralMetrics.OPTIONAL_FEATURES)
                        metrics[prop.value].append(feature.name)
                        stack.append((rel.children[0], depth + 1))
                        n_children += 1
                
                # Local children statistics
                metrics['Children'] += n_children
                metrics[FMStructuralMetrics.MIN_CHILDREN_PER_FEATURE.value] = n_children if metrics[FMStructuralMetrics.MIN_CHILDREN_PER_FEATURE.value] is None else min(metrics[FMStructuralMetrics.MIN_CHILDREN_PER_FEATURE.value], n_children)
                metrics[FMStructuralMetrics.MAX_CHILDREN_PER_FEATURE.value] = max(metrics[FMStructuralMetrics.MAX_CHILDREN_PER_FEATURE.value], n_children)
                
            else:
                metrics[FMStructuralMetrics.LEAF_FEATURES.value].append(feature.name)
                metrics[FMStructuralMetrics.MEAN_DEPTH_TREE.value].append(depth)
                metrics[FMStructuralMetrics.DEPTH_TREE.value] = max(metrics[FMStructuralMetrics.DEPTH_TREE.value], depth)
                
                if feature.is_abstract:
                    metrics[FMStructuralMetrics.ABSTRACT_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.ABSTRACT_LEAF_FEATURES.value].append(feature.name)
                else:
                    metrics[FMStructuralMetrics.CONCRETE_FEATURES.value].append(feature.name)
                    metrics[FMStructuralMetrics.CONCRETE_LEAF_FEATURES.value].append(feature.name)

            metrics[FMStructuralMetrics.AVG_CHILDREN_PER_FEATURE.value].append(n_children)
    
    def _run_traverse_constraints_metrics(self, fm: FeatureModel, metrics: dict[str, Any]) -> None:
        for ctc in fm.get_constraints():
            # We use the string representation of the constraint as the value
            ctc_str = ctc.ast.pretty_str()
            metrics[FMStructuralMetrics.CROSS_TREE_CONSTRAINTS.value].append(ctc_str)

            # Classification by type of logical constraint
            if ctc.is_logical_constraint():
                metrics[FMStructuralMetrics.LOGICAL_CONSTRAINTS.value].append(ctc_str)
                
                if ctc.is_single_feature_constraint():
                    metrics[FMStructuralMetrics.SINGLE_FEATURE_CONSTRAINTS.value].append(ctc_str)
                elif ctc.is_requires_constraint():
                    metrics[FMStructuralMetrics.SIMPLE_CONSTRAINTS.value].append(ctc_str)
                    metrics[FMStructuralMetrics.REQUIRES_CONSTRAINTS.value].append(ctc_str)
                elif ctc.is_excludes_constraint():
                    metrics[FMStructuralMetrics.SIMPLE_CONSTRAINTS.value].append(ctc_str)
                    metrics[FMStructuralMetrics.EXCLUDES_CONSTRAINTS.value].append(ctc_str)
                else:
                    metrics[FMStructuralMetrics.COMPLEX_CONSTRAINTS.value].append(ctc_str)
                    if ctc.is_pseudocomplex_constraint():
                        metrics[FMStructuralMetrics.PSEUDO_COMPLEX_CONSTRAINTS.value].append(ctc_str)
                    else:
                        metrics[FMStructuralMetrics.STRICT_COMPLEX_CONSTRAINTS.value].append(ctc_str)
            
            # Non-logical constraints (arithmetic/aggregation)
            elif ctc.is_aggregation_constraint():
                metrics[FMStructuralMetrics.AGGREGATION_CONSTRAINTS.value].append(ctc_str)
            elif ctc.is_arithmetic_constraint():
                metrics[FMStructuralMetrics.ARITHMETIC_CONSTRAINTS.value].append(ctc_str)
            
            # Analysis of features involved in the constraint
            features_in_ctc = ctc.get_features()
            # Representativeness (set for avoiding duplicates)
            metrics[FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value].update(features_in_ctc)
            # Data for average features per constraint
            metrics[FMStructuralMetrics.AVG_FEATURES_PER_CONSTRAINT.value].append(len(features_in_ctc))
            
            # Counter of constraints per feature
            for feature in features_in_ctc:
                metrics[FMStructuralMetrics.AVG_CONSTRAINTS_PER_FEATURE.value][feature] += 1

    def _post_process_metrics(self, metrics: dict[str, Any]) -> None:
        def get_mean(data): return statistics.mean(data) if data else 0

        # Branching and Depth
        metrics[FMStructuralMetrics.BRANCHING_FACTOR.value] = (
            round(metrics['Children'] / metrics['Branches'], 2) if metrics['Branches'] > 0 else 0
        )
        metrics[FMStructuralMetrics.MEAN_DEPTH_TREE.value] = get_mean(metrics[FMStructuralMetrics.MEAN_DEPTH_TREE.value])
        metrics[FMStructuralMetrics.AVG_CHILDREN_PER_FEATURE.value] = get_mean(metrics[FMStructuralMetrics.AVG_CHILDREN_PER_FEATURE.value])

        # Attributes
        attr_counts = metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE.value]
        metrics[FMStructuralMetrics.MIN_ATTRIBUTES_PER_FEATURE.value] = min(attr_counts) if attr_counts else 0
        metrics[FMStructuralMetrics.MAX_ATTRIBUTES_PER_FEATURE.value] = max(attr_counts) if attr_counts else 0
        metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE.value] = get_mean(attr_counts)
        metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE_WITH_ATTRIBUTES.value] = get_mean(
            metrics[FMStructuralMetrics.AVG_ATTRIBUTES_PER_FEATURE_WITH_ATTRIBUTES.value]
        )

        # Clean-up: Convert sets to lists for size calculation by PropertyMeasure
        metrics[FMStructuralMetrics.FEATURE_ATTRIBUTES.value] = list(metrics[FMStructuralMetrics.FEATURE_ATTRIBUTES.value])
        metrics[FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value] = list(
            metrics[FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value]
        )
        
        # Constraint Processing (Assuming traverse_constraints_metrics was executed before)
        # Stats of constraints per feature (using the list of features per constraint)
        f_per_c = metrics[FMStructuralMetrics.AVG_FEATURES_PER_CONSTRAINT.value]
        metrics[FMStructuralMetrics.MIN_FEATURES_PER_CONSTRAINT.value] = min(f_per_c) if f_per_c else 0
        metrics[FMStructuralMetrics.MAX_FEATURES_PER_CONSTRAINT.value] = max(f_per_c) if f_per_c else 0
        # Replace the list with its mean for direct use by PropertyMeasure
        metrics[FMStructuralMetrics.AVG_FEATURES_PER_CONSTRAINT.value] = get_mean(f_per_c)

        # Stats of constraints per feature (using the counter by feature name)
        c_per_f_counts = metrics[FMStructuralMetrics.AVG_CONSTRAINTS_PER_FEATURE.value].values()
        
        metrics[FMStructuralMetrics.MIN_CONSTRAINTS_PER_FEATURE.value] = min(c_per_f_counts) if c_per_f_counts else 0
        metrics[FMStructuralMetrics.MAX_CONSTRAINTS_PER_FEATURE.value] = max(c_per_f_counts) if c_per_f_counts else 0
        metrics[FMStructuralMetrics.AVG_CONSTRAINTS_PER_FEATURE.value] = get_mean(c_per_f_counts)

        # Conversion of representatividad to list
        # As it is a set, PropertyMeasure will calculate its 'size' automatically in the post-init
        metrics[FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value] = list(
            metrics[FMStructuralMetrics.EXTRA_CONSTRAINT_REPRESENTATIVENESS.value]
        )
            

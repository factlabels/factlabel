from abc import abstractmethod
from collections import defaultdict
import pathlib
import statistics
import logging
from typing import Any, Callable, Optional
from functools import lru_cache

from flamapy.metamodels.fm_metamodel.models import FeatureModel, Feature, FeatureType
from flamapy.metamodels.fm_metamodel.operations import FMLanguageLevel, LanguageLevel
from flamapy.metamodels.fm_metamodel.transformations import UVLReader
from flamapy.metamodels.pysat_metamodel.transformations import FmToPysat
from flamapy.metamodels.z3_metamodel.transformations import FmToZ3
from flamapy.metamodels.bdd_metamodel.transformations import FmToBDD
from flamapy.metamodels.pysat_metamodel import operations as sat_operations
from flamapy.metamodels.bdd_metamodel import operations as bdd_operations
from flamapy.metamodels.fm_metamodel import operations as fm_operations
from flamapy.metamodels.z3_metamodel import operations as z3_operations


from factlabel import Property, PropertyEntry, PropertyMeasure, MetricProvider, ModelCatalog
from factlabel.utils import ProgressSignal
from fmfactlabel import FMStructuralMetrics, FMSemanticMetrics, FMModelCatalog


class FMMetricProvider(MetricProvider[FeatureModel]):

    PRECISION = 2

    def __init__(self, 
                 on_progress: Optional[Callable[[ProgressSignal], None]] = None, 
                 custom_metadata: Optional[dict[str, Any]] = None,
                 light_factlabel: bool = False) -> None:
        super().__init__(on_progress)
        self.custom_metadata: dict[str, Any] = custom_metadata or {}
        self.light_factlabel: str = light_factlabel
        self._current_measures: dict[Property, PropertyMeasure] = {}

    @property
    def catalog(self) -> ModelCatalog:
        return FMModelCatalog()
        
    async def load_model(self, model_path: str) -> FeatureModel:
        return UVLReader(model_path).transform()

    async def compute_metadata(self, model: FeatureModel) -> list[PropertyEntry]:
        meta = self.catalog.metadata
        results = [
            PropertyMeasure(property=meta.NAME.value, value=self.custom_metadata.get('name', model.root.name)),
            PropertyMeasure(property=meta.DESCRIPTION.value, value=self.custom_metadata.get('description')),
            PropertyMeasure(property=meta.AUTHOR.value, value=self.custom_metadata.get('author')),
            PropertyMeasure(property=meta.YEAR.value, value=self.custom_metadata.get('year')),
            PropertyMeasure(property=meta.REFERENCE.value, value=self.custom_metadata.get('reference')),
            PropertyMeasure(property=meta.TAGS.value, value=self.custom_metadata.get('tags')),
            PropertyMeasure(property=meta.DOMAIN.value, value=self.custom_metadata.get('domain')),
        ]
        # Language Level
        lang_level = self._get_language_level(model)
        minors = f" ({', '.join(l.name.capitalize() for l in lang_level.minors)})" if lang_level.minors else ""
        results.append(PropertyMeasure(property=meta.LANGUAGE_LEVEL.value, value=f"{lang_level.major.name.capitalize()}{minors}"))
        return results

    async def compute_structural_metrics(self, model: FeatureModel) -> list[PropertyEntry]:
        raw_metrics = self._traverse_model_metrics(model)
        self._current_measures = {
            prop_enum.value: PropertyMeasure(prop_enum.value, raw_metrics.get(prop_enum.value))
            for prop_enum in self.catalog.structural_metrics
        }
        for measure in self._current_measures.values():
            measure.set_ratio(self._current_measures)
        
        return [self._current_measures[prop_enum.value] for prop_enum in self.catalog.structural_metrics]
    
    async def compute_semantic_metrics(self, model: FeatureModel) -> list[PropertyEntry]:
        semantic_cat = self.catalog.semantic_metrics
        analysis_results = await self._run_semantic_analysis(model)

        semantic_measures = {}
        for prop_enum in semantic_cat:
            val = analysis_results.get(prop_enum.value)
            measure = PropertyMeasure(prop_enum.value, val)
            
            semantic_measures[prop_enum.value] = measure
            self._current_measures[prop_enum.value] = measure
            
        for measure in semantic_measures.values():
            measure.set_ratio(self._current_measures)
            
        return [semantic_measures[p.value] for p in semantic_cat]

    @lru_cache(maxsize=1)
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
        metrics = {prop.value: [] for prop in self.catalog.structural_metrics}
        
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
        def get_mean(data): return round(statistics.mean(data), FMMetricProvider.PRECISION) if data else 0

        # Branching and Depth
        metrics[FMStructuralMetrics.BRANCHING_FACTOR.value] = (
            round(metrics['Children'] / metrics['Branches'], FMMetricProvider.PRECISION) if metrics['Branches'] > 0 else 0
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
            
    async def _run_semantic_analysis(self, model: FeatureModel) -> dict[str, Any]:
        results = {}
        sem = FMSemanticMetrics  # Alias

        features_names = [f.name for f in model.get_features()]
        lang_level = self._get_language_level(model)
        results['approximation'] = None 
        results['boolean_approximation'] = None
        
        # Try the BDD
        bdd_model = None
        if not self.light_factlabel:
            try:
                bdd_model = FmToBDD(model).transform()
            except Exception:
                logging.warning("BDD too large, falling back to SAT/SMT")

        if bdd_model:
            valid = bdd_operations.BDDSatisfiable().execute(bdd_model).get_result()
            results[sem.SATISFIABLE.value] = 'Yes' if valid else 'No'
            results[sem.CONFIGURATIONS.value] = bdd_operations.BDDConfigurationsNumber().execute(bdd_model).get_result()
            fip = bdd_operations.BDDFeatureInclusionProbability().execute(bdd_model).get_result()
            results[sem.CORE_FEATURES.value] = [f for f, p in fip.items() if p >= 1.0]
            results[sem.DEAD_FEATURES.value] = [f for f, p in fip.items() if p <= 0.0]
            results[sem.VARIANT_FEATURES.value] = [f for f, p in fip.items() if 0.0 < p < 1.0]
            results[sem.PURE_OPTIONAL_FEATURES.value] = [f for f, p in fip.items() if p == 0.5]
            results[sem.FALSE_OPTIONAL_FEATURES.value] = bdd_operations.BDDFalseOptionalFeatures().execute(bdd_model).get_result()
            results[sem.UNIQUE_FEATURES.value] = bdd_operations.BDDUniqueFeatures().execute(bdd_model).get_result()
            _homogeneity = bdd_operations.BDDHomogeneity().execute(bdd_model).get_result()
            _homogeneity = get_percentage_str(_homogeneity, FMMetricProvider.PRECISION) + "%"
            results[sem.HOMOGENEITY.value] = _homogeneity
        
            pd_op = bdd_operations.BDDProductDistribution()
            pd_op.execute(bdd_model)
            pd = pd_op.get_result()
            stats = pd_op.descriptive_statistics()
            results.update({
                sem.PD_MEAN.value: round(stats['Mean'], FMMetricProvider.PRECISION),
                sem.PD_STD.value: round(stats['Standard deviation'], FMMetricProvider.PRECISION),
                sem.PD_MEDIAN.value: round(stats['Median'], FMMetricProvider.PRECISION),
                sem.PD_MIN.value: stats['Min'],
                sem.PD_MAX.value: stats['Max'],
                sem.PD_RANGE.value: stats['Range'],
                sem.PD_MAD.value: round(stats['Median absolute deviation'], FMMetricProvider.PRECISION),
                sem.PD_MODE.value: stats['Mode'],
                sem.PRODUCT_DISTRIBUTION.value: None
            })
        else:
            # SAT fallback
            sat_model = FmToPysat(model).transform()
            sat_model.original_model = model

            valid = sat_operations.PySATSatisfiable().execute(sat_model).get_result()
            results[sem.SATISFIABLE.value] = 'Yes' if valid else 'No'
            
            # Lógica de configuraciones exactas vs estimadas (Tu umbral de 1e3)
            bool_configs = fm_operations.FMEstimatedConfigurationsNumber().execute(model).get_result()
            if model.get_constraints():
                if bool_configs <= 1e3:
                    # Si es pequeño, calculamos el número exacto con PySAT
                    results[sem.CONFIGURATIONS.value] = sat_operations.PySATConfigurationsNumber().execute(sat_model).get_result()
                else:
                    # Si es grande, nos quedamos con la estimación y marcamos aproximación
                    results[sem.CONFIGURATIONS.value] = bool_configs
                    results['boolean_approximation'] = '≤'
            else:
                results[sem.CONFIGURATIONS.value] = bool_configs

            backbone = sat_operations.PySATBackbone().execute(sat_model).get_result()
            results[sem.CORE_FEATURES.value] = backbone['core']
            results[sem.DEAD_FEATURES.value] = backbone['dead']
            results[sem.FALSE_OPTIONAL_FEATURES.value] = sat_operations.PySATFalseOptionalFeatures().execute(sat_model).get_result()
            results[sem.VARIANT_FEATURES.value] = [f for f in features_names if f not in results[sem.CORE_FEATURES.value] and f not in results[sem.DEAD_FEATURES.value]]

        # 3. LÓGICA Z3 (Modelos No-Booleanos: Atributos, Multi-features)
        results[sem.BOOLEAN_CONFIGURATIONS.value] = results.get(sem.CONFIGURATIONS.value)
        _boolean_variant_features = results.get(sem.VARIANT_FEATURES.value, [])
        
        if lang_level.major != fm_operations.MajorLevel.BOOLEAN:
            # Buscamos multi-features no acotadas (infinitas)
            unbounded_features = [f.name for f in model.get_features() if f.is_multifeature() and (f.feature_cardinality.min == -1 or f.feature_cardinality.max == -1)]
            
            if unbounded_features:
                results[sem.CONFIGURATIONS.value] = float('inf')
                results[sem.UNBOUNDED_FEATURES.value] = unbounded_features
            else:
                # Si no son infinitas por cardinalidad, probamos con Z3
                z3_model = FmToZ3(model).transform()
                results['approximation'] = '≈'

                valid = z3_operations.Z3Satisfiable().execute(z3_model).get_result()
                results[sem.SATISFIABLE.value] = 'Yes' if valid else 'No'
                
                # Backbone complejo con Z3
                backbone = z3_operations.Z3Backbone().execute(z3_model).get_result()
                results[sem.CORE_FEATURES.value] = backbone['core']
                results[sem.DEAD_FEATURES.value] = backbone['dead']
                results[sem.VARIANT_FEATURES.value] = [f for f in features_names if f not in backbone['core'] and f not in backbone['dead']]
                results[sem.FALSE_OPTIONAL_FEATURES.value] = z3_operations.Z3FalseOptionalFeatures().execute(z3_model).get_result()
                
                # Bounds de atributos con Z3
                f_bounds = z3_operations.Z3AllFeatureBounds().execute(z3_model).get_result()
                unbounded_typed = [f for f, b in f_bounds.items() if not b['bounded']]
                results[sem.UNBOUNDED_FEATURES.value] = list(set(unbounded_features + unbounded_typed))
                
                estimated_total = estimate_total_configurations(results[sem.BOOLEAN_CONFIGURATIONS.value], f_bounds)
                print(f"Estimated total configurations (considering attributes): {estimated_total}")  # Debug print
                print(f'bounds: {f_bounds}')  # Debug print
                if results[sem.UNBOUNDED_FEATURES.value]:
                    results[sem.CONFIGURATIONS.value] = float('inf')
                    results['approximation'] = None
                elif estimated_total <= 1e6 and not self.light_factlabel:
                    # Si el número de booleanas es pequeño, intentamos el conteo exacto de Z3
                    results[sem.CONFIGURATIONS.value] = z3_operations.Z3ConfigurationsNumber().execute(z3_model).get_result()
                    results['approximation'] = None
                else:
                    results[sem.CONFIGURATIONS.value] = estimated_total 
                    results['approximation'] = '≈'

        # Compute total and partial variability
        _total_variability = 0.0
        _partial_variability = 0.0
        _configs = results.get(sem.CONFIGURATIONS.value)
        _boolean_configs = results.get(sem.BOOLEAN_CONFIGURATIONS.value)
        if results['approximation'] is None and results[sem.CONFIGURATIONS.value] != float('inf'):
            _total_variability = _configs / (2 ** len(features_names) - 1)
            _variant_features = results.get(sem.VARIANT_FEATURES.value, [])
            _partial_variability = 0 if not _variant_features else _configs / (2 ** len(_variant_features) - 1)
        else:
            _total_variability = _boolean_configs / (2 ** len(features_names) - 1)
            _partial_variability = 0 if not _boolean_variant_features else _boolean_configs / (2 ** len(_boolean_variant_features) - 1)

        _total_variability = get_percentage_str(_total_variability, FMMetricProvider.PRECISION) + "%"
        results[sem.TOTAL_VARIABILITY.value] = _total_variability
        _partial_variability = get_percentage_str(_partial_variability, FMMetricProvider.PRECISION) + "%"
        results[sem.PARTIAL_VARIABILITY.value] = _partial_variability

        _configs = results.get(sem.CONFIGURATIONS.value)
        if _configs == float('inf'):
            _configs_str = '∞ (inf)'
        else:
            _configs_str = get_nof_configuration_as_str(_configs, results.get('approximation'))
        _boolean_configs = get_nof_configuration_as_str(results.get(sem.BOOLEAN_CONFIGURATIONS.value), results.get('boolean_approximation'))
        results[sem.CONFIGURATIONS.value] = _configs_str
        results[sem.BOOLEAN_CONFIGURATIONS.value] = _boolean_configs

        # Limpiar recursos (BDD files)
        if bdd_model and hasattr(bdd_model, 'bdd_file'):
            pathlib.Path(bdd_model.bdd_file).with_suffix('.dddmp').unlink(missing_ok=True)

        return results


def get_percentage_str(value: int | float, precision: int = 4) -> str:
        if value == 0:
            return str(value)
        percentage = value * 100
        format_percentage = '{:.pe}'
        format_percentage = format_percentage.replace('p', str(precision))
        percentage_value = round(percentage, precision)
        return str(percentage_value) if percentage_value > 0 else format_percentage.format(percentage)


def get_nof_configuration_as_str(nof_configurations: int, aproximation: str = None) -> str:
    """Return the number of configurations as a string, using scientific notation if the number is large."""
    approximation_str = f"{aproximation} " if aproximation is not None else ""
    return f"{approximation_str}{int_to_scientific_notation(nof_configurations, FMMetricProvider.PRECISION) if nof_configurations > 1e6 else nof_configurations}"


def int_to_scientific_notation(n: int, precision: int = 2) -> str:
    """Convert a large int into scientific notation.
    
    It is required for large numbers that Python cannot convert to float,
    solving the error `OverflowError: int too large to convert to float`.
    """
    str_n = str(n)
    decimal = str_n[1:precision+1]
    exponent = str(len(str_n) - 1)
    return str_n[0] + '.' + decimal + 'e' + exponent


def estimate_total_configurations(bool_configs: int, bounds: dict) -> float:
    total_domain_extension = 1
    
    for attr, data in bounds.items():
        if data['bounded']:
            # Calculamos el tamaño del dominio: (max - min) + 1
            domain_size = (data['max'] - data['min']) + 1
            total_domain_extension *= domain_size
            
        elif not data['bounded']:
            return float('inf')

    return bool_configs * total_domain_extension
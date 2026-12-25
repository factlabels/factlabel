from dataclasses import dataclass, field
from functools import cached_property

from factlabel import Context
from flamapy.core.models.language_level import LanguageLevel
from flamapy.metamodels.fm_metamodel.models import Constraint, Feature, FeatureModel, Relation

from .fm_reader import feature_models


@dataclass
class Structure:
    """The tree and the constraints, traversed once for all the structural metrics."""
    features: list[Feature] = field(default_factory=list)    # in depth-first order
    relations: list[Relation] = field(default_factory=list)  # in depth-first order
    children: list[int] = field(default_factory=list)        # of each feature
    leaf_depths: list[int] = field(default_factory=list)
    constraints: list['ConstraintInfo'] = field(default_factory=list)

    @cached_property
    def attributes(self) -> list[int]:
        """The number of attributes of each feature."""
        return [len(feature.get_attributes()) for feature in self.features]

    @cached_property
    def constraints_per_feature(self) -> dict[str, int]:
        """Only of the features that are in some constraint."""
        result: dict[str, int] = {}
        for constraint in self.constraints:
            for feature in constraint.features:
                result[feature] = result.get(feature, 0) + 1
        return result


@dataclass
class ConstraintInfo:
    text: str
    kind: str
    features: set[str]

    @property
    def is_logical(self) -> bool:
        return self.kind not in ('aggregation', 'arithmetic', 'other')


def constraint_kind(constraint: Constraint) -> str:
    if constraint.is_logical_constraint():
        if constraint.is_single_feature_constraint():
            return 'single'
        if constraint.is_requires_constraint():
            return 'requires'
        if constraint.is_excludes_constraint():
            return 'excludes'
        return 'pseudo-complex' if constraint.is_pseudocomplex_constraint() else 'strict-complex'
    if constraint.is_aggregation_constraint():
        return 'aggregation'
    return 'arithmetic' if constraint.is_arithmetic_constraint() else 'other'


@feature_models.resource
async def language(context: Context) -> LanguageLevel:
    return context.model.language_level()


@feature_models.resource
async def structure(context: Context) -> Structure:
    model: FeatureModel = context.model
    result = Structure()
    _traverse(model.root, 0, result)
    names = {feature.name for feature in result.features}
    result.constraints = [
        ConstraintInfo(constraint.ast.pretty_str(), constraint_kind(constraint),
                       features_involved(constraint.get_features(), names))
        for constraint in model.get_constraints()]
    return result


def _traverse(feature: Feature, depth: int, result: Structure) -> None:
    relations = feature.get_relations()
    result.features.append(feature)
    result.children.append(sum(len(relation.children) for relation in relations))
    if not relations:
        result.leaf_depths.append(depth)
    for relation in relations:
        result.relations.append(relation)
        for child in relation.children:
            _traverse(child, depth + 1, result)


def features_involved(references: list[str], names: set[str]) -> set[str]:
    """The features that a constraint refers to, by themselves or by one of their attributes
    ('Pizza.Price' involves 'Pizza')."""
    features = set()
    for reference in references:
        while reference not in names and '.' in reference:
            reference = reference.rpartition('.')[0]
        if reference in names:
            features.add(reference)
    return features

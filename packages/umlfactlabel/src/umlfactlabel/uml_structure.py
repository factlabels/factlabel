from dataclasses import dataclass
from itertools import combinations

from factlabel import UNAVAILABLE, Context

from .graphs import Graph, connected_components, depths
from .uml_model import (Attribute, ClassDiagram, Classifier, Kind, Operation, Relation,
                        Relationship)
from .uml_reader import class_diagram, uml_diagrams


@dataclass
class Structure:
    """What several metrics use, obtained once."""
    relationships: list[Relationship]
    attributes: list[tuple[Classifier, Attribute]]
    operations: list[tuple[Classifier, Operation]]
    parents: Graph[Classifier]
    children: Graph[Classifier]
    inheritance_depth: dict[Classifier, int]  # from the root of its hierarchy
    hierarchies: list[list[Classifier]]
    components: list[list[Classifier]]        # with some class or interface
    related: dict[Classifier, set[Classifier]]  # by a relationship, or by the type of a member


@uml_diagrams.resource
async def structure(context: Context) -> Structure:
    diagram: ClassDiagram = await context.get(class_diagram)
    if diagram is UNAVAILABLE:
        return UNAVAILABLE
    parents = _graph(diagram, [r for r in diagram.relationships
                               if r.kind is Relation.GENERALIZATION])
    children: dict[Classifier, list[Classifier]] = {c: [] for c in diagram.classifiers}
    for child, its_parents in parents.items():
        for parent in its_parents:
            children[parent].append(child)
    connected = _graph(diagram, diagram.relationships)
    related: dict[Classifier, set[Classifier]] = {c: set() for c in diagram.classifiers}
    for classifier in diagram.classifiers:
        types = [t for member in (*classifier.attributes, *classifier.operations)
                 for t in member.types]
        for other in (*connected[classifier], *types):
            if other is not classifier:
                related[classifier].add(other)
                related[other].add(classifier)
    return Structure(
        diagram.relationships,
        [(c, attribute) for c in diagram.classifiers for attribute in c.attributes],
        [(c, operation) for c in diagram.classifiers for operation in c.operations],
        parents, children, depths(parents),
        [c for c in connected_components(parents) if len(c) > 1],
        [c for c in connected_components(connected)
         if any(member.kind in (Kind.CLASS, Kind.INTERFACE) for member in c)], related)


def _graph(diagram: ClassDiagram, relationships: list[Relationship]) -> Graph[Classifier]:
    graph: dict[Classifier, dict[Classifier, None]] = {c: {} for c in diagram.classifiers}
    for relationship in relationships:
        members = [relationship.source, relationship.target]
        if relationship.ends:  # there may be more than two
            members = [end.classifier for end in relationship.ends]
        for a, b in combinations(members, 2):
            if a is not None and b is not None:
                graph[a][b] = None
    return {classifier: list(others) for classifier, others in graph.items()}

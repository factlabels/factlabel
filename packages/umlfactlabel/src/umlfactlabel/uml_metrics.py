"""The structure of a class diagram, and the relationships that other diagrams also have.

Most of them are the usual measures of the literature: M. Genero, M. Piattini and C. Calero, "A
survey of metrics for UML class diagrams", Journal of Object Technology, 2005; and S. R. Chidamber
and C. F. Kemerer, "A metrics suite for object oriented design", IEEE TSE, 1994."""
from typing import Any, Callable, Iterable, Optional

from factlabel import UNAVAILABLE, Property, Resource

from .uml_model import (Attribute, ClassDiagram, Classifier, Diagram, DiagramType, Kind,
                        Relation)
from .uml_reader import class_diagram, only_of, uml_diagrams
from .uml_structure import Structure, structure

T = DiagramType
with_relationships = only_of(T.CLASS, T.COMPONENT, T.OBJECT, T.DEPLOYMENT, T.PACKAGE,
                             T.COMPOSITE_STRUCTURE, T.PROFILE, T.USE_CASE)
with_packages = only_of(T.CLASS, T.COMPONENT, T.OBJECT, T.DEPLOYMENT, T.PACKAGE, T.USE_CASE)
with_associations = only_of(T.CLASS, T.COMPONENT, T.DEPLOYMENT, T.PROFILE, T.USE_CASE)
with_generalizations = only_of(T.CLASS, T.COMPONENT, T.DEPLOYMENT, T.PROFILE, T.USE_CASE)
with_realizations = only_of(T.CLASS, T.COMPONENT, T.DEPLOYMENT)
with_dependencies = only_of(T.CLASS, T.COMPONENT, T.OBJECT, T.DEPLOYMENT, T.PACKAGE,
                            T.COMPOSITE_STRUCTURE, T.PROFILE, T.USE_CASE)


def metric(name: str, description: str, parent: Optional[Property] = None,
           ratio_of: Optional[Property] = None,
           needs: Iterable[Resource] = (class_diagram,)) -> Callable:
    """By default, only of the class diagrams."""
    return uml_diagrams.metric(name, description, parent=parent, ratio_of=ratio_of, needs=needs)


def _names(classifiers: Iterable[Classifier]) -> list[str]:
    return [str(classifier) for classifier in classifiers]


def _members(members: Iterable[tuple[Classifier, Attribute]],
             condition: Callable[[Any], bool] = lambda _: True) -> list[str]:
    return [f'{owner}.{member.name}' for owner, member in members if condition(member)]


def _mean(values: list[int]) -> float:
    return sum(values) / len(values) if values else 0.0


def _classes(diagram: ClassDiagram) -> list[Classifier]:
    return [c for c in diagram.classifiers if c.kind is Kind.CLASS]


@metric('Classifiers', 'Classes, interfaces, enumerations and data types.')
def classifiers(diagram: ClassDiagram) -> list[str]:
    return _names(diagram.classifiers)


@metric('Classes', 'Classes of the diagram, also the abstract ones.', parent=classifiers)
def classes(diagram: ClassDiagram) -> list[str]:
    return _names(_classes(diagram))


@metric('Abstract classes', 'Classes that cannot have direct instances.', parent=classes)
def abstract_classes(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in _classes(diagram) if c.abstract)


@metric('Concrete classes', 'Classes that can have direct instances.', parent=classes)
def concrete_classes(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in _classes(diagram) if not c.abstract)


@metric('Association classes', 'Associations that are also a class.', parent=classes)
def association_classes(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in _classes(diagram) if c.is_association)


@metric('Interfaces', 'Interfaces of the diagram.', parent=classifiers)
def interfaces(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in diagram.classifiers if c.kind is Kind.INTERFACE)


@metric('Enumerations', 'Data types whose values are listed.', parent=classifiers)
def enumerations(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in diagram.classifiers if c.kind is Kind.ENUMERATION)


@metric('Data types', 'Data types and primitive types that the diagram declares.',
        parent=classifiers)
def data_types(diagram: ClassDiagram) -> list[str]:
    return _names(c for c in diagram.classifiers if c.kind is Kind.DATA_TYPE)


@metric('Packages', 'Packages (namespaces) inside the model.', needs=[with_packages])
def packages(diagram: ClassDiagram | Diagram) -> list[str]:
    return ['::'.join(names) for names in diagram.packages]


@metric('Depth of packages', 'Maximum number of packages, one inside another.', parent=packages,
        needs=[with_packages])
def depth_of_packages(diagram: ClassDiagram | Diagram) -> int:
    return max((len(names) for names in diagram.packages), default=0)


@metric('Attributes', 'Attributes of the classifiers. The ends of the associations and the '
        'literals of the enumerations are not attributes.', needs=[structure])
def attributes(s: Structure) -> list[str]:
    return _members(s.attributes)


def _of_visibility(name: str, elements: str, get: Callable[[Structure], list], parent: Any) -> None:
    metric(f'{name.capitalize()} {elements}', f'{elements.capitalize()} with {name} visibility.',
           parent=parent, needs=[structure])(
        lambda s: _members(get(s), lambda member: member.visibility == name))


for visibility in ('public', 'protected', 'private', 'package'):
    _of_visibility(visibility, 'attributes', lambda s: s.attributes, attributes)


@metric('Static attributes', 'Attributes of the class, and not of each instance.',
        parent=attributes, needs=[structure])
def static_attributes(s: Structure) -> list[str]:
    return _members(s.attributes, lambda attribute: attribute.static)


@metric('Avg attributes per class', 'Mean number of attributes of a class.', parent=attributes)
def avg_attributes(diagram: ClassDiagram) -> float:
    return _mean([len(c.attributes) for c in _classes(diagram)])


@metric('Max attributes per class', 'Attributes of the class that has the most.',
        parent=attributes)
def max_attributes(diagram: ClassDiagram) -> int:
    return max((len(c.attributes) for c in _classes(diagram)), default=0)


@metric('Operations', 'Operations (methods) of the classifiers.', needs=[structure])
def operations(s: Structure) -> list[str]:
    return _members(s.operations)


for visibility in ('public', 'protected', 'private', 'package'):
    _of_visibility(visibility, 'operations', lambda s: s.operations, operations)


@metric('Abstract operations', 'Operations without implementation, explicitly abstract.',
        parent=operations, needs=[structure])
def abstract_operations(s: Structure) -> list[str]:
    return _members(s.operations, lambda operation: operation.abstract)


@metric('Static operations', 'Operations of the class, and not of each instance.',
        parent=operations, needs=[structure])
def static_operations(s: Structure) -> list[str]:
    return _members(s.operations, lambda operation: operation.static)


@metric('Avg operations per class', 'Mean number of operations of a class.', parent=operations)
def avg_operations(diagram: ClassDiagram) -> float:
    return _mean([len(c.operations) for c in _classes(diagram)])


@metric('Max operations per class', 'Operations of the class that has the most.',
        parent=operations)
def max_operations(diagram: ClassDiagram) -> int:
    return max((len(c.operations) for c in _classes(diagram)), default=0)


@metric('Avg parameters per operation', 'Mean number of parameters, without the result.',
        parent=operations, needs=[structure])
def avg_parameters(s: Structure) -> float:
    return _mean([operation.parameters for _, operation in s.operations])


def _relationships(diagram: ClassDiagram | Diagram, *kinds: Relation) -> list[str]:
    return [str(r) for r in diagram.relationships if not kinds or r.kind in kinds]


@metric('Relationships', 'Relationships between the elements of the diagram.',
        needs=[with_relationships])
def relationships(diagram: ClassDiagram | Diagram) -> list[str]:
    return _relationships(diagram)


@metric('Associations', 'Associations, also the aggregations and the compositions.',
        parent=relationships, needs=[with_associations])
def associations(diagram: ClassDiagram | Diagram) -> list[str]:
    return [str(r) for r in diagram.relationships if r.kind.is_association]


@metric('Aggregations', 'Associations between a whole and its parts, that may be shared.',
        parent=associations)
def aggregations(diagram: ClassDiagram) -> list[str]:
    return _relationships(diagram, Relation.AGGREGATION)


@metric('Compositions', 'Associations in which each part belongs to a single whole.',
        parent=associations)
def compositions(diagram: ClassDiagram) -> list[str]:
    return _relationships(diagram, Relation.COMPOSITION)


@metric('Reflexive associations', 'Associations of a classifier with itself.',
        parent=associations)
def reflexive_associations(diagram: ClassDiagram) -> list[str]:
    return [str(r) for r in diagram.relationships
            if r.kind.is_association and r.source is not None and r.source is r.target]


@metric('Generalizations', 'Inheritance relationships.', parent=relationships,
        needs=[with_generalizations])
def generalizations(diagram: ClassDiagram | Diagram) -> list[str]:
    return _relationships(diagram, Relation.GENERALIZATION)


@metric('Realizations', 'Relationships between a specification, such as an interface, and who '
        'implements it.', parent=relationships, needs=[with_realizations])
def realizations(diagram: ClassDiagram | Diagram) -> list[str]:
    return _relationships(diagram, Relation.REALIZATION)


@metric('Dependencies', 'Relationships in which an element only uses another one.',
        parent=relationships, needs=[with_dependencies])
def dependencies(diagram: ClassDiagram | Diagram) -> list[str]:
    return _relationships(diagram, Relation.DEPENDENCY)


@metric('Inheritance hierarchies', 'Groups of classifiers related by generalizations.',
        needs=[structure])
def hierarchies(s: Structure) -> int:
    return len(s.hierarchies)


@metric('Depth of inheritance', 'Maximum number of generalizations from a classifier to the root '
        'of its hierarchy (DIT).', parent=hierarchies, needs=[structure])
def depth_of_inheritance(s: Structure) -> int:
    return max(s.inheritance_depth.values(), default=0)


@metric('Max children per classifier', 'Direct children of the classifier that has the most (NOC).',
        parent=hierarchies, needs=[structure])
def max_children(s: Structure) -> int:
    return max((len(children) for children in s.children.values()), default=0)


@metric('Multiple inheritance', 'Classifiers with more than one parent.', parent=hierarchies,
        ratio_of=classifiers, needs=[structure])
def multiple_inheritance(s: Structure) -> list[str]:
    return _names(c for c, parents in s.parents.items() if len(parents) > 1)


@metric('Connected components', 'Groups of classes and interfaces without relationships between '
        'them.',
        needs=[structure])
def components(s: Structure) -> int:
    return len(s.components)


@metric('Isolated classes', 'Classes without any relationship.', parent=components,
        ratio_of=classes, needs=[structure])
def isolated_classes(s: Structure) -> list[str]:
    return _names(c[0] for c in s.components if len(c) == 1 and c[0].kind is Kind.CLASS)


@metric('Coupling', 'Mean number of other classifiers that a class or an interface is coupled to '
        '(CBO), by a relationship or by the type of an attribute or of a parameter.',
        needs=[structure])
def coupling(s: Structure) -> Any:
    values = _couplings(s)
    return _mean(values) if values else UNAVAILABLE


@metric('Max coupling', 'Coupling of the class or interface that has the most.', parent=coupling,
        needs=[structure])
def max_coupling(s: Structure) -> Any:
    return max(_couplings(s), default=UNAVAILABLE)


def _couplings(s: Structure) -> list[int]:
    return [len(others) for c, others in s.related.items()
            if c.kind in (Kind.CLASS, Kind.INTERFACE)]

"""The class diagram of a UML 2 model in XMI."""
from typing import Optional

from .uml_model import (Attribute, ClassDiagram, Classifier, End, Kind, Operation, Relation,
                        Relationship)
from .xmi_document import PACKAGES, Document, Node, flag, local, type_of

CLASSIFIERS = {
    'Class': Kind.CLASS, 'AssociationClass': Kind.CLASS, 'Component': Kind.CLASS,
    'Interface': Kind.INTERFACE, 'Enumeration': Kind.ENUMERATION,
    'DataType': Kind.DATA_TYPE, 'PrimitiveType': Kind.DATA_TYPE,
}
ASSOCIATIONS = {'Association', 'AssociationClass'}
DEPENDENCIES = {
    'Dependency': Relation.DEPENDENCY, 'Usage': Relation.DEPENDENCY,
    'Abstraction': Relation.DEPENDENCY, 'Substitution': Relation.DEPENDENCY,
    'Realization': Relation.REALIZATION, 'InterfaceRealization': Relation.REALIZATION,
}


def read_classes(document: Document) -> ClassDiagram:
    return _Reader(document).read()


class _Reader:
    def __init__(self, document: Document) -> None:
        self.document = document
        self.diagram = ClassDiagram(document.format)
        self.classifiers: dict[Node, Classifier] = {}
        self.in_classifiers: set[Node] = set()  # the properties that a classifier owns
        self.associations: list[Node] = []
        self.pending: list[tuple[Node, Optional[Node]]] = []  # (dependency, its client)

    def read(self) -> ClassDiagram:
        for model in self.document.models:
            self._read_package(model, ())
        ends = {association: self._ends(association) for association in self.associations}
        in_associations = {end for members in ends.values() for end in members}
        for element, classifier in self.classifiers.items():
            self._read_features(element, classifier, in_associations)
        for association in self.associations:
            self._add_association(ends[association])
        for element, client in self.pending:
            self._add_dependency(element, client)
        return self.diagram

    def _read_package(self, package: Node, names: tuple[str, ...]) -> None:
        for element in package:
            if local(element.tag) in ('packagedElement', 'ownedMember', 'nestedClassifier',
                                       'ownedType', 'nestedPackage'):
                self._read_member(element, names)

    def _read_member(self, element: Node, names: tuple[str, ...]) -> None:
        name, kind = element.get('name', ''), type_of(element)
        if kind in PACKAGES:
            self.diagram.packages.append((*names, name))
            self._read_package(element, (*names, name))
        if kind in ASSOCIATIONS:
            self.associations.append(element)
        if kind in CLASSIFIERS:
            classifier = Classifier(name, CLASSIFIERS[kind], names, flag(element, 'isAbstract'),
                                    kind == 'AssociationClass')
            self.classifiers[element] = classifier
            self.diagram.classifiers.append(classifier)
            self._read_package(element, (*names, name))
        if kind in DEPENDENCIES:
            self.pending.append((element, None))

    def _read_features(self, element: Node, classifier: Classifier,
                       in_associations: set[Node]) -> None:
        for child in element:
            tag = local(child.tag)
            if tag == 'ownedAttribute':
                self.in_classifiers.add(child)
                if child.get('association') is None and child not in in_associations:
                    classifier.attributes.append(Attribute(
                        child.get('name', ''), child.get('visibility', 'public'),
                        flag(child, 'isStatic'), self._types(child)))
            elif tag == 'ownedOperation':
                parameters = [p for p in child if local(p.tag) == 'ownedParameter']
                classifier.operations.append(Operation(
                    child.get('name', ''), child.get('visibility', 'public'),
                    flag(child, 'isStatic'), [t for p in parameters for t in self._types(p)],
                    sum(p.get('direction') != 'return' for p in parameters),
                    flag(child, 'isAbstract')))
            elif tag == 'generalization':
                self._add(Relation.GENERALIZATION, classifier, self._classifier(child, 'general'))
            elif tag == 'interfaceRealization':
                self.pending.append((child, element))

    def _types(self, element: Node) -> list[Classifier]:
        found = self._classifier(element, 'type')
        return [found] if found else []

    def _ends(self, association: Node) -> list[Node]:
        ends = [*self.document.references(association, 'memberEnd'),
                *(child for child in association if local(child.tag) == 'ownedEnd')]
        return list(dict.fromkeys(end for end in ends if end is not None))

    def _add_association(self, properties: list[Node]) -> None:
        # The property of the whole, whose type is the part, is the one that is an aggregation.
        aggregations = [p.get('aggregation', 'none') for p in properties]
        kind = (Relation.COMPOSITION if 'composite' in aggregations else
                Relation.AGGREGATION if 'shared' in aggregations else Relation.ASSOCIATION)
        ends = [End(self._classifier(p, 'type'), *_multiplicity(p)) for p in properties]
        # It goes from the classifier that has the property to the type of the property.
        target = next((i for i, p in enumerate(properties) if p in self.in_classifiers), 1)
        if kind is not Relation.ASSOCIATION:
            target = next(i for i, a in enumerate(aggregations) if a in ('composite', 'shared'))
        source = 1 - target if len(ends) == 2 else 0
        if kind is Relation.COMPOSITION and len(ends) == 2:
            ends[source].is_whole = True
        found = [end.classifier for end in ends] + [None, None]
        self.diagram.relationships.append(Relationship(kind, found[source], found[target], ends))

    def _add_dependency(self, element: Node, client: Optional[Node]) -> None:
        kind = Relation.REALIZATION if client is not None else DEPENDENCIES[type_of(element)]
        source = (self.classifiers.get(client) if client is not None
                  else self._classifier(element, 'client'))
        self._add(kind, source, self._classifier(element, 'supplier')
                  or self._classifier(element, 'contract'))

    def _add(self, kind: Relation, source: Optional[Classifier],
             target: Optional[Classifier]) -> None:
        self.diagram.relationships.append(Relationship(kind, source, target))

    def _classifier(self, element: Node, feature: str) -> Optional[Classifier]:
        for reference in self.document.references(element, feature):
            if reference in self.classifiers:
                return self.classifiers[reference]
        return None


def _multiplicity(element: Node) -> tuple[int, Optional[int]]:
    """By default, 1 in UML. What is not a number may be anything."""
    lower, upper = _bound(element, 'lower'), _bound(element, 'upper')
    return (int(lower) if lower.isdecimal() else 0,
            int(upper) if upper.isdecimal() else None)


def _bound(element: Node, name: str) -> str:
    for child in element:
        if local(child.tag) == f'{name}Value':
            value = child.get('value') or next(
                (c.text for c in child if local(c.tag) == 'value' and c.text), None)
            if value is None:  # the default value is not in the file
                return '0' if type_of(child) in ('LiteralInteger', 'LiteralUnlimitedNatural') else ''
            return value.strip()
    return element.get(name, '1')

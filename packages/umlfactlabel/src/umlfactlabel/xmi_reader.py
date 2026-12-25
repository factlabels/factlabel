"""UML 2 models in XMI: those of Eclipse (UML2, Papyrus) and those of the OMG.

They are read directly, without the metamodel of UML: loading it takes more than the analysis.
"""
import re
from collections import defaultdict
from typing import Iterator, Optional
from urllib.parse import unquote
from xml.etree import ElementTree

from factlabel import FactLabelError

from .uml_model import (Attribute, ClassDiagram, Classifier, End, Kind, Operation, Relation,
                        Relationship)

Element = ElementTree.Element

PACKAGES = {'Model', 'Package', 'Profile'}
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


def read_xmi(path: str) -> ClassDiagram:
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as error:
        raise FactLabelError(f'it is not valid XML ({error})') from error
    models = [e for e in (root, *root) if _is_uml(e) and _local(e.tag) in PACKAGES]
    if not models:
        raise FactLabelError('it has no UML 2 model. XMI 1.x, of UML 1, is not supported: export '
                             'the model again as UML 2')
    if models[0] is root:
        models = [root]
    return _Reader(root).read(models)


def _local(name: str) -> str:
    return name.rpartition('}')[2]


def _is_uml(element: Element) -> bool:
    return bool(re.search(r'uml', element.tag.partition('}')[0], re.IGNORECASE))


def _qualified(element: Element, name: str) -> Optional[str]:
    """The attribute xmi:id, xmi:type, xsi:type..., whatever the version in its namespace."""
    for key, value in element.attrib.items():
        if key[0] == '{' and _local(key) == name:
            return value
    return None


def _type(element: Element) -> str:
    return (_qualified(element, 'type') or '').rpartition(':')[2]


def _flag(element: Element, name: str) -> bool:
    return element.get(name) == 'true'


class _Reader:
    def __init__(self, root: Element) -> None:
        self.root = root
        self.diagram = ClassDiagram('UML 2 (XMI)')
        self.ids = {identifier: element for element in root.iter()
                    if (identifier := _qualified(element, 'id')) is not None}
        self.paths: Optional[dict[str, Element]] = None
        self.classifiers: dict[Element, Classifier] = {}
        self.in_classifiers: set[Element] = set()  # the properties that a classifier owns
        self.associations: list[Element] = []
        self.pending: list[tuple[Element, Optional[Element]]] = []  # (dependency, its client)

    def read(self, models: list[Element]) -> ClassDiagram:
        for model in models:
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

    def _read_package(self, package: Element, names: tuple[str, ...]) -> None:
        for element in package:
            if _local(element.tag) in ('packagedElement', 'ownedMember', 'nestedClassifier',
                                       'ownedType', 'nestedPackage'):
                self._read_member(element, names)

    def _read_member(self, element: Element, names: tuple[str, ...]) -> None:
        name, kind = element.get('name', ''), _type(element)
        if kind in PACKAGES:
            self.diagram.packages.append((*names, name))
            self._read_package(element, (*names, name))
        if kind in ASSOCIATIONS:
            self.associations.append(element)
        if kind in CLASSIFIERS:
            classifier = Classifier(name, CLASSIFIERS[kind], names, _flag(element, 'isAbstract'),
                                    kind == 'AssociationClass')
            self.classifiers[element] = classifier
            self.diagram.classifiers.append(classifier)
            self._read_package(element, (*names, name))
        if kind in DEPENDENCIES:
            self.pending.append((element, None))

    def _read_features(self, element: Element, classifier: Classifier,
                       in_associations: set[Element]) -> None:
        for child in element:
            tag = _local(child.tag)
            if tag == 'ownedAttribute':
                self.in_classifiers.add(child)
                if child.get('association') is None and child not in in_associations:
                    classifier.attributes.append(Attribute(
                        child.get('name', ''), child.get('visibility', 'public'),
                        _flag(child, 'isStatic'), self._types(child)))
            elif tag == 'ownedOperation':
                parameters = [p for p in child if _local(p.tag) == 'ownedParameter']
                classifier.operations.append(Operation(
                    child.get('name', ''), child.get('visibility', 'public'),
                    _flag(child, 'isStatic'), [t for p in parameters for t in self._types(p)],
                    sum(p.get('direction') != 'return' for p in parameters),
                    _flag(child, 'isAbstract')))
            elif tag == 'generalization':
                self._add(Relation.GENERALIZATION, classifier, self._classifier(child, 'general'))
            elif tag == 'interfaceRealization':
                self.pending.append((child, element))

    def _types(self, element: Element) -> list[Classifier]:
        found = self._classifier(element, 'type')
        return [found] if found else []

    def _ends(self, association: Element) -> list[Element]:
        ends = [*self._references(association, 'memberEnd'),
                *(child for child in association if _local(child.tag) == 'ownedEnd')]
        return list(dict.fromkeys(end for end in ends if end is not None))

    def _add_association(self, properties: list[Element]) -> None:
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

    def _add_dependency(self, element: Element, client: Optional[Element]) -> None:
        kind = Relation.REALIZATION if client is not None else DEPENDENCIES[_type(element)]
        source = (self.classifiers.get(client) if client is not None
                  else self._classifier(element, 'client'))
        self._add(kind, source, self._classifier(element, 'supplier')
                  or self._classifier(element, 'contract'))

    def _add(self, kind: Relation, source: Optional[Classifier],
             target: Optional[Classifier]) -> None:
        self.diagram.relationships.append(Relationship(kind, source, target))

    def _classifier(self, element: Element, feature: str) -> Optional[Classifier]:
        for reference in self._references(element, feature):
            if reference in self.classifiers:
                return self.classifiers[reference]
        return None

    def _references(self, element: Element, feature: str) -> Iterator[Optional[Element]]:
        """The elements that the feature refers to: in an attribute, or in child elements."""
        for value in element.get(feature, '').split():
            yield self._find(value)
        for child in element:
            if _local(child.tag) == feature:
                value = _qualified(child, 'idref') or child.get('href')
                if value:
                    yield self._find(value)

    def _find(self, reference: str) -> Optional[Element]:
        document, separator, fragment = reference.rpartition('#')
        if document:
            return None  # in another file
        found = self.ids.get(fragment)
        if found is None and fragment.startswith('/'):
            if self.paths is None:
                self.paths = dict(_paths(self.root))
            found = self.paths.get(unquote(fragment))
        return found


def _paths(root: Element) -> Iterator[tuple[str, Element]]:
    """The addresses that Eclipse uses for the elements without identifier: by their names,
    //Shop/Order, or by their positions, //@packagedElement.0/@ownedAttribute.1"""
    pending = [(root, '/', '/')]
    while pending:
        element, names, positions = pending.pop()
        counts: dict[str, int] = defaultdict(int)
        for child in element:
            tag = _local(child.tag)
            by_position = f'{positions}/@{tag}.{counts[tag]}'
            counts[tag] += 1
            by_name = f'{names}/{child.get("name", "")}'
            yield by_position, child
            yield by_name, child
            pending.append((child, by_name, by_position))


def _multiplicity(element: Element) -> tuple[int, Optional[int]]:
    """By default, 1 in UML. What is not a number may be anything."""
    lower, upper = _bound(element, 'lower'), _bound(element, 'upper')
    return (int(lower) if lower.isdecimal() else 0,
            int(upper) if upper.isdecimal() else None)


def _bound(element: Element, name: str) -> str:
    for child in element:
        if _local(child.tag) == f'{name}Value':
            value = child.get('value') or next(
                (c.text for c in child if _local(c.tag) == 'value' and c.text), None)
            if value is None:  # the default value is not in the file
                return '0' if _type(child) in ('LiteralInteger', 'LiteralUnlimitedNatural') else ''
            return value.strip()
    return element.get(name, '1')

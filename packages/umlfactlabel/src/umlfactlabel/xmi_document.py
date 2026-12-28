"""A UML 2 model in XMI: that of Eclipse (UML2, Papyrus) or that of the OMG.

It is read directly, without the metamodel of UML: loading it takes more than the analysis.
"""
import re
from collections import defaultdict
from typing import IO, Iterator, Optional
from urllib.parse import unquote
from xml.etree import ElementTree

from factlabel import FactLabelError

Node = ElementTree.Element
PACKAGES = {'Model', 'Package', 'Profile'}


def local(name: str) -> str:
    return name.rpartition('}')[2]


def is_uml(element: Node) -> bool:
    return bool(re.search(r'uml', element.tag.partition('}')[0], re.IGNORECASE))


def qualified(element: Node, name: str) -> Optional[str]:
    """The attribute xmi:id, xmi:type, xsi:type..., whatever the version in its namespace."""
    for key, value in element.attrib.items():
        if key[0] == '{' and local(key) == name:
            return value
    return None


def type_of(element: Node) -> str:
    return (qualified(element, 'type') or '').rpartition(':')[2]


def flag(element: Node, name: str) -> bool:
    return element.get(name) == 'true'


def parse(file: str | IO[bytes]) -> Node:
    try:
        return ElementTree.parse(file).getroot()
    except ElementTree.ParseError as error:
        raise FactLabelError(f'it is not valid XML ({error})') from error


class Document:
    def __init__(self, root: Node, format: str = 'UML 2 (XMI)') -> None:
        self.root = root
        self.format = format
        self.models = [e for e in (root, *root) if is_uml(e) and local(e.tag) in PACKAGES]
        if not self.models:
            raise FactLabelError('it has no UML 2 model. XMI 1.x, of UML 1, is only supported in '
                                 'the files of Umbrello: export the model again as UML 2')
        if self.models[0] is root:
            self.models = [root]
        self.ids = {identifier: element for element in root.iter()
                    if (identifier := qualified(element, 'id')) is not None}
        self.paths: Optional[dict[str, Node]] = None

    def references(self, element: Node, feature: str) -> Iterator[Optional[Node]]:
        """The elements that the feature refers to: in an attribute, or in child elements."""
        for value in element.get(feature, '').split():
            yield self.find(value)
        for child in element:
            if local(child.tag) == feature:
                value = qualified(child, 'idref') or child.get('href')
                if value:
                    yield self.find(value)

    def find(self, reference: str) -> Optional[Node]:
        document, separator, fragment = reference.rpartition('#')
        if document:
            return None  # in another file
        found = self.ids.get(fragment)
        if found is None and fragment.startswith('/'):
            if self.paths is None:
                self.paths = dict(_paths(self.root))
            found = self.paths.get(unquote(fragment))
        return found


def _paths(root: Node) -> Iterator[tuple[str, Node]]:
    """The addresses that Eclipse uses for the elements without identifier: by their names,
    //Shop/Order, or by their positions, //@packagedElement.0/@ownedAttribute.1"""
    pending = [(root, '/', '/')]
    while pending:
        element, names, positions = pending.pop()
        counts: dict[str, int] = defaultdict(int)
        for child in element:
            tag = local(child.tag)
            by_position = f'{positions}/@{tag}.{counts[tag]}'
            counts[tag] += 1
            by_name = f'{names}/{child.get("name", "")}'
            yield by_position, child
            yield by_name, child
            pending.append((child, by_name, by_position))

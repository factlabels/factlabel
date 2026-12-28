"""The files of Umbrello (https://umbrello.kde.org), that say which diagrams they have.

They are XMI 1.2 of UML 1.4 or, if it is chosen in its settings, of UML 2.1, both with some elements
of its own. The classes, use cases, components, nodes and instances are in the model, that is
translated here to UML 2 to be read as any other. The states, activities and messages are only in
the drawings, the widgets of each diagram, and are obtained from them.
"""
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional
from xml.etree import ElementTree

from factlabel import FactLabelError

from .state_text import LABEL
from .uml_model import ClassDiagram, Diagram, DiagramType, Element, Relation
from .xmi_diagrams import NUMBERED, Model
from .xmi_document import Document, Node, local, qualified, type_of
from .xmi_reader import read_classes

XMI = '{http://schema.omg.org/spec/XMI/2.1}'
UML = '{http://schema.omg.org/spec/UML/2.1}'

TYPES = {
    1: DiagramType.CLASS, 2: DiagramType.USE_CASE, 3: DiagramType.SEQUENCE,
    4: DiagramType.COMMUNICATION, 5: DiagramType.STATE_MACHINE, 6: DiagramType.ACTIVITY,
    7: DiagramType.COMPONENT, 8: DiagramType.DEPLOYMENT, 10: DiagramType.OBJECT,
}
ENTITY_RELATIONSHIP = 9  # it is not of UML

# -- the numbers of the widgets, those of the enumerations of its source code
GENERALIZATION = 500
ANCHOR = 513  # the line of a note
SYNCHRONOUS_LINKS = {507, 520}
STATES = {0: 'initial', 1: 'state', 2: 'final', 3: 'fork', 4: 'join', 5: 'junction',
          6: 'deep history', 7: 'history', 8: 'choice', 9: 'state'}
ACTIVITIES = {0: 'initial', 1: 'action', 2: 'final', 3: 'final', 4: 'decision', 5: 'action',
              6: 'object node'}
MESSAGES = {1000: Relation.SYNCHRONOUS, 1001: Relation.ASYNCHRONOUS, 1002: Relation.CREATION,
            1003: Relation.ASYNCHRONOUS, 1004: Relation.ASYNCHRONOUS, 1005: Relation.DESTRUCTION}
LOST, FOUND = 1003, 1004
FRAGMENTS = {0: 'interaction use', 1: 'opt', 2: 'break', 3: 'loop', 4: 'neg', 5: 'critical',
             6: 'assert', 7: 'alt', 8: 'par'}
DECORATIONS = {'notewidget', 'boxwidget', 'floatingtext', 'floatingtextwidget',
               'floatingdashlinewidget', 'preconditionwidget', 'pinwidget'}

CLASSIFIERS = {'Class', 'Interface', 'Enumeration', 'DataType', 'Actor', 'UseCase', 'Component',
               'Node', 'Artifact'}
REALIZATIONS = {'Abstraction', 'Realization', 'InterfaceRealization'}
VISIBILITY = {'implementation': 'package', '200': 'public', '201': 'private', '202': 'protected'}


def is_umbrello(root: Node) -> bool:
    """It says it in the header, in both versions."""
    header = [e for child in root if local(child.tag) in ('XMI.header', 'Documentation')
              for e in child.iter()]
    return any('umbrello' in f"{e.get('exporter', '')} {e.text or ''}".lower() for e in header)


@dataclass(eq=False)
class Drawing:
    """A diagram of the file."""
    identifier: str
    name: str
    number: int
    widgets: list[Node] = field(default_factory=list)
    messages: list[Node] = field(default_factory=list)
    lines: list[Node] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.messages) + len(self.lines) + sum(
            local(w.tag).lower() not in DECORATIONS for w in self.widgets)

    @property
    def type(self) -> Optional[DiagramType]:
        kinds = {local(w.tag).lower() for w in self.widgets} - DECORATIONS
        if self.number == 1 and kinds == {'packagewidget'}:
            return DiagramType.PACKAGE
        if 'activitywidget' in kinds:  # they had another number in the first versions
            return DiagramType.ACTIVITY
        return TYPES.get(self.number)


def read_umbrello(root: Node) -> ClassDiagram | Diagram:
    drawings = _drawings(root)
    names = {i: e.get('name', '') for e in root.iter() if (i := _id(e)) and e.get('name')}
    version = '1.2' if local(root.tag) == 'XMI' and root.get('xmi.version') else '2.1'
    document = _Translator(root, drawings).document(f'Umbrello (XMI {version})')
    model = Model(document)
    sizes = model.sizes()
    drawn: Counter = Counter()
    for drawing in drawings:
        if drawing.type in DRAWN_READERS or drawing.type in sizes:
            drawn[drawing.type] += drawing.size
    drawn = +drawn  # without the empty ones
    if not drawn and not sizes:
        raise FactLabelError('it only has an entity-relationship diagram, that is not of UML'
                             if any(d.number == ENTITY_RELATIONSHIP and d.size for d in drawings)
                             else 'it has no elements of any UML diagram')
    # `max` gives the first one of those with the same size.
    main = max(drawn or sizes, key=lambda type_: (drawn or sizes)[type_])
    diagram: ClassDiagram | Diagram
    if main in DRAWN_READERS:
        diagram = DRAWN_READERS[main](
            Diagram(main, document.format), [d for d in drawings if d.type is main and d.size],
            names)
    elif main is DiagramType.CLASS:
        diagram = read_classes(document)
    else:
        diagram = model.read(main)
        if main is DiagramType.OBJECT:
            for link in diagram.relationships:
                if link.kind is Relation.ASSOCIATION:
                    link.kind = Relation.LINK
    present = {*drawn, *model.main_types()} - {main}
    diagram.others = [type_ for type_ in DiagramType if type_ in present]
    return diagram


def _id(element: Node) -> str:
    return element.get('xmi.id') or qualified(element, 'id') or ''


def _drawings(root: Node) -> list[Drawing]:
    result = []
    for diagram in root.iter('diagram'):
        number = int(diagram.get('type', '0'))
        drawing = Drawing(_id(diagram), diagram.get('name', ''),
                          number - 400 if number > 400 else number)  # those of the old versions
        for group in diagram:
            for widget in group:
                tag = local(widget.tag).lower()
                if tag == 'messagewidget':
                    drawing.messages.append(widget)
                elif tag == 'assocwidget':
                    if widget.get('type') != str(ANCHOR):
                        drawing.lines.append(widget)
                else:
                    drawing.widgets.append(widget)
        result.append(drawing)
    return result


# -- the model -----------------------------------------------------------------------------------

class _Translator:
    """From the model of Umbrello to one of UML 2."""

    def __init__(self, root: Node, drawings: list[Drawing]) -> None:
        self.root = root
        self.drawings = drawings
        self.drawn = {_id(widget) for drawing in drawings for widget in drawing.widgets}
        self.kinds = {i: _kind(e) for e in root.iter() if '.' not in local(e.tag) and (i := _id(e))
                      and (_kind(e) in CLASSIFIERS or _kind(e) in ('Instance', 'Port'))}
        self.stereotypes = {_id(e): e.get('name', '').lower() for e in root.iter()
                            if _kind(e) == 'Stereotype'}
        self.elements: dict[str, Node] = {}
        self.relationships: list[tuple[Node, Node]] = []  # (what it is here, its new owner)

    def document(self, format: str) -> Document:
        model = ElementTree.Element(f'{UML}Model', {'name': ''})
        for element in self.root.iter():
            if _kind(element) == 'Model' and element.tag != 'packagedElement' or (
                    element.tag == 'umlobjects'):  # that of the old versions
                self._translate(element, model)
                break
        for relationship, owner in self.relationships:
            self._relate(relationship, owner)
        self._add_drawn_generalizations(model)
        return Document(model, format)

    def _add_drawn_generalizations(self, model: Node) -> None:
        """In UML 2 it does not save those of the actors and the use cases, but only their lines."""
        parents = {(owner.get(f'{XMI}id'), g.get('general')) for owner in model.iter()
                   for g in owner if g.tag == 'generalization'}
        for drawing in self.drawings:
            identifiers = {w.get('localid') or _id(w): _id(w) for w in drawing.widgets}
            for line in drawing.lines:
                ends = tuple(identifiers.get(line.get(f'widget{end}id', ''), '') for end in 'ab')
                if line.get('type') == str(GENERALIZATION) and ends not in parents and all(
                        end in self.elements for end in ends):
                    parents.add(ends)
                    self._new(self.elements[ends[0]], 'generalization', 'Generalization', line,
                              general=ends[1])

    def _translate(self, node: Node, owner: Node) -> None:
        """What the node contains, inside its new owner."""
        for child in node:
            tag, kind = local(child.tag), _kind(child)
            if tag.lower().endswith('extension') or child.get('xmi.idref'):
                continue
            if kind == 'Model' or '.' in tag:  # one of its views, or only a group of elements
                self._translate(child, owner)
            elif kind == 'Package':
                self._add_package(child, owner)
            elif kind == 'DataType' and _id(child) not in self.drawn:
                pass  # those of the programming language, that it always adds
            elif kind in CLASSIFIERS:
                self._translate(child, self._add_classifier(child, kind, owner))
            elif kind in ('Attribute', 'Property'):
                self._add_feature('ownedAttribute', 'Property', child, owner)
            elif kind == 'Port':
                self.elements[_id(child)] = self._new(owner, 'ownedAttribute', 'Port', child)
            elif kind == 'Operation':
                self._add_operation(child, owner)
            elif kind == 'Instance':
                self._add_instance(child, owner)
            elif kind in ('Generalization', 'Association', 'Dependency', *REALIZATIONS):
                self.relationships.append((child, owner))

    def _new(self, owner: Node, tag: str, type_: str, original: Node, **attributes: str) -> Node:
        return ElementTree.SubElement(owner, tag, {
            f'{XMI}type': f'uml:{type_}', f'{XMI}id': _id(original),
            'name': original.get('name', ''), **attributes})

    def _add_package(self, node: Node, owner: Node) -> None:
        package = self._new(owner, 'packagedElement', 'Package', node)
        self._translate(node, package)
        if not len(package) and (_id(node) == 'Datatypes'
                                 or any(_kind(e) == 'DataType' for e in node.iter())):
            owner.remove(package)

    def _add_classifier(self, node: Node, kind: str, owner: Node) -> Node:
        # It says that all the interfaces are abstract.
        abstract = kind != 'Interface' and _is_true(node, 'isAbstract', 'abstract')
        element = self._new(owner, 'packagedElement', kind, node,
                            isAbstract=str(abstract).lower())
        self.elements[_id(node)] = element
        return element

    def _add_feature(self, tag: str, type_: str, node: Node, owner: Node, **options: str) -> Node:
        visibility = node.get('visibility') or node.get('scope') or 'public'
        static = node.get('ownerScope') == 'classifier' or _is_true(node, 'static')
        return self._new(owner, tag, type_, node, isStatic=str(static).lower(),
                         visibility=VISIBILITY.get(visibility, visibility),
                         type=self._reference(node.get('type', '')), **options)

    def _add_operation(self, node: Node, owner: Node) -> None:
        operation = self._add_feature(
            'ownedOperation', 'Operation', node, owner,
            isAbstract=str(_is_true(node, 'isAbstract', 'abstract')).lower())
        for parameter in node.iter():
            if _kind(parameter) == 'Parameter' or local(parameter.tag) == 'ownedParameter':
                self._new(operation, 'ownedParameter', 'Parameter', parameter,
                          direction=parameter.get('direction') or parameter.get('kind') or 'in',
                          type=self._reference(parameter.get('type', '')))

    def _add_instance(self, node: Node, owner: Node) -> None:
        instance = self._new(owner, 'packagedElement', 'InstanceSpecification', node,
                             classifier=self._reference(node.get('classifier', '')))
        self.elements[_id(node)] = instance
        for slot in node.iter('slot'):
            self._new(instance, 'slot', 'Slot', slot, definingFeature=slot.get('attribute', ''))

    def _reference(self, identifier: str) -> str:
        """Without the spaces of the types that are given by their name: they would be several."""
        return identifier if ' ' not in identifier else ''

    def _relate(self, node: Node, owner: Node) -> None:
        kind = _kind(node)
        if kind == 'Generalization':
            # That of UML 2 is in the child.
            child = self.elements.get(node.get('child', '')) if node.get('child') else owner
            if child is not None:
                self._new(child, 'generalization', kind, node,
                          general=node.get('general') or node.get('parent', ''))
        elif kind == 'Association':
            self._associate(node, owner)
        else:
            client, supplier = node.get('client', ''), node.get('supplier', '')
            stereotype = self.stereotypes.get(node.get('stereotype', ''), '')
            use_case = self.elements.get(client) if self.kinds.get(client) == 'UseCase' else None
            if use_case is not None and stereotype.startswith('include'):
                self._new(use_case, 'include', 'Include', node, addition=supplier)
            elif use_case is not None and stereotype.startswith('extend'):
                self._new(use_case, 'extend', 'Extend', node, extendedCase=supplier)
            elif stereotype.startswith('deploy') and self.kinds.get(supplier) == 'Node':
                # In UML 2 it is a dependency of the node, although its arrow is the opposite one.
                self._new(owner, 'packagedElement', 'Deployment', node,
                          client=supplier, supplier=client)
            else:
                requires = (self.kinds.get(client) in ('Component', 'Port')
                            and self.kinds.get(supplier) == 'Interface')
                self._new(owner, 'packagedElement', 'Realization' if kind in REALIZATIONS else
                          'Usage' if requires else 'Dependency', node,
                          client=client, supplier=supplier)

    def _associate(self, node: Node, owner: Node) -> None:
        ends = [e for e in node.iter() if _kind(e) == 'AssociationEnd']
        if len(ends) != 2:
            return
        types = [self.kinds.get(end.get('type', '')) for end in ends]
        association = self._new(
            owner, 'packagedElement',
            'CommunicationPath' if types == ['Node', 'Node'] else 'Association', node)
        for end, other in (ends, reversed(ends)):
            # In UML 1 the aggregation is said next to the whole, and in UML 2 next to the part.
            whole = end.get('aggregation', 'none')
            lower, upper = _multiplicity(end.get('multiplicity', ''), whole == 'composite')
            aggregation = {'composite': 'composite', 'aggregate': 'shared', 'shared': 'shared'}.get(
                other.get('aggregation', 'none'), 'none')
            self._new(association, 'ownedEnd', 'Property', end, type=end.get('type', ''),
                      lower=lower, upper=upper, aggregation=aggregation)


def _kind(element: Node) -> str:
    """The metaclass: it is the tag in UML 1, and usually an attribute in UML 2."""
    return type_of(element) or (
        {'generalization': 'Generalization'}.get(local(element.tag)) or local(element.tag))


def _is_true(node: Node, *names: str) -> bool:
    return any(node.get(name) in ('true', '1') for name in names)


def _multiplicity(text: str, of_whole: bool) -> tuple[str, str]:
    """That which is not given may be anything, but a part only has one whole."""
    text = text.replace(' ', '')
    if not text:
        return '0', '1' if of_whole else '*'
    # 1,3..5: from the lowest one to the highest one
    bounds = [bound for part in text.split(',') for bound in part.split('..')]
    return (bounds[0] if bounds[0].isdecimal() else '0',
            bounds[-1] if bounds[-1].isdecimal() else '*')


# -- the drawings --------------------------------------------------------------------------------

class _Widgets:
    """The elements of the diagram by the identifier of their widgets."""

    def __init__(self) -> None:
        self.elements: dict[str, Optional[Element]] = {}  # None: a note, that is not an element

    def add(self, widget: Node, element: Optional[Element]) -> None:
        # `xmi.id` is that of the class of an object, that may be several times in the diagram.
        self.elements.setdefault(_id(widget), element)
        if widget.get('localid'):
            self.elements[widget.get('localid', '')] = element

    def find(self, identifier: str) -> Optional[Element]:
        # Some versions add a `u` to the identifiers, but not to all their references.
        for candidate in (identifier, f'u{identifier}', identifier.removeprefix('u')):
            if candidate in self.elements:
                return self.elements[candidate]
        return None

    def ends(self, line: Node) -> tuple[Optional[Element], Optional[Element]]:
        return self.find(line.get('widgetaid', '')), self.find(line.get('widgetbid', ''))


def _number(widget: Node, name: str) -> int:
    return int(widget.get(name) or 0)


def _measure(widget: Node, name: str) -> float:
    return float((widget.get(name) or '0').replace(',', '.'))  # in the language of the user


def _contains(outside: Node, inside: Node) -> bool:
    """Whether a rectangle of the drawing is inside another."""
    return all(_measure(outside, start) <= _measure(inside, start)
               and _measure(outside, start) + _measure(outside, size)
               >= _measure(inside, start) + _measure(inside, size)
               for start, size in (('x', 'width'), ('y', 'height')))


def _text(line: Node) -> str:
    """What it has written: the name of the association or of the message."""
    texts = [e.get('text', '') for e in line.iter()
             if local(e.tag).lower() in ('floatingtext', 'floatingtextwidget')
             and e.get('role', '703') in ('703', '704', '705', '706', '707', '708')]
    return ' '.join(next(filter(None, texts), '').split())


def _scopes(diagram: Diagram, drawings: list[Drawing]) -> Iterator[tuple[Drawing, Optional[Element]]]:
    """What contains the elements of each diagram, only if there are several to tell apart."""
    for drawing in drawings:
        yield drawing, diagram.add('scope', drawing.name) if len(drawings) > 1 else None


def _settle(diagram: Diagram, bars: list[Element]) -> None:
    """The same drawing is a fork or a join, and a decision or a merge."""
    leaving = Counter(link.source for link in diagram.relationships)
    entering = Counter(link.target for link in diagram.relationships)
    for element in bars:
        element.kind = 'fork' if leaving[element] > 1 else 'join'
    for element in diagram.of('decision'):
        if leaving[element] < 2 <= entering[element]:
            element.kind = 'merge'


def _read_states(diagram: Diagram, drawings: list[Drawing], names: dict[str, str]) -> Diagram:
    # The content of a combined state is another diagram.
    inside = {i for d in drawings for w in d.widgets if (i := w.get('diagramlinkid'))}
    outside = [d for d in drawings if d.identifier not in inside]
    scopes = {drawing.identifier: scope for drawing, scope in _scopes(diagram, outside)}
    bars: list[Element] = []
    for drawing in sorted(drawings, key=lambda d: d.identifier in inside):
        widgets = _Widgets()
        parent = scopes.get(drawing.identifier)
        if parent is not None and parent.kind == 'state':
            parent.parts = 1
        for widget in drawing.widgets:
            tag = local(widget.tag).lower()
            element = None
            if tag == 'statewidget':
                kind = STATES.get(_number(widget, 'statetype'), 'state')
                element = diagram.add(
                    kind, widget.get('statename', '') if kind == 'state' else '', parent,
                    details=[a.get('name', '') for a in widget.iter('Activity')])
                if linked := widget.get('diagramlinkid'):
                    scopes.setdefault(linked, element)
            elif tag in ('forkjoin', 'forkjoinwidget'):
                element = diagram.add('join', '', parent)
                bars.append(element)
            widgets.add(widget, element)
        for line in drawing.lines:
            text = _text(line)
            label = LABEL.fullmatch(text)
            parts = label.groupdict() if label else {'event': text}
            diagram.link(Relation.TRANSITION, *widgets.ends(line), name=(parts['event'] or '').strip(),
                         guard=(parts.get('guard') or '').strip(),
                         effect=(parts.get('effect') or '').strip())
    _settle(diagram, bars)
    return diagram


def _read_activities(diagram: Diagram, drawings: list[Drawing], names: dict[str, str]) -> Diagram:
    bars: list[Element] = []
    for drawing, scope in _scopes(diagram, drawings):
        widgets = _Widgets()
        pins = []
        for widget in drawing.widgets:
            tag = local(widget.tag).lower()
            element = None
            if tag == 'activitywidget':
                kind = ACTIVITIES.get(_number(widget, 'activitytype'), 'action')
                named = kind in ('action', 'object node')
                element = diagram.add(kind, widget.get('activityname', '') if named else '', scope)
            elif tag in ('forkjoin', 'forkjoinwidget'):
                element = diagram.add('join', '', scope)
                bars.append(element)
            elif tag in ('signalwidget', 'regionwidget'):
                name = widget.get('signalname') or widget.get('regionname') or ''
                element = diagram.add('action', name, scope)
            elif tag == 'objectnodewidget':
                element = diagram.add('object node', widget.get('objectnodename', ''), scope)
            elif tag == 'pinwidget':
                pins.append(widget)
                continue
            widgets.add(widget, element)
        for pin in pins:  # its flows are those of its action
            widgets.add(pin, widgets.find(pin.get('widgetaid', '')))
        for line in drawing.lines:
            source, target = widgets.ends(line)
            is_object = any(e is not None and e.kind == 'object node' for e in (source, target))
            text = _text(line)
            is_guard = text.startswith('[') or source is not None and source.kind == 'decision'
            diagram.link(Relation.OBJECT_FLOW if is_object else Relation.FLOW, source, target,
                         **{'guard' if is_guard else 'name': text.strip('[]')})
    _settle(diagram, bars)
    return diagram


def _add_objects(diagram: Diagram, drawing: Drawing, scope: Optional[Element],
                 names: dict[str, str]) -> _Widgets:
    widgets = _Widgets()
    fragments: list[tuple[Node, Element]] = []
    # Those that contain others, before them. The rest keeps its order.
    for widget in sorted(drawing.widgets, key=lambda w: -(
            _measure(w, 'width') * _measure(w, 'height') if 'fragment' in w.tag.lower() else 0)):
        tag = local(widget.tag).lower()
        element = None
        if tag in ('objectwidget', 'actorwidget'):
            is_actor = tag == 'actorwidget' or widget.get('drawasactor') == '1'
            element = diagram.add('actor' if is_actor else 'lifeline',
                                  widget.get('instancename', ''), scope,
                                  type=names.get(_id(widget), ''))
        elif tag == 'combinedfragmentwidget':
            kind = FRAGMENTS.get(_number(widget, 'CombinedFragmenttype'), 'seq')
            is_use = kind == 'interaction use'
            lines = sum(local(c.tag).lower() == 'floatingdashlinewidget' for c in widget)
            # It is only known by its place that a fragment is inside another.
            parent = next((e for w, e in reversed(fragments) if _contains(w, widget)), scope)
            element = diagram.add(
                kind, widget.get('combinedFragmentname', '') if is_use else '', parent,
                parts=0 if is_use else 1 + lines)
            if not is_use:
                fragments.append((widget, element))
        widgets.add(widget, element)
    return widgets


def _add_message(diagram: Diagram, message: Node, kind: Relation, ends: tuple,
                 names: dict[str, str]) -> None:
    operation = message.get('operation', '')
    name = _text(message) or names.get(operation, operation)
    number = message.get('seqnum', '')
    if numbered := NUMBERED.fullmatch(name):
        number, name = number or numbered[1], numbered[2]
    diagram.link(kind, *ends, name=name, number=number)


def _read_sequences(diagram: Diagram, drawings: list[Drawing], names: dict[str, str]) -> Diagram:
    for drawing, scope in _scopes(diagram, drawings):
        widgets = _add_objects(diagram, drawing, scope, names)
        for message in sorted(drawing.messages, key=lambda m: _measure(m, 'y')):
            type_ = _number(message, 'sequencemessagetype')
            source, target = widgets.ends(message)
            _add_message(diagram, message, MESSAGES.get(type_, Relation.SYNCHRONOUS),
                         (None if type_ == FOUND else source, None if type_ == LOST else target),
                         names)
    return diagram


def _read_communications(diagram: Diagram, drawings: list[Drawing],
                         names: dict[str, str]) -> Diagram:
    def order(line: Node) -> list[int]:
        return [int(n) for n in re.findall(r'\d+', line.get('seqnum', ''))]

    for drawing, scope in _scopes(diagram, drawings):
        widgets = _add_objects(diagram, drawing, scope, names)
        linked = set()
        for line in sorted(drawing.lines, key=order):
            ends = widgets.ends(line)
            if frozenset(ends) not in linked:
                linked.add(frozenset(ends))
                diagram.link(Relation.LINK, *ends)
            kind = (Relation.SYNCHRONOUS if _number(line, 'type') in SYNCHRONOUS_LINKS
                    else Relation.ASYNCHRONOUS)
            _add_message(diagram, line, kind, ends, names)
    return diagram


# Those that are not in the model, but only in the drawings.
DRAWN_READERS: dict[Optional[DiagramType],
                    Callable[[Diagram, list[Drawing], dict[str, str]], Diagram]] = {
    DiagramType.STATE_MACHINE: _read_states,
    DiagramType.ACTIVITY: _read_activities,
    DiagramType.SEQUENCE: _read_sequences,
    DiagramType.COMMUNICATION: _read_communications,
}

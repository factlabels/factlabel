"""The diagrams of yUML (https://yuml.me) that are of UML: class, use case, activity, state and
sequence diagrams, as in its specification: https://app.yuml.me/dsl/v1/spec

Also the files of the extension of Visual Studio Code, that has its own state and sequence diagrams,
and besides deployment and package diagrams: https://github.com/jaime-olivares/yuml-diagram/wiki

A diagram is a series of nodes with a connector between each two: [A]->[B]->[C], [A]-[D]
"""
import re
from collections import Counter
from dataclasses import dataclass
from html import unescape
from typing import Callable, Iterator, Optional
from urllib.parse import unquote

from factlabel import FactLabelError

from .profiles import as_profile
from .sequence_text import OPERATORS, SequenceBuilder
from .state_text import LABEL
from .text_diagram import TextDiagram
from .uml_model import ClassDiagram, Classifier, Diagram, DiagramType, Element, Kind, Relation

FORMAT = 'yUML'
TYPES = {
    'class': DiagramType.CLASS, 'usecase': DiagramType.USE_CASE,
    'activity': DiagramType.ACTIVITY, 'state': DiagramType.STATE_MACHINE,
    'sequence': DiagramType.SEQUENCE, 'deployment': DiagramType.DEPLOYMENT,
    'package': DiagramType.PACKAGE,
}
OTHER_TYPES = {'c4', 'journey', 'journeyflow', 'roadmap', 'timeline', 'canvas', 'causalloop',
               'mindmap', 'bar', 'column', 'line', 'pie', 'story'}
DIRECTIVE = re.compile(r'^\s*//.*?\{\s*type\s*:\s*(\w+)\s*\}', re.MULTILINE)
# https://app.yuml.me/diagram/v1/class/clean/[A]->[B].svg, https://yuml.me/diagram/scruffy/class/...
URL = re.compile(
    r'(?:<img\b[^>]*?\bsrc=")?https?://(?:\w+\.)?yuml\.me/diagram/'
    r'(?:v\d+/(?P<new>\w+)/[^/]+|[^/]+/(?P<old>\w+))/(?P<text>[^"]*?)(?:\.(?:svg|png|jpg|pdf|json))?'
    r'(?:"[^>]*>)?')

SQUARE, ROUND = r'\[(?:\\.|[^\]\\])*\]', r'\((?:\\.|[^)\\])*\)'
NOTE = re.compile(r'note\s*:', re.IGNORECASE)
MULTIPLICITY = r'(?:\d+|\*|n)(?:\s*\.\.\s*(?:\d+|\*|n))?'
MARKS = {'^': '<|', '++': '*', '+': 'o', '<>': 'o', '<': '<', '>': '>', '': ''}

# What may be between two nodes of each diagram. The possessive quantifiers (*+) make them linear.
NOTE_LINE = r'\s*-(?=\s*[\[(<|])'
FLOW = re.compile(r'\s*+(?P<label>[^\[(<|>\n]*+)'
                  r'(?:\[(?P<guard>[^\]\n]*+)\](?P<after>[^\[(<|>\n]*+))?>'
                  rf'|{NOTE_LINE}')
CONNECTORS = {
    DiagramType.CLASS: re.compile(r'(?=[^\[\n]*?[\^+<>-])[^\[\n]*+(?=\[)'),
    DiagramType.USE_CASE: re.compile(r'(?=[^\[(\n]*?[\^<>-])[^\[(\n]*+(?=[\[(])'),
    DiagramType.ACTIVITY: FLOW,
    DiagramType.STATE_MACHINE: re.compile(
        r'\s*+(?P<dash>-(?!>))?(?P<event>(?:(?!->)[^\[/\n])*+)(?:\[(?P<guard>[^\]\n]*+)\]\s*+)?'
        rf'(?:/(?P<effect>(?:(?!->)[^\[\n])*+))?->|{NOTE_LINE}'),
    DiagramType.SEQUENCE: re.compile(
        r'\s*+(?P<before>[()](?!\s*[\[(]))?(?P<text>[^\[\n]*?)(?P<arrow>-->>|->>|-->|->|\.>|>>|>)'
        rf'(?P<after>[()])?(?=\s*[\[(])|\s*\)X|{NOTE_LINE}'),
    DiagramType.DEPLOYMENT: re.compile(r'(?P<label>[^\[\n]*)-(?=\s*\[)'),
    DiagramType.PACKAGE: re.compile(r'(?P<label>[^\[\n]*?)-(?P<arrow>>)?(?=\s*\[)'),
}
NODES = {
    DiagramType.CLASS: SQUARE, DiagramType.DEPLOYMENT: SQUARE, DiagramType.PACKAGE: SQUARE,
    DiagramType.USE_CASE: f'{SQUARE}|{ROUND}',
    DiagramType.ACTIVITY: rf'{SQUARE}|{ROUND}|<[^<>\n]*>|\|[^|\n]*\|',
    DiagramType.STATE_MACHINE: rf'{SQUARE}|{ROUND}|<[^<>\n]*>',
    DiagramType.SEQUENCE: rf'{SQUARE}|{ROUND}|\{{[^}}\n]*\}}',
}


@dataclass(eq=False)
class Node:
    shape: str  # its first character: [ ( < | {
    text: str
    is_note: bool
    line: int

    @property
    def parts(self) -> list[str]:
        """The compartments, that are separated by bars."""
        return [part.strip() for part in re.split(r'(?<!\\)\|', self.text)]

    @property
    def name(self) -> str:
        return _clean(self.parts[0])


# (a node, the connector before it, if any, and the previous node)
Step = tuple[Node, Optional[re.Match], Optional[Node]]


def read_yuml(path: str) -> ClassDiagram | Diagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_yuml(file.read())


def parse_yuml(text: str) -> ClassDiagram | Diagram:
    directive = DIRECTIVE.search(text)
    name = directive[1] if directive else ''
    if url := URL.fullmatch(text.strip()):
        name, text = url['new'] or url['old'], unquote(unescape(url['text']))
    name = name.lower().replace('_', '')
    if name in OTHER_TYPES:
        raise FactLabelError(f'it is not a UML diagram, but {name!r}. In yUML, those of UML are '
                             + ', '.join(TYPES))
    if name and name not in TYPES:
        raise FactLabelError(f'{name!r} is not a type of diagram of yUML')
    text = '\n'.join('' if re.match(r'\s*(?://|@\w)', line) else line
                     for line in text.splitlines())
    if not text.strip():
        raise FactLabelError('it is empty')
    type_ = TYPES[name] if name else guess_type(text)
    return PARSERS[type_](_steps(text, type_))


def guess_type(text: str) -> DiagramType:
    """If the file does not say it, by the shapes of the nodes and the arrows between them."""
    text = re.sub(r'\{\s*bg\s*:[^}]*\}', '', text)
    rounds = {r[1:-1].strip().lower() for r in re.findall(ROUND, text)}
    # Only the shapes, without what they have written.
    shapes = re.sub(f'{SQUARE}|{ROUND}', lambda m: '[]' if m[0][0] == '[' else '()', text)
    if re.search(rf'-->|->>|>>|^\s*\{{(?:{"|".join(OPERATORS)}|else|end)\b', shapes, re.MULTILINE):
        return DiagramType.SEQUENCE
    if '()' in shapes:
        between = re.split(r'\[\]|\(\)|,|\n', shapes)
        if all(connector.strip() in ('', '-', '<', '>', '^') for connector in between):
            return DiagramType.USE_CASE
        actions = {r for r in rounds - {'start', 'end'} if not NOTE.match(r)}
        return (DiagramType.ACTIVITY if actions or '|' in shapes else DiagramType.STATE_MACHINE)
    if re.search(r'\]-[^\[\]\n>]*(?:\[\])?[^\[\]\n>]*->\s*\[', shapes):  # [A]-event->[B]
        return DiagramType.STATE_MACHINE
    return DiagramType.CLASS


def _steps(text: str, type_: DiagramType) -> Iterator[Step]:
    node, connector = re.compile(rf'\s*({NODES[type_]})'), CONNECTORS[type_]
    position = 0
    previous: Optional[Node] = None
    while True:
        separator = re.compile(r'[\s,;]*').match(text, position)
        assert separator is not None
        if re.search(r'[\n,;]', separator[0]):
            previous = None
        # A diagram may go on in the next line, but only after a connector.
        link = connector.match(text, position) if previous is not None else None
        if link is None:
            position = separator.end()
            if position == len(text):
                return
        else:
            position = link.end()
        found = node.match(text, position)
        line = text.count('\n', 0, found.start(1) if found else position) + 1
        if found is None:
            if link is not None and link[0].strip() == ')X':  # it only ends an activation
                previous = None
                continue
            content = text.splitlines()[line - 1].strip()
            raise FactLabelError(f'line {line} is not understood: {content}')
        position = found.end()
        content = re.sub(r'\{\s*[\w-]+\s*:[^{}]*\}', '', found[1][1:-1]).strip()
        current = Node(found[1][0], content, bool(NOTE.match(content)), line)
        yield current, link, previous
        previous = current if current.shape != '{' else None


def _clean(text: str) -> str:
    """Without the changes of line (\\n, \\r) nor the other escapes."""
    return ' '.join(re.sub(r'\\(.)', r'\1', re.sub(r'\\[nr]', ' ', text)).split())


def _links(steps: Iterator[Step]) -> Iterator[tuple[Node, Optional[re.Match], Optional[Node]]]:
    """Without the notes nor their lines."""
    for node, connector, previous in steps:
        if not node.is_note:
            if previous is not None and previous.is_note:
                connector = previous = None
            yield node, connector, previous


# -- structural diagrams -------------------------------------------------------------------------

class _Classes(TextDiagram):
    def __init__(self) -> None:
        super().__init__(FORMAT)
        self.classifiers: dict[str, Classifier] = {}

    def parse(self, steps: Iterator[Step]) -> ClassDiagram | Diagram:
        for node, connector, previous in _links(steps):
            classifier = self._get(node)
            if previous is None:
                continue
            if connector is None:  # [A]-[B][C]: C is the class of the association
                classifier.is_association = True
            else:
                self._relate(self._get(previous), classifier, connector[0].strip())
        return as_profile(self.finish(self.classifiers))

    def _get(self, node: Node) -> Classifier:
        header, *compartments = node.parts
        lines = [line for line in map(_clean, re.split(r'(?<!\\);', header)) if line]
        stereotypes = [line for line in lines if re.fullmatch(r'<<.*>>', line)]
        names = [line for line in lines if line not in stereotypes]
        name = ' '.join(names) if names else ' '.join(s.strip('<> ') for s in stereotypes)
        if name not in self.classifiers:
            # Its documentation writes the interfaces so: [<<ITask>>]
            self.classifiers[name] = Classifier(
                name, Kind.CLASS if names or not stereotypes else Kind.INTERFACE)
            self.diagram.classifiers.append(self.classifiers[name])
        classifier = self.classifiers[name]
        if names:
            self.annotate(classifier, ' '.join(stereotypes))
        if not (classifier.attributes or classifier.operations):  # it may be repeated complete
            for i, compartment in enumerate(compartments):
                for member in re.split(r'(?<!\\);', compartment):
                    self._add_member(classifier, _clean(member), i)
        return classifier

    def _add_member(self, classifier: Classifier, text: str, compartment: int) -> None:
        static = bool(re.fullmatch(r'_.+_', text))      # underlined
        if static or re.fullmatch(r'\*.+\*', text):     # bold
            text = text[1:-1]
        if compartment and text and '(' not in text:
            text += '()'
        self.add_member(classifier, text, static, False)

    def _relate(self, a: Classifier, b: Classifier, text: str) -> None:
        match = re.fullmatch(r'(<>|\+\+|\+|<|\^)?(.*?)(<>|\+\+|\+|>|\^)?', text, re.DOTALL)
        assert match is not None
        left, middle, right = match[1] or '', match[2], match[3] or ''
        dashed = '-.-' in middle
        texts = middle.split('-.-' if dashed else '-', 1)
        ends = [re.search(rf'(?:^|\s)({MULTIPLICITY})(?:\s|$)', end.strip()) for end in texts]
        many = [end[1] if end else None for end in ends] + [None]
        self.relate(a, b, MARKS[left], '|>' if right == '^' else MARKS[right], dashed,
                    many[0], many[1])


class _Graph:
    """The diagrams whose nodes are told apart by their shape and their name."""

    def __init__(self, type_: DiagramType) -> None:
        self.diagram = Diagram(type_, FORMAT)
        self.elements: dict[tuple[str, str], Element] = {}

    def get(self, node: Node, kind: str, shape: str = '') -> Element:
        key = (shape or node.shape, node.name)
        if key not in self.elements:
            self.elements[key] = self.diagram.add(kind, node.name)
        return self.elements[key]


def _parse_boxes(type_: DiagramType, kind: str, relation: Relation
                 ) -> Callable[[Iterator[Step]], Diagram]:
    def parse(steps: Iterator[Step]) -> Diagram:
        graph = _Graph(type_)
        for node, connector, previous in _links(steps):
            element = graph.get(node, kind)
            if connector is not None and previous is not None:
                graph.diagram.link(relation, graph.get(previous, kind), element,
                                   name=_clean(connector['label']))
        return graph.diagram
    return parse


# -- behavioral diagrams -------------------------------------------------------------------------

def _parse_use_cases(steps: Iterator[Step]) -> Diagram:
    graph = _Graph(DiagramType.USE_CASE)

    def get(node: Node) -> Element:
        return graph.get(node, 'actor' if node.shape == '[' else 'use case')

    for node, connector, previous in _links(steps):
        element = get(node)
        if connector is None or previous is None:
            continue
        ends, arrow = (get(previous), element), connector[0].strip()
        if '^' in arrow:  # as in its examples, [Cms Admin]^[User], and not as in the classes
            graph.diagram.link(Relation.GENERALIZATION, *ends)
        elif arrow == '>':
            graph.diagram.link(Relation.INCLUDE, *ends)
        elif arrow == '<':
            graph.diagram.link(Relation.EXTEND, *reversed(ends))
        else:
            graph.diagram.link(Relation.ASSOCIATION, *ends, name=_clean(arrow.strip('-<> ')))
    return graph.diagram


def _parse_activity(steps: Iterator[Step]) -> Diagram:
    graph = _Graph(DiagramType.ACTIVITY)

    def get(node: Node) -> Element:
        special = {'start': 'initial', 'end': 'final'}.get(node.name.lower())
        if node.shape == '(' and special:
            element = graph.get(node, special)
            element.name = ''
            return element
        return graph.get(node, {'(': 'action', '[': 'object node', '<': 'decision',
                                '|': 'join'}[node.shape])

    for node, connector, previous in _links(steps):
        element = get(node)
        if connector is not None and previous is not None:
            source = get(previous)
            label = re.sub(r'\{[^}]*\}', '', f"{connector['label'] or ''} {connector['after'] or ''}")
            label = _clean(label).strip('- ')
            guard = _clean(connector['guard'] or '')
            if source.kind == 'decision' and not guard:
                label, guard = '', label
            graph.diagram.link(Relation.FLOW, source, element, name=label, guard=guard)
    diagram = graph.diagram
    if not diagram.of('action'):  # [Pay] is an object, but some write the actions so
        for element in diagram.of('object node'):
            element.kind = 'action'
    leaving = Counter(link.source for link in diagram.relationships)
    entering = Counter(link.target for link in diagram.relationships)
    for element in diagram.elements:
        if element.kind == 'join' and leaving[element] > 1:
            element.kind = 'fork'
        elif element.kind == 'decision' and leaving[element] < 2 <= entering[element]:
            element.kind = 'merge'
    for link in diagram.relationships:
        if 'object node' in (link.source.kind, link.target.kind):  # type: ignore
            link.kind = Relation.OBJECT_FLOW
    return diagram


def _parse_states(steps: Iterator[Step]) -> Diagram:
    graph = _Graph(DiagramType.STATE_MACHINE)

    def get(node: Node) -> Element:
        special = {'start': 'initial', 'end': 'final'}.get(node.name.lower())
        if node.shape == '(' and special:
            element = graph.get(node, special)
            element.name = ''
            return element
        if node.shape == '<':
            return graph.get(node, 'choice')
        element = graph.get(node, 'state', '[')  # they are round in Visual Studio Code
        for part in node.parts[1:]:
            for text in filter(None, map(_clean, re.split(r'(?<!\\);', part))):
                if text not in element.details:
                    element.details.append(text)
        return element

    for node, connector, previous in _links(steps):
        element = get(node)
        if connector is None or previous is None:
            continue
        event, guard, effect = (_clean(connector[name] or '') for name in
                                ('event', 'guard', 'effect'))
        if not connector['dash'] and not event and (label := LABEL.fullmatch(guard)):
            # (Idle)[start / go]->(Running), as an activity
            event, guard, effect = ((text or '').strip() for text in label.group(
                'event', 'guard', 'effect'))
        graph.diagram.link(Relation.TRANSITION, get(previous), element, name=event, guard=guard,
                           effect=effect)
    return graph.diagram


def _parse_sequence(steps: Iterator[Step]) -> Diagram:
    builder = SequenceBuilder(FORMAT)

    def get(node: Node) -> Element:
        # server:Computer, :Computer
        name = re.sub(r'^([^:]*?)\s*:\s*(?=[^\s:])', r'\1 : ', node.name)
        return builder.lifeline(name, 'actor' if node.shape == '(' else 'lifeline')

    for node, connector, previous in _links(steps):
        if node.shape == '{':
            kind = (node.text.split() or [''])[0].lower()
            if kind == 'end':
                builder.close(node.line)
            elif kind in ('else', 'and'):
                builder.next_operand()
            elif kind in OPERATORS:
                builder.open(kind)
            else:
                raise FactLabelError(
                    f'line {node.line} is not understood: {{{node.text}}}')
            continue
        target = get(node)
        if connector is None or previous is None or not connector['arrow']:
            continue
        source, arrow = get(previous), connector['arrow']
        kind_ = (Relation.ASYNCHRONOUS if '>>' in arrow else
                 Relation.REPLY if arrow in ('-->', '.>') else Relation.SYNCHRONOUS)
        builder.message(kind_, source, target, _clean(connector['text']))
        for mark, element in ((connector['before'], source), (connector['after'], target)):
            if mark == '(':
                builder.activate(element)
            elif mark == ')':
                builder.deactivate(element)
    return builder.finish()


PARSERS: dict[DiagramType, Callable[[Iterator[Step]], ClassDiagram | Diagram]] = {
    DiagramType.CLASS: lambda steps: _Classes().parse(steps),
    DiagramType.USE_CASE: _parse_use_cases,
    DiagramType.ACTIVITY: _parse_activity,
    DiagramType.STATE_MACHINE: _parse_states,
    DiagramType.SEQUENCE: _parse_sequence,
    DiagramType.DEPLOYMENT: _parse_boxes(DiagramType.DEPLOYMENT, 'node',
                                         Relation.COMMUNICATION_PATH),
    DiagramType.PACKAGE: _parse_boxes(DiagramType.PACKAGE, 'package', Relation.DEPENDENCY),
}

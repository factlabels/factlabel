"""The diagrams of PlantUML that are made of boxes and lines: components, deployment, use cases,
objects, packages, composite structures and communication.
https://plantuml.com/component-diagram, deployment-diagram, use-case-diagram, object-diagram"""
import re
from typing import Optional

from factlabel import FactLabelError

from .plantuml_text import NOTES, clean, unquote
from .uml_model import Diagram, DiagramType, Element, Relation

NODES = {'node', 'cloud', 'database', 'storage', 'stack', 'queue', 'collections', 'server',
         'device', 'execution environment'}
CONTAINERS = {'package', 'namespace', 'folder', 'frame', 'rectangle', 'card', 'together', 'agent',
              'hexagon'}
KINDS = {
    **dict.fromkeys(NODES, 'node'), **dict.fromkeys(CONTAINERS, 'package'),
    'component': 'component', 'artifact': 'artifact', 'file': 'artifact',
    'interface': 'interface', 'circle': 'interface', 'port': 'port', 'portin': 'port',
    'portout': 'port', 'usecase': 'use case', 'actor': 'actor', 'person': 'actor',
    'object': 'object', 'map': 'object', 'class': 'class', 'boundary': 'component',
    'control': 'component', 'entity': 'component', 'process': 'component',
    'action': 'component', 'label': 'label', 'diamond': 'n-ary association',
}
STEREOTYPES = {'device': 'device', 'executionenvironment': 'execution environment',
               'execution environment': 'execution environment', 'artifact': 'artifact',
               'node': 'node', 'component': 'component'}
WORD = r'[\w$@.]+(?:::[\w$@.]+)*(?:-[\w$@.]+(?=[\s{:]|$))*'
TARGET = rf'(?:"[^"]*"|\[[^\]]+\]|\([^()]+\)/?|:[^:]+:/?|{WORD})'
BODY = r'\s*(?P<open>[\[{])?\s*(?P<end>[\]}])?'
DECLARATION = re.compile(
    rf'(?P<kind>{"|".join(k for k in KINDS if " " not in k)})/?\s+(?P<name>{TARGET})'
    rf'(?:\s+as\s+(?P<alias>{TARGET}))?{NOTES}(?:\s+as\s+(?P<late>{TARGET}))?{BODY}', re.I)
ANONYMOUS = re.compile(rf'(?P<kind>{"|".join(CONTAINERS | NODES - {"execution environment"})})\s*'
                       rf'{NOTES}\s*\{{\s*(?P<end>\}})?', re.IGNORECASE)
SHORT = re.compile(rf'(?P<name>"[^"]*"(?=\s+as\s)|\[[^\]]+\]|\([^()]+\)/?|:[^:]+:/?|\(\)\s*{TARGET})'
                   rf'(?:\s+as\s+(?P<alias>{TARGET}))?{NOTES}(?P<open>)(?P<end>)')
DIRECTION = r'(?:left|right|up|down|le|ri|do|[lrud])'
STYLE = r'(?:\[[^\]]*\])?'
LINK = re.compile(
    rf'(?P<a>(?:\(\)\s*)?{TARGET})\s*(?:"(?P<many_a>[^"]*)")?\s*'
    r'(?P<left><\|\|?|<<|<|\*|\+|\^|#|x(?=[-.=~])|o(?=[-.=~])|\(\)|0\)|0|\)|\}|@)?'
    rf'(?P<line>[-.=~]+{STYLE}(?:{DIRECTION}(?=[-.=~\[]))?{STYLE}'
    rf'(?P<ball>(?:\(0\)|\(0|0\)|0|\(|\))(?=[-.=~]))?{STYLE}[-.=~]*)'
    r'(?P<right>\|\|?>|>>|>|\*|\+|\^|#|x(?=\s)|o(?=[\s"\[(])|\(\)|\(0|0|\((?=\s)|\{|@)?'
    rf'\s*(?:"(?P<many_b>[^"]*)")?\s*(?P<b>(?:\(\)\s*)?{TARGET}){NOTES}\s*(?::(?P<label>.*))?')
FIELD = re.compile(rf'(?P<name>"[^"]*"|{WORD})\s*:(?!:)\s*(?P<text>.+)')
IGNORED = re.compile(
    r'!|(?:skinparam|skin|hide|show|remove|restore|scale|page|newpage|title|caption|header|footer|'
    r'legend|mainframe|(?:left|right|center)\s+(?:header|footer|legend)|allow_?mixing|url|sprite|'
    r'left\s+to\s+right|top\s+to\s+bottom|note|floating\s+note|style|set|json)\b', re.IGNORECASE)
NUMBER = re.compile(r'\s*([<>]?)\s*(\d+(?:\.\d+)*[a-z]?)\s*:\s*(.*?)\s*([<>]?)\s*')


def parse_structure(lines: list[tuple[int, str]], type_: DiagramType) -> Diagram:
    return _Parser(type_).parse(lines)


class _Parser:
    def __init__(self, type_: DiagramType) -> None:
        self.type = type_
        self.diagram = Diagram(type_, 'PlantUML')
        self.names: dict[str, Element] = {}
        self.notes: set[str] = set()
        self.boxes: set[Element] = set()
        self.containers: list[Optional[Element]] = [None]

    def parse(self, lines: list[tuple[int, str]]) -> Diagram:
        closing = ''                        # what ends the text of an element
        owner: Optional[Element] = None     # the object whose slots are being read
        for number, line in lines:
            if closing:
                closing = '' if closing in line else closing
            elif owner is not None:
                if line.strip() != '}':
                    self._add_slot(owner, line.rstrip('}'))
                owner = None if line.endswith('}') else owner
            elif line == '}' and len(self.containers) > 1:
                self.containers.pop()
            elif match := re.fullmatch(r'note\s+"[^"]*"\s+as\s+(\w+).*', line, re.I):
                self.notes.add(match[1])
            elif match := DECLARATION.fullmatch(line) or SHORT.fullmatch(line):
                element = self._declare(match)
                if match['open'] and not match['end']:
                    if match['open'] == '[':
                        closing = ']'
                    elif element.kind == 'object':
                        owner = element
                    else:
                        self.containers.append(element)
            elif match := ANONYMOUS.fullmatch(line):
                if not match['end']:
                    self.containers.append(self.containers[-1])
            elif match := re.match(rf'(\w+)\s+({WORD})\s*\[[^\]]*$', line):  # cloud c [several
                self._declare_as(match[1].lower(), match[2], None)           # lines]
                closing = ']'
            elif line.count('"') == 1:  # a name of several lines
                closing = '"'
                if match := re.match(rf'(\w+)\s+({WORD})\s+as\s+"(.*)', line):
                    self._declare_as(match[1].lower(), match[3], match[2])
            elif IGNORED.match(line):
                pass
            elif match := LINK.fullmatch(line):
                self._add_link(match)
            elif match := re.fullmatch(rf'({TARGET}){NOTES}', line):  # User << Human >>
                self._get(match[1])
            elif match := FIELD.fullmatch(line):
                self._add_slot(self._get(match['name']), match['text'])
            else:
                raise FactLabelError(f'line {number} is not understood: {line}')
        self._finish()
        return self.diagram

    # -- elements --------------------------------------------------------------------------------

    def _declare(self, match: re.Match) -> Element:
        groups = match.groupdict()
        name, alias = groups['name'], groups['alias'] or groups.get('late')
        kind = (groups.get('kind') or '').lower()
        if alias and alias[0] in '"([:' and re.fullmatch(WORD, name):
            name, alias = alias, name  # usecase U as "Buy a book"
        if not kind:
            kind = _short(name)[0] or (_short(alias)[0] if alias else '') or 'actor'
        return self._declare_as(kind, name, alias, groups['notes'] or '')

    def _declare_as(self, kind: str, name: str, alias: Optional[str], notes: str = '') -> Element:
        _, text = _short(name)
        key = _short(alias)[1] if alias else text
        element = self.names.get(key)
        if element is None:
            element = self.names[key] = self.diagram.add('', parent=self.containers[-1])
        elif element.parent is None and self.containers[-1] is not element:
            element.parent = self.containers[-1]  # it was only in a link before
        element.kind = KINDS.get(kind, kind)
        if kind in CONTAINERS and self.type is DiagramType.USE_CASE and kind in (
                'rectangle', 'frame', 'card'):
            element.kind = 'subject'
        elif kind in CONTAINERS and self.type in (DiagramType.COMMUNICATION, DiagramType.OBJECT
                                                  ) and kind in ('rectangle', 'card', 'agent'):
            element.kind = 'object'
        for stereotype in re.findall(r'<<\s*(.*?)\s*>>', notes):
            element.kind = STEREOTYPES.get(stereotype.lower(), element.kind)
        if kind in ('rectangle', 'card', 'agent', 'hexagon'):
            self.boxes.add(element)
        element.name = clean(text)
        if element.kind in ('object', 'component', 'actor') or (
                self.type is DiagramType.COMPOSITE_STRUCTURE and element.kind != 'port'):
            if typed := re.fullmatch(r'(.*?)\s*(?<!:):(?!:)\s*(.+)', element.name):
                element.name, element.type = typed.groups()
        return element

    def _get(self, text: str) -> Element:
        kind, name = _short(text)
        if name not in self.names:
            kind = kind or {DiagramType.USE_CASE: 'actor', DiagramType.OBJECT: 'object',
                            DiagramType.COMMUNICATION: 'object',
                            DiagramType.PACKAGE: 'package'}.get(self.type, 'interface')
            return self._declare_as(kind, text, None)
        return self.names[name]

    def _add_slot(self, element: Element, text: str) -> None:
        text = text.strip()
        if match := re.match(rf'(.+?)\s*\*-+>\s*({WORD})$', text):  # in a map
            self.diagram.link(Relation.LINK, element, self._get(match[2]))
            text = match[1]
        if text and not re.match(r'--|\.\.|==|__', text):
            element.details.append(re.split(r'\s*=>?\s*', text)[0].split(' : ')[0])

    # -- links -----------------------------------------------------------------------------------

    def _add_link(self, match: re.Match) -> None:
        if {match['a'], match['b']} & self.notes:
            return
        a, b = self._get(match['a']), self._get(match['b'])
        line = re.sub(r'\[.*?\]', '', match['line'])
        if 'hidden' in match['line']:
            return
        left, right, ball = (match[part] or '' for part in ('left', 'right', 'ball'))
        label = clean(match['label'])
        stereotypes = f"{label} {match['notes'] or ''}".lower()
        dashed = '.' in line or '~' in line
        if '+' in (left, right):
            inner, outer = (b, a) if left == '+' else (a, b)
            inner.parent = outer
            return
        if self.type is DiagramType.COMMUNICATION:
            self._add_messages(a, b, match['label'] or '', left, right)
            return
        # From the one without the head of the arrow.
        source, target = (b, a) if left and not right else (a, b)
        head = right or left
        kind = self._kind(source, target, head, dashed, stereotypes)
        if ball in ('(0', '0)', '(0)', '0'):
            kind = Relation.CONNECTOR  # a provided interface with a required one
        elif self.type in (DiagramType.COMPONENT, DiagramType.DEPLOYMENT) and head in (
                '(', ')', '0', '()', '0)', '(0'):
            kind = Relation.REQUIRED if head in ('(', ')') else Relation.PROVIDED
        if kind in (Relation.PROVIDED, Relation.REQUIRED) and source.kind == 'interface' and (
                target.kind != 'interface'):
            source, target = target, source
        self.diagram.link(kind, source, target,
                          name=re.sub(r'<<.*?>>', '', label).strip())

    def _kind(self, source: Element, target: Element, head: str, dashed: bool,
              text: str) -> Relation:
        kinds = {source.kind, target.kind}
        if head in ('|>', '<|', '||>', '<||', '^'):
            of_interface = target.kind == 'interface' and source.kind != 'interface'
            if of_interface and self.type is DiagramType.COMPONENT:
                return Relation.PROVIDED
            return Relation.REALIZATION if dashed or of_interface else Relation.GENERALIZATION
        if self.type is DiagramType.USE_CASE:
            if re.search(r'\binclu', text) or re.search(r'<<\s*uses?\s*>>', text):
                return Relation.INCLUDE
            if re.search(r'\bexten', text):
                return Relation.EXTEND
            return Relation.DEPENDENCY if dashed else Relation.ASSOCIATION
        if self.type is DiagramType.PACKAGE:
            return (Relation.MERGE if 'merge' in text else
                    Relation.IMPORT if re.search(r'\b(import|access)\b', text) else
                    Relation.DEPENDENCY)
        if self.type is DiagramType.OBJECT:
            return Relation.DEPENDENCY if dashed and head else Relation.LINK
        if self.type is DiagramType.COMPOSITE_STRUCTURE:
            return Relation.DEPENDENCY if dashed else Relation.CONNECTOR
        if self.type is DiagramType.DEPLOYMENT:
            places = {'node', 'device', 'execution environment'}
            if source.kind in ('artifact', 'component') and target.kind in places and head and (
                    dashed or 'deploy' in text):
                return Relation.DEPLOYMENT
            if kinds <= places and not dashed:
                return Relation.COMMUNICATION_PATH
        if 'interface' in kinds and kinds != {'interface'}:
            uses = head and target.kind == 'interface' or 'use' in text.split()
            return Relation.REQUIRED if uses else Relation.PROVIDED
        if 'port' in kinds or not head and not dashed:
            return Relation.CONNECTOR
        return Relation.DEPENDENCY

    def _add_messages(self, a: Element, b: Element, label: str, left: str, right: str) -> None:
        """A link, and the numbered messages that go through it: 1: login() > \\n 1.1: check() <"""
        if not any(link.kind is Relation.LINK and {link.source, link.target} == {a, b}
                   for link in self.diagram.relationships):
            self.diagram.link(Relation.LINK, a, b)
        for text in filter(None, map(str.strip, re.split(r'\\[nlr]', label))):
            match = NUMBER.fullmatch(text)
            before, number, name, after = match.groups() if match else ('', '', text, '')
            mark = before or after or ('<' if '<' in left and '>' not in right else '>')
            source, target = (b, a) if mark == '<' else (a, b)
            reply = re.fullmatch(r'<<\s*(?:reply|return)\s*>>\s*(.*)', name)
            self.diagram.link(Relation.REPLY if reply else Relation.SYNCHRONOUS, source, target,
                              name=clean(reply[1] if reply else name), number=number)

    def _finish(self) -> None:
        elements = self.diagram.elements
        containers = {element.parent for element in elements}
        for element in self.boxes - containers:  # a box with nothing inside is not a package
            if element.kind == 'package':
                element.kind = 'component'
        if self.type is DiagramType.COMMUNICATION:
            for element in elements:
                element.kind = 'actor' if element.kind == 'actor' else 'lifeline'
        elif self.type is DiagramType.COMPOSITE_STRUCTURE:
            for element in elements:
                if element.kind not in ('port', 'interface'):
                    element.kind = ('structured classifier' if element.parent is None
                                    and element in containers else 'part')
        if not elements:
            raise FactLabelError('it has no elements')


def _short(text: str) -> tuple[str, str]:
    """The kind and the name of [A component], (A use case), :An actor: and () An interface"""
    text = text.strip()
    for start, end, kind in (('()', '', 'interface'), ('[', ']', 'component'),
                             ('(', ')', 'usecase'), (':', ':', 'actor')):
        if text.startswith(start):
            return kind, unquote(text[len(start):].strip().removesuffix('/').removesuffix(end))
    return '', unquote(text)

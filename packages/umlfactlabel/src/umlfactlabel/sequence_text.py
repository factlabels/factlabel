"""Sequence diagrams of PlantUML (https://plantuml.com/sequence-diagram) and of Mermaid
(https://mermaid.js.org/syntax/sequenceDiagram.html)."""
import re
from collections import defaultdict
from typing import Optional

from factlabel import FactLabelError

from .plantuml_text import NOTES, clean, unquote
from .uml_model import Diagram, DiagramType, Element, Link, Relation

# The operators of the combined fragments of UML. What is not one is a weak sequence, `seq`.
OPERATORS = {'alt', 'opt', 'loop', 'par', 'break', 'critical', 'neg', 'assert', 'strict', 'seq',
             'ignore', 'consider'}

PARTICIPANTS = r'participant|actor|boundary|control|entity|database|collections|queue'
NAME = r'(?:"[^"]+"|[\w$@.]+)'
PARTICIPANT = re.compile(
    rf'(?P<create>create\s+)?(?:(?P<role>{PARTICIPANTS})\s+)?(?P<name>{NAME})'
    rf'(?:\s+as\s+(?P<alias>{NAME}))?(?:\s+order\s+-?\d+)?{NOTES}(?:\s+order\s+-?\d+)?'
    r'\s*(?P<body>\[)?', re.IGNORECASE)
ARROW = (r'(?:\(\d+\))?(?P<left>[ox]?(?:<<?|\\\\?|//?)|[ox](?=-))?(?P<line>-(?:\[[^\]]*\])?-*(?:\[[^\]]*\])?-*)'
         r'(?P<right>(?:>>?|\\\\?|//?)(?:[ox](?!\w))?|[ox](?!\w))?(?:\(\d+\))?')
MESSAGE = re.compile(
    rf'(?:&\s*)?(?:\{{\w+\}}\s*)?(?P<a>{NAME}|\[[ox]?|\?)?\s*{ARROW}\s*'
    rf'(?P<b>{NAME}|[ox]?\]|\?)?(?:\s+as\s+(?P<alias>{NAME}))?'
    r'\s*(?P<life>(?:\s*(?:\+\+|--|\*\*|!!))*)\s*(?:#\w+)?\s*(?::(?P<text>.*))?')
FRAGMENT = re.compile(r'(?P<kind>alt|opt|loop|par2?|break|critical|group|partition)\b'
                      r'(?:#\S+)*\s*(?P<text>.*)', re.IGNORECASE)
LIFE = re.compile(rf'(?P<what>activate|deactivate|destroy|create)\s+(?P<name>{NAME})\s*(?:#\S+\s*)*',
                  re.IGNORECASE)
IGNORED = re.compile(
    r'!|&\s*note|\.\.\.|\|\|\||\|\|\d+\|\||={2,}|/\s*note|(?:autonumber|hide|show|skinparam|skin|title|'
    r'caption|header|footer|legend|mainframe|note|hnote|rnote|box|end\s*box|newpage|scale|style|'
    r'(?:left|right|center)\s+(?:header|footer)|url|sprite|ignore\s+newpage)\b|\{\w+\}\s*<->', re.I)

M_NAME = r'[^\s:;<>+()-](?:[^:;<>+-]*[^\s:;<>+-])?'
M_MESSAGE = re.compile(
    rf'(?P<a>{M_NAME})\s*(?:\(\))?(?P<arrow><<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))'
    rf'(?:\(\))?\s*(?P<life>[+-])?\s*(?P<b>{M_NAME})\s*(?::(?P<text>.*))?')
M_PARTICIPANT = re.compile(
    r'(?P<create>create\s+)?(?P<role>participant|actor)\s+(?P<name>.+?)(?:@\{.*\})?'
    r'(?:\s+as\s+(?P<alias>.+))?')
M_IGNORED = re.compile(r'(?:autonumber|note|title|accTitle|accDescr|links?|properties|details)\b',
                       re.I)


class SequenceBuilder:
    def __init__(self, format: str) -> None:
        self.diagram = Diagram(DiagramType.SEQUENCE, format)
        self.lifelines: dict[str, Element] = {}
        self.blocks: list[Optional[Element]] = []  # the open ones. None: it is not a fragment
        self.last: Optional[Link] = None
        self.active: list[tuple[Element, Optional[Element]]] = []  # (who, who called it)
        self.times: dict[Element, int] = defaultdict(int)
        self.to_create: Optional[Element] = None   # by the next message
        self.to_destroy: Optional[Element] = None

    def lifeline(self, name: str, kind: str = 'lifeline') -> Element:
        name = unquote(name)
        if name not in self.lifelines:
            label, _, type_name = clean(name).partition(' : ')
            self.lifelines[name] = self.diagram.add(kind, label, type=type_name)
        return self.lifelines[name]

    def declare(self, name: str, alias: Optional[str], role: str) -> Element:
        if alias and alias.startswith('"'):  # participant B as "The browser"
            name, alias = alias, name
        element = self.lifeline(alias or name)
        element.kind = 'actor' if role == 'actor' else 'lifeline'
        element.name, _, element.type = clean(name).partition(' : ')
        return element

    def message(self, kind: Relation, source: Optional[Element], target: Optional[Element],
                text: Optional[str]) -> None:
        if target is not None and target is self.to_create:
            kind, self.to_create = Relation.CREATION, None
        if self.to_destroy is not None and self.to_destroy in (source, target):
            kind = Relation.DESTRUCTION if self.to_destroy is target else kind
            self.to_destroy = None
        self.last = self.diagram.link(kind, source, target, name=clean(text))

    def activate(self, element: Element) -> None:
        self.times[element] += 1
        self.diagram.add('activation', str(self.times[element]), element)
        caller = self.last.source if self.last and self.last.target is element else None
        self.active.append((element, caller))

    def deactivate(self, element: Element) -> None:
        for i in range(len(self.active) - 1, -1, -1):
            if self.active[i][0] is element:
                del self.active[i]
                return

    def open(self, kind: Optional[str]) -> None:
        """`kind` is None for the blocks that are not a combined fragment."""
        fragment = None
        if kind is not None:
            fragment = self.diagram.add(kind, '', self._inside(), parts=1)
        self.blocks.append(fragment)

    def next_operand(self) -> None:
        if (fragment := self._inside()) is not None:
            fragment.parts += 1

    def close(self, number: int) -> None:
        if not self.blocks:
            raise FactLabelError(f'the end of the line {number} does not close anything')
        self.blocks.pop()

    def use(self, name: str) -> None:
        self.diagram.add('interaction use', clean(name), self._inside())

    def _inside(self) -> Optional[Element]:
        return next((block for block in reversed(self.blocks) if block is not None), None)

    def finish(self) -> Diagram:
        if not self.lifelines:
            raise FactLabelError('it has no lifelines nor messages')
        if self.blocks:
            raise FactLabelError(f'{len(self.blocks)} blocks are not closed with `end`')
        return self.diagram


def parse_plantuml_sequence(lines: list[tuple[int, str]]) -> Diagram:
    builder = SequenceBuilder('PlantUML')
    skipping = ''       # what ends the text that is being skipped
    reference = None    # the text of a `ref` of several lines
    automatic = False   # autoactivate
    for number, line in lines:
        if skipping:
            skipping = '' if re.match(skipping, line, re.I) else skipping
        elif reference is not None:
            if re.match(r'end\s*ref', line, re.I):
                builder.use(' '.join(reference))
                reference = None
            else:
                reference.append(line)
        elif match := re.match(r'[hr]note\b[^:]*$', line, re.I):
            skipping = r'end\s*[hr]?note'
        elif re.match(r'autoactivate\s+on', line, re.I):
            automatic = True
        elif re.match(r'autoactivate\b', line, re.I):
            automatic = False
        elif match := re.match(r'ref(?:#\S+)?\s+over\s+([^:]*)(?::(.*))?$', line, re.I):
            for name in filter(None, map(str.strip, match[1].split(','))):
                builder.lifeline(name)
            if match[2] is None:
                reference = []
            else:
                builder.use(match[2])
        elif re.match(r'(?:else|also)\b', line, re.I):
            builder.next_operand()
        elif re.fullmatch(r'end', line, re.I) or line == '}':
            builder.close(number)
        elif match := LIFE.fullmatch(line):
            _change_life(builder, match['what'].lower(), builder.lifeline(match['name']))
        elif match := re.match(r'return\b(.*)', line, re.I):
            _return(builder, match[1], number)
        elif (match := MESSAGE.fullmatch(line)) and (match['left'] or match['right']):
            _add_message(builder, match, automatic)
        elif match := FRAGMENT.fullmatch(line):
            kind = match['kind'].lower().removesuffix('2')
            if kind in ('group', 'partition'):
                first = (match['text'].split() or [''])[0].lower()
                kind = first if first in OPERATORS else 'seq'
            builder.open(kind)
        elif IGNORED.match(line):
            pass
        elif (match := PARTICIPANT.fullmatch(line)) and (match['role'] or match['create']):
            element = builder.declare(match['name'], match['alias'], (match['role'] or '').lower())
            if match['create']:
                builder.to_create = element
            if match['body']:
                skipping = r'\]'
        else:
            raise FactLabelError(f'line {number} is not understood: {line}')
    return builder.finish()


def _change_life(builder: SequenceBuilder, what: str, element: Element) -> None:
    if what == 'create':
        builder.to_create = element
    elif what == 'activate':
        builder.activate(element)
    else:
        builder.deactivate(element)
        last = builder.last
        if what == 'destroy' and last and last.target is element and last.kind in (
                Relation.SYNCHRONOUS, Relation.ASYNCHRONOUS):
            last.kind = Relation.DESTRUCTION


def _return(builder: SequenceBuilder, text: str, number: int) -> None:
    if builder.active:
        element, caller = builder.active.pop()
    elif builder.last is not None and builder.last.target is not None:
        element, caller = builder.last.target, builder.last.source
    else:
        raise FactLabelError(f'the return of the line {number} has no previous message')
    builder.message(Relation.REPLY, element, caller, text)


def _add_message(builder: SequenceBuilder, match: re.Match, automatic: bool) -> None:
    def end(text: Optional[str]) -> Optional[Element]:
        return None if text is None or text[-1] in '[]?' or text[0] == '[' else (
            builder.lifeline(text))

    left, right = match['left'] or '', match['right'] or ''
    a, b = end(match['a']), end(match['b'])
    if match['alias'] and b is not None:
        name = unquote(match['b'])
        del builder.lifelines[name]
        builder.lifelines[unquote(match['alias'])] = b
    heads = re.compile(r'[<>\\/]')
    reverse = bool(heads.search(left)) and not heads.search(right)
    source, target = (b, a) if reverse else (a, b)
    head = left if reverse else right
    dashed = re.sub(r'\[.*?\]', '', match['line']).count('-') > 1
    kind = (Relation.REPLY if dashed else
            Relation.ASYNCHRONOUS if re.search(r'>>|<<|[\\/]', head) else Relation.SYNCHRONOUS)
    if 'x' in head:
        target = None  # it is lost
    marks = re.findall(r'\+\+|--|\*\*|!!', match['life'])
    if '**' in marks:
        builder.to_create = target
    builder.message(kind, source, target, match['text'])
    if '--' in marks and source is not None:
        builder.deactivate(source)
    if target is not None and ('++' in marks or automatic and kind is Relation.SYNCHRONOUS):
        builder.activate(target)
    elif automatic and dashed and source is not None:
        builder.deactivate(source)
    if '!!' in marks and target is not None:
        _change_life(builder, 'destroy', target)


def parse_mermaid_sequence(lines: list[tuple[int, str]]) -> Diagram:
    builder = SequenceBuilder('Mermaid')
    for number, line in lines:
        if match := re.fullmatch(r'(alt|opt|loop|par|break|critical|rect|box|par_over)\b.*', line):
            kind = match[1].removesuffix('_over')
            builder.open(kind if kind in OPERATORS else None)
        elif re.match(r'(?:else|and|option)\b', line):
            builder.next_operand()
        elif line == 'end':
            builder.close(number)
        elif match := re.fullmatch(r'(activate|deactivate|destroy)\s+(.+)', line):
            element = builder.lifeline(match[2])
            if match[1] == 'destroy':
                builder.to_destroy = element
            else:
                _change_life(builder, match[1], element)
        elif match := M_PARTICIPANT.fullmatch(line):
            name, alias = match['name'].strip(), match['alias']
            element = builder.declare(alias or name, name if alias else None, match['role'])
            if match['create']:
                builder.to_create = element
        elif match := M_MESSAGE.fullmatch(line):
            arrow = match['arrow']
            source, target = builder.lifeline(match['a']), builder.lifeline(match['b'])
            kind = (Relation.REPLY if '--' in arrow else
                    Relation.ASYNCHRONOUS if arrow.endswith(')') else Relation.SYNCHRONOUS)
            builder.message(kind, source, target, match['text'])
            if match['life'] == '+':
                builder.activate(target)
            elif match['life'] == '-':
                builder.deactivate(source)
        elif M_IGNORED.match(line) or not line:
            pass
        else:
            raise FactLabelError(f'line {number} is not understood: {line}')
    return builder.finish()

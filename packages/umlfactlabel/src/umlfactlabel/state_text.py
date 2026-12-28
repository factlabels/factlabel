"""State machine diagrams of PlantUML (https://plantuml.com/state-diagram) and of Mermaid
(https://mermaid.js.org/syntax/stateDiagram.html), whose languages are almost the same."""
import re
from collections import defaultdict
from typing import Optional

from factlabel import FactLabelError

from .plantuml_text import clean, unquote
from .uml_model import Diagram, DiagramType, Element, Relation

KINDS = {
    'choice': 'choice', 'fork': 'fork', 'join': 'join', 'junction': 'junction',
    'start': 'initial', 'end': 'final', 'history': 'history', 'history*': 'deep history',
    'entrypoint': 'entry point', 'exitpoint': 'exit point', 'inputpin': 'entry point',
    'outputpin': 'exit point', 'expansioninput': 'entry point', 'expansionoutput': 'exit point',
    'terminate': 'terminate',
}
NAME = r'(?:"[^"]+"|[\w$][\w.$-]*?)'
END = rf'(?:\[\*\]|\[H\*?\]|{NAME}(?:\[H\*?\])?)'
STYLE = r'(?:\s*(?:<<[^>]*>>|:::[\w-]+|#[^\s:{]+))*'
DIRECTION = r'(?:left|right|up|down|le|ri|do|[lrud])'
ARROW = rf'(?P<left>[ox]?<)?(?:[ox](?=-))?-(?:-|\[[^\]]*\]|{DIRECTION}(?=[-\[]))*(?P<right>>[ox]?(?!\w))?'
TRANSITION = re.compile(
    rf'(?P<a>{END}){STYLE}\s*{ARROW}\s*(?P<b>{END}){STYLE}\s*(?::(?P<label>.*))?')
STATE = re.compile(
    rf'(?:state|frame)\s+(?P<name>{NAME})(?:\s+as\s+(?P<alias>{NAME}))?'
    r'\s*(?:\[\[(?P<kind>\w+)\]\])?'
    r'(?P<notes>(?:\s*(?:<<[^>]*>>|:::[\w-]+|\[\[.*?\]\]|#[^\s:{]+))*)'
    r'\s*(?::(?P<text>.*?))?\s*(?P<body>\{\s*(?P<end>\})?)?', re.IGNORECASE)
DESCRIPTION = re.compile(rf'(?P<name>{NAME}){STYLE}\s*:(?!:)(?P<text>.*)')
LABEL = re.compile(r'(?P<event>[^\[/]*)(?:\[(?P<guard>.*?)\])?\s*(?:/(?P<effect>.*))?', re.DOTALL)
IGNORED = re.compile(
    r'!|(?:skinparam|skin|hide|show|scale|title|caption|header|footer|legend|mainframe|note|style|'
    r'left\s+to\s+right|top\s+to\s+bottom|direction|classDef|class|click|accTitle|accDescr|'
    r'(?:left|right|center)\s+(?:header|footer)|page|newpage|floating|url|json|sprite)\b', re.I)


def parse_states(lines: list[tuple[int, str]], format: str) -> Diagram:
    return _Parser(format).parse(lines)


class _Parser:
    def __init__(self, format: str) -> None:
        self.diagram = Diagram(DiagramType.STATE_MACHINE, format)
        self.states: dict[str, Element] = {}
        self.declared: set[Element] = set()
        # [*] and [H]: one in each region
        self.pseudostates: dict[tuple[str, Optional[Element], int], Element] = {}
        self.regions: dict[Optional[Element], int] = defaultdict(int)
        self.containers: list[Optional[Element]] = [None]

    def parse(self, lines: list[tuple[int, str]]) -> Diagram:
        for number, line in lines:
            line = line.rstrip(';').rstrip()
            if line == '}' and len(self.containers) > 1:
                self.containers.pop()
            elif re.fullmatch(r'--+|\|\|+', line):  # another region of the same state
                self.regions[self.containers[-1]] += 1
            elif match := TRANSITION.fullmatch(line):
                self._add_transition(match, line, number)
            elif match := STATE.fullmatch(line):
                self._declare(match)
            elif (match := DESCRIPTION.fullmatch(line)) and not IGNORED.match(line):
                self._describe(self._get(match['name']), match['text'])
            elif IGNORED.match(line) or not line:
                pass
            elif re.fullmatch(rf'{NAME}{STYLE}', line):
                self._get(re.match(NAME + r'(?![\w.$-])', line)[0])  # type: ignore
            else:
                raise FactLabelError(f'line {number} is not understood: {line}')
        for element in self.diagram.elements:
            if element.parent is not None:
                element.parent.parts = 1 + self.regions[element.parent]
        if not self.diagram.elements:
            raise FactLabelError('it has no states')
        return self.diagram

    def _get(self, name: str) -> Element:
        name = unquote(name)
        if name not in self.states:
            self.states[name] = self.diagram.add('state', name, self.containers[-1])
        return self.states[name]

    def _declare(self, match: re.Match) -> None:
        name, alias = match['name'], match['alias']
        if alias and alias.startswith('"'):  # state S as "A state"
            name, alias = alias, name
        state = self._get(alias or name)
        if state not in self.declared and self.containers[-1] not in (None, state):
            state.parent = self.containers[-1]  # it was only in a transition before
        self.declared.add(state)
        state.name = clean(name)
        for stereotype in (*re.findall(r'<<\s*(.*?)\s*>>', match['notes']), match['kind'] or ''):
            state.kind = KINDS.get(stereotype.lower(), state.kind)
        if match['text']:
            self._describe(state, match['text'])
        if match['body'] and not match['end']:
            self.containers.append(state)

    def _describe(self, state: Element, text: str) -> None:
        if re.match(r'\s*[^/]+/', text):  # entry / open the door
            state.details.append(clean(text))

    def _end(self, text: str, is_source: bool) -> Element:
        container = self.containers[-1]
        history = re.fullmatch(r'(.*?)\[H(\*?)\]', text)
        if text == '[*]':
            kind = 'initial' if is_source else 'final'
        elif history:
            kind = 'deep history' if history[2] else 'history'
            container = self._get(history[1]) if history[1] else container
        else:
            return self._get(text)
        region = self.regions[container]
        if (kind, container, region) not in self.pseudostates:
            self.pseudostates[kind, container, region] = self.diagram.add(kind, '', container)
        return self.pseudostates[kind, container, region]

    def _add_transition(self, match: re.Match, line: str, number: int) -> None:
        reverse = bool(match['left'] and not match['right'])
        if not match['left'] and not match['right']:
            raise FactLabelError(f'line {number} is not a transition: {line}')
        a, b = self._end(match['a'], not reverse), self._end(match['b'], reverse)
        source, target = (b, a) if reverse else (a, b)
        label = LABEL.fullmatch(clean(match['label'] or ''))
        parts = label.groupdict() if label else {'event': clean(match['label'])}
        self.diagram.link(Relation.TRANSITION, source, target,
                          name=(parts['event'] or '').strip(),
                          guard=(parts.get('guard') or '').strip(),
                          effect=(parts.get('effect') or '').strip())

"""Activity diagrams of PlantUML, with the current syntax (https://plantuml.com/activity-diagram-beta)
and with the previous one (https://plantuml.com/activity-diagram-legacy).

If the actions are interactions, `:ref Pay;` or `:sd Pay;`, it is an interaction overview diagram.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from factlabel import FactLabelError

from .plantuml_text import clean
from .uml_model import Diagram, DiagramType, Element, Relation

LEGACY = re.compile(r'\(\*(?:top)?\)|"[^"]*"\s*-+.*>|-+[a-z]*-*>\s*(?:\[.*\]\s*)?(?:"|===|\(\*)|={2,3}\w+={2,3}|.*->\s*={2,3}\w')
ACTION = re.compile(r'(?:#[^:]*)?:(?P<text>.*?)(?P<end>[;|<>/\\\]}])\s*(?P<notes>(?:<<.*?>>\s*)*)',
                    re.DOTALL)
LANE = re.compile(r'\|(?:#[^|]*\||\[#[^\]]*\])?(?P<name>[^|]+)\|(?P<title>[^|]*)')
IGNORED = re.compile(
    r'!|(?:link|skinparam|skin|hide|show|scale|title|caption|header|footer|legend|mainframe|note|page|'
    r'(?:left|right|center)\s+(?:header|footer)|floating|url|sprite|style|newpage|'
    r'left\s+to\s+right|top\s+to\s+bottom)\b', re.IGNORECASE)
CONDITION = r'\((?P<condition>.*?)\)'
IF = re.compile(rf'(?:\((?P<before>[^()]*)\)\s*)?(?P<what>if|else\s*if)\s*{CONDITION}'
                r'\s*(?:(?:is|equals?)\s*\((?P<is>.*?)\)\s*)?(?:then\s*(?:\((?P<then>.*?)\))?)?',
                re.IGNORECASE)
WHILE = re.compile(rf'while\s*{CONDITION}\s*(?:(?:is|equals?)\s*\((?P<is>.*)\))?', re.IGNORECASE)
REPEAT_WHILE = re.compile(rf'repeat\s*while\s*(?:{CONDITION})?\s*(?:(?:is|equals?)\s*\((?P<is>.*?)\))?'
                          r'\s*(?:not\s*\((?P<not>.*?)\))?\s*(?:->.*)?', re.IGNORECASE)
GROUP = re.compile(r'(?:partition|group|package|rectangle|card)\b\s*(?:#\S+\s+)?(?P<name>.*?)\s*'
                   r'(?:#\S+\s*)?\{?', re.IGNORECASE)
POINT = re.compile(r'(?:#[^:\s]*:)?\((\w)\)|(?:label|goto)\s+(\w+)')
Ends = list[tuple[Element, str]]  # from where the next node is reached, and with what guard


@dataclass
class Block:
    kind: str
    node: Optional[Element] = None                   # the decision, the fork, or where a loop goes back
    ends: Ends = field(default_factory=list)         # of the branches that are finished
    breaks: Ends = field(default_factory=list)       # of a loop
    has_else: bool = False
    backward: list[Element] = field(default_factory=list)
    decision: Optional[Element] = None               # of a while


def parse_activity(lines: list[tuple[int, str]]) -> Diagram:
    is_legacy = any(LEGACY.match(line) for _, line in lines)
    parser = _LegacyParser() if is_legacy else _Parser()
    diagram = parser.parse(lines)
    if not diagram.of('action', 'interaction use', 'interaction'):
        raise FactLabelError('it has no actions')
    uses = diagram.of('interaction use', 'interaction')
    if 2 * len(uses) >= len(diagram.of('action')) + len(uses):
        diagram.type = DiagramType.INTERACTION_OVERVIEW
    return diagram


class _Base:
    def __init__(self) -> None:
        self.diagram = Diagram(DiagramType.ACTIVITY, 'PlantUML')
        self.partitions: dict[tuple[Optional[Element], str], Element] = {}

    def _partition(self, name: str, parent: Optional[Element] = None) -> Element:
        if (parent, name) not in self.partitions:
            self.partitions[parent, name] = self.diagram.add('partition', clean(name), parent)
        return self.partitions[parent, name]

    def _action(self, text: str, notes: str, parent: Optional[Element]) -> Element:
        text = clean(text)
        stereotypes = {s.lower() for s in re.findall(r'<<\s*(\w+)\s*>>', f'{notes} {text}')}
        text = re.sub(r'<<.*?>>', '', text).strip()
        frame = re.match(r'(ref|sd)\s+', text)
        if frame or stereotypes & {'ref', 'sd'}:
            is_use = frame[1] == 'ref' if frame else 'ref' in stereotypes
            return self.diagram.add('interaction use' if is_use else 'interaction',
                                    re.sub(r'^(?:ref|sd)\s+', '', text), parent)
        kind = ('object node' if stereotypes & {'object', 'datastore', 'centralbuffer'}
                else 'action')
        return self.diagram.add(kind, text, parent)


class _Parser(_Base):
    def __init__(self) -> None:
        super().__init__()
        self.ends: Ends = []
        self.label = ''                   # of the next flow
        self.blocks: list[Block] = []
        self.lane: Optional[Element] = None
        self.lanes: dict[str, Element] = {}
        self.groups: list[Element] = []
        self.points: dict[str, Element] = {}  # connectors and labels

    def parse(self, lines: list[tuple[int, str]]) -> Diagram:
        text = ''  # of an action of several lines
        for number, line in lines:
            if text:
                line = f'{text}\\n{line}'
            text = ''
            if ACTION.fullmatch(line) or POINT.fullmatch(line):
                self._read(line, number)
            elif (re.match(r'(?:#[^:\s]*)?:|-(?:\[[^\]]*\])?-*>\s*\S', line)
                  and not line.endswith(';')):
                text = line
            else:
                self._read(line, number)
        if text or self.blocks:
            what = 'an action' if text else f'`{self.blocks[-1].kind}`'
            raise FactLabelError(f'{what} is not closed')
        return self.diagram

    def _inside(self) -> Optional[Element]:
        return self.groups[-1] if self.groups else self.lane

    def _reach(self, node: Element, ends: Optional[Ends] = None) -> Element:
        for source, guard in self.ends if ends is None else ends:
            label = self.label or guard
            is_guard = source.kind == 'decision' or label.startswith('[')
            self.diagram.link(Relation.FLOW, source, node, name='' if is_guard else label,
                              guard=label.strip('[]') if is_guard else '')
        self.label = ''
        return node

    def _place(self, kind: str, name: str = '') -> Element:
        node = self._reach(self.diagram.add(kind, clean(name), self._inside()))
        self.ends = [(node, '')]
        return node

    def _block(self, number: int, *kinds: str) -> Block:
        if not self.blocks or self.blocks[-1].kind not in kinds:
            raise FactLabelError(f"the line {number} is not inside {' or '.join(kinds)}")
        return self.blocks[-1]

    def _read(self, line: str, number: int) -> None:
        lower = line.lower().rstrip(';').strip()
        if match := ACTION.fullmatch(line):
            self._reach(node := self._action(match['text'], match['notes'], self._inside()))
            self.ends = [(node, '')]
        elif lower == 'start':
            self._place('initial')
        elif lower in ('stop', 'end'):
            self._place('final')
            self.ends = []
        elif lower in ('kill', 'detach'):
            self.ends = []
        elif match := LANE.fullmatch(line):
            name = match['name'].strip()
            if name not in self.lanes:
                self.lanes[name] = self._partition(match['title'].strip() or name)
            self.lane = self.lanes[name]
        elif re.match(r'-(?:\[[^\]]*\])?-*>', line):
            self.label = clean(re.sub(r'^-(?:\[[^\]]*\])?-*>', '', line).rstrip(';'))
        elif match := IF.fullmatch(line):
            self._if(match, number)
        elif match := re.fullmatch(r'else\s*(?:\((.*)\))?', line, re.IGNORECASE):
            block = self._block(number, 'if')
            block.ends += self.ends
            block.has_else = True
            assert block.node is not None
            self.ends = [(block.node, match[1] or 'else')]
        elif re.fullmatch(r'end\s*if', lower):
            block = self._block(number, 'if')
            if not block.has_else and block.node is not None:
                self.ends.append((block.node, 'else'))
            self._merge(block)
        elif match := re.fullmatch(r'switch\s*\((.*)\)', line, re.IGNORECASE):
            self.blocks.append(Block('switch', self._place('decision', match[1])))
            self.ends = []
        elif match := re.fullmatch(r'case\s*\((.*)\)', line, re.IGNORECASE):
            block = self._block(number, 'switch')
            block.ends += self.ends
            assert block.node is not None
            self.ends = [(block.node, match[1].strip())]
        elif re.fullmatch(r'end\s*switch', lower):
            self._merge(self._block(number, 'switch'))
        elif match := WHILE.fullmatch(line):
            merge = self._place('merge')
            decision = self._place('decision', match['condition'])
            self.blocks.append(Block('while', merge, decision=decision))
            self.ends = [(decision, match['is'] or match['condition'])]
        elif match := re.fullmatch(r'end\s*while\s*(?:\((.*)\))?', line, re.IGNORECASE):
            block = self._block(number, 'while')
            self._back(block)
            assert block.decision is not None
            self.ends = [(block.decision, match[1] or 'else'), *block.breaks]
            self.blocks.pop()
        elif match := REPEAT_WHILE.fullmatch(line):
            self._repeat_while(match, number)
        elif match := re.fullmatch(r'repeat\s*(:.*)?', line, re.IGNORECASE):
            self.blocks.append(Block('repeat', self._place('merge')))
            if match[1]:
                self._read(match[1], number)
        elif match := re.fullmatch(r'backward\s*(:.*)', line, re.IGNORECASE):
            block = self._block(number, 'while', 'repeat')
            if action := ACTION.fullmatch(match[1]):
                block.backward.append(self._action(action['text'], action['notes'],
                                                   self._inside()))
        elif lower == 'break':
            loop = next((b for b in reversed(self.blocks) if b.kind in ('while', 'repeat')), None)
            if loop is not None:
                loop.breaks += self.ends
            self.ends = []
        elif lower in ('fork', 'split'):
            self.blocks.append(Block(lower, self._place('fork')))
        elif re.fullmatch(r'(?:fork|split)\s+again', lower):
            block = self._block(number, 'fork', 'split')
            block.ends += self.ends
            assert block.node is not None
            self.ends = [(block.node, '')]
        elif match := re.fullmatch(r'end\s*(fork|split|merge)\s*(?:\{.*\})?', lower):
            self._merge(self._block(number, 'fork', 'split'),
                        'merge' if match[1] == 'merge' else 'join')
        elif match := POINT.fullmatch(line):
            self._point(match[1] or match[2], line.startswith('goto'))
        elif line == '}' or re.fullmatch(r'end\s*group', lower):
            if self.groups:
                self.groups.pop()
        elif IGNORED.match(line) or not lower:
            pass
        elif match := GROUP.fullmatch(line):
            self.groups.append(self._partition(match['name'], self._inside()))
        elif match := re.fullmatch(r'[-*]+\s+(.+)', line):  # a list of actions
            self._read(f':{match[1]};', number)
        else:
            raise FactLabelError(f'line {number} is not understood: {line}')

    def _if(self, match: re.Match, number: int) -> None:
        condition = match['condition']
        yes = match['then'] or match['is'] or condition
        if match['what'].lower() == 'if':
            decision = self._place('decision', condition)
            self.blocks.append(Block('if', decision))
        else:
            block = self._block(number, 'if')
            block.ends += self.ends
            assert block.node is not None
            self.ends = [(block.node, match['before'] or 'else')]
            decision = block.node = self._place('decision', condition)
        self.ends = [(decision, yes)]

    def _merge(self, block: Block, kind: str = 'merge') -> None:
        """What the branches that go on have after them."""
        self.blocks.pop()
        self.ends = block.ends + self.ends
        if len(self.ends) > 1 or kind == 'join' and self.ends:
            self._place(kind)

    def _back(self, block: Block) -> None:
        for action in block.backward:
            self._reach(action)
            self.ends = [(action, '')]
        assert block.node is not None
        self._reach(block.node)

    def _repeat_while(self, match: re.Match, number: int) -> None:
        block = self._block(number, 'repeat')
        after: Ends = []
        if self.ends:
            decision = self._place('decision', match['condition'] or '')
            self.ends = [(decision, match['is'] or match['condition'] or 'else')]
            self._back(block)
            after = [(decision, match['not'] or 'else')]
        self.blocks.pop()
        self.ends = after + block.breaks

    def _point(self, name: str, leaves: bool) -> None:
        if name not in self.points:
            self.points[name] = self.diagram.add('connector', name, self._inside())
        self._reach(self.points[name])
        self.ends = [] if leaves else [(self.points[name], '')]


class _LegacyParser(_Base):
    NODE = r'(?:\(\*(?:top)?\)|"[^"]*"|={2,3}\s*\w*\s*={2,3}|[\w.]+)'
    FLOW = re.compile(rf'(?P<a>{NODE})?\s*(?P<line>-+(?:\[#[^\]]*\]|left|right|up|down|le|ri|do|[lrud]|-)*>)'
                      rf'\s*(?:\[(?P<guard>[^\]]*)\])?\s*(?P<b>{NODE})?(?:\s+as\s+(?P<alias>\w+))?'
                      r'\s*(?:#\w+)?\s*(?P<if>if\s.*)?', re.IGNORECASE)
    IF = re.compile(r'if\s+(?:"(?P<text>[^"]*)"|\((?P<other>.*)\))?\s*(?:then)?', re.IGNORECASE)

    def __init__(self) -> None:
        super().__init__()
        self.nodes: dict[str, Element] = {}
        self.current: Optional[Element] = None
        self.guard = ''
        self.decisions: list[Element] = []
        self.groups: list[Element] = []

    def _get(self, text: str, is_source: bool, alias: Optional[str] = None) -> Element:
        text = text.strip()
        if text.startswith('(*'):
            text = 'initial' if is_source else 'final'
            kind = text
        else:
            kind = 'bar' if text.startswith('==') else 'action'
            text = clean(text.strip('= '))
        key = f'{kind} {text}'
        if (found := self.nodes.get(f'action {text}') or self.nodes.get(key)) is not None:
            return found
        parent = self.groups[-1] if self.groups else None
        node = (self._action(text, '', parent) if kind == 'action' else
                self.diagram.add(kind, text if kind == 'bar' else '', parent))
        self.nodes[key] = node
        if alias:
            self.nodes[f'action {alias}'] = node
        return node

    def parse(self, lines: list[tuple[int, str]]) -> Diagram:
        whole = ''  # a name may have several lines
        for number, line in lines:
            line, whole = f'{whole} {line}'.strip(), ''
            if line.count('"') % 2:
                whole = line
                continue
            line = re.sub(r'\s*<<[^>]*>>', '', line)
            if match := self.FLOW.fullmatch(line):
                self._add_flow(match, number)
            elif match := self.IF.fullmatch(line):
                self._decide(match)
            elif re.fullmatch(r'else', line, re.IGNORECASE) and self.decisions:
                self.current = self.decisions[-1]
            elif re.fullmatch(r'end\s*if', line, re.IGNORECASE) and self.decisions:
                self.decisions.pop()
            elif line == '}' and self.groups:
                self.groups.pop()
            elif match := re.fullmatch(rf'({self.NODE})(?:\s+as\s+(\w+))?', line):
                self.current = self._get(match[1], True, match[2])
            elif IGNORED.match(line):
                pass
            elif match := GROUP.fullmatch(line):
                self.groups.append(self._partition(match['name'],
                                                   self.groups[-1] if self.groups else None))
            else:
                raise FactLabelError(f'line {number} is not understood: {line}')
        for bar in self.diagram.of('bar'):  # a line that joins and forks
            leaving = sum(link.source is bar for link in self.diagram.relationships)
            bar.kind = 'fork' if leaving > 1 else 'join'
        return self.diagram

    def _add_flow(self, match: re.Match, number: int) -> None:
        source = self._get(match['a'], True) if match['a'] else self.current
        if source is None:
            raise FactLabelError(f'the arrow of the line {number} has no origin')
        self.current, self.guard = source, match['guard'] or ''
        if match['b'] and match['b'].lower() != 'if':
            target = self._get(match['b'], False, match['alias'])
            self.diagram.link(Relation.FLOW, source, target, guard=clean(self.guard))
            self.current, self.guard = target, ''
        if match['if'] and (decision := self.IF.fullmatch(match['if'])):
            self._decide(decision)

    def _decide(self, match: re.Match) -> None:
        decision = self.diagram.add('decision', clean(match['text'] or match['other']),
                                    self.groups[-1] if self.groups else None)
        if self.current is not None:
            self.diagram.link(Relation.FLOW, self.current, decision, guard=clean(self.guard))
        self.guard = ''
        self.current = decision
        self.decisions.append(decision)

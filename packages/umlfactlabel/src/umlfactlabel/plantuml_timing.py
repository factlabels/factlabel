"""Timing diagrams of PlantUML: https://plantuml.com/timing-diagram"""
import re
from datetime import date
from typing import Optional

from factlabel import FactLabelError

from .plantuml_text import NOTES, clean, unquote
from .uml_model import Diagram, DiagramType, Element, Relation

NAME = r'(?:"[^"]+"|[\w$.]+)'
LIFELINE = re.compile(
    rf'(?:compact\s+)?(?P<kind>robust|concise|binary|clock|analog|digital|rectangle)\s+(?P<name>"[^"]+"|[\w$.]+)'
    rf'(?:\s+between\s+\S+\s+and\s+\S+)?(?:\s+as\s+(?P<alias>\w+))?{NOTES}(?:\s+with\s+period\s+(?P<period>[\d.]+))?'
    r'(?:\s+(?:with|pulse|offset)\s+.*)?', re.I)
TIME = r'(?:[+-]?\d[\w:./]*|:\w+(?:[+-][\d.]+)?|\w+[+-][\d.]+|\w+\*\d+|\w+)'
AT = re.compile(rf'@(?P<time>{TIME})(?:\s+as\s+:(?P<name>\w+))?')
STATE = r'(?:"[^"]*"|\{[^}]*\}|[^\s:#{]+(?:\s*,\s*[^\s:#{]+)*)'
IS = re.compile(rf'(?P<who>{NAME}|[+-]?\d+)\s+is\s+(?P<state>{STATE})\s*(?:#\S+\s*)*(?::.*)?', re.I)
HAS = re.compile(rf'(?P<who>{NAME})\s+has\s+(?P<states>.+)', re.IGNORECASE)
POINT = rf'(?:(?P<{{0}}>{NAME}))?(?:@{TIME})?'
MESSAGE = re.compile(rf'{POINT.format("a")}\s*(?P<line>-(?:\[[^\]]*\])?-*(?:\[[^\]]*\])?-*>+)\s*'
                     rf'{POINT.format("b")}\s*(?::(?P<text>.*))?')
CONSTRAINT = re.compile(rf'(?:{NAME})?\s*(?:@{TIME})?\s*<-*(?:\[[^\]]*\])?-*>\s*(?:{NAME})?(?:@{TIME})?\s*'
                        r'(?::(?P<text>.*))?')
IGNORED = re.compile(
    r'!|(?:skinparam|skin|hide|show|scale|title|caption|header|footer|legend|mainframe|note|page|'
    r'(?:left|right|center)\s+(?:header|footer)|highlight|manual|use\s+date|mode|style)\b', re.I)


def parse_timing(lines: list[tuple[int, str]]) -> Diagram:
    return _Parser().parse(lines)


class _Parser:
    def __init__(self) -> None:
        self.diagram = Diagram(DiagramType.TIMING, 'PlantUML')
        self.lifelines: dict[str, Element] = {}
        self.aliases: dict[Element, dict[str, str]] = {}  # of the names of its states
        self.states: dict[tuple[Element, str], Element] = {}
        self.changes: dict[Element, list[tuple[float, int, Element]]] = {}
        self.names: dict[str, float] = {}
        self.times: list[float] = []
        self.periods: dict[str, float] = {}  # of the clocks

    def parse(self, lines: list[tuple[int, str]]) -> Diagram:
        now = 0.0
        focus: Optional[Element] = None  # `@A`: the next lines are times of that lifeline
        for number, line in lines:
            if match := LIFELINE.fullmatch(line):
                self._declare(match)
            elif (match := AT.fullmatch(line)) and match['time'] in self.lifelines:
                focus = self.lifelines[match['time']]
            elif match:
                focus = None
                now = self._time(match['time'], now, number)
                if match['name']:
                    self.names[match['name']] = now
            elif re.search(r'\sticks\s+num\s|\spixels\s+height', line, re.IGNORECASE):
                pass
            elif match := HAS.fullmatch(line):
                self._declare_states(self._get(match['who'], number), match['states'])
            elif match := IS.fullmatch(line):
                if focus is not None and re.match(r'[+-]?\d', match['who']):
                    now = self._time(match['who'], now, number)
                    self._change(focus, now, match['state'])
                else:
                    self._change(self._get(match['who'], number), now, match['state'])
            elif CONSTRAINT.fullmatch(line):
                self.diagram.add('time constraint',
                                 clean(CONSTRAINT.fullmatch(line)['text']))  # type: ignore
            elif match := MESSAGE.fullmatch(line):
                ends = [self._get(match[side], number) if match[side] else focus for side in 'ab']
                self.diagram.link(Relation.ASYNCHRONOUS, *ends, name=clean(match['text']))
            elif IGNORED.match(line) or re.fullmatch(r'anchor.*', line):
                pass
            else:
                raise FactLabelError(f'line {number} is not understood: {line}')
        for changes in self.changes.values():
            changes.sort(key=lambda change: change[:2])
            for (_, _, before), (_, _, after) in zip(changes, changes[1:]):
                if before is not after:
                    self.diagram.link(Relation.TRANSITION, before, after)
        if self.times:
            self.diagram.duration = max(self.times) - min(self.times)
        return self.diagram

    def _declare(self, match: re.Match) -> None:
        name = clean(match['name'])
        lifeline = self.diagram.add('clock' if match['kind'].lower() == 'clock' else 'lifeline',
                                    name)
        self.lifelines[match['alias'] or name] = lifeline
        self.aliases[lifeline] = {}
        if match['period']:
            self.periods[match['alias'] or name] = float(match['period'])

    def _get(self, name: str, number: int) -> Element:
        if unquote(name) not in self.lifelines:
            raise FactLabelError(f'the line {number} uses {name}, that is not declared')
        return self.lifelines[unquote(name)]

    def _declare_states(self, lifeline: Element, text: str) -> None:
        if match := re.fullmatch(r'"([^"]*)"\s+as\s+(\w+)', text.strip()):
            self.aliases[lifeline][match[2]] = clean(match[1])
            self._state(lifeline, match[1])
            return
        for name in text.split(','):
            self._state(lifeline, name)

    def _state(self, lifeline: Element, name: str) -> Element:
        name = clean(name)
        name = self.aliases[lifeline].get(name, name)
        if (lifeline, name) not in self.states:
            self.states[lifeline, name] = self.diagram.add('timeline state', name, lifeline)
        return self.states[lifeline, name]

    def _change(self, lifeline: Element, time: float, state: str) -> None:
        if state.startswith('{'):  # {-}, {hidden}...: without a state
            return
        changes = self.changes.setdefault(lifeline, [])
        changes.append((time, len(changes), self._state(lifeline, state)))

    def _time(self, text: str, now: float, number: int) -> float:
        if relative := re.fullmatch(r':?(\w*?)([+-]\d+(?:\.\d+)?)', text):
            time = (self.names.get(relative[1], now) if relative[1] else now) + float(relative[2])
        elif text.lstrip(':') in self.names:
            time = self.names[text.lstrip(':')]
        elif re.fullmatch(r'\d+(?:\.\d+)?', text):
            time = float(text)
        elif (ticks := re.fullmatch(r'(\w+)\*(\d+)', text)) and ticks[1] in self.periods:
            time = self.periods[ticks[1]] * int(ticks[2])
        elif day := re.fullmatch(r'(\d{4})/(\d\d?)/(\d\d?)', text):  # in days
            time = float(date(*map(int, day.groups())).toordinal())
        elif re.fullmatch(r'\d+(?::\d+){1,2}', text):  # hours, in seconds
            time = 0.0
            for part in text.split(':'):
                time = 60 * time + int(part)
        else:
            raise FactLabelError(f'the time of the line {number} is not understood: {text}')
        self.times.append(time)
        return time

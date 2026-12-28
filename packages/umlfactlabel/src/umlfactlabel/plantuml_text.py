"""What is common to all the diagrams of PlantUML."""
import re
from typing import Iterator, Optional

from factlabel import FactLabelError

QUOTED = r'"[^"]+"'
# net.shop.Order, shop::Order, "Order item"
NAME = rf'(?:{QUOTED}|\.?[\w$@]+(?:(?:\.|::|\\|/)(?:[\w$@]+|{QUOTED}))*)'
GENERIC = r'(?:<(?!<)(?:[^<>]|<(?:[^<>]|<[^<>]*>)*>)*>)?'
NOTES = r'(?P<notes>(?:\s*(?:<<.*?>>|\[\[.*?\]\]|\$\w+|#[^\s{]+(?:\s*;[^\s{]+)*|\#\#\[\w+\]\w*))*)'
# What goes on for several lines, until another one ends it.
BLOCKS = (
    (re.compile(r'(?:floating\s+)?note\b(?!.*(?<!:):(?!:))(?!\s+"[^"]*"\s+as\b)', re.I), r'end\s*note'),
    (re.compile(r'(?:(?:left|right|center|top|bottom)\s+)*(?P<what>title|legend|header|footer)'
                r'(?:\s+(?:left|right|center|top|bottom))*$', re.I), r'end\s*{what}'),
    (re.compile(r'<style>', re.I), r'</style>'),
    (re.compile(r'(?:json|yaml)\s.*\{$', re.I), None),
    (re.compile(r'(?:skinparam|sprite|!(?:unquoted\s+|final\s+)*(?:procedure|function))\b.*(?<!\})$',
                re.I), None),
)


def statements(text: str) -> Iterator[tuple[int, str]]:
    """The lines with something of the only diagram, without comments, notes nor styles."""
    text = re.sub(r"/'.*?'/", lambda m: '\n' * m[0].count('\n'), text, flags=re.DOTALL)
    lines: list[tuple[int, str]] = []
    for i, line in enumerate(text.splitlines()):
        line = line.strip()
        if lines and lines[-1][1].endswith('\\'):  # it goes on in this one
            lines[-1] = (lines[-1][0], f'{lines[-1][1][:-1]} {line}')
        elif line == '{' and lines:
            lines[-1] = (lines[-1][0], lines[-1][1] + ' {')
        elif line:
            lines.append((i + 1, line))
    starts = [i for i, (_, line) in enumerate(lines) if line.lower().startswith('@start')]
    if len(starts) > 1:
        raise FactLabelError(f'it has {len(starts)} diagrams: put each one in its own file')
    if starts:
        first = lines[starts[0]][1].lower()
        if not first.startswith('@startuml'):
            raise FactLabelError(f'it is not a UML diagram, but {first}')
        lines = lines[starts[0] + 1:]
    end: Optional[str] = None  # what ends the block that is being skipped
    depth = 0
    for number, line in lines:
        if line.lower().startswith('@enduml'):
            return
        if line.startswith("'"):
            continue
        if end is not None:
            if re.match(end, line, re.IGNORECASE):
                end = None
            continue
        if depth:  # a block between braces
            depth += line.count('{') - line.count('}')
            continue
        for block, closing in BLOCKS:
            if match := block.match(line):
                if closing is not None:
                    end = closing.format(**match.groupdict())
                else:
                    depth = max(0, line.count('{') - line.count('}'))
                break
        else:
            yield number, line


def unquote(name: str) -> str:
    return name.strip('"')


def clean(text: Optional[str]) -> str:
    """A text without the marks of the format nor the changes of line."""
    text = re.sub(r'\\[nlr]|<br\s*/?>', ' ', text or '')
    text = re.sub(r'</?(?:b|i|u|s|w|size|color|font|back)\b[^>]*>|\*\*|//(?=\S)|""', '', text)
    return ' '.join(text.strip().strip('"').split())

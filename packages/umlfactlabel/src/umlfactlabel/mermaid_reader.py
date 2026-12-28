"""The diagrams of Mermaid that are of UML: https://mermaid.js.org"""
import re

from factlabel import FactLabelError

from .mermaid_classes import parse_classes
from .profiles import as_profile
from .sequence_text import parse_mermaid_sequence
from .state_text import parse_states
from .uml_model import ClassDiagram, Diagram


def read_mermaid(path: str) -> ClassDiagram | Diagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_mermaid(file.read())


def parse_mermaid(text: str) -> ClassDiagram | Diagram:
    lines = _lines(text)
    if not lines:
        raise FactLabelError('it is empty')
    kind = lines[0][1].split()[0]
    if kind in ('classDiagram', 'classDiagram-v2'):
        return as_profile(parse_classes(lines[1:]))
    lines = _without_notes(lines[1:])
    if kind in ('stateDiagram', 'stateDiagram-v2'):
        return parse_states(lines, 'Mermaid')
    if kind == 'sequenceDiagram':
        return parse_mermaid_sequence(lines)
    raise FactLabelError(f'it is not a UML diagram, but {kind!r}. In Mermaid, those of UML are '
                         'classDiagram, sequenceDiagram and stateDiagram')


def _lines(text: str) -> list[tuple[int, str]]:
    """The lines with something, without the configuration at the beginning and the comments."""
    text = re.sub(r'%%\{.*?\}%%', lambda m: '\n' * m[0].count('\n'), text, flags=re.DOTALL)
    lines = [(i + 1, line.strip()) for i, line in enumerate(text.split('\n'))]
    lines = [(i, line) for i, line in lines if line and not line.startswith('%%')]
    if lines and lines[0][1] == '---':
        end = next((i for i, (_, line) in enumerate(lines) if i and line == '---'), 0)
        lines = lines[end + 1:]
    lines = [(i, re.sub(r'\s%%.*', '', line)) for i, line in lines]
    return [(i, line.rstrip(';').strip() if line != ';' else '') for i, line in lines]


def _without_notes(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Nor the descriptions of several lines."""
    result = []
    end = ''
    for number, line in lines:
        if end:
            end = '' if re.search(end, line, re.IGNORECASE) else end
        elif re.match(r'note\b[^:]*$', line, re.IGNORECASE):
            end = r'^end\s*note'
        elif re.match(r'accDescr\s*\{', line):
            end = '' if '}' in line else r'\}'
        else:
            result.append((number, line))
    return result

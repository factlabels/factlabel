"""Class diagrams of Mermaid: https://mermaid.js.org/syntax/classDiagram.html"""
import re
from typing import Optional

from factlabel import FactLabelError

from .text_diagram import TextDiagram
from .uml_model import ClassDiagram, Classifier

# A name, maybe between quotes, and its generic parameters: `Order item`, Map~String, List~int~~
NAME = r'(?:`[^`]+`|\w+(?:[.-]\w+)*)(?:~(?:[^~"]|~[^~"]*~)*?~+)?'
STYLE = r'(?::::[\w-]+(?:\s*,\s*[\w-]+)*)?'
RELATION = re.compile(
    rf'(?P<a>{NAME}){STYLE}\s*(?:"(?P<many_a>[^"]*)")?\s*'
    r'(?P<left><\||<|\*|o(?=[-.])|\(\))?(?P<line>--|\.\.)(?P<right>\|>|>|\*|o(?=[\s"`])|\(\))?'
    rf'\s*(?:"(?P<many_b>[^"]*)")?\s*(?P<b>{NAME}){STYLE}\s*(?::.*)?')
CLASS = re.compile(
    rf'class\s+(?P<name>{NAME})\s*(?:\[.*?\])?\s*{STYLE}\s*'
    r'(?P<notes>(?:<<.*?>>\s*)*)(?P<body>\{.*)?')
NAMESPACE = re.compile(rf'namespace\s+(?P<name>{NAME})\s*(?:\[.*?\])?\s*\{{\s*(?P<end>\}})?')
ANNOTATION = re.compile(rf'<<\s*(?P<text>.*?)\s*>>\s*(?P<name>{NAME})?')
MEMBER = re.compile(rf'(?P<name>{NAME})\s*:(?!::)\s*(?P<member>.*)')
IGNORED = re.compile(r'(?:direction|note|click|link|callback|style|classDef|cssClass|title|accTitle'
                     r'|accDescr|hide|layout|icon|scale)\b')


def read_mermaid(path: str) -> ClassDiagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_mermaid(file.read())


def parse_mermaid(text: str) -> ClassDiagram:
    return _Parser().parse(text)


class _Parser(TextDiagram):
    def __init__(self) -> None:
        super().__init__('Mermaid')
        self.classifiers: dict[str, Classifier] = {}
        self.package: tuple[str, ...] = ()

    def parse(self, text: str) -> ClassDiagram:
        started = False
        current: Optional[Classifier] = None  # the one whose body is being read
        skipping = False                      # a description of several lines
        for number, line in _lines(text):
            if not started:
                if not re.match(r'classDiagram(-v2)?\b', line):
                    raise FactLabelError(f'it is not a class diagram, but {line.split()[0]!r}')
                started = True
            elif skipping:
                skipping = '}' not in line
            elif current is not None:
                current = self._read_body(current, line)
            elif re.match(r'accDescr\s*\{', line):
                skipping = '}' not in line
            elif line == '}' and self.package:
                self.package = self.package[:-1]
            elif match := NAMESPACE.fullmatch(line):
                self._enter(_clean(match['name']), bool(match['end']))
            elif match := RELATION.fullmatch(line):
                self._add_relation(match)
            elif match := CLASS.fullmatch(line):
                current = self._get(match['name'])
                self.annotate(current, match['notes'])
                current = self._read_body(current, match['body'][1:]) if match['body'] else None
            elif (match := ANNOTATION.fullmatch(line)) and match['name']:
                self.annotate(self._get(match['name']), line)
            elif IGNORED.match(line) and not MEMBER.fullmatch(line):
                pass
            elif match := MEMBER.fullmatch(line):
                self._add_member(self._get(match['name']), match['member'])
            elif re.fullmatch(NAME + STYLE, line):
                self._get(line.partition(':::')[0])
            else:
                raise FactLabelError(f'line {number} is not understood: {line}')
        if not started:
            raise FactLabelError('it is empty')
        return self.finish(self.classifiers)

    def _enter(self, name: str, is_empty: bool) -> None:
        package = (*self.package, name)
        self.add_package(package)
        if not is_empty:
            self.package = package

    def _get(self, name: str) -> Classifier:
        name = _clean(name)
        if name not in self.classifiers:
            self.classifiers[name] = Classifier(name, package=self.package)
            self.diagram.classifiers.append(self.classifiers[name])
        elif self.package and not self.classifiers[name].package:
            self.classifiers[name].package = self.package  # it was only in a relation before
        return self.classifiers[name]

    def _read_body(self, classifier: Classifier, line: str) -> Optional[Classifier]:
        """The classifier while its body goes on."""
        body, closed, _ = line.rpartition('}') if line.endswith('}') else (line, '', '')
        for member in body.split(';'):
            self._add_member(classifier, member.strip())
        return None if closed else classifier

    def _add_member(self, classifier: Classifier, text: str) -> None:
        if text.startswith('<<'):
            self.annotate(classifier, text)
            return
        operation = re.fullmatch(r'.*?\(.*\)([^)]*)', text)
        marks = operation[1] if operation else text[-1:]
        self.add_member(classifier, text.rstrip('$*'), '$' in marks, '*' in marks)

    def _add_relation(self, match: re.Match) -> None:
        a, b = self._get(match['a']), self._get(match['b'])
        self.relate(a, b, match['left'] or '', match['right'] or '', match['line'] == '..',
                    match['many_a'], match['many_b'])


def _lines(text: str) -> list[tuple[int, str]]:
    """The lines with something, without the configuration at the beginning and the comments."""
    text = re.sub(r'%%\{.*?\}%%', lambda m: '\n' * m[0].count('\n'), text, flags=re.DOTALL)
    lines = [(i + 1, line.strip()) for i, line in enumerate(text.split('\n'))]
    lines = [(i, line) for i, line in lines if line and not line.startswith('%%')]
    if lines and lines[0][1] == '---':
        end = next((i for i, (_, line) in enumerate(lines) if i and line == '---'), 0)
        lines = lines[end + 1:]
    return [(i, line.rstrip(';').strip() if line != ';' else '') for i, line in lines]


def _clean(name: str) -> str:
    """Without the quotes nor the generic parameters."""
    return name.strip('`') if name.startswith('`') else name.partition('~')[0]

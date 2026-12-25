"""Class diagrams of Mermaid: https://mermaid.js.org/syntax/classDiagram.html"""
import re
from typing import Optional

from factlabel import FactLabelError

from .uml_model import (Attribute, ClassDiagram, Classifier, End, Kind, Operation, Relation,
                        Relationship)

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
VISIBILITY = {'+': 'public', '-': 'private', '#': 'protected', '~': 'package'}
ANNOTATIONS = {'interface': Kind.INTERFACE, 'enumeration': Kind.ENUMERATION,
               'enum': Kind.ENUMERATION, 'datatype': Kind.DATA_TYPE, 'primitive': Kind.DATA_TYPE}


def read_mermaid(path: str) -> ClassDiagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_mermaid(file.read())


def parse_mermaid(text: str) -> ClassDiagram:
    return _Parser().parse(text)


class _Parser:
    def __init__(self) -> None:
        self.diagram = ClassDiagram('Mermaid')
        self.classifiers: dict[str, Classifier] = {}
        self.types: list[tuple[Attribute, str]] = []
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
                self._annotate(current, match['notes'])
                current = self._read_body(current, match['body'][1:]) if match['body'] else None
            elif (match := ANNOTATION.fullmatch(line)) and match['name']:
                self._annotate(self._get(match['name']), line)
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
        self._resolve()
        return self.diagram

    def _enter(self, name: str, is_empty: bool) -> None:
        package = (*self.package, name)
        if package not in self.diagram.packages:
            self.diagram.packages.append(package)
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

    def _annotate(self, classifier: Classifier, text: str) -> None:
        for annotation in re.findall(r'<<\s*(.*?)\s*>>', text):
            annotation = annotation.lower().replace(' ', '')
            classifier.kind = ANNOTATIONS.get(annotation, classifier.kind)
            classifier.abstract |= annotation == 'abstract'

    def _add_member(self, classifier: Classifier, text: str) -> None:
        if text.startswith('<<'):
            self._annotate(classifier, text)
            return
        visibility = VISIBILITY.get(text[:1])
        text = text[1:].strip() if visibility else text
        if not text:
            return
        if operation := re.fullmatch(r'(.*?)\((.*)\)([^)]*)', text):
            before, parameters, after = operation.groups()
            member = Operation(before.split()[-1] if before.split() else '', visibility,
                               '$' in after, [], _count(parameters), '*' in after)
            classifier.operations.append(member)
        else:
            static = text.endswith('$')
            text = text.rstrip('$*').split('=')[0].strip()
            named = text.partition(':')[0].split() if ':' in text else text.split()
            member = Attribute(named[-1] if named else '', visibility, static)
            classifier.attributes.append(member)
        self.types.append((member, text.replace(member.name, ' ', 1) if member.name else text))

    def _add_relation(self, match: re.Match) -> None:
        a, b = self._get(match['a']), self._get(match['b'])
        left, right = match['left'] or '', match['right'] or ''
        ends = [_end(a, match['many_a']), _end(b, match['many_b'])]
        # The first end is the parent, the whole or the supplier.
        dashed = match['line'] == '..'
        if '<|' in left or '|>' in right:
            kind = Relation.REALIZATION if dashed else Relation.GENERALIZATION
            source, target = (b, a) if '<|' in left else (a, b)
        elif '()' in (left, right):  # a lollipop: the interface is on that side
            kind = Relation.REALIZATION
            source, target = (b, a) if left == '()' else (a, b)
            target.kind = Kind.INTERFACE
        elif '*' in (left, right) or 'o' in (left, right):
            mark = '*' if '*' in (left, right) else 'o'
            kind = Relation.COMPOSITION if mark == '*' else Relation.AGGREGATION
            whole = 0 if left == mark else 1
            source, target = (a, b) if whole == 0 else (b, a)
            given = match['many_b' if whole else 'many_a'] is not None
            ends[whole].is_whole = mark == '*' and given
        else:
            kind = Relation.DEPENDENCY if dashed else Relation.ASSOCIATION
            source, target = (b, a) if left == '<' and right != '>' else (a, b)
        self.diagram.relationships.append(
            Relationship(kind, source, target, ends if kind.is_association else []))

    def _resolve(self) -> None:
        """The classes that the members use, once all of them are known."""
        for member, text in self.types:
            names = dict.fromkeys(re.findall(r'\w+', text))
            member.types = [self.classifiers[n] for n in names if n in self.classifiers]
        for classifier in self.classifiers.values():
            if classifier.kind is Kind.ENUMERATION:
                classifier.attributes = []  # they are its literals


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


def _count(parameters: str) -> int:
    """The parameters are separated by the commas that are not in a type: Map~String, int~"""
    outside = re.sub(r'~.*~|<.*>|\(.*\)', '', parameters)
    return outside.count(',') + 1 if parameters.strip() else 0


def _end(classifier: Classifier, text: Optional[str]) -> End:
    """A multiplicity that is not given, or that is not a number, may be anything."""
    lower, separator, upper = (text or '').replace(' ', '').partition('..')
    if not separator:
        upper = lower
    return End(classifier, int(lower) if lower.isdecimal() else 0,
               int(upper) if upper.isdecimal() else None)

"""Class diagrams of PlantUML: https://plantuml.com/class-diagram"""
import re
from typing import Iterator, Optional

from factlabel import FactLabelError

from .text_diagram import TextDiagram
from .uml_model import ClassDiagram, Classifier, Kind

QUOTED = r'"[^"]+"'
# net.shop.Order, shop::Order, "Order item"
NAME = rf'(?:{QUOTED}|\.?[\w$@]+(?:(?:\.|::|\\|/)(?:[\w$@]+|{QUOTED}))*)'
GENERIC = r'(?:<(?!<)(?:[^<>]|<(?:[^<>]|<[^<>]*>)*>)*>)?'
NOTES = r'(?P<notes>(?:\s*(?:<<.*?>>|\[\[.*?\]\]|\$\w+|#[^\s{]+(?:\s*;[^\s{]+)*|\#\#\[\w+\]\w*))*)'
KINDS = {
    'class': Kind.CLASS, 'abstract': Kind.CLASS, 'abstract class': Kind.CLASS,
    'entity': Kind.CLASS, 'struct': Kind.CLASS, 'record': Kind.CLASS, 'dataclass': Kind.CLASS,
    'exception': Kind.CLASS, 'metaclass': Kind.CLASS, 'stereotype': Kind.CLASS,
    'interface': Kind.INTERFACE, 'protocol': Kind.INTERFACE, 'annotation': Kind.INTERFACE,
    'enum': Kind.ENUMERATION,
}
KIND = '|'.join(sorted((k.replace(' ', r'\s+') for k in KINDS), key=len, reverse=True))
CLASS = re.compile(
    rf'[-+#~]?\s*(?:static\s+|final\s+)*(?P<kind>{KIND})\s+(?P<name>{NAME}(?:-[\w$@]+)*)\s*{GENERIC}'
    rf'(?:\s+as\s+(?P<alias>{NAME})\s*{GENERIC})?{NOTES}'
    rf'(?:\s*\bextends\s+(?P<extends>.+?))?(?:\s*\bimplements\s+(?P<implements>.+?))?'
    rf'(?:\s*(?:\[\[.*?\]\]|#[^\s{{]+))*\s*(?P<body>\{{.*)?', re.IGNORECASE)
# A note, a circle or a diamond are not classifiers: only something to draw arrows to.
NOTE_NAME = re.compile(r'^\s*(?:floating\s+)?note\b.*\bas\s+(\w+)\s*(?:#\S+)?$', re.I | re.M)
SYMBOL = re.compile(rf'(?:circle|diamond|\(\)|<>)\s+(?P<name>{NAME}|\S+)'
                    rf'(?:\s+as\s+(?P<alias>{NAME}))?{NOTES}', re.IGNORECASE)
PACKAGE = re.compile(
    rf'(?P<kind>package|namespace|rectangle|folder|frame|node|cloud|database|card|component|'
    rf'together|storage|file|agent|artifact|stack)\b\s*(?P<name>{NAME})?'
    rf'(?:\s+as\s+(?P<alias>{NAME}))?.*?\{{\s*(?P<end>\}})?', re.IGNORECASE)
# The marks of the ends. Those of the entity-relationship diagrams are multiplicities.
LEFT = r'<\|\|?|\^|<<|<|\*|\(\)|\(0|0|o(?=[-.=\[])|\+|#|x(?=[-.=\[])|@|\}\||\}o|\|\||\|o|\}'
RIGHT = r'\|\|?>|\^|>>|>|\*|\(\)|\)|0\)|0|o(?![\w.])|\+|#|x(?![\w.])|@|\|\{|o\{|\|\||o\||\{'
MARKS = {'<||': '<|', '^': '<|', '<<': '<', '0': '()', '(0': '()', ')': '()', '0)': '()',
         '||>': '|>', '>>': '>'}
MULTIPLICITIES = {'}|': '1..*', '|{': '1..*', '}o': '0..*', 'o{': '0..*', '||': '1', '|o': '0..1',
                  'o|': '0..1'}
LINE = (r'[-.=]+(?:\[[^\]]*\])?(?:(?:left|right|up|down|le|ri|do|[lrud])(?=[-.=\[]))?(?:\[[^\]]*\])?'
        r'[-.=]*')
END = rf'(?:{NAME}|\(\s*{NAME}\s*,\s*{NAME}\s*\))'
QUALIFIER = r'(?:\s*\[[^\]]*\])?'
RELATION = re.compile(
    rf'(?P<a>{END}){QUALIFIER}\s*(?:"(?P<many_a>[^"]*)")?\s*(?P<left>{LEFT})?(?P<line>{LINE})'
    rf'(?P<right>{RIGHT})?\s*(?:"(?P<many_b>[^"]*)")?{QUALIFIER}\s*(?P<b>{END})\s*{GENERIC}'
    rf'{NOTES}\s*(?::.*)?')
# The arrows that only the class diagrams have, and not those of the sequences.
CLASS_MARKS = {'<|', '|>', '*', 'o', '()'}
MEMBER = re.compile(rf'(?P<name>{NAME})\s*:(?!:)\s*(?P<member>.+)')
HERITAGE = re.compile(rf'(?P<name>{NAME})\s+(?P<how>extends|implements)\s+(?P<others>.+)',
                      re.IGNORECASE)
SEPARATOR = re.compile(r'set\s+(?:namespace)?separator\s+(?P<text>\S+)', re.IGNORECASE)
IGNORED = re.compile(
    r'!|<style>|(?:skinparam|skin|hide|show|remove|restore|scale|page|newpage|title|caption|header|footer|'
    r'legend|mainframe|(?:left|right|center)\s+(?:header|footer|legend)|allow_?mixing|url|sprite|'
    r'left\s+to\s+right|top\s+to\s+bottom|note|floating\s+note|autonumber|style)\b',
    re.IGNORECASE)
# What only other diagrams have.
OTHERS = re.compile(
    r'(?:participant|actor|boundary|control|queue|activate|deactivate|usecase|state|start|stop|'
    r'partition|fork|robust|concise|object|map|json|salt|alt|loop|swimlane)\b|\[\*\]|:.*[;|<>/\]}]$',
    re.IGNORECASE)
# What goes on for several lines, until another one ends it.
BLOCKS = (
    (re.compile(r'(?:floating\s+)?note\b(?!.*(?<!:):(?!:))(?!\s+"[^"]*"\s+as\b)', re.I), r'end\s*note'),
    (re.compile(r'(?:(?:left|right|center|top|bottom)\s+)*(?P<what>title|legend|header|footer)'
                r'(?:\s+(?:left|right|center|top|bottom))*$', re.I), r'end\s*{what}'),
    (re.compile(r'<style>', re.I), r'</style>'),
    (re.compile(r'(?:skinparam|sprite|!(?:unquoted\s+|final\s+)*(?:procedure|function))\b.*(?<!\})$',
                re.I), None),
)


def read_plantuml(path: str) -> ClassDiagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_plantuml(file.read())


def parse_plantuml(text: str) -> ClassDiagram:
    return _Parser().parse(text)


class _Parser(TextDiagram):
    def __init__(self) -> None:
        super().__init__('PlantUML')
        self.classifiers: dict[tuple[str, ...], Classifier] = {}  # by its package and name
        self.aliases: dict[str, Classifier] = {}
        self.symbols: set[str] = set()       # and packages: what is not a classifier
        self.declared: set[Classifier] = set()
        self.containers: list[tuple[str, ...]] = [()]  # the open packages
        self.separator = '.'
        self.is_class_diagram = False

    def parse(self, text: str) -> ClassDiagram:
        self.symbols.update(NOTE_NAME.findall(text))
        current: Optional[Classifier] = None  # the one whose body is being read
        for number, line in _statements(text):
            if current is not None:
                current = self._read_body(current, line)
                continue
            line = line.rstrip(';').rstrip()
            if not line:
                pass
            elif line == '}' and len(self.containers) > 1:
                self.containers.pop()
            elif match := CLASS.fullmatch(line):
                current = self._declare(match)
            elif match := SYMBOL.fullmatch(line):
                self.symbols.update(_unquote(n) for n in (match['name'], match['alias']) if n)
            elif match := PACKAGE.fullmatch(line):
                self._enter(match)
            elif match := SEPARATOR.fullmatch(line):
                self.separator = '' if match['text'].lower() == 'none' else match['text']
            elif match := RELATION.fullmatch(line):
                self._add_relation(match)
            elif match := HERITAGE.fullmatch(line):
                self._inherit(self._get(match['name']), match['how'].lower(), match['others'])
            elif IGNORED.match(line):
                pass
            elif match := MEMBER.fullmatch(line):
                self.is_class_diagram = True
                self._add_member(self._get(match['name']), match['member'])
            elif OTHERS.match(line):
                raise FactLabelError(f'it is not a class diagram: line {number} is {line}')
            elif not re.fullmatch(NAME, line):
                raise FactLabelError(f'line {number} is not understood: {line}')
        if self.classifiers and not self.is_class_diagram:
            raise FactLabelError('it seems a sequence diagram: it does not declare any class, and '
                                 'its arrows are not of a class diagram')
        simple = {names[-1]: classifier for names, classifier in self.classifiers.items()}
        return self.finish({**simple, **self.aliases})

    def add_package(self, package: tuple[str, ...]) -> None:
        super().add_package(package)
        self.symbols.add((self.separator or '.').join(package))

    # -- names -----------------------------------------------------------------------------------

    def _split(self, name: str) -> tuple[str, ...]:
        """The packages and the name of net.shop.Order"""
        if name.startswith('"') or not self.separator:
            return (_unquote(name),)
        return tuple(_unquote(part) for part in name.split(self.separator) if part)

    def _find(self, name: str) -> Optional[Classifier]:
        if _unquote(name) in self.aliases:
            return self.aliases[_unquote(name)]
        names, package = self._split(name), self.containers[-1]
        for i in range(len(package), -1, -1):  # from the inside to the outside
            if (*package[:i], *names) in self.classifiers:
                return self.classifiers[(*package[:i], *names)]
        same = [c for path, c in self.classifiers.items() if path[-len(names):] == names]
        return same[0] if len(same) == 1 else None

    def _create(self, name: str) -> Classifier:
        names = self._split(name)
        path = names if name.startswith('.') else (*self.containers[-1], *names)
        for i in range(1, len(path)):
            self.add_package(path[:i])
        self.classifiers[path] = Classifier(path[-1], package=path[:-1])
        self.diagram.classifiers.append(self.classifiers[path])
        return self.classifiers[path]

    def _get(self, name: str) -> Classifier:
        """That of a relationship, which may be anywhere."""
        found = self._find(name)
        if found is None and '::' in name and self.separator != '::':
            name = name.partition('::')[0]  # Order::total, a member
            found = self._find(name)
        return found or self._create(name)

    def _declare(self, match: re.Match) -> Optional[Classifier]:
        self.is_class_diagram = True
        name, alias = match['name'], match['alias']
        if alias and alias.startswith('"'):  # class Order as "An order"
            name, alias = alias, name
        path = (*self.containers[-1], *self._split(name))
        classifier = self.classifiers.get(path) or self.aliases.get(_unquote(alias or name))
        if classifier is None:
            classifier = self._find(alias or name)
            if classifier is None or classifier in self.declared:
                classifier = self._create(name)
            else:  # it was only in a relationship before: now its package is known
                self._move(classifier, path)
        self.declared.add(classifier)
        if alias:
            self.aliases[_unquote(alias)] = classifier
        kind = re.sub(r'\s+', ' ', match['kind'].lower())
        classifier.kind = KINDS[kind]
        classifier.abstract |= kind.startswith('abstract')
        self.annotate(classifier, match['notes'])
        for how in ('extends', 'implements'):
            if match[how]:
                self._inherit(classifier, how, match[how])
        return self._read_body(classifier, match['body'][1:].strip()) if match['body'] else None

    def _move(self, classifier: Classifier, path: tuple[str, ...]) -> None:
        self.classifiers = {p: c for p, c in self.classifiers.items() if c is not classifier}
        classifier.name, classifier.package = path[-1], path[:-1]
        self.classifiers[path] = classifier
        for i in range(1, len(path)):
            self.add_package(path[:i])

    def _enter(self, match: re.Match) -> None:
        package = self.containers[-1]
        if match['name'] and match['kind'].lower() != 'together':
            for name in self._split(match['name']):
                package = (*package, name)
                self.add_package(package)
            self.symbols.update(_unquote(n) for n in (match['name'], match['alias']) if n)
        if not match['end']:
            self.containers.append(package)

    # -- members ---------------------------------------------------------------------------------

    def _read_body(self, classifier: Classifier, line: str) -> Optional[Classifier]:
        """The classifier while its body goes on."""
        body, closed, _ = (line, '', '')
        if line.endswith('}') and line.count('}') > line.count('{'):
            body, closed, _ = line.rpartition('}')
        self._add_member(classifier, body.strip())
        return None if closed else classifier

    def _add_member(self, classifier: Classifier, text: str) -> None:
        if re.match(r'--|\.\.|==|__', text):  # a line that separates the members
            return
        modifiers = {m.lower() for m in re.findall(r'\{\s*(\w+)\s*\}', text)}
        text = re.sub(r'\{[^}]*\}|<<.*?>>|\[\[.*?\]\]', '', text).strip().lstrip('\\')
        # The modifiers may also go after the visibility.
        text = re.sub(r'^([-+#~])\s+', r'\1', text).rstrip(';')
        if 'field' in modifiers:
            text = text.replace('(', ' ').replace(')', ' ')
        elif 'method' in modifiers and '(' not in text:
            text += '()'
        words = text.lstrip('-+#~').split()
        self.add_member(classifier, text, bool(modifiers & {'static', 'classifier'})
                        or 'static' in words, 'abstract' in modifiers or 'abstract' in words)

    # -- relationships ---------------------------------------------------------------------------

    def _inherit(self, classifier: Classifier, how: str, others: str) -> None:
        self.is_class_diagram = True
        for name in re.split(r'\s*,\s*', re.sub(r'<.*>', '', others).strip()):
            if not re.fullmatch(NAME, name):
                raise FactLabelError(f'the name {name!r} is not understood')
            other = self._get(name)
            if other not in self.declared and (
                    how == 'implements' or classifier.kind is Kind.INTERFACE):
                other.kind = Kind.INTERFACE
            self.relate(classifier, other, '', '|>', how == 'implements', None, None)

    def _add_relation(self, match: re.Match) -> None:
        left, right = match['left'] or '', match['right'] or ''
        many_a = match['many_a'] or MULTIPLICITIES.get(left)
        many_b = match['many_b'] or MULTIPLICITIES.get(right)
        marks = [MARKS.get(mark, mark) for mark in (left, right)]
        self.is_class_diagram |= bool(
            CLASS_MARKS & {*marks} or not left and not right or many_a or many_b
            or re.search(r'[a-z]', re.sub(r'\[.*?\]', '', match['line'])))
        if match['a'].startswith('(') and match['b'].startswith('('):
            return  # nothing in UML
        for one, other in ((match['a'], match['b']), (match['b'], match['a'])):
            if one.startswith('('):  # (A, B) .. C: C is the class of an association
                self.is_class_diagram = True
                for name in one[1:-1].split(','):
                    self._get(name.strip())
                self._get(other).is_association = True
                return
        ends = [_unquote(match['a']), _unquote(match['b'])]
        symbols = [end in self.symbols and self._find(end) is None for end in ends]
        classifiers = [None if is_symbol else self._get(match[side])
                       for side, is_symbol in zip('ab', symbols)]
        if any(symbols) or 'hidden' in match['line']:
            return
        a, b = classifiers
        assert a is not None and b is not None
        if '+' in marks:  # a class inside another one
            inner, outer = (b, a) if marks[0] == '+' else (a, b)
            inner.package = (*outer.package, outer.name)
            return
        known = {'<|', '|>', '<', '>', '*', 'o', '()'}
        left, right = (mark if mark in known else '' for mark in marks)
        self.relate(a, b, left, right, '.' in re.sub(r'\[.*?\]', '', match['line']),
                    many_a, many_b)


def _statements(text: str) -> Iterator[tuple[int, str]]:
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
            raise FactLabelError(f'it is not a class diagram, but {first}')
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


def _unquote(name: str) -> str:
    return name.strip('"')

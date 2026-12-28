"""The diagrams of PlantUML. The language does not say of which type each one is: it is known by
what it has. A comment may also say it, `' uml: communication diagram`, for the few cases in which
the same text could be of several types."""
import re
from typing import Callable, Optional

from factlabel import FactLabelError

from .plantuml_activity import parse_activity
from .plantuml_classes import CLASS, OnlyArrows
from .plantuml_classes import parse_classes
from .plantuml_structure import NUMBER, parse_structure
from .plantuml_text import statements
from .plantuml_timing import parse_timing
from .profiles import as_profile
from .sequence_text import parse_plantuml_sequence
from .state_text import parse_states
from .uml_model import ClassDiagram, Diagram, DiagramType

Lines = list[tuple[int, str]]
STATEMENT = re.compile(r"^[ \t]*'[ \t]*uml[ \t]*:[ \t]*(.+?)[ \t]*$", re.IGNORECASE | re.MULTILINE)


def _starts(words: str) -> re.Pattern:
    """A line that starts with one of the words of the language. In `Node "1" -- "2" Link` and in
    `Group : name` it is the name of a class."""
    return re.compile(rf'(?:{words})(?!\w)(?!\s*(?:"[^"]*"\s*)?(?:[-.<*#+|^}}:]|[ox][-.]))', re.IGNORECASE)


CLASSES = re.compile(r'(?:[-+#~]?\s*)?(?:abstract|annotation|class|enum|exception|metaclass|protocol|'
                     r'record|dataclass|stereotype|struct)\b(?!\s*[-.<]+[-.>])', re.IGNORECASE)
TIMING = re.compile(r'(?:compact\s+)?(?:robust|concise|binary|clock|analog)\s+["\w]', re.I)
STATES = re.compile(r'state\s+["\w]|\[\*\]|.*[->]\s*\[\*\]', re.IGNORECASE)
ACTIVITIES = re.compile(
    r'(?:start|stop|(?:if|while|switch)\s*\(.*|repeat|fork|split|partition\s.*\{)$|\(\*|.*>\s*\(\*|'
    r'(?!:[^:]+:(?:/|\s+(?:as|<<|-)|$))(?:#\w+)?:.*[;|<>/\\\]}]$|(?:#\w+)?:[^:]*$|\|[^|]+\||[-*]+\s+\w', re.IGNORECASE)
SEQUENCES = _starts(r'participant|activate|deactivate|autonumber|autoactivate|alt|opt|loop|par|'
                    r'critical|break|group|ref\s+over|return|destroy|hide\s+footbox')
SEQUENCE_MARKS = re.compile(r'==.*==$|.*(?:<-|->)\s*\]|\[\s*[ox<]?-')
MESSAGE = re.compile(r'(?:"[^"]+"|[\w$@.]+)\s*(?:<<?-{1,2}|-{1,2}>>?)\s*(?:"[^"]+"|[\w$@.]+)\s*(?::.*)?')
USE_CASES = re.compile(r'usecase/?\s+["\w(]|\([^()*,]+\)|:[^:]+:/?(?:\s|$)|.*[->.]\s*\([^()*,]+\)\s*(?::.*|as\s.*|<<.*)?$', re.I)
COMPONENTS = re.compile(r'(?:component|port|portin|portout)\s+["\w\[]|\[[^\]*]+\]|.*[->.(0]\s*\[[^\]*#]+\]'
                        r'\s*(?::.*)?$', re.IGNORECASE)
NODES, ARTIFACTS = _starts('node'), _starts('artifact')
OTHER_NODES = _starts('cloud|database|storage|stack|file|queue')
OBJECTS = _starts('object|map')
BOXES = _starts('object|rectangle|card|agent|actor')
PORTS = _starts('port|portin|portout')
PART = re.compile(r'(?:component|rectangle|card|agent)?\s*["\[][^"\]:]*(?<!:):(?!:)[^"\]:]+["\]]', re.I)
LINK_LABEL = re.compile(r'.*?[-.]+\S*\s*(?:"[^"]*"|\S+)\s*:(?P<label>.+)')


def _classes(lines: Lines) -> ClassDiagram | Diagram:
    return as_profile(parse_classes(lines))


def _structure(type_: DiagramType) -> Callable[[Lines], Diagram]:
    return lambda lines: parse_structure(lines, type_)


PARSERS: dict[DiagramType, Callable[[Lines], ClassDiagram | Diagram]] = {
    DiagramType.CLASS: parse_classes, DiagramType.PROFILE: _classes,
    DiagramType.ACTIVITY: parse_activity, DiagramType.INTERACTION_OVERVIEW: parse_activity,
    DiagramType.STATE_MACHINE: lambda lines: parse_states(lines, 'PlantUML'),
    DiagramType.SEQUENCE: parse_plantuml_sequence, DiagramType.TIMING: parse_timing,
    **{type_: _structure(type_) for type_ in (
        DiagramType.COMPONENT, DiagramType.OBJECT, DiagramType.DEPLOYMENT, DiagramType.PACKAGE,
        DiagramType.COMPOSITE_STRUCTURE, DiagramType.USE_CASE, DiagramType.COMMUNICATION)},
}


def read_plantuml(path: str) -> ClassDiagram | Diagram:
    with open(path, encoding='utf-8-sig') as file:
        return parse_plantuml(file.read())


def parse_plantuml(text: str) -> ClassDiagram | Diagram:
    lines = list(statements(text))
    type_ = _stated_type(text)
    if type_ is not None:
        diagram = PARSERS[type_](lines)
        if diagram.type is not type_ and not (  # the notation is the same
                {diagram.type, type_} == {DiagramType.ACTIVITY, DiagramType.INTERACTION_OVERVIEW}):
            raise FactLabelError(f'it says that it is a {type_.value.lower()}, but it is a '
                                 f'{diagram.type.value.lower()}')
        diagram.type = type_
        return diagram
    type_ = detect([line for _, line in lines])
    if type_ is not None:
        return PARSERS[type_](lines)
    try:
        diagram = _classes(lines)
    except OnlyArrows:
        return parse_plantuml_sequence(lines)
    except FactLabelError as error:
        try:
            return parse_plantuml_sequence(lines)
        except FactLabelError:
            if any(BOXES.match(line) for _, line in lines):
                raise FactLabelError(
                    "its type is not clear, because it only has boxes. Say it in a comment, such "
                    "as ' uml: component diagram") from error
            raise error from None
    if isinstance(diagram, ClassDiagram) and not diagram.classifiers and diagram.packages:
        return parse_structure(lines, DiagramType.PACKAGE)
    return diagram


def _stated_type(text: str) -> Optional[DiagramType]:
    match = STATEMENT.search(text)
    if match is None:
        return None
    name = re.sub(r'[\s_-]+', ' ', match[1].lower()).removesuffix(' diagram')
    for type_ in DiagramType:
        if name == type_.value.lower().removesuffix(' diagram'):
            return type_
    raise FactLabelError(f'{match[1]!r} is not a type of UML diagram. They are: '
                         + ', '.join(t.value.lower() for t in DiagramType))


def detect(lines: list[str]) -> Optional[DiagramType]:
    """None if it may be of classes, of packages, or a sequence with only arrows."""
    def has(pattern: re.Pattern) -> bool:
        return any(pattern.match(line) for line in lines)

    if has(TIMING):
        return DiagramType.TIMING
    if any(CLASSES.match(line) and CLASS.fullmatch(line) for line in lines):
        return None
    if has(STATES):
        return DiagramType.STATE_MACHINE
    if (has(SEQUENCES) or has(SEQUENCE_MARKS)) and not has(re.compile(r'(?:start|stop|if\s*\(.*|:.*;)$', re.I)):
        return DiagramType.SEQUENCE
    if has(ACTIVITIES) or (lines[:1] and lines[0].startswith(':')
                           and any(line.endswith(';') for line in lines)):
        return DiagramType.ACTIVITY
    if has(_starts('object|rectangle|card|agent')) and not has(NODES) and _is_numbered(lines):
        return DiagramType.COMMUNICATION
    if has(USE_CASES):
        return DiagramType.USE_CASE
    if has(OBJECTS):
        return DiagramType.OBJECT
    if has(PORTS) and has(PART) and not has(NODES):
        return DiagramType.COMPOSITE_STRUCTURE
    if has(NODES):
        return DiagramType.DEPLOYMENT
    if has(COMPONENTS):  # maybe with the artifacts that implement them
        return DiagramType.COMPONENT
    if has(ARTIFACTS):
        return DiagramType.DEPLOYMENT
    participants = re.compile(r'(?:actor|boundary|control|entity|database|collections|queue)\s', re.I)
    if has(participants) and any(MESSAGE.fullmatch(line) for line in lines) and all(
            participants.match(line) or MESSAGE.fullmatch(line) or not re.search(r'--|\.\.|->', line)
            for line in lines):
        return DiagramType.SEQUENCE
    if has(_starts('actor')):
        return DiagramType.USE_CASE
    # The class diagrams use some of them as packages, with their body.
    if any(OTHER_NODES.match(line) and not line.endswith('{') for line in lines):
        return DiagramType.DEPLOYMENT
    return None


def _is_numbered(lines: list[str]) -> bool:
    """Whether the texts of the links are messages with their number: `1.2: pay()`"""
    labels = [match['label'] for line in lines if not BOXES.match(line)
              and (match := LINK_LABEL.fullmatch(line))]
    return bool(labels) and all(NUMBER.fullmatch(part.strip()) for label in labels
                                for part in re.split(r'\\[nlr]', label) if part.strip())

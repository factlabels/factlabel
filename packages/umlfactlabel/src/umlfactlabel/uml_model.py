"""The diagrams of UML, whatever the format of their file. Only with what the metrics need.

A class diagram has its own classes. The others are graphs: elements, that may contain others, and
the relationships between them."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class DiagramType(Enum):
    """Those of UML 2.5.1 (annex A), all of them."""
    CLASS = 'Class diagram'
    COMPONENT = 'Component diagram'
    OBJECT = 'Object diagram'
    DEPLOYMENT = 'Deployment diagram'
    PACKAGE = 'Package diagram'
    COMPOSITE_STRUCTURE = 'Composite structure diagram'
    PROFILE = 'Profile diagram'
    USE_CASE = 'Use case diagram'
    ACTIVITY = 'Activity diagram'
    STATE_MACHINE = 'State machine diagram'
    SEQUENCE = 'Sequence diagram'
    COMMUNICATION = 'Communication diagram'
    INTERACTION_OVERVIEW = 'Interaction overview diagram'
    TIMING = 'Timing diagram'

    @property
    def is_interaction(self) -> bool:
        return self in INTERACTIONS

    @property
    def is_behavioral(self) -> bool:
        return self in BEHAVIORAL

    @property
    def classification(self) -> str:
        if self.is_interaction:
            return 'Behavioral diagram / Interaction diagram'
        return 'Behavioral diagram' if self.is_behavioral else 'Structural diagram'


INTERACTIONS = frozenset({DiagramType.SEQUENCE, DiagramType.COMMUNICATION,
                          DiagramType.INTERACTION_OVERVIEW, DiagramType.TIMING})
BEHAVIORAL = INTERACTIONS | {DiagramType.USE_CASE, DiagramType.ACTIVITY,
                             DiagramType.STATE_MACHINE}


class Kind(Enum):
    CLASS = 'class'
    INTERFACE = 'interface'
    ENUMERATION = 'enumeration'
    DATA_TYPE = 'data type'


class Relation(Enum):
    ASSOCIATION = 'association'
    AGGREGATION = 'aggregation'
    COMPOSITION = 'composition'
    GENERALIZATION = 'generalization'
    REALIZATION = 'realization'
    DEPENDENCY = 'dependency'
    # Those that are not in the class diagrams.
    PROVIDED = 'provided interface'      # from who provides it
    REQUIRED = 'required interface'      # from who requires it
    CONNECTOR = 'connector'
    LINK = 'link'
    COMMUNICATION_PATH = 'communication path'
    DEPLOYMENT = 'deployment'            # from the artifact to the node
    IMPORT = 'import'
    MERGE = 'merge'
    EXTENSION = 'extension'              # from the stereotype to the metaclass
    INCLUDE = 'include'
    EXTEND = 'extend'                    # from the use case that extends to the extended one
    FLOW = 'control flow'
    OBJECT_FLOW = 'object flow'
    TRANSITION = 'transition'
    SYNCHRONOUS = 'synchronous message'
    ASYNCHRONOUS = 'asynchronous message'
    REPLY = 'reply'
    CREATION = 'creation'
    DESTRUCTION = 'destruction'

    @property
    def is_association(self) -> bool:
        return self in (Relation.ASSOCIATION, Relation.AGGREGATION, Relation.COMPOSITION)

    @property
    def is_message(self) -> bool:
        return self in MESSAGES


MESSAGES = frozenset({Relation.SYNCHRONOUS, Relation.ASYNCHRONOUS, Relation.REPLY,
                      Relation.CREATION, Relation.DESTRUCTION})


@dataclass(eq=False)
class Classifier:
    name: str
    kind: Kind = Kind.CLASS
    package: tuple[str, ...] = ()  # the names of the packages (or classes) that contain it
    abstract: bool = False
    is_association: bool = False   # an association class
    role: Optional[str] = None     # 'stereotype' or 'metaclass', in a profile
    attributes: list['Attribute'] = field(default_factory=list)
    operations: list['Operation'] = field(default_factory=list)

    def __str__(self) -> str:
        return '::'.join((*self.package, self.name or '(unnamed)'))


@dataclass(eq=False)
class Attribute:
    """Those that are the end of an association are not here, but in the association."""
    name: str
    visibility: Optional[str] = None  # public, private, protected, package, or not given
    static: bool = False
    types: list[Classifier] = field(default_factory=list)  # those of the diagram it uses


@dataclass(eq=False)
class Operation(Attribute):
    parameters: int = 0  # without the result
    abstract: bool = False


@dataclass(eq=False)
class End:
    """How many instances of the classifier are linked to each one of the other end."""
    classifier: Optional[Classifier]  # None if it is not in the file
    lower: int = 0
    upper: Optional[int] = None       # None: *
    is_whole: bool = False            # of a composition, with an explicit multiplicity


@dataclass(eq=False)
class Relationship:
    """From the child, the client or the whole, to the parent, the supplier or the part."""
    kind: Relation
    source: Optional[Classifier]  # None if it is not in the file
    target: Optional[Classifier]
    ends: list[End] = field(default_factory=list)  # only of the associations

    def __str__(self) -> str:
        return f'{self.source or "(external)"} → {self.target or "(external)"}'


@dataclass(eq=False)
class ClassDiagram:
    format: str
    classifiers: list[Classifier] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    packages: list[tuple[str, ...]] = field(default_factory=list)
    type: DiagramType = DiagramType.CLASS
    others: list[DiagramType] = field(default_factory=list)  # that the model also has


@dataclass(eq=False)
class Element:
    """Something of a diagram that is not of classes. `kind` is its name in UML, in lower case."""
    kind: str
    name: str = ''
    parent: Optional['Element'] = None    # the one that contains it
    type: str = ''                        # the classifier of an instance, a part or a lifeline
    details: list[str] = field(default_factory=list)  # slots, tagged values, internal activities
    parts: int = 0                        # regions of a state, operands of a fragment
    abstract: bool = False

    @property
    def path(self) -> tuple['Element', ...]:
        """Those that contain it, from the outside, and itself."""
        path = [self]
        while path[-1].parent is not None:
            path.append(path[-1].parent)
        return tuple(reversed(path))

    @property
    def label(self) -> str:
        if self.type:
            return f'{self.name} : {self.type}'.strip()
        return self.name or f'({self.kind})'

    def __str__(self) -> str:
        return '::'.join(element.label for element in self.path)


@dataclass(eq=False)
class Link:
    """A relationship, a flow, a transition or a message."""
    kind: Relation
    source: Optional[Element]  # None if it is not in the file, or if it is not known
    target: Optional[Element]
    name: str = ''    # the event of a transition, the operation of a message
    guard: str = ''
    effect: str = ''
    number: str = ''  # of a message: 1.2

    def __str__(self) -> str:
        ends = f'{self.source or "(external)"} → {self.target or "(external)"}'
        number = f'{self.number}: ' if self.number else ''
        return f'{ends}: {number}{self.name}' if number or self.name else ends


@dataclass(eq=False)
class Diagram:
    """Any diagram but those of classes."""
    type: DiagramType
    format: str
    elements: list[Element] = field(default_factory=list)
    relationships: list[Link] = field(default_factory=list)
    others: list[DiagramType] = field(default_factory=list)
    duration: Optional[float] = None  # of a timing diagram

    def add(self, kind: str, name: str = '', parent: Optional[Element] = None,
            **options: Any) -> Element:
        self.elements.append(Element(kind, name, parent, **options))
        return self.elements[-1]

    def link(self, kind: Relation, source: Optional[Element], target: Optional[Element],
             **options: Any) -> Link:
        self.relationships.append(Link(kind, source, target, **options))
        return self.relationships[-1]

    def of(self, *kinds: str) -> list[Element]:
        return [element for element in self.elements if element.kind in kinds]

    @property
    def packages(self) -> list[tuple[str, ...]]:
        return [tuple(e.label for e in package.path) for package in self.of('package')]

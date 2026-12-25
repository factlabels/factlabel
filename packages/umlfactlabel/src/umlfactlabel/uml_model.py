"""A class diagram, whatever the format of its file. Only with what the metrics need."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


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

    @property
    def is_association(self) -> bool:
        return self in (Relation.ASSOCIATION, Relation.AGGREGATION, Relation.COMPOSITION)


@dataclass(eq=False)
class Classifier:
    name: str
    kind: Kind = Kind.CLASS
    package: tuple[str, ...] = ()  # the names of the packages (or classes) that contain it
    abstract: bool = False
    is_association: bool = False   # an association class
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

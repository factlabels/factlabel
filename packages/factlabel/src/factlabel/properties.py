from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from .values import DECIMALS, display, number


class Section(Enum):
    """The parts of a fact label, in order. The value is their key in the JSON."""
    METADATA = 'metadata'
    METRICS = 'metrics'      # the structure of the model
    ANALYSIS = 'analysis'    # its semantics


@dataclass(frozen=True, eq=False)
class Property:
    """A row of the fact label: its texts, its place, and how its value is computed."""
    name: str
    description: str
    section: Section
    parent: Optional['Property'] = field(default=None, repr=False)
    ratio_of: Optional['Property'] = field(default=None, repr=False)  # the whole it is a part of
    needs: tuple[Any, ...] = field(default=(), repr=False)  # resources that `compute` receives
    compute: Optional[Callable[..., Any]] = field(default=None, repr=False)
    light: bool = True  # whether the light label has it

    @property
    def level(self) -> int:
        return 0 if self.parent is None else 1 + self.parent.level

    def to_json(self) -> dict[str, Any]:
        return {'name': self.name,
                'description': self.description,
                'parent': self.parent.name if self.parent else None,
                'level': self.level}


@dataclass(frozen=True)
class Measure:
    """The value of a property in a model."""
    property: Property
    value: Any = None
    ratio: Optional[float] = None  # exact, from 0 to 1

    @property
    def size(self) -> Optional[int]:
        return len(self.value) if isinstance(self.value, (list, tuple)) else None

    @property
    def number(self) -> Optional[int | float]:
        return number(self.value)

    def to_json(self) -> dict[str, Any]:
        ratio = None if self.ratio is None else round(self.ratio, DECIMALS)
        return self.property.to_json() | {
            'value': display(self.value), 'size': self.size, 'ratio': ratio}

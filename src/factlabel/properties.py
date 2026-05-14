from abc import ABC, abstractmethod
from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Type, Optional, Collection, TypeAlias
from functools import cached_property
import statistics


@dataclass(frozen=True)  # Inmutable and hashable
class Property:
    """It defines a property of the fact label."""
    name: str
    description: Optional[str] = None
    parent: Optional['Property'] = field(default=None, repr=False)

    @cached_property
    def level(self) -> int:
        """Return the level of the property in the hierarchy."""
        count = 0
        current = self.parent
        while current is not None:
            count += 1
            current = current.parent
        return count

    def to_dict(self) -> dict[str, Any]:
        """Return the property as a dictionary."""
        return {
            'name': self.name, 
            'description': self.description,
            'parent': self.parent.name if self.parent is not None else None,
            'level': self.level
        }
    
    def __str__(self) -> str:
        tabs = '  ' * self.level
        return f"{tabs}{self.name}"


@dataclass
class PropertyMeasure:
    """It represent the measure of a property for an object."""
    property: Property
    value: Optional[Any] = None
    size: Optional[int] = field(init=False, default=None)
    ratio: Optional[float] = field(init=False, default=None)

    def __post_init__(self):
        """Calculate the size automatically if the value is a collection."""
        if isinstance(self.value, Collection) and not isinstance(self.value, (str, bytes)):
            self.size = len(self.value)
        else:
            self.size = None

    def set_ratio(self, context: dict[Property, 'PropertyMeasure']) -> None:
        """Calculate the ratio of this measure with respect to its parent measure in the context, if applicable."""
        if self.property.parent and self.property.parent in context:
            parent_measure = context[self.property.parent]
            base = parent_measure.size if parent_measure.size is not None else None
            if isinstance(base, (int, float)) and base > 0:
                current = self.size if self.size is not None else None
                if isinstance(current, (int, float)):
                    self.ratio = current / base

    def to_dict(self) -> dict[str, Any]:
        """Return the property measure as a dictionary."""
        return self.property.to_dict() | {
            'value': self.value,
            'size': self.size,
            'ratio': round(self.ratio, 4) if self.ratio is not None else None
        }
    
    def __str__(self) -> str:
        value = self.size if self.size is not None else self.value
        ratio = f"({self.ratio * 100:.2f}%)" if self.ratio is not None else ""
        return f"{self.property}: {value} {ratio}"


@dataclass
class PropertyStats:
    """It represent the statistics of a property measure for a set of objects."""
    property: Property
    values: list[Any] = field(default_factory=list)

    count: int = field(init=False, default=0)
    min: Optional[float] = field(init=False, default=None)
    max: Optional[float] = field(init=False, default=None)
    mean: Optional[float] = field(init=False, default=None)
    std: Optional[float] = field(init=False, default=None)
    median: Optional[float] = field(init=False, default=None)
    q1: Optional[float] = field(init=False, default=None)
    q3: Optional[float] = field(init=False, default=None)
    irq: Optional[float] = field(init=False, default=None)
    outliers: list[float] = field(init=False, default_factory=list)

    def __post_init__(self):
        """Calculate the statistics of the property measure values."""
        self.count = len(self.values)
        
        if self.count == 0:
            return

        sorted_v = sorted(self.values)
        self.min = sorted_v[0]
        self.max = sorted_v[-1]
        self.mean = sum(sorted_v) / self.count
        self.std = statistics.stdev(self.values) if self.count > 1 else 0.0
        if self.count > 1:
            q = statistics.quantiles(sorted_v, n=4, method='exclusive')
            self.q1, self.median, self.q3 = q[0], q[1], q[2]
        else:
            self.q1 = self.median = self.q3 = self.min
        self.irq = self.q3 - self.q1
        step = 1.5 * self.irq
        lower_fence = self.q1 - step
        upper_fence = self.q3 + step
        self.outliers = [v for v in self.values if v < lower_fence or v > upper_fence]
    
    def to_dict(self, include_values: bool = True) -> dict[str, Any]:
        """Return the property stats as a dictionary."""
        stats_data = {
            "count": self.count,
            "min": self.min,
            "max": self.max,
            "mean": self.mean,
            "std": self.std,
            "median": self.median,
            "q1": self.q1,
            "q3": self.q3,
            "irq": self.irq,
            "outliers": self.outliers,
        }
        if include_values:
            stats_data["values"] = self.values
        return self.property.to_dict() | {"stats": stats_data}

    def __str__(self) -> str:
        if self.count == 0:
            return f"{self.property}: N/A"
        
        # Combinamos Mediana y Media para ver el sesgo
        # Si Media > Mediana, hay valores muy altos "tirando" de la media
        central = f"{self.median:.2f} (μ={self.mean:.2f})"
        
        # La desviación típica como medida de error/dispersión
        dispersion = f"±{self.std:.2f}"
        
        # El rango intercuartílico (IQR) y los extremos
        # Esto representa la "caja" y los "bigotes" de un diagrama de caja
        distribution = f"[{self.min:.1f} | {self.q1:.1f} ↔ {self.q3:.1f} | {self.max:.1f}]"
        
        return f"{self.property}: {central} {dispersion} {distribution}"
    
    # def __str__(self) -> str:
    #     if self.count == 0:
    #         return f"{self.property}: N/A"
    #     # Formato: Propiedad: 15.50 (±2.31)
    #     #return f"{self.property}: {self.mean:.2f} (±{self.std:.2f})"
    #     return f"{self.property}: {self.median:.2f} [{self.min}, {self.max}]"
    #     #return f"{self.property}: {self.median:.2f} ({self.irq:.2f})"


# Type alias for a property entry, which can be either a measure or stats.
PropertyEntry: TypeAlias = PropertyMeasure | PropertyStats


class ModelCatalog(ABC):
    """It defines the catalog of properties for a specific model type, which can be used by a metric provider to compute the properties of a fact label."""
    
    @property
    @abstractmethod
    def metadata(self) -> Type[Enum]: ...

    @property
    @abstractmethod
    def structural_metrics(self) -> Type[Enum]: ...

    @property
    @abstractmethod
    def semantic_metrics(self) -> Type[Enum]: ...

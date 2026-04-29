from abc import ABC, abstractmethod
from typing import Any, Callable, Generic, Optional, TypeVar

from factlabel import PropertyEntry, ModelCatalog, ProgressSignal
from factlabel import utils


T = TypeVar('T')


class MetricProvider(Generic[T], ABC):

    def __init__(self, on_progress: Optional[Callable[[ProgressSignal], None]] = None) -> None:
        self.on_progress = on_progress or utils.noop_progress
    
    @property
    @abstractmethod
    def catalog(self) -> ModelCatalog:
        """Return the catalog of properties supported by this provider."""
        ...
    
    @abstractmethod
    async def load_model(self, model_path: str) -> T:
        """Read the model from the given path."""
        ...

    @abstractmethod
    async def compute_metadata(self, model: T) -> list[PropertyEntry]:
        """Compute metadata for the given model."""
        ...

    @abstractmethod
    async def compute_structural_metrics(self, model: T) -> list[PropertyEntry]:
        """Compute structural metrics for the given model."""
        ...

    @abstractmethod
    async def compute_semantic_metrics(self, model: T) -> list[PropertyEntry]:
        """Compute semantic metrics for the given model."""
        ...
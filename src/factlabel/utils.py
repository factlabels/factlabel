from dataclasses import dataclass
from typing import Any, Optional, Literal, TypeAlias


ProgressStatus: TypeAlias = Literal['start', 'running', 'done', 'error']


@dataclass
class ProgressSignal:
    """Data Transfer Object to encapsulate progress information."""
    status: ProgressStatus
    message: str
    percentage: int
    result: Optional[Any] = None


def noop_progress(signal: ProgressSignal) -> None:
    """A no-operation progress function that does nothing."""
    pass
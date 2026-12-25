"""The statistics of the labels of several models."""
import asyncio
import math
import tempfile
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any, Optional, Type

from . import files
from .exceptions import ModelReadError
from .kind import ModelKind, Progress
from .label import FactLabel, header
from .properties import Property, Section
from .values import DECIMALS, scientific_notation


@dataclass(frozen=True)
class Statistics:
    """The numbers of a property in the models that have it.

    The infinite ones are counted apart: the rest of the statistics are about the finite ones.
    They are exact, because float cannot hold the configurations of a large feature model."""
    count: int
    infinite: int
    approximated: int
    min: Optional[Decimal] = None
    min_model: Optional[str] = None
    q1: Optional[Decimal] = None
    median: Optional[Decimal] = None
    q3: Optional[Decimal] = None
    max: Optional[Decimal] = None
    max_model: Optional[str] = None
    mean: Optional[Decimal] = None
    std: Optional[Decimal] = None
    ratio: Optional[float] = None  # the mean of the ratios

    def to_json(self) -> dict[str, Any]:
        return {name: _json_number(value) if isinstance(value, Decimal) else value
                for name, value in vars(self).items()}


def summarize(prop: Property, labels: dict[str, FactLabel]) -> Optional[Statistics]:
    measures = {model: label[prop.name] for model, label in labels.items() if prop.name in label}
    numbers = {model: m.number for model, m in measures.items() if m.number is not None}
    if not numbers:
        return None
    ratios = [m.ratio for m in measures.values() if m.ratio is not None]
    counts = {
        'count': len(numbers),
        'infinite': sum(math.isinf(n) for n in numbers.values() if isinstance(n, float)),
        'approximated': sum(bool(getattr(measures[model].value, 'approximation', None))
                            for model in numbers),
        'ratio': round(sum(ratios) / len(ratios), DECIMALS) if ratios else None,
    }
    with localcontext(prec=50):
        ordered = sorted((_decimal(n), model) for model, n in numbers.items() if n != math.inf)
        if not ordered:
            return Statistics(**counts)
        values = [value for value, _ in ordered]
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / max(len(values) - 1, 1)
        return Statistics(**counts, mean=mean, std=variance.sqrt(),
                          min=values[0], min_model=ordered[0][1],
                          max=values[-1], max_model=ordered[-1][1],
                          q1=_quantile(values, 1), median=_quantile(values, 2),
                          q3=_quantile(values, 3))


def _decimal(value: int | float) -> Decimal:
    return Decimal(value) if isinstance(value, int) else Decimal(repr(value))


def _quantile(ordered: list[Decimal], quarter: int) -> Decimal:
    """Linear interpolation: the quartiles are between the minimum and the maximum."""
    position, rest = divmod((len(ordered) - 1) * quarter, 4)
    following = ordered[min(position + 1, len(ordered) - 1)]
    return ordered[position] + (following - ordered[position]) * rest / 4


def _json_number(value: Decimal) -> int | float | str:
    """JSON readers use float: the numbers that do not fit go as text, '1.23e456'."""
    if abs(value) >= Decimal('1e300'):
        return scientific_notation(int(value))
    return int(value) if value == value.to_integral_value() else float(value)


class DatasetLabel:
    """The fact label of a set of models."""

    def __init__(self, kind: ModelKind, name: str, labels: dict[str, FactLabel],
                 failures: dict[str, str]) -> None:
        self.kind = kind
        self.name = name
        self.labels = labels      # model -> its label
        self.failures = failures  # model -> why it is not in the statistics
        self.statistics = {prop: statistics for prop in kind.properties
                           if (statistics := summarize(prop, labels)) is not None}

    @classmethod
    async def from_zip_async(cls, label_class: Type[FactLabel], path: str, light: bool = False,
                             on_progress: Optional[Progress] = None) -> 'DatasetLabel':
        labels: dict[str, FactLabel] = {}
        failures: dict[str, str] = {}
        kind = label_class.kind
        with files.open_zip(path) as file:
            total = sum(kind.reads(name) for name in file.namelist()) or 1
        with tempfile.TemporaryDirectory() as folder:
            for i, (model, model_path) in enumerate(files.unzip(path, folder, kind.reads)):
                if on_progress:
                    on_progress(5 + 90 * i // total, f'Model {i + 1} of {total}', model)
                    await asyncio.sleep(0)
                try:
                    labels[model] = await label_class.from_path_async(model_path, light)
                except Exception as error:  # the others are still useful, and it is reported
                    failures[model] = str(error)
        if not labels:
            reason = next(iter(failures.values()), f'there are no files {", ".join(kind.readers)}')
            raise ModelReadError(f'No {kind.name} could be read from the ZIP file: {reason}')
        return cls(kind, files.model_name(path), labels, failures)

    @classmethod
    def from_zip(cls, label_class: Type[FactLabel], path: str,
                 light: bool = False) -> 'DatasetLabel':
        return asyncio.run(cls.from_zip_async(label_class, path, light))

    def to_json(self) -> dict[str, Any]:
        return header(self.kind) | {
            'dataset': {'name': self.name, 'models': list(self.labels),
                        'failures': self.failures},
        } | {section.value: [prop.to_json() | {'stats': statistics.to_json()}
                             for prop, statistics in self.statistics.items()
                             if prop.section is section]
             for section in Section}

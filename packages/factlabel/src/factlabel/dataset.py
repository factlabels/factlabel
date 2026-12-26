"""The statistics of the labels of several models."""
import asyncio
import math
import os
import tempfile
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any, Iterator, Optional, Type

from . import files, processes
from .exceptions import ModelReadError
from .kind import DEFAULT_TIME_LIMIT, LIGHT_TIME_LIMIT_IN_DATASET, ModelKind, Progress
from .label import FactLabel, header, json_to_text
from .properties import Measure, Property, Section
from .values import (DECIMALS, LARGEST_PLAIN_COUNT, Percentage, display, scientific_notation)

MAX_TEXTS = 5  # different texts of a metadata that are shown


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


def summarize(measures: dict[str, Measure]) -> Optional[Statistics]:
    """The statistics of the measures of a property: model -> measure."""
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


def _show(value: Decimal, percentage: bool) -> str:
    if percentage:
        return str(Percentage(float(value)))
    if abs(value) > LARGEST_PLAIN_COUNT:
        return scientific_notation(int(value))
    return str(display(float(value)))


def _describe(measures: dict[str, Measure], total: int) -> Optional[dict[str, Any]]:
    """What the label of a dataset shows of a property. The main value is the median with the
    range, '15 [10 – 20]', and `summary` has the rows with the details."""
    values = [measure.value for measure in measures.values()]
    models = [('Models', f'{len(values)} of {total}')]
    if values and all(isinstance(value, bool) for value in values):
        shown, rows = f'Yes in {sum(values)} of {len(values)}', []
        statistics = summarize(measures)
    elif (statistics := summarize(measures)) is not None:
        shown, rows = _describe_numbers(statistics, any(isinstance(v, Percentage) for v in values))
        models = [('Models', f'{statistics.count} of {total}')]
    else:
        texts = Counter(value for value in values if isinstance(value, str)).most_common()
        if not texts:
            return None
        rows = [(display(text), f'{times} of {total}') for text, times in texts]
        shown = '; '.join(f'{display(text)} ({times})' for text, times in texts[:MAX_TEXTS])
        shown += f'; {len(texts) - MAX_TEXTS} more' if len(texts) > MAX_TEXTS else ''
    return {'value': shown, 'size': None, 'ratio': statistics.ratio if statistics else None,
            'summary': [{'name': name, 'value': value} for name, value in models + rows],
            'stats': statistics.to_json() if statistics else None}


def _describe_numbers(statistics: Statistics,
                      percentage: bool) -> tuple[str, list[tuple[str, str]]]:
    rows = []
    shown = '∞'
    if statistics.median is not None:
        text = {name: _show(value, percentage) for name, value in vars(statistics).items()
                if isinstance(value, Decimal)}
        shown = text['median']
        if text['min'] != text['max']:
            shown += f" [{text['min']} – {text['max']}]"
        rows = [('Median', text['median']),
                ('Minimum', f"{text['min']} ({statistics.min_model})"),
                ('Maximum', f"{text['max']} ({statistics.max_model})"),
                ('Quartiles', f"{text['q1']} – {text['q3']}"),
                ('Mean', text['mean']),
                ('Standard deviation', text['std'])]
        if statistics.infinite:
            shown += f', ∞ in {statistics.infinite}'
    if statistics.ratio is not None:
        rows.append(('Mean ratio', str(Percentage(statistics.ratio))))
    for name, models in (('Infinite', statistics.infinite),
                         ('Estimated', statistics.approximated)):
        if models:
            rows.append((name, f"in {models} {'model' if models == 1 else 'models'}"))
    return shown, rows


def default_workers(light: bool) -> int:
    """The models that are analysed at the same time. The full analysis of each one may use
    several processes, and the light one only uses its own."""
    if not processes.available():
        return 1
    cores = os.cpu_count() or 1
    return max(1, min(8, cores - 1) if light else min(4, cores // 4))


class DatasetLabel:
    """The fact label of a set of models."""

    def __init__(self, kind: ModelKind, name: str, labels: dict[str, FactLabel],
                 failures: dict[str, str]) -> None:
        self.kind = kind
        self.labels = labels      # model -> its label
        self.failures = failures  # model -> why it is not in the statistics
        self.user_metadata: dict[str, Optional[str]] = dict.fromkeys(kind.fields)
        self.set_metadata(name=name)

    @property
    def name(self) -> str:
        return self.user_metadata['Name']

    def set_metadata(self, **fields: Optional[str]) -> None:
        """As that of a label, about the whole dataset."""
        for field, value in fields.items():
            self.user_metadata[self.kind.user_property(field).name] = value

    @classmethod
    async def from_zip_async(cls, label_class: Type[FactLabel], path: str, light: bool = False,
                             on_progress: Optional[Progress] = None,
                             time_limit: float = DEFAULT_TIME_LIMIT) -> 'DatasetLabel':
        """The time limit is that of each model."""
        if light:
            time_limit = min(time_limit, LIGHT_TIME_LIMIT_IN_DATASET)
        kind = label_class.kind
        labels: dict[str, FactLabel] = {}
        failures: dict[str, str] = {}
        turns = asyncio.Semaphore(default_workers(light))
        started = 0
        # Reading takes most of the light analysis. The full one starts its own processes.
        # The first model is analysed here: what its parser learns (the tables of ANTLR) is
        # inherited by the processes of the others, that go faster.
        in_processes = light and processes.available()

        async def add(model: str, model_path: str) -> None:
            nonlocal started
            async with turns:
                started += 1
                if on_progress:
                    done = len(labels) + len(failures)
                    on_progress(5 + 90 * done // len(models),
                                f'Analysing model {started} of {len(models)}...', model)
                    await asyncio.sleep(0)
                try:
                    labels[model] = await (
                        processes.run(label_class.from_path, model_path, light, time_limit)
                        if in_processes and started > 1
                        else label_class.from_path_async(model_path, light, None, time_limit))
                except Exception as error:  # the others are still useful, and it is reported
                    failures[model] = str(error)

        with tempfile.TemporaryDirectory() as folder:
            models = dict(files.unzip(path, folder, kind.reads))
            async with asyncio.TaskGroup() as group:  # if it is cancelled, so are all of them
                for model, model_path in models.items():
                    group.create_task(add(model, model_path))
        in_order = [model for model in models if model in labels]
        if not in_order:
            reason = next(iter(failures.values()), f'there are no files {", ".join(kind.readers)}')
            raise ModelReadError(f'No {kind.name} could be read from the ZIP file: {reason}')
        return cls(kind, files.model_name(path), {model: labels[model] for model in in_order},
                   {model: failures[model] for model in models if model in failures})

    @classmethod
    def from_zip(cls, label_class: Type[FactLabel], path: str,
                 light: bool = False, time_limit: float = DEFAULT_TIME_LIMIT) -> 'DatasetLabel':
        return asyncio.run(cls.from_zip_async(label_class, path, light, None, time_limit))

    def to_json(self) -> dict[str, Any]:
        """As that of a label, so whatever shows a label can also show this one."""
        out_of_time = any(label.out_of_time for label in self.labels.values())
        return header(self.kind, out_of_time) | {
            'dataset': {'name': self.name, 'models': list(self.labels),
                        'failures': self.failures},
        } | {section.value: list(self._entries(section)) for section in Section}

    def _entries(self, section: Section) -> Iterator[dict[str, Any]]:
        for prop in self.kind.section(section):
            if prop.name in self.user_metadata:
                yield prop.to_json() | {'value': self.user_metadata[prop.name], 'size': None,
                                        'ratio': None}
                continue
            measures = {model: label[prop.name] for model, label in self.labels.items()
                        if prop.name in label}
            if (description := _describe(measures, len(self.labels))) is not None:
                yield prop.to_json() | description
        if section is Section.METADATA:
            yield {'name': 'Models', 'description': f'Number of models of the kind {self.kind.name}'
                                                    ' in the dataset.',
                   'parent': None, 'level': 0, 'value': len(self.labels), 'size': None,
                   'ratio': None}

    def __str__(self) -> str:
        return json_to_text(self.to_json())

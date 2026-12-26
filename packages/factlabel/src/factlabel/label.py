import asyncio
import json
import tempfile
from typing import Any, ClassVar, Optional

from . import files
from .kind import (DEFAULT_TIME_LIMIT, LIGHT_TIME_LIMIT, UNAVAILABLE, Context, ModelKind,
                   Progress)
from .properties import Measure, Property, Section

SCHEMA_VERSION = 1

_STEPS = {
    Section.METADATA: (20, 'Generating metadata...'),
    Section.METRICS: (30, 'Obtaining structural metrics...'),
    Section.ANALYSIS: (40, 'Obtaining analytical metrics...'),
}


class FactLabel:
    """The fact label of a model. Each kind of model has its subclass, which only sets `kind`."""

    kind: ClassVar[ModelKind]

    def __init__(self, measures: list[Measure], out_of_time: bool = False) -> None:
        self.measures = {measure.property.name: measure for measure in measures}
        self.out_of_time = out_of_time  # something is missing or estimated due to the time limit

    def __reduce__(self) -> tuple[Any, ...]:
        """Only the values, to send the label to another process."""
        values = [(m.property.name, m.value, m.ratio) for m in self.measures.values()]
        return _restore, (type(self), values, self.out_of_time)

    def __getitem__(self, name: str) -> Measure:
        return self.measures[name]

    def __contains__(self, name: str) -> bool:
        return name in self.measures

    @property
    def name(self) -> str:
        return self['Name'].value

    def set_metadata(self, **fields: Optional[str]) -> None:
        """set_metadata(author='Ada', year='2026')"""
        for field, value in fields.items():
            prop = self.kind.user_property(field)
            self.measures[prop.name] = Measure(prop, value)

    @classmethod
    async def from_model_async(cls, model: Any, name: str, light: bool = False,
                               on_progress: Optional[Progress] = None,
                               time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        """The light label is almost immediate: it has the structure of the model and, of its
        semantics, only what is quick to compute."""
        if light:
            time_limit = min(time_limit, LIGHT_TIME_LIMIT)
        context = Context(model, on_progress, time_limit, light)
        values: dict[Property, Any] = {}
        for section, (percentage, message) in _STEPS.items():
            properties = [p for p in cls.kind.section(section) if p.light or not light]
            if not properties:
                continue
            await context.start(percentage, message)
            for prop in properties:
                value = await _compute(prop, context)
                if value is not UNAVAILABLE:
                    values[prop] = value
        await context.report(95, 'Finishing')
        label = cls([Measure(prop, value, _ratio(prop, values))
                     for prop, value in values.items()],
                    # What a light label lacks is not due to the limit.
                    context.out_of_time and not light)
        label.set_metadata(name=name)
        return label

    @classmethod
    async def from_path_async(cls, path: str, light: bool = False,
                              on_progress: Optional[Progress] = None,
                              time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        if on_progress:
            on_progress(10, f'Reading {cls.kind.name}...')
            await asyncio.sleep(0)
        model = cls.kind.read(path)
        return await cls.from_model_async(model, files.model_name(path), light, on_progress,
                                          time_limit)

    @classmethod
    async def from_url_async(cls, url: str, light: bool = False,
                             on_progress: Optional[Progress] = None,
                             time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        if on_progress:
            on_progress(5, f'Downloading {cls.kind.name}...')
            await asyncio.sleep(0)
        with tempfile.TemporaryDirectory() as folder:
            return await cls.from_path_async(files.download(url, folder), light, on_progress,
                                             time_limit)

    @classmethod
    def from_model(cls, model: Any, name: str, light: bool = False,
                   time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        return asyncio.run(cls.from_model_async(model, name, light, None, time_limit))

    @classmethod
    def from_path(cls, path: str, light: bool = False,
                  time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        return asyncio.run(cls.from_path_async(path, light, None, time_limit))

    @classmethod
    def from_url(cls, url: str, light: bool = False,
                 time_limit: float = DEFAULT_TIME_LIMIT) -> 'FactLabel':
        return asyncio.run(cls.from_url_async(url, light, None, time_limit))

    def to_json(self) -> dict[str, Any]:
        return header(self.kind, self.out_of_time) | {
            section.value: [measure.to_json() for measure in self.measures.values()
                            if measure.property.section is section]
            for section in Section}

    def to_json_str(self) -> str:
        return json.dumps(self.to_json(), indent=4, ensure_ascii=False)

    def to_json_file(self, path: str) -> None:
        with open(path, 'w', encoding='utf-8') as file:
            file.write(self.to_json_str())

    def __str__(self) -> str:
        return json_to_text(self.to_json())


def _restore(label_class: type[FactLabel], values: list[tuple[str, Any, Any]],
             out_of_time: bool) -> FactLabel:
    return label_class([Measure(label_class.kind[name], value, ratio)
                        for name, value, ratio in values], out_of_time)


def header(kind: ModelKind, out_of_time: bool) -> dict[str, Any]:
    """What identifies a saved label, for the versions to come."""
    return ({'schema': SCHEMA_VERSION, 'kind': kind.name}
            | ({'out_of_time': True} if out_of_time else {}))


async def _compute(prop: Property, context: Context) -> Any:
    if prop.compute is None:
        return None
    arguments = [await context.get(resource) for resource in prop.needs]
    if any(argument is UNAVAILABLE for argument in arguments):
        return UNAVAILABLE
    return prop.compute(*arguments)


def _ratio(prop: Property, values: dict[Property, Any]) -> Optional[float]:
    part, whole = values[prop], values.get(prop.ratio_of)
    if not isinstance(part, (list, tuple)) or not isinstance(whole, (list, tuple)):
        return None
    return len(part) / len(whole) if whole else 0.0


def json_to_text(data: dict[str, Any]) -> str:
    """The text version of a label, also of one that was saved by a previous version."""
    lines = []
    for section in Section:
        if data[section.value]:  # a light label may have no analysis
            lines.append(section.name)
        for entry in data[section.value]:
            value = entry['size'] if entry.get('size') is not None else entry.get('value')
            ratio = entry.get('ratio')
            lines.append(' ' * entry.get('level', 0) + f"{entry['name']}: {value}"
                         + (f' ({round(ratio * 100, 2)}%)' if ratio is not None else ''))
    return '\n'.join(lines)

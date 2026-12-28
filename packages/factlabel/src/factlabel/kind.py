import asyncio
import contextlib
import gc
import math
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterable, Iterator, Optional

from .exceptions import FactLabelError, ModelReadError
from .properties import Property, Section

# on_progress(percentage, message, detail)
Progress = Callable[..., None]

# Seconds for the analysis of a model: what is not ready then is left out of its label. The user
# may choose another limit, or math.inf.
DEFAULT_TIME_LIMIT = 30.0
# In a light label, for what is only worth computing if it is quick. Shorter for each model of a
# dataset, that may have hundreds.
LIGHT_TIME_LIMIT = 0.5
LIGHT_TIME_LIMIT_IN_DATASET = 0.02


class _Unavailable:
    def __repr__(self) -> str:
        return 'UNAVAILABLE'


# What a resource returns when it could not be computed (too expensive, not applicable...): the
# metrics that need it are left out of the label. A metric may also return it.
UNAVAILABLE = _Unavailable()


@dataclass(frozen=True, eq=False)
class Resource:
    """Something expensive that several metrics share: it is computed once per model."""
    name: str
    compute: Callable[['Context'], Awaitable[Any]] = field(repr=False)


class Context:
    """The computation of the label of one model. The resources receive it."""

    def __init__(self, model: Any, on_progress: Optional[Progress] = None,
                 time_limit: float = DEFAULT_TIME_LIMIT, light: bool = False) -> None:
        self.model = model
        self.light = light  # what takes longer than `time_limit`, very short, is left out
        self.time_limit = time_limit
        self.out_of_time = False  # a resource sets it when it lacks something for that reason
        self._start = time.monotonic()
        self._percentage = 0
        self._on_progress = on_progress
        self._message = ''
        self._results: dict[Resource, asyncio.Future] = {}

    async def get(self, resource: Resource) -> Any:
        """The result of the resource, computed the first time. Several can be asked for at the
        same time, with `asyncio.gather`."""
        if resource not in self._results:
            self._results[resource] = asyncio.ensure_future(resource.compute(self))
        return await self._results[resource]

    @property
    def time_left(self) -> float:
        """Seconds until the time limit, maybe negative or infinite."""
        if math.isinf(self.time_limit):
            return math.inf
        return self._start + self.time_limit - time.monotonic()

    async def start(self, percentage: int, message: str) -> None:
        self._message = message
        await self._report(percentage)

    async def report(self, percentage: int, detail: str) -> None:
        """Tell the user what is being done, before doing it."""
        await self._report(percentage, detail)

    async def _report(self, percentage: int, *detail: str) -> None:
        self._percentage = max(self._percentage, percentage)  # what goes at the same time
        if self._on_progress:
            self._on_progress(self._percentage, self._message, *detail)
            await asyncio.sleep(0)  # lets the browser repaint


async def _model(context: Context) -> Any:
    return context.model


@contextlib.contextmanager
def _without_garbage_collection() -> Iterator[None]:
    """A parser creates a great number of objects that are all in use: looking for garbage among
    them again and again takes more than half of the time."""
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


class ModelKind:
    """A kind of model (feature model, UML...): how it is read and the metrics that it has.

        petri_nets = ModelKind('Petri net', {'.pnml': read_pnml})

        @petri_nets.metric('Places', 'Places of the net.')
        def places(net):
            return [place.name for place in net.places]

    The label has the metrics in the order in which they are declared.
    """

    def __init__(self, name: str, readers: dict[str, Callable[[str], Any]],
                 former_names: Iterable[str] = ()) -> None:
        self.name = name
        self.former_names = tuple(former_names)  # in the labels saved before it was renamed
        self.readers = readers
        self.model = Resource('model', _model)
        self._properties: dict[str, Property] = {}
        for field_name, description in (
                ('Name', f'Name of the {name}.'),
                ('Description', f'Description of the {name}.'),
                ('Author', f'Author of the {name}'),
                ('Year', f'Year of creation of the {name}'),
                ('Reference', f'Main paper for reference or DOI of the {name}'),
                ('Tags', f'Tags or keywords that identify the {name}.'),
                ('Domain', f'Domain of the {name}.')):
            self._add(Property(field_name, description, Section.METADATA))

    def __repr__(self) -> str:
        return f'ModelKind({self.name!r})'

    @property
    def properties(self) -> list[Property]:
        return list(self._properties.values())

    @property
    def fields(self) -> list[str]:
        """The metadata that the user writes, because it is not in the model."""
        return [p.name for p in self.properties if p.compute is None]

    def __getitem__(self, name: str) -> Property:
        return self._properties[name]

    def user_property(self, field_name: str) -> Property:
        """The one of the metadata that the user writes: 'author' -> Author"""
        for name in self.fields:
            if name.lower() == field_name:
                return self._properties[name]
        raise ValueError(f"{field_name} is not one of {', '.join(self.fields).lower()}.")

    def section(self, section: Section) -> list[Property]:
        return [p for p in self.properties if p.section is section]

    def resource(self, compute: Callable[[Context], Awaitable[Any]]) -> Resource:
        """Decorator: an async function of the context whose result several metrics need."""
        return Resource(compute.__name__, compute)

    def metadata(self, name: str, description: str, **options: Any) -> Callable:
        """Decorator, as `metric`, for the metadata that can be obtained from the model."""
        return self._declare(Section.METADATA, name, description, **options)

    def metric(self, name: str, description: str, **options: Any) -> Callable:
        """Decorator: a function that computes a structural metric.

        The function receives the results of the resources in `needs`, by default only the model,
        and returns a value (see `values`). It becomes a `Property`, to be used as:
          parent: the metric under which this one is shown.
          ratio_of: the metric with the whole of which this one is a part. By default the
            parent. There is only a ratio when both are lists.
        """
        return self._declare(Section.METRICS, name, description, **options)

    def analysis(self, name: str, description: str, **options: Any) -> Callable:
        """Decorator, as `metric`, for the metrics about the semantics of the model.

        The light label only has those declared with `light=True`: their resources have to be
        quick when `context.light`, even if they are less precise or UNAVAILABLE."""
        return self._declare(Section.ANALYSIS, name, description,
                             **{'light': False} | options)

    def _declare(self, section: Section, name: str, description: str,
                 parent: Optional[Property] = None, ratio_of: Optional[Property] = None,
                 needs: Optional[Iterable[Resource]] = None, light: bool = True) -> Callable:
        def declare(compute: Callable[..., Any]) -> Property:
            return self._add(Property(name, description, section, parent, ratio_of or parent,
                                      tuple(needs) if needs is not None else (self.model,),
                                      compute, light))
        return declare

    def _add(self, new: Property) -> Property:
        if new.name in self._properties:
            raise ValueError(f'The {self.name} already has a property called {new.name!r}.')
        for related in (new.parent, new.ratio_of):
            if related is not None and self._properties.get(related.name) is not related:
                raise ValueError(f'{related.name!r}, used by {new.name!r}, is not a property '
                                 f'of the {self.name}.')
        self._properties[new.name] = new
        return new

    def reads(self, filename: str) -> bool:
        return self._reader(filename) is not None

    def _reader(self, filename: str) -> Optional[Callable[[str], Any]]:
        suffixes = [s for s in self.readers if filename.lower().endswith(s)]
        return self.readers[max(suffixes, key=len)] if suffixes else None

    def read(self, path: str) -> Any:
        """The model in the file. The error does not reveal the folders of the server."""
        filename = path.replace('\\', '/').rpartition('/')[2]
        reader = self._reader(filename)
        try:
            if reader is None:
                raise FactLabelError(
                    f"Unsupported file format. It has to be: {', '.join(self.readers)}")
            with _without_garbage_collection():
                return reader(path)
        except Exception as error:
            message = str(error).replace(path, filename)
            raise ModelReadError(
                f'Error reading {self.name} from {filename}: {message}') from error

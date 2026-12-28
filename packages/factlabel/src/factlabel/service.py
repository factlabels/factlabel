"""What a web application asks for, the same for the Flask server and for Pyodide.

Both only have to carry the request here and the progress and the result back.
"""
import asyncio
import math
import tempfile
from typing import Any, Optional, Type

from . import files
from .dataset import DatasetLabel
from .kind import DEFAULT_TIME_LIMIT, Progress
from .label import FactLabel, json_to_text
from .properties import Section

# Field of the web form -> metadata
FORM_FIELDS = {
    'inputName': 'name',
    'inputDescription': 'description',
    'inputAuthor': 'author',
    'inputReference': 'reference',
    'inputKeywords': 'tags',
    'inputDomain': 'domain',
    'inputYear': 'year',
}


class Service:
    """The operations of the web application of a kind of model."""

    def __init__(self, label_class: Type[FactLabel]) -> None:
        self.label_class = label_class
        self.kind = label_class.kind

    async def label_of_file(self, path: str, light: bool = False,
                            on_progress: Optional[Progress] = None,
                            time_limit: float = DEFAULT_TIME_LIMIT) -> FactLabel | DatasetLabel:
        """The label of a model, or that of all the models of a ZIP file."""
        if path.lower().endswith('.zip'):
            return await DatasetLabel.from_zip_async(self.label_class, path, light, on_progress,
                                                     time_limit)
        return await self.label_class.from_path_async(path, light, on_progress, time_limit)

    async def label_of_url(self, url: str, light: bool = False,
                           on_progress: Optional[Progress] = None,
                           time_limit: float = DEFAULT_TIME_LIMIT) -> FactLabel | DatasetLabel:
        if on_progress:
            on_progress(5, 'Downloading the file...')
            await asyncio.sleep(0)
        with tempfile.TemporaryDirectory() as folder:
            return await self.label_of_file(files.download(url, folder), light, on_progress,
                                            time_limit)

    async def characterize_file(self, path: str, form: Optional[dict[str, str]] = None,
                                light: bool = False,
                                on_progress: Optional[Progress] = None) -> dict[str, Any]:
        """The answer with the label of a file. The metadata of the form, if any, prevail."""
        label = await self.label_of_file(path, light, on_progress, _time_limit(form or {}))
        for form_field, metadata in FORM_FIELDS.items():
            value = ' '.join(((form or {}).get(form_field) or '').split())
            if value:
                label.set_metadata(**{metadata: value})
        return _result(label.to_json())

    async def characterize_url(self, url: str,
                               on_progress: Optional[Progress] = None) -> dict[str, Any]:
        """The answer with the label of the file in a URL."""
        return _result((await self.label_of_url(url, False, on_progress)).to_json())

    def load_characterization(self, data: Any) -> dict[str, Any]:
        """A fact label that was saved as JSON, also by the versions without `kind`."""
        try:
            # Only the analysis may be empty, in some light labels.
            if (any(not isinstance(data[section.value], list) for section in Section)
                    or not data['metadata'] or not data['metrics']):
                raise ValueError
            result = _result(data)
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError('The file is not a fact label saved as JSON.') from error
        kind = data.get('kind', self.kind.name)
        if kind not in (self.kind.name, *self.kind.former_names):
            raise ValueError(f'The file is the fact label of a {kind}, not of a {self.kind.name}.')
        return result


def _time_limit(form: dict[str, str]) -> float:
    """The one that the user chose: a number of minutes, none, or that by default."""
    choice = form.get('timeLimit', 'default')
    if choice == 'default':
        return DEFAULT_TIME_LIMIT
    if choice == 'none':
        return math.inf
    try:
        minutes = float(form['timeLimitMinutes'])
    except (KeyError, ValueError):
        minutes = 0
    if not 0 < minutes < math.inf:
        raise ValueError('The time limit has to be a number of minutes greater than 0.')
    return minutes * 60


def _result(data: dict[str, Any]) -> dict[str, Any]:
    name = next((p['value'] for p in data['metadata'] if p['name'] == 'Name'), None)
    return {'name': name or 'Unnamed',
            'label': data,
            'text': json_to_text(data)}

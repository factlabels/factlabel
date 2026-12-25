"""What a web application asks for, the same for the Flask server and for Pyodide.

Both only have to carry the request here and the progress and the result back.
"""
from typing import Any, Optional, Type

from .kind import Progress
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

    async def characterize_file(self, path: str, form: Optional[dict[str, str]] = None,
                                light: bool = False,
                                on_progress: Optional[Progress] = None) -> dict[str, Any]:
        """The fact label of a model. The metadata of the form, if any, prevail."""
        label = await self.label_class.from_path_async(path, light, on_progress)
        for form_field, metadata in FORM_FIELDS.items():
            value = ' '.join(((form or {}).get(form_field) or '').split())
            if value:
                label.set_metadata(**{metadata: value})
        return _result(label.to_json())

    async def characterize_url(self, url: str,
                               on_progress: Optional[Progress] = None) -> dict[str, Any]:
        """The fact label of the model in a URL."""
        return _result((await self.label_class.from_url_async(url, False, on_progress)).to_json())

    def load_characterization(self, data: Any) -> dict[str, Any]:
        """A fact label that was saved as JSON, also by the versions without `kind`."""
        try:
            if any(not data[section.value] for section in Section):
                raise ValueError
            result = _result(data)
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ValueError('The file is not a fact label saved as JSON.') from error
        kind = data.get('kind', self.kind.name)
        if kind != self.kind.name:
            raise ValueError(f'The file is the fact label of a {kind}, not of a {self.kind.name}.')
        return result


def _result(data: dict[str, Any]) -> dict[str, Any]:
    name = next((p['value'] for p in data['metadata'] if p['name'] == 'Name'), None)
    return {'FM_NAME': name or 'Unnamed',
            'JSON_CHARACTERIZATION': data,
            'TXT_CHARACTERIZATION': json_to_text(data)}

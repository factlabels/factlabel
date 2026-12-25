import pathlib

import pytest

from fmfactlabel import FMCharacterization

SECTIONS = ('metadata', 'metrics', 'analysis')
MODELS = pathlib.Path(__file__).parent / 'models'


@pytest.fixture(scope='session')
def label():
    """label('Pizzas') -> {property name: its entry in the JSON}, computed once per model."""
    cache = {}

    def get(name):
        if name not in cache:
            data = FMCharacterization.from_path(  # with time enough for busy computers
                str(MODELS / f'{name}.uvl'), time_limit=300).to_json()
            cache[name] = {p['name']: p for section in SECTIONS for p in data[section]}
        return cache[name]
    return get

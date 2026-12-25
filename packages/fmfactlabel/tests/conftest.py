import os
import pathlib
from unittest import mock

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
            with mock.patch.dict(os.environ, FMFACTLABEL_TIMEOUT='300'):  # for busy computers
                data = FMCharacterization.from_path(
                    str(MODELS / f'{name}.uvl')).to_json()
            cache[name] = {p['name']: p for section in SECTIONS for p in data[section]}
        return cache[name]
    return get

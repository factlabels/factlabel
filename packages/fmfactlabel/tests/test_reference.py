"""The complete results of the reference models, to notice any change in them.

If a change is intended: python packages/fmfactlabel/tests/test_reference.py
and review the differences with git before committing them.
"""
import json
import os
import pathlib
from unittest import mock

import pytest

from fmfactlabel import FMCharacterization

MODELS = pathlib.Path(__file__).parent / 'models'
REFERENCE = pathlib.Path(__file__).parent / 'reference'
# Its count of configurations is slow, and test_metrics.py already checks it.
LIGHT = {'Pizzas_z3_groupcardinality'}
NAMES = sorted(path.stem for path in MODELS.glob('*.uvl'))


def characterize(name):
    with mock.patch.dict(os.environ, FMFACTLABEL_TIMEOUT='300'):  # for busy computers
        data = FMCharacterization.from_path(str(MODELS / f'{name}.uvl'), name in LIGHT).to_json()
    return json.loads(json.dumps(data))


@pytest.mark.parametrize('name', NAMES)
def test_results_are_the_reference(name):
    expected = json.loads((REFERENCE / f'{name}.json').read_text(encoding='utf-8'))
    actual = characterize(name)
    assert actual.keys() == expected.keys()
    assert (actual['schema'], actual['kind']) == (expected['schema'], expected['kind'])
    for section in ('metadata', 'metrics', 'analysis'):
        assert [p['name'] for p in actual[section]] == [p['name'] for p in expected[section]]
        for new, old in zip(actual[section], expected[section]):
            assert new == old, old['name']


if __name__ == '__main__':
    REFERENCE.mkdir(exist_ok=True)
    for model in NAMES:
        text = json.dumps(characterize(model), indent=1, ensure_ascii=False)
        (REFERENCE / f'{model}.json').write_text(text + '\n', encoding='utf-8')
        print(model)

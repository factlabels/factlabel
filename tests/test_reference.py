"""The complete results of the reference models of every kind, to notice any change in them.

If a change is intended: python tests/test_reference.py [package]
and review the differences with git before committing them.
"""
import importlib
import json
import pathlib
import sys

import pytest

PACKAGES = pathlib.Path(__file__).parents[1] / 'packages'
MODELS = {f'{path.parents[2].name}/{path.stem}': path
          for path in sorted(PACKAGES.glob('*/tests/models/*'))}


def characterize(path):
    label_class = importlib.import_module(path.parents[2].name).service.label_class
    data = label_class.from_path(str(path), time_limit=300).to_json()  # for busy computers
    return json.loads(json.dumps(data))


def reference_of(path):
    return path.parents[1] / 'reference' / f'{path.stem}.json'


@pytest.mark.parametrize('name', MODELS)
def test_results_are_the_reference(name):
    expected = json.loads(reference_of(MODELS[name]).read_text(encoding='utf-8'))
    actual = characterize(MODELS[name])
    assert actual.keys() == expected.keys()
    assert (actual['schema'], actual['kind']) == (expected['schema'], expected['kind'])
    for section in ('metadata', 'metrics', 'analysis'):
        assert [p['name'] for p in actual[section]] == [p['name'] for p in expected[section]]
        for new, old in zip(actual[section], expected[section]):
            assert new == old, old['name']


if __name__ == '__main__':
    for name, model in MODELS.items():
        if len(sys.argv) == 1 or name.startswith(f'{sys.argv[1]}/'):
            text = json.dumps(characterize(model), indent=1, ensure_ascii=False)
            reference_of(model).parent.mkdir(exist_ok=True)
            reference_of(model).write_text(text + '\n', encoding='utf-8')
            print(name)

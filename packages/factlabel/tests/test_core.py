"""The core with a minimal kind of model: a text file with a task per line."""
import asyncio
import json
import math
import zipfile

import pytest

from factlabel import (UNAVAILABLE, Count, DatasetLabel, FactLabel, FactLabelError, ModelKind,
                       ModelReadError, Percentage, Service)
from factlabel.values import display


def read_tasks(path):
    with open(path, encoding='utf-8') as file:
        lines = file.read().split('\n')
    if not lines[0]:
        raise ValueError(f'{path} is empty')
    return lines


tasks = ModelKind('task list', {'.tasks': read_tasks, '.old.tasks': lambda path: ['old']})
CALLS = []


@tasks.resource
async def plan(context):
    CALLS.append(len(context.model))
    await context.report(50, 'Planning')
    return UNAVAILABLE if context.light else 10 ** (400 * len(context.model))


@tasks.metric('Tasks', 'All the tasks.')
def all_tasks(model):
    return model


@tasks.metric('Done', 'Tasks that start with x.', parent=all_tasks)
def done(model):
    return [task for task in model if task.startswith('x')]


@tasks.metric('Long', 'Done tasks with more than 5 letters, over all.', parent=done,
              ratio_of=all_tasks)
def long(model):
    return [task for task in done.compute(model) if len(task) > 5]


@tasks.metric('Average length', 'Letters per task.', parent=all_tasks)
def average_length(model):
    return sum(map(len, model)) / len(model)


@tasks.analysis('Orders', 'Ways of doing the tasks.', needs=[plan])
def orders(ways):
    return Count(ways, '≈')


@tasks.analysis('Feasible', 'Whether there is any order.', needs=[tasks.model, plan])
def feasible(model, ways):
    return ways > 0


@tasks.analysis('Endless', 'Only when a task is "forever".')
def endless(model):
    return Count(math.inf) if 'forever' in model else UNAVAILABLE


class TaskLabel(FactLabel):
    kind = tasks


def write(folder, name, *lines):
    path = folder / name
    path.write_text('\n'.join(lines), encoding='utf-8')
    return str(path)


def test_a_new_kind_only_declares_its_metrics(tmp_path):
    label = TaskLabel.from_path(write(tmp_path, 'home.tasks', 'x cook', 'x', 'wash', 'iron'))
    assert label.name == 'home'
    assert (label['Done'].size, label['Done'].ratio) == (2, 0.5)
    assert (label['Long'].size, label['Long'].ratio) == (1, 0.25)
    data = label.to_json()
    assert (data['schema'], data['kind']) == (1, 'task list')
    assert [p['name'] for p in data['metrics']] == ['Tasks', 'Done', 'Long', 'Average length']
    assert data['metrics'][2]['level'] == 2 and data['metrics'][2]['parent'] == 'Done'
    assert [p['value'] for p in data['analysis']] == ['≈ 1.00e1600', 'Yes']
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    assert '  Long: 1 (25.0%)' in str(label)


def test_a_resource_is_computed_once():
    CALLS.clear()
    TaskLabel.from_model(['a', 'b'], 'two')
    assert CALLS == [2]


def test_metrics_without_their_resource_are_left_out():
    label = TaskLabel.from_model(['a'], 'one', light=True)
    assert 'Orders' not in label and 'Feasible' not in label and 'Tasks' in label


def test_progress_only_grows():
    received = []
    asyncio.run(TaskLabel.from_model_async(['a'], 'one', on_progress=lambda *p: received.append(p)))
    assert (50, 'Obtaining analytical metrics...', 'Planning') in received
    assert [p[0] for p in received] == sorted(p[0] for p in received)


def test_wrong_declarations_are_detected():
    with pytest.raises(ValueError, match='already has'):
        tasks.metric('Tasks', 'Again.')(len)
    other = ModelKind('other', {})
    with pytest.raises(ValueError, match='not a property of the other'):
        other.metric('Part', 'Of another kind.', parent=all_tasks)(len)


def test_reading(tmp_path):
    assert TaskLabel.from_path(write(tmp_path, 'a.old.tasks', 'x')).kind.read(
        str(tmp_path / 'a.old.tasks')) == ['old']
    with pytest.raises(ModelReadError, match='Unsupported file format.*.tasks'):
        TaskLabel.from_path(write(tmp_path, 'a.txt', 'x'))
    with pytest.raises(ModelReadError) as error:
        TaskLabel.from_path(write(tmp_path, 'empty.tasks', ''))
    assert str(error.value) == 'Error reading task list from empty.tasks: empty.tasks is empty'


@pytest.mark.parametrize('value, shown', [
    (True, 'Yes'), (2.0, 2), (1.005, 1.0), (2.345678, 2.35), (None, None), ('a "b"', 'a b'),
    (math.inf, '∞'), (Count(math.inf), '∞ (inf)'), (Count(1_000_000), '1000000'),
    (Count(1_234_567, '≤'), '≤ 1.23e6'), (Count(123 * 10 ** 9998), '1.23e10000'),
    (Percentage(0), '0%'), (Percentage(0.5), '50.0%'), (Percentage(1.5e-9), '1.50e-07%')])
def test_values_are_formatted_only_to_be_shown(value, shown):
    assert display(value) == shown


def test_metadata_of_the_user():
    label = TaskLabel.from_model(['a'], 'one')
    label.set_metadata(name='Mine', author='Ada')
    assert (label.name, label['Author'].value) == ('Mine', 'Ada')
    with pytest.raises(ValueError):
        label.set_metadata(price='1')


def test_dataset_statistics_are_exact(tmp_path):
    path = tmp_path / 'lists.zip'
    with zipfile.ZipFile(path, 'w') as file:
        file.writestr('v3/a.tasks', 'x1\n2')
        file.writestr('b.tasks', 'x\nforever\nc')
        file.writestr('c.tasks', '1\n2\n3\n4\n5\n6\n7')
        file.writestr('bad.tasks', '')
        file.writestr('readme.txt', 'x')
    dataset = DatasetLabel.from_zip(TaskLabel, str(path))
    data = dataset.to_json()
    json.dumps(data, allow_nan=False)
    assert data['dataset']['models'] == ['v3/a.tasks', 'b.tasks', 'c.tasks']
    assert 'is empty' in data['dataset']['failures']['bad.tasks']
    stats = {p['name']: p['stats'] for s in ('metadata', 'metrics', 'analysis') for p in data[s]}
    assert 'Name' not in stats  # the 3 of 'v3' is not a number of the model
    t = stats['Tasks']
    assert (t['count'], t['min'], t['median'], t['max'], t['mean']) == (3, 2, 3, 7, 4)
    assert (t['q1'], t['q3'], t['min_model'], t['max_model']) == (2.5, 5, 'v3/a.tasks', 'c.tasks')
    assert t['std'] == pytest.approx(7 ** 0.5)
    assert stats['Done']['ratio'] == 0.28
    assert (stats['Orders']['min'], stats['Orders']['max']) == ('1.00e800', '1.00e2800')
    assert (stats['Orders']['approximated'], stats['Feasible']['mean']) == (3, 1)
    assert (stats['Endless']['infinite'], stats['Endless']['max']) == (1, None)


def test_dataset_errors(tmp_path):
    with pytest.raises(ModelReadError, match='not a valid ZIP'):
        DatasetLabel.from_zip(TaskLabel, write(tmp_path, 'a.zip', 'text'))
    with zipfile.ZipFile(tmp_path / 'none.zip', 'w') as file:
        file.writestr('readme.txt', 'x')
    with pytest.raises(ModelReadError, match='there are no files .tasks'):
        DatasetLabel.from_zip(TaskLabel, str(tmp_path / 'none.zip'))


def test_saved_labels(tmp_path):
    service = Service(TaskLabel)
    data = TaskLabel.from_model(['a'], 'one').to_json()
    assert service.load_characterization(data)['FM_NAME'] == 'one'
    previous = {key: value for key, value in data.items() if key not in ('schema', 'kind')}
    assert service.load_characterization(previous)['JSON_CHARACTERIZATION'] == previous
    with pytest.raises(ValueError, match='of a feature model, not of a task list'):
        service.load_characterization(data | {'kind': 'feature model'})
    with pytest.raises(ValueError, match='not a fact label'):
        service.load_characterization({'metadata': []})


def test_errors_have_a_common_base():
    assert issubclass(ModelReadError, FactLabelError)

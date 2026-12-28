"""The core with a minimal kind of model: a text file with a task per line."""
import asyncio
import json
import math
import multiprocessing
import os
import time
import zipfile

import pytest

from factlabel import (UNAVAILABLE, Count, DatasetLabel, FactLabel, FactLabelError, ModelKind,
                       ModelReadError, Percentage, Service)
from factlabel import cli, processes
from factlabel import dataset as dataset_module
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
    return UNAVAILABLE if 'chaos' in context.model else 10 ** (400 * len(context.model))


@tasks.metadata('Colour', 'Red if it is endless.')
def colour(model):
    return 'red' if 'forever' in model else 'blue'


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
    label = TaskLabel.from_model(['chaos'], 'one')
    assert 'Orders' not in label and 'Feasible' not in label and 'Tasks' in label


def test_light_label_only_has_the_structure():
    CALLS.clear()
    label, full = (TaskLabel.from_model(['a', 'xb'], 'two', light) for light in (True, False))
    assert label.to_json() == full.to_json() | {'analysis': []}
    assert CALLS == [2]  # only the full one
    assert 'ANALYSIS' not in str(label)
    assert Service(TaskLabel).load_characterization(label.to_json())['name'] == 'two'


def test_light_label_has_the_analysis_that_is_quick():
    kind = ModelKind('list', {})
    seen = []

    @kind.resource
    async def way(context):
        seen.append(context.light)
        context.out_of_time = True
        return 1

    kind.analysis('Quick', '', needs=[way], light=True)(lambda x: x)
    kind.analysis('Slow', '')(lambda model: 1 / 0)
    label = type('L', (FactLabel,), {'kind': kind}).from_model([], 'one', light=True)
    assert 'Quick' in label and 'Slow' not in label
    assert seen == [True] and not label.out_of_time


def test_light_dataset_is_analysed_in_processes(lists_zip, monkeypatch):
    in_processes = DatasetLabel.from_zip(TaskLabel, lists_zip, light=True)
    monkeypatch.setattr(processes, 'available', lambda: False)
    here = DatasetLabel.from_zip(TaskLabel, lists_zip, light=True)
    assert in_processes.to_json() == here.to_json()
    assert list(here.labels) == ['v3/a.tasks', 'b.tasks', 'c.tasks'] and here.failures


def test_a_process_that_dies_or_is_cancelled():
    with pytest.raises(FactLabelError, match='ended unexpectedly'):
        asyncio.run(processes.run(os._exit, 1))

    async def cancel():
        await asyncio.wait_for(processes.run(time.sleep, 60), 0.2)

    with pytest.raises(TimeoutError):
        asyncio.run(cancel())
    assert not multiprocessing.active_children()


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


@pytest.fixture
def lists_zip(tmp_path):
    path = tmp_path / 'lists.zip'
    with zipfile.ZipFile(path, 'w') as file:
        file.writestr('v3/a.tasks', 'x1\n2')
        file.writestr('b.tasks', 'x\nforever\nc')
        file.writestr('c.tasks', '1\n2\n3\n4\n5\n6\n7')
        file.writestr('bad.tasks', '')
        file.writestr('readme.txt', 'x')
    return str(path)


def test_dataset_statistics_are_exact(lists_zip):
    dataset = DatasetLabel.from_zip(TaskLabel, lists_zip)
    data = dataset.to_json()
    json.dumps(data, allow_nan=False)
    assert data['dataset']['models'] == ['v3/a.tasks', 'b.tasks', 'c.tasks']
    assert 'is empty' in data['dataset']['failures']['bad.tasks']
    stats = {p['name']: p['stats'] for s in ('metrics', 'analysis') for p in data[s]}
    t = stats['Tasks']
    assert (t['count'], t['min'], t['median'], t['max'], t['mean']) == (3, 2, 3, 7, 4)
    assert (t['q1'], t['q3'], t['min_model'], t['max_model']) == (2.5, 5, 'v3/a.tasks', 'c.tasks')
    assert t['std'] == pytest.approx(7 ** 0.5)
    assert stats['Done']['ratio'] == 0.28
    assert (stats['Orders']['min'], stats['Orders']['max']) == ('1.00e800', '1.00e2800')
    assert (stats['Orders']['approximated'], stats['Feasible']['mean']) == (3, 1)
    assert (stats['Endless']['infinite'], stats['Endless']['max']) == (1, None)


def test_dataset_is_shown_as_a_label(lists_zip):
    service, received = Service(TaskLabel), []
    result = asyncio.run(service.characterize_file(
        lists_zip, {'inputName': 'My lists', 'inputYear': '2026'}, False,
        lambda *progress: received.append(progress)))
    data = result['label']
    metadata = {p['name']: p['value'] for p in data['metadata']}
    assert (result['name'], data['dataset']['name'], metadata['Year']) == ('My lists',) * 2 + ('2026',)
    assert (metadata['Models'], metadata['Colour']) == (3, 'blue (2); red (1)')
    shown = {p['name']: p for s in ('metrics', 'analysis') for p in data[s]}
    assert shown['Tasks']['value'] == '3 [2 – 7]'
    assert (shown['Done']['value'], shown['Done']['ratio']) == ('1 [0 – 1]', 0.28)
    assert shown['Long']['value'] == '0'  # the same in all of them
    assert shown['Orders']['value'] == '1.00e1200 [1.00e800 – 1.00e2800]'
    assert (shown['Feasible']['value'], shown['Endless']['value']) == ('Yes in 3 of 3', '∞')
    rows = {row['name']: row['value'] for row in shown['Tasks']['summary']}
    assert (rows['Models'], rows['Maximum'], rows['Quartiles']) == ('3 of 3', '7 (c.tasks)', '2.5 – 5')
    assert {'name': 'Estimated', 'value': 'in 3 models'} in shown['Orders']['summary']
    assert {'name': 'Models', 'value': '1 of 3'} in shown['Endless']['summary']
    assert 'Tasks: 3 [2 – 7]' in result['text']
    assert [p[0] for p in received] == sorted(p[0] for p in received)
    assert ('Analysing model 4 of 4...', 'bad.tasks') in [p[1:] for p in received]
    assert service.load_characterization(json.loads(json.dumps(data))) == result


def test_models_of_a_dataset_are_analysed_at_the_same_time(lists_zip, monkeypatch):
    active, most = 0, 0

    async def slow(path, *options):
        nonlocal active, most
        active += 1
        most = max(most, active)
        await asyncio.sleep(0.01 if path.endswith('c.tasks') else 0.03)
        active -= 1
        return await original(path, *options)

    original = TaskLabel.from_path_async
    monkeypatch.setattr(TaskLabel, 'from_path_async', slow)
    monkeypatch.setattr(dataset_module, 'default_workers', lambda light: 2)
    dataset = DatasetLabel.from_zip(TaskLabel, lists_zip)
    assert most == 2
    assert list(dataset.labels) == ['v3/a.tasks', 'b.tasks', 'c.tasks']  # in the order of the file


def test_a_dataset_can_be_cancelled(lists_zip, monkeypatch):
    started = []

    async def endless(path, *_):
        started.append(path)
        await asyncio.sleep(3600)

    async def cancel():
        task = asyncio.ensure_future(DatasetLabel.from_zip_async(TaskLabel, lists_zip))
        await asyncio.sleep(0.2)
        task.cancel()
        await task

    monkeypatch.setattr(TaskLabel, 'from_path_async', endless)
    monkeypatch.setattr(dataset_module, 'default_workers', lambda light: 1)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancel())
    assert len(started) == 1


@pytest.mark.parametrize('form, seconds', [
    ({}, 30), ({'timeLimit': 'default', 'timeLimitMinutes': '9'}, 30),
    ({'timeLimit': 'minutes', 'timeLimitMinutes': '2.5'}, 150), ({'timeLimit': 'none'}, math.inf)])
def test_time_limit_of_the_form(tmp_path, monkeypatch, form, seconds):
    received = []

    async def read(path, light, on_progress, time_limit):
        received.append(time_limit)
        return await TaskLabel.from_model_async(['a'], 'one')

    monkeypatch.setattr(TaskLabel, 'from_path_async', read)
    asyncio.run(Service(TaskLabel).characterize_file('a.tasks', form))
    assert received == [seconds]


@pytest.mark.parametrize('minutes', ['', '0', '-1', 'x', 'nan', 'inf'])
def test_wrong_time_limits(minutes):
    with pytest.raises(ValueError, match='number of minutes'):
        asyncio.run(Service(TaskLabel).characterize_file(
            'a.tasks', {'timeLimit': 'minutes', 'timeLimitMinutes': minutes}))


def test_what_ran_out_of_time_is_told(lists_zip, capsys):
    @tasks.resource
    async def out_of_time(context):
        context.out_of_time = context.time_left < 0
        return UNAVAILABLE

    object.__setattr__(orders, 'needs', (out_of_time,))  # it is frozen
    try:
        assert 'out_of_time' not in TaskLabel.from_model(['a'], 'one', time_limit=math.inf).to_json()
        assert TaskLabel.from_model(['a'], 'one', time_limit=1e-9).to_json()['out_of_time']
        assert cli.main(TaskLabel, [lists_zip, '--time-limit', '1e-9']) == 0
        assert 'time limit was reached' in capsys.readouterr().err
    finally:
        object.__setattr__(orders, 'needs', (plan,))


def test_command_line(lists_zip, tmp_path, capsys):
    output = tmp_path / 'label.json'
    assert cli.main(TaskLabel, [lists_zip, '--author', 'Ada', '-o', str(output)]) == 0
    printed = capsys.readouterr()
    assert 'Author: Ada' in printed.out and 'Tasks: 3 [2 – 7]' in printed.out
    assert 'bad.tasks is not included' in printed.err
    assert json.loads(output.read_text(encoding='utf-8'))['dataset']['name'] == 'lists'
    assert cli.main(TaskLabel, [str(tmp_path / 'missing.tasks')]) == 1
    assert 'missing.tasks' in capsys.readouterr().err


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
    assert service.load_characterization(data)['name'] == 'one'
    previous = {key: value for key, value in data.items() if key not in ('schema', 'kind')}
    assert service.load_characterization(previous)['label'] == previous
    with pytest.raises(ValueError, match='of a feature model, not of a task list'):
        service.load_characterization(data | {'kind': 'feature model'})
    with pytest.raises(ValueError, match='not a fact label'):
        service.load_characterization({'metadata': []})


def test_errors_have_a_common_base():
    assert issubclass(ModelReadError, FactLabelError)


def test_a_kind_that_was_renamed_opens_its_previous_labels():
    renamed = ModelKind('new name', {}, former_names=['old name'])

    class Label(FactLabel):
        kind = renamed

    data = {'metadata': [{'name': 'Name', 'value': 'x'}], 'metrics': [{'name': 'M', 'value': 1}],
            'analysis': []}
    for name in ('old name', 'new name'):
        assert Service(Label).load_characterization(data | {'kind': name})['name'] == 'x'
    with pytest.raises(ValueError, match='of a other, not of a new name'):
        Service(Label).load_characterization(data | {'kind': 'other'})

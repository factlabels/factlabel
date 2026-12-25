import asyncio
import functools
import http.server
import json
import pathlib
import sys
import threading
import zipfile

import pytest

ROOT = pathlib.Path(__file__).parents[2]
MODELS = ROOT / 'packages' / 'fmfactlabel' / 'tests' / 'models'

sys.path.insert(0, str(ROOT / 'server'))

from fmfactlabel import FMCharacterization, service  # noqa: E402

flask_app = pytest.importorskip('flask_app')


@pytest.fixture
def client():
    return flask_app.app.test_client()


@pytest.fixture
def models_url():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(
        ('127.0.0.1', 0), functools.partial(Handler, directory=str(MODELS)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown()


def events(response):
    lines = response.get_data(as_text=True).splitlines()
    return [json.loads(line[len('data: '):]) for line in lines if line.startswith('data: ')]


def upload(client, filename, **form):
    with open(MODELS / 'Pizzas.uvl', 'rb') as file:
        return events(client.post('/', data={'inputModel': (file, filename), **form}))


def test_upload_reports_progress_and_result(client):
    received = upload(client, 'Pizzas.uvl', inputAuthor='Ada', inputYear='2026')
    percentages = [e['p'] for e in received if e['type'] == 'progress']
    assert percentages == sorted(percentages) and len(percentages) > 4
    data = received[-1]['data']
    metadata = {p['name']: p['value'] for p in data['label']['metadata']}
    assert received[-1]['type'] == 'final'
    assert (data['name'], metadata['Author'], metadata['Year']) == ('Pizzas', 'Ada', '2026')


@pytest.mark.parametrize('filename', ['../../escaped.uvl', '/tmp/escaped.uvl'])
def test_upload_does_not_choose_the_folder(client, filename):
    before = set(pathlib.Path.cwd().iterdir())
    assert upload(client, filename)[-1]['type'] == 'final'
    assert set(pathlib.Path.cwd().iterdir()) == before
    assert not pathlib.Path('/tmp/escaped.uvl').exists()
    assert not (pathlib.Path.cwd() / '../../escaped.uvl').exists()


def test_errors_are_sent(client):
    received = upload(client, 'Pizzas.txt')
    assert received[-1]['type'] == 'error' and 'Unsupported' in received[-1]['msg']
    assert client.post('/').status_code == 400
    assert client.post('/fromURL', json={}).status_code == 400


def test_saved_label_can_be_loaded_again(client, tmp_path):
    data = FMCharacterization.from_path(str(MODELS / 'Pizzas.uvl')).to_json()
    path = tmp_path / 'label.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    with open(path, 'rb') as file:
        received = events(client.post('/uploadJSON', data={'inputCharacterization': (file, 'l.json')}))
    assert received[-1]['data']['label'] == data
    with pytest.raises(ValueError):
        service.load_characterization([1, 2])


@pytest.fixture
def models_zip(tmp_path):
    path = tmp_path / 'models.zip'
    with zipfile.ZipFile(path, 'w') as file:
        file.write(MODELS / 'Pizzas.uvl', 'Pizzas.uvl')
        file.write(MODELS / 'Truck.uvl', 'trucks/Truck.uvl')
        file.writestr('broken.uvl', 'this is not a model')
    return path


def test_dataset(client, models_zip):
    received = events(client.post('/', data={'inputModel': (models_zip.open('rb'), 'models.zip'),
                                             'inputAuthor': 'Ada'}))
    label = received[-1]['data']['label']
    assert received[-1]['data']['name'] == label['dataset']['name'] == 'models'
    assert label['dataset']['models'] == ['Pizzas.uvl', 'trucks/Truck.uvl']
    assert list(label['dataset']['failures']) == ['broken.uvl']
    assert any('model 3 of 3' in e.get('m', '') for e in received)


def test_analysis_stops_when_the_client_leaves(client, monkeypatch):
    started, stopped = threading.Event(), threading.Event()

    async def endless(*_):
        started.set()
        try:
            await asyncio.sleep(3600)
        finally:
            stopped.set()

    monkeypatch.setattr(service, 'characterize_file', endless)
    monkeypatch.setattr(flask_app, 'KEEP_ALIVE_SECONDS', 0.01)
    with open(MODELS / 'Pizzas.uvl', 'rb') as file:
        response = client.post('/', data={'inputModel': (file, 'Pizzas.uvl')}, buffered=False)
    assert next(response.response).startswith(b':')  # nothing to say, but it is sent
    assert started.wait(5) and not stopped.is_set()
    response.close()
    assert stopped.wait(5)


def test_from_url(client, models_url):
    received = events(client.post('/fromURL', json={'url': f'{models_url}/Pizzas.uvl?token=x'}))
    assert received[-1]['type'] == 'final'
    assert received[-1]['data']['name'] == 'Pizzas'
    assert FMCharacterization.from_url(f'{models_url}/Truck.uvl').name == 'Truck'


def test_local_files_cannot_be_read_by_url(client):
    received = events(client.post('/fromURL', json={'url': (MODELS / 'Pizzas.uvl').as_uri()}))
    assert received[-1]['type'] == 'error'

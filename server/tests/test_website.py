"""The pages, and the version for the browser."""
import json
import pathlib
import re
import subprocess
import sys

import pytest

SERVER = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(SERVER))

website = pytest.importorskip('website')
flask_app = pytest.importorskip('flask_app')
KINDS = [path.parent.name for path in (SERVER.parent / 'web').glob('*/site.json')]


def config_of(page):
    return json.loads(re.search(r'id="config">(.*?)</script>', page).group(1))


@pytest.mark.parametrize('kind', KINDS)
def test_every_file_of_the_page_exists(kind):
    site = website.Website(kind)
    page = site.index()
    files = re.findall(r'(?:src|href)="static/([^"]+)"', page)
    assert len(files) >= 4
    for file in files:
        assert (site.static_folder(file) / file).is_file(), file
    assert f"<title>{site.site['title']}</title>" in page
    assert '{%' not in page and page.count('<form') == page.count('</form>') == 2
    assert config_of(page)['browser'] is None and 'pyodide' not in page


@pytest.mark.parametrize('kind', KINDS)
def test_every_kind_has_its_application(kind):
    client = flask_app.create_app(kind).test_client()
    page = client.get('/').get_data(as_text=True)
    site = website.Website(kind)
    accepted = site.site['model']['accept'].split(',')
    assert accepted[-1] == '.zip' and all(site.service().kind.reads(f'x{e}') for e in accepted[:-1])
    assert site.site['title'] in page and client.get('/static/js/main.js').status_code == 200
    names = {p.name for p in site.service().kind.properties}
    assert set(site.site['rules_before']) <= names


def test_the_interface_does_not_know_the_kinds():
    code = [path for path in website.UI.rglob('*') if path.suffix in ('.ts', '.html', '.css')
            and 'node_modules' not in path.parts]
    for path in code:
        assert not re.search(r'uvl|flamapy|feature model|class diagram|\b(FM|UML)\b', path.read_text(), re.I), path


def test_the_server_only_serves_the_static_files():
    client = flask_app.app.test_client()
    assert client.get('/').status_code == 200
    assert client.get('/static/js/main.js').status_code == 200
    assert client.get('/static/img/favicon.ico').status_code == 200
    for path in ('/site.json', '/static/../site.json', '/static/%2e%2e/site.json', '/server/website.py'):
        assert client.get(path).status_code == 404, path


def test_a_changed_download_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(website, 'CACHE', tmp_path)
    file = tmp_path / 'source'
    file.write_text('changed')
    with pytest.raises(ValueError, match='not the expected file'):
        website.download(file.as_uri(), '0' * 64)


def test_the_target_is_never_overwritten(tmp_path):
    (tmp_path / 'mine.txt').write_text('x')
    result = subprocess.run([sys.executable, SERVER / 'website.py', 'fm', tmp_path],
                            capture_output=True, text=True)
    assert result.returncode and 'is not empty' in result.stderr

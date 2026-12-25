"""The browser version installs its own wheels: they must match the code and the page."""
import re
import json
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
WEB = ROOT / 'web' / 'fm'
PACKAGE = ROOT / 'packages' / 'fmfactlabel'
WHEELS = WEB / 'flamapy'
VERSION = tomllib.loads((PACKAGE / 'pyproject.toml').read_text())['project']['version']


def test_the_page_installs_exactly_the_bundled_wheels():
    bundled = {wheel.name for wheel in WHEELS.glob('*.whl')}
    for script in ('src/PyodideEngine.ts', 'static/js/PyodideEngine.js'):
        code = (WEB / script).read_text()
        assert set(re.findall(r'"flamapy/([^"]+\.whl)"', code)) == bundled, script


def test_the_bundled_fmfactlabel_is_the_current_code():
    """If it fails: python -m build --wheel --outdir web/fm/flamapy packages/fmfactlabel"""
    with zipfile.ZipFile(WHEELS / f'fmfactlabel-{VERSION}-py3-none-any.whl') as wheel:
        bundled = {name: wheel.read(name) for name in wheel.namelist() if name.endswith('.py')}
    source = {f'fmfactlabel/{path.name}': path.read_bytes()
              for path in (PACKAGE / 'src' / 'fmfactlabel').glob('*.py')}
    assert bundled == source


def test_the_web_shows_the_version_of_the_package():
    for name in ('config.json', 'package.json'):
        assert json.loads((WEB / name).read_text())['version'] == VERSION, name


def test_the_pages_included_by_the_index_exist():
    included = re.findall(r'data-include="([^"]+)"', (WEB / 'index.html').read_text())
    assert included
    assert [page for page in included if not (WEB / page).is_file()] == []

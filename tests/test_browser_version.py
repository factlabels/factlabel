"""The browser version installs its own wheels: they must match the code and the page."""
import re
import json
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
WEB = ROOT / 'web' / 'fm'
PACKAGES = ROOT / 'packages'
WHEELS = WEB / 'flamapy'


def version(package):
    return tomllib.loads((PACKAGES / package / 'pyproject.toml').read_text())['project']['version']


def test_the_page_installs_exactly_the_bundled_wheels():
    bundled = {wheel.name for wheel in WHEELS.glob('*.whl')}
    for script in ('src/PyodideEngine.ts', 'static/js/PyodideEngine.js'):
        code = (WEB / script).read_text()
        assert set(re.findall(r'"flamapy/([^"]+\.whl)"', code)) == bundled, script


@pytest.mark.parametrize('package', ['factlabel', 'fmfactlabel'])
def test_the_bundled_packages_are_the_current_code(package):
    """If it fails: python -m build --wheel --outdir web/fm/flamapy packages/<package>"""
    wheel_path = WHEELS / f'{package}-{version(package)}-py3-none-any.whl'
    with zipfile.ZipFile(wheel_path) as wheel:
        bundled = {name: wheel.read(name) for name in wheel.namelist() if name.endswith('.py')}
    source = {f'{package}/{path.name}': path.read_bytes()
              for path in (PACKAGES / package / 'src' / package).glob('*.py')}
    assert bundled == source


def test_the_web_shows_the_version_of_the_package():
    for name in ('config.json', 'package.json'):
        assert json.loads((WEB / name).read_text())['version'] == version('fmfactlabel'), name


def test_the_pages_included_by_the_index_exist():
    included = re.findall(r'data-include="([^"]+)"', (WEB / 'index.html').read_text())
    assert included
    assert [page for page in included if not (WEB / page).is_file()] == []

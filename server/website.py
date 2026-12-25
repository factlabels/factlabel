"""The website of a kind of model: the shared interface (web/ui) with its own files (web/<kind>).

The server uses it to answer, and the command exports the version that runs in the browser alone:

    python server/website.py fm dist/fm
"""
import argparse
import hashlib
import importlib
import json
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from importlib.metadata import version
from typing import Any, Iterator, Optional

import jinja2

from factlabel import DEFAULT_TIME_LIMIT, Service

ROOT = pathlib.Path(__file__).resolve().parent.parent
UI = ROOT / 'web' / 'ui'
CACHE = ROOT / 'dist' / 'wheels'  # downloaded and built packages, to export faster
PYODIDE_VERSION = '314.0.8'


class Website:
    def __init__(self, kind: str) -> None:
        self.folder = ROOT / 'web' / kind
        self.site = json.loads((self.folder / 'site.json').read_text(encoding='utf-8'))
        self._pages = jinja2.Environment(loader=jinja2.FileSystemLoader([self.folder, UI]),
                                         autoescape=True)

    def service(self) -> Service:
        """That of the Python package of the kind of model."""
        return importlib.import_module(self.site['service']).service

    def index(self, browser: Optional[dict[str, Any]] = None) -> str:
        config = {'title': self.site['title'], 'version': version(self.site['service']),
                  'rules_before': self.site['rules_before'], 'browser': browser,
                  'time_limit': round(DEFAULT_TIME_LIMIT)}
        return self._pages.get_template('index.html').render(site=self.site, config=config)

    def static_folder(self, path: str) -> pathlib.Path:
        """Where the static file is: the site may replace those of the interface."""
        own = self.folder / 'static'
        return own if (own / path).is_file() else UI / 'static'

    def export(self, target: pathlib.Path) -> None:
        """Write the version for the browser, that only needs a server of static files."""
        options = self.site['browser']
        wheels = list(find_wheels(self.site['service'], options))
        shutil.copytree(UI / 'static', target / 'static')
        shutil.copytree(self.folder / 'static', target / 'static', dirs_exist_ok=True)
        (target / 'wheels').mkdir()
        for wheel in wheels:
            shutil.copy(wheel, target / 'wheels')
        browser = {'pyodide': PYODIDE_VERSION, 'pyodide_packages': options['pyodide_packages'],
                   'wheels': [f'wheels/{wheel.name}' for wheel in wheels],
                   'service': self.site['service']}
        (target / 'index.html').write_text(self.index(browser), encoding='utf-8')


def find_wheels(service: str, options: dict[str, Any]) -> Iterator[pathlib.Path]:
    """The packages to install in the browser, in order. Their versions are those of uv.lock, so
    the browser and the server use the same ones."""
    lock = tomllib.loads((ROOT / 'uv.lock').read_text(encoding='utf-8'))
    locked = {package['name']: package for package in lock['package']}
    for name in ['pyodide-http', *options['wheels']]:
        yield locked_wheel(locked[name])
    for file in options['files']:
        yield download(file['url'], file['sha256'])
    for name in ('factlabel', service):  # always built again: their code may have changed
        yield build(ROOT / 'packages' / name)


def locked_wheel(package: dict[str, Any]) -> pathlib.Path:
    for wheel in package.get('wheels', []):
        if wheel['url'].endswith('-none-any.whl'):
            return download(wheel['url'], wheel['hash'].removeprefix('sha256:'))
    prefix = f"{package['name'].replace('-', '_')}-{package['version']}-"
    built = [path for path in CACHE.glob('*-none-any.whl') if path.name.startswith(prefix)]
    if built:
        return built[0]
    source = download(package['sdist']['url'], package['sdist']['hash'].removeprefix('sha256:'))
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(source) as file:
            file.extractall(folder, filter='data')
        return build(next(pathlib.Path(folder).iterdir()))


def download(url: str, sha256: str) -> pathlib.Path:
    path = CACHE / url.rpartition('/')[2]
    if not path.is_file():
        with urllib.request.urlopen(url, timeout=60) as response:
            content = response.read()
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        path.unlink()
        raise ValueError(f'{url} is not the expected file.')
    return path


def build(source: pathlib.Path) -> pathlib.Path:
    """Build the wheel of a package. It has to be only Python, to work in the browser."""
    with tempfile.TemporaryDirectory() as folder:
        copy = pathlib.Path(folder) / 'source'  # not to use nor leave anything in its folder
        shutil.copytree(source, copy, ignore=shutil.ignore_patterns(
            'build', 'tests', '__pycache__', '*.egg-info'))
        result = subprocess.run([sys.executable, '-m', 'build', '--wheel', '--outdir', folder, copy],
                                capture_output=True, text=True)
        wheels = list(pathlib.Path(folder).glob('*-none-any.whl'))
        if not wheels:
            raise RuntimeError(f'{source.name} has no wheel for the browser.\n{result.stdout}'
                               f'{result.stderr}')
        CACHE.mkdir(parents=True, exist_ok=True)
        return pathlib.Path(shutil.copy(wheels[0], CACHE))


def main() -> None:
    parser = argparse.ArgumentParser(description='Export a website that runs in the browser.')
    parser.add_argument('kind', help='folder in web/, for example fm')
    parser.add_argument('target', type=pathlib.Path, help='new or empty folder')
    options = parser.parse_args()
    if options.target.exists() and any(options.target.iterdir()):
        parser.error(f'{options.target} is not empty.')
    Website(options.kind).export(options.target)
    print(f'Exported to {options.target}. To try it: python -m http.server -d {options.target}')


if __name__ == '__main__':
    main()

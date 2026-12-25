"""Models that come in a URL or in a ZIP file."""
import pathlib
import urllib.request
import zipfile
from typing import Callable, Iterator
from urllib.parse import unquote, urlparse

from .exceptions import ModelReadError

DOWNLOAD_TIMEOUT = 30  # seconds
MAX_DOWNLOAD_BYTES = 50 * 2**20
MAX_UNZIPPED_BYTES = 500 * 2**20


def download(url: str, folder: str) -> str:
    """Download the file of a URL into the folder, with its own name, and return its path.

    Only http(s): urllib would also open the files of this machine (file://).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        raise ModelReadError(f'Only http and https URLs are supported: {url}')
    filename = pathlib.PurePosixPath(unquote(parsed.path)).name
    if not filename:
        raise ModelReadError(f'The URL does not name a file: {url}')
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as response:
        content = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(content) > MAX_DOWNLOAD_BYTES:
        raise ModelReadError(f'The file is larger than {MAX_DOWNLOAD_BYTES // 2**20} MiB: {url}')
    path = pathlib.Path(folder) / filename
    path.write_bytes(content)
    return str(path)


def unzip(path: str, folder: str, accepts: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
    """Extract the accepted files one by one: (name in the ZIP, path of the file)."""
    with open_zip(path) as file:
        entries = [e for e in file.infolist() if not e.is_dir() and accepts(e.filename)
                   and not e.filename.startswith('__MACOSX/')]
        if sum(e.file_size for e in entries) > MAX_UNZIPPED_BYTES:
            raise ModelReadError(
                f'The models take more than {MAX_UNZIPPED_BYTES // 2**20} MiB unzipped.')
        for entry in entries:
            yield entry.filename, file.extract(entry, folder)


def open_zip(path: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as error:
        raise ModelReadError(f'{pathlib.PurePath(path).name} is not a valid ZIP file.') from error


def model_name(path: str) -> str:
    """The file name without its folders and extensions: models/pizzas.gfm.json -> pizzas"""
    return pathlib.PurePath(path).name.split('.')[0]

"""The files that have a model in XMI: those of UML 2, MagicDraw and Umbrello."""
import tarfile
import zipfile

from factlabel import FactLabelError
from factlabel.files import MAX_UNZIPPED_BYTES, open_zip

from .uml_model import ClassDiagram, Diagram
from .umbrello import is_umbrello, read_umbrello
from .xmi_diagrams import read_document
from .xmi_document import PACKAGES, Document, Node, is_uml, local, parse

MAGICDRAW = 'MagicDraw (UML 2 XMI)'
# The parts of a project of MagicDraw. Its other files are its pictures and its options.
MAIN_PART, SHARED_PART = (f'com.nomagic.magicdraw.uml_model.{name}'
                          for name in ('model', 'shared_model'))


def read_xmi(path: str) -> ClassDiagram | Diagram:
    return _read(parse(path))


def read_mdxml(path: str) -> ClassDiagram | Diagram:
    return read_document(Document(parse(path), MAGICDRAW))


def read_mdzip(path: str) -> ClassDiagram | Diagram:
    """A project of MagicDraw, or of the tools of its family (Cameo)."""
    with open_zip(path) as file:
        names = [name for name in (MAIN_PART, SHARED_PART) if name in file.namelist()]
        if not names:  # until version 17 it was only a compressed .mdxml
            names = [e.filename for e in file.infolist() if not e.is_dir()][:1]
        if sum(file.getinfo(name).file_size for name in names) > MAX_UNZIPPED_BYTES:
            raise FactLabelError(f'it takes more than {MAX_UNZIPPED_BYTES // 2**20} MiB unzipped')
        roots = [_parse_part(file, name) for name in names]
    if not roots:
        raise FactLabelError('it is empty')
    main = roots[0]
    model = next((e for e in main.iter() if is_uml(e) and local(e.tag) in PACKAGES), main)
    for root in roots[1:]:  # the packages that the project shares with others are also its own
        for package in (e for e in root if is_uml(e) and local(e.tag) in PACKAGES):
            package.set('{http://www.omg.org/spec/XMI/20131001}type', f'uml:{local(package.tag)}')
            package.tag = 'packagedElement'
            model.append(package)
    return read_document(Document(main, MAGICDRAW))


def _parse_part(file: zipfile.ZipFile, name: str) -> Node:
    with file.open(name) as part:
        return parse(part)


def read_compressed_umbrello(path: str) -> ClassDiagram | Diagram:
    """Umbrello can save its .xmi in a .tgz or in a .tar.bz2."""
    try:
        with tarfile.open(path) as archive:
            for member in archive:
                if member.isfile() and member.name.lower().endswith('.xmi'):
                    if member.size > MAX_UNZIPPED_BYTES:
                        raise FactLabelError(
                            f'it takes more than {MAX_UNZIPPED_BYTES // 2**20} MiB unzipped')
                    content = archive.extractfile(member)
                    assert content is not None
                    return _read(parse(content))
    except (tarfile.TarError, EOFError) as error:
        raise FactLabelError(f'it is not a valid compressed file ({error})') from error
    raise FactLabelError('it has no .xmi file')


def _read(root: Node) -> ClassDiagram | Diagram:
    if is_umbrello(root):
        return read_umbrello(root)
    is_magicdraw = any('MagicDraw' in text for child in root for text in (
        child.get('extender', ''), *(e.text or '' for e in child if local(e.tag) == 'exporter')))
    return read_document(Document(root, MAGICDRAW) if is_magicdraw else Document(root))

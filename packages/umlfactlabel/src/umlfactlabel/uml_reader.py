from typing import Callable

from factlabel import UNAVAILABLE, Context, FactLabelError, ModelKind, Resource

from .mermaid_reader import read_mermaid
from .plantuml_reader import read_plantuml
from .uml_model import ClassDiagram, Diagram, DiagramType
from .xmi_files import read_compressed_umbrello, read_mdxml, read_mdzip, read_xmi
from .yuml_reader import read_yuml

AnyDiagram = ClassDiagram | Diagram


def _with(reader: Callable[[str], AnyDiagram]) -> Callable[[str], AnyDiagram]:
    def read(path: str) -> AnyDiagram:
        diagram = reader(path)
        if not (diagram.classifiers if isinstance(diagram, ClassDiagram) else diagram.elements):
            raise FactLabelError('it has no elements of any UML diagram')
        return diagram
    return read


uml_diagrams = ModelKind('UML diagram', {
    '.uml': _with(read_xmi),
    '.xmi': _with(read_xmi),
    '.xmi.tgz': _with(read_compressed_umbrello),
    '.xmi.tar.bz2': _with(read_compressed_umbrello),
    '.mdxml': _with(read_mdxml),
    '.mdzip': _with(read_mdzip),
    '.mmd': _with(read_mermaid),
    '.mermaid': _with(read_mermaid),
    '.pu': _with(read_plantuml),
    '.puml': _with(read_plantuml),
    '.plantuml': _with(read_plantuml),
    '.yuml': _with(read_yuml),
}, former_names=['UML class diagram'])


def only_of(*types: DiagramType) -> Resource:
    """The diagram, if it is of one of the types: the metrics that need it are left out of the
    labels of the others."""
    async def diagram(context: Context) -> AnyDiagram:
        return context.model if context.model.type in types else UNAVAILABLE
    return uml_diagrams.resource(diagram)


class_diagram = only_of(DiagramType.CLASS)

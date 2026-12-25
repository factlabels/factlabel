from typing import Callable

from factlabel import FactLabelError, ModelKind

from .mermaid_reader import read_mermaid
from .plantuml_reader import read_plantuml
from .uml_model import ClassDiagram
from .xmi_reader import read_xmi


def _with(reader: Callable[[str], ClassDiagram]) -> Callable[[str], ClassDiagram]:
    def read(path: str) -> ClassDiagram:
        diagram = reader(path)
        if not diagram.classifiers:
            raise FactLabelError('it has no classes nor interfaces. Only the class diagrams are '
                                 'analysed')
        return diagram
    return read


class_diagrams = ModelKind('UML class diagram', {
    '.uml': _with(read_xmi),
    '.xmi': _with(read_xmi),
    '.mmd': _with(read_mermaid),
    '.mermaid': _with(read_mermaid),
    '.pu': _with(read_plantuml),
    '.puml': _with(read_plantuml),
    '.plantuml': _with(read_plantuml),
})

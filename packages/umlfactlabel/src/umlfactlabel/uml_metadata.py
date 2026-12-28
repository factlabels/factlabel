from typing import Any

from factlabel import UNAVAILABLE

from .uml_reader import AnyDiagram, uml_diagrams


@uml_diagrams.metadata('Diagram type', 'Type of the diagram, one of the 14 of UML 2.5.')
def diagram_type(diagram: AnyDiagram) -> str:
    return diagram.type.value


@uml_diagrams.metadata('Classification', 'Whether the diagram is structural (what the system '
                       'has) or behavioral (what it does), and, if it is behavioral, whether it is '
                       'an interaction diagram.')
def classification(diagram: AnyDiagram) -> str:
    return diagram.type.classification


@uml_diagrams.metadata('Also in the model', 'Other diagrams whose elements the file also has. '
                       'The label is about the main one.')
def others(diagram: AnyDiagram) -> Any:
    return ', '.join(type_.value for type_ in diagram.others) or UNAVAILABLE


@uml_diagrams.metadata('Format', 'Language in which the diagram is written.')
def format_(diagram: AnyDiagram) -> str:
    return diagram.format

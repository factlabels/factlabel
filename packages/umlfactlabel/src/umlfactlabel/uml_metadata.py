from .uml_model import ClassDiagram
from .uml_reader import class_diagrams


@class_diagrams.metadata('Format', 'Language in which the class diagram is written.')
def format_(diagram: ClassDiagram) -> str:
    return diagram.format

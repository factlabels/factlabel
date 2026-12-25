from factlabel import FactLabel, Service

from . import uml_metadata, uml_metrics, uml_analysis  # noqa: F401  they declare the metrics
from .uml_reader import class_diagrams


class UMLCharacterization(FactLabel):
    """The fact label of a class diagram: UMLCharacterization.from_path('shop.uml')"""
    kind = class_diagrams


service = Service(UMLCharacterization)

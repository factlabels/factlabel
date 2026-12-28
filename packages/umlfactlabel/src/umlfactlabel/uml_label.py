from factlabel import FactLabel, Service

# They declare the metrics, that the label shows in this order.
from . import uml_metadata, element_metrics, uml_metrics, link_metrics, uml_analysis  # noqa: F401
from .uml_reader import uml_diagrams


class UMLCharacterization(FactLabel):
    """The fact label of a UML diagram: UMLCharacterization.from_path('shop.uml')"""
    kind = uml_diagrams


service = Service(UMLCharacterization)

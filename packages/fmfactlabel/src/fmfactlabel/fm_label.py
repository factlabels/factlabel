from factlabel import FactLabel, Service

from . import fm_analysis, fm_metadata, fm_metrics  # noqa: F401  they declare the metrics
from .fm_reader import feature_models


class FMCharacterization(FactLabel):
    """The fact label of a feature model: FMCharacterization.from_path('pizzas.uvl')"""
    kind = feature_models


service = Service(FMCharacterization)

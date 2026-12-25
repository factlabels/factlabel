import re
from typing import Any, Callable

from factlabel import FactLabelError, ModelKind
from flamapy.core.exceptions import MalformedModelError
from flamapy.metamodels.fm_metamodel.models import FeatureModel
from flamapy.metamodels.fm_metamodel.transformations import (
    AFMReader, FeatureIDEReader, GlencoeReader, JSONReader, UVLReader)


def _with(reader: Any) -> Callable[[str], FeatureModel]:
    def read(path: str) -> FeatureModel:
        try:
            return reader(path).transform()
        except MalformedModelError as error:
            raise FactLabelError(explain_malformed_model(str(error))) from error
    return read


def explain_malformed_model(message: str) -> str:
    """The problems of the model, for who uses the application and not the library.

    A text without quotes is the usual cause of a name that is not declared: flamapy lost the
    quotes when it exported a model to UVL, at least in 2.5 and 2.6.
    """
    problems = message.split('. Correct the model, or pass')[0] + '.'
    undeclared = re.search(r"'([^']+)', which is not declared", problems)
    if undeclared:
        name = undeclared.group(1)
        problems += (f" There is no feature or attribute called {name}. If it is a text value, "
                     f"write it between single quotes in the model: '{name}'")
    return problems


feature_models = ModelKind('feature model', {
    '.uvl': _with(UVLReader),
    '.xml': _with(FeatureIDEReader),
    '.fide': _with(FeatureIDEReader),
    '.gfm.json': _with(GlencoeReader),
    '.json': _with(JSONReader),
    '.afm': _with(AFMReader),
})

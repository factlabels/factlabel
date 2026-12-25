from flamapy.metamodels.fm_metamodel.models import FeatureModel
from flamapy.metamodels.fm_metamodel.operations import FMLanguageLevel

from .fm_reader import feature_models


@feature_models.metadata('Language level', 'Language level of the feature model.')
def language_level(model: FeatureModel) -> str:
    level = FMLanguageLevel().execute(model).get_result()
    minors = ', '.join(sorted(m.name.capitalize().replace('_', ' ') for m in level.minors))
    return level.major.name.capitalize() + (f' ({minors})' if minors else '')

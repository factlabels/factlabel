from flamapy.core.models.language_level import LanguageLevel

from .fm_reader import feature_models
from .fm_structure import language


@feature_models.metadata('Language level', 'Language level of the feature model.',
                         needs=[language])
def language_level(level: LanguageLevel) -> str:
    minors = ', '.join(sorted(m.name.capitalize().replace('_', ' ') for m in level.minors))
    return level.major.name.capitalize() + (f' ({minors})' if minors else '')

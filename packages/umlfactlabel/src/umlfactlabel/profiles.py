"""The profile diagrams that are written as class diagrams, with <<stereotype>> and <<metaclass>>."""
from .uml_model import (ClassDiagram, Classifier, Diagram, DiagramType, Element, Relation)


def is_profile(diagram: ClassDiagram) -> bool:
    roles = [classifier.role for classifier in diagram.classifiers]
    return 'stereotype' in roles and 2 * sum(map(bool, roles)) >= len(roles)


def as_profile(diagram: ClassDiagram) -> ClassDiagram | Diagram:
    """The same diagram if it is not a profile."""
    if not is_profile(diagram):
        return diagram
    profile = Diagram(DiagramType.PROFILE, diagram.format)
    packages: dict[tuple[str, ...], Element] = {}
    for names in diagram.packages:
        packages[names] = profile.add('profile' if len(names) == 1 else 'package', names[-1],
                                      packages.get(names[:-1]))
    elements: dict[Classifier, Element] = {}
    for c in diagram.classifiers:
        elements[c] = profile.add(c.role or c.kind.value, c.name, packages.get(c.package),
                                  abstract=c.abstract,
                                  details=[attribute.name for attribute in c.attributes])
    for relationship in diagram.relationships:
        source, target = relationship.source, relationship.target
        kind = relationship.kind
        if source and target and {source.role, target.role} == {'stereotype', 'metaclass'}:
            kind = Relation.EXTENSION
            if source.role == 'metaclass':
                source, target = target, source
        profile.link(kind, elements.get(source) if source else None,
                     elements.get(target) if target else None)
    return profile

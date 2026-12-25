from collections import Counter

from factlabel import Context

from .graphs import in_cycles
from .satisfiability import unsatisfiable
from .uml_metrics import classifiers, relationships
from .uml_model import ClassDiagram, Classifier, Kind, Relationship
from .uml_reader import class_diagrams
from .uml_structure import Structure, structure

analysis = class_diagrams.analysis


def _cyclic(s: Structure) -> list[Classifier]:
    cyclic = in_cycles(s.parents)
    return [c for c in s.parents if c in cyclic]


def _repeated(diagram: ClassDiagram) -> list[Classifier]:
    # In UML, two elements of different kinds may have the same name.
    times = Counter((c.package, c.name, c.kind) for c in diagram.classifiers if c.name)
    return [c for c in diagram.classifiers if times[c.package, c.name, c.kind] > 1]


def _wrong(diagram: ClassDiagram) -> list[Relationship]:
    return [r for r in diagram.relationships
            if any((end.upper is not None and end.lower > end.upper)
                   or (end.is_whole and end.upper != 1) for end in r.ends)]


@analysis('Well-formed', 'The diagram follows the rules of UML: there are no cycles of '
          'inheritance, repeated names nor wrong multiplicities.', needs=[class_diagrams.model, structure])
def well_formed(diagram: ClassDiagram, s: Structure) -> bool:
    return not (_cyclic(s) or _repeated(diagram) or _wrong(diagram))


@analysis('Classifiers in inheritance cycles', 'Classifiers that inherit from themselves.',
          parent=well_formed, ratio_of=classifiers, needs=[structure])
def inheritance_cycles(s: Structure) -> list[str]:
    return [str(c) for c in _cyclic(s)]


@analysis('Repeated names', 'Classifiers of the same kind with the same name in the same package.',
          parent=well_formed, ratio_of=classifiers)
def repeated_names(diagram: ClassDiagram) -> list[str]:
    return [str(c) for c in _repeated(diagram)]


@analysis('Wrong multiplicities', 'Associations with a minimum greater than the maximum, or '
          'compositions in which a part may belong to several wholes.',
          parent=well_formed, ratio_of=relationships)
def wrong_multiplicities(diagram: ClassDiagram) -> list[str]:
    return [str(r) for r in _wrong(diagram)]


@class_diagrams.resource
async def without_instances(context: Context) -> list[Classifier]:
    diagram: ClassDiagram = context.model
    await context.report(60, 'Satisfiability of the multiplicities')
    return [c for c in unsatisfiable(diagram.classifiers, diagram.relationships)
            if c.kind in (Kind.CLASS, Kind.INTERFACE)]


@analysis('Finitely satisfiable', 'Every class can have instances in a finite system, according to '
          'the multiplicities of the binary associations and to the generalizations.',
          needs=[without_instances])
def finitely_satisfiable(found: list[Classifier]) -> bool:
    return not found


@analysis('Unsatisfiable classes', 'Classes that can never have instances, because their '
          'multiplicities contradict each other.', parent=finitely_satisfiable,
          ratio_of=classifiers, needs=[without_instances])
def unsatisfiable_classes(found: list[Classifier]) -> list[str]:
    return [str(c) for c in found]

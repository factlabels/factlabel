import random

import pytest

from umlfactlabel import UMLCharacterization
from umlfactlabel.mermaid_reader import parse_mermaid
from umlfactlabel.satisfiability import unsatisfiable
from umlfactlabel.uml_model import Classifier, End, Relation, Relationship


def label(text):
    return UMLCharacterization.from_model(parse_mermaid(f'classDiagram\n{text}'), 'test')


def test_inheritance():
    x = label('A <|-- B\nB <|-- C\nA <|-- D\nC --|> D\nP <|-- Q\nI <|.. A')
    assert x['Inheritance hierarchies'].value == 2
    assert x['Depth of inheritance'].value == 2
    assert x['Max children per classifier'].value == 2
    assert x['Multiple inheritance'].value == ['C']
    assert x['Connected components'].value == 2


def test_a_very_deep_hierarchy():
    x = label('\n'.join(f'C{i} <|-- C{i + 1}' for i in range(5000)))
    assert x['Depth of inheritance'].value == 5000
    assert x['Well-formed'].value and x['Finitely satisfiable'].value


def test_inheritance_cycles():
    x = label('A <|-- B\nB <|-- A\nB <|-- C\nD <|-- D\nE <|-- F')
    assert x['Classifiers in inheritance cycles'].value == ['A', 'B', 'D']
    assert not x['Well-formed'].value
    assert x['Depth of inheritance'].value == 1


@pytest.mark.parametrize('text, classes', [
    ('A "1" -- "2" B\nA "1" -- "1" B', ['A', 'B']),
    ('A "1" -- "2" B\nA "1" -- "1..*" B', []),
    ('Person "1" -- "2" Person', ['Person']),            # each one has 2 children and 1 parent
    ('Person "2" -- "0..2" Person', []),
    ('A "1" -- "2" B\nA <|-- B', ['A', 'B']),            # twice as many B as A, that include them
    ('A "1" -- "2" B\nA <|-- B\nB <|-- C\nD "1" --> "1" C', ['A', 'B', 'C', 'D']),
    ('A "1" -- "3..2" B', ['A', 'B']),
    ('A -- B\nB "1" *-- "1..*" C', [])])
def test_unsatisfiable_classes(text, classes):
    assert label(text)['Unsatisfiable classes'].value == classes


def test_unsatisfiable_classes_are_those_of_z3():
    """The same inequalities in a general solver, with random diagrams."""
    z3 = pytest.importorskip('z3')
    generator = random.Random(1)
    contradictory = 0
    for _ in range(400):
        classifiers = [Classifier(f'C{i}') for i in range(generator.randint(1, 6))]
        relationships = []
        for _ in range(generator.randint(1, 8)):
            a, b = generator.choices(classifiers, k=2)
            if generator.random() < 0.3:
                relationships.append(Relationship(Relation.GENERALIZATION, a, b))
                continue
            ends = [End(c, lower := generator.choice([0, 0, 1, 1, 2, 3]),
                        generator.choice([None, lower, lower + 1, max(lower - 1, 1)]))
                    for c in (a, b)]
            relationships.append(Relationship(Relation.ASSOCIATION, a, b, ends))
        sizes = {c: z3.Real(c.name) for c in classifiers}
        solver = z3.Solver()
        solver.add([size >= 0 for size in sizes.values()])
        for i, r in enumerate(relationships):
            if r.kind is Relation.GENERALIZATION:
                solver.add(sizes[r.source] <= sizes[r.target])
                continue
            links = z3.Real(f'links{i}')
            for own, other in (r.ends, r.ends[::-1]):
                solver.add(links >= other.lower * sizes[own.classifier])
                if other.upper is not None:
                    solver.add(links <= other.upper * sizes[own.classifier])
        expected = [c for c in classifiers if solver.check(sizes[c] >= 1) == z3.unsat]
        assert unsatisfiable(classifiers, relationships) == expected
        contradictory += bool(expected) and len(expected) < len(classifiers)
    assert contradictory > 40  # the interesting ones

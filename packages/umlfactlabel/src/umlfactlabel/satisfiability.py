"""Whether the classes can have instances, according to the multiplicities.

In an association between A and B, where each a has from `lb` to `ub` objects of B, and each b
from `la` to `ua` of A, the number of links L is lb·|A| ≤ L ≤ ub·|A| and la·|B| ≤ L ≤ ua·|B|. Then
|A| ≤ (ua/lb)·|B| and |B| ≤ (ub/la)·|A|. In a generalization, |child| ≤ |parent|.

A class is satisfiable if it has instances in some finite, not empty, state of the system. With
inequalities of the form x ≤ w·y it does not, only when a cycle multiplies to less than 1, or when
it depends on another one that does not. See M. Lenzerini and P. Nobili, "On the satisfiability of
dependency constraints in entity-relationship schemata", Information Systems, 1990.

The constraints that are not in the multiplicities nor in the generalizations are not considered:
OCL, disjoint or complete hierarchies, n-ary associations, nor that a composition has no cycles.
"""
from collections import defaultdict
from fractions import Fraction

from .graphs import strong_components
from .uml_model import Classifier, Relation, Relationship

Bounds = dict[Classifier, dict[Classifier, Fraction]]  # bounds[x][y] = w means |x| ≤ w·|y|


def unsatisfiable(classifiers: list[Classifier],
                  relationships: list[Relationship]) -> list[Classifier]:
    bounds, impossible = _bounds(classifiers, relationships)
    # A component goes after those it depends on, so a single pass is enough.
    for component in strong_components(bounds):
        if (any(y in impossible for x in component for y in bounds[x])
                or any(x in impossible for x in component)
                or _is_contradictory(component, bounds)):
            impossible.update(component)
    return [classifier for classifier in classifiers if classifier in impossible]


def _bounds(classifiers: list[Classifier],
            relationships: list[Relationship]) -> tuple[Bounds, set[Classifier]]:
    bounds: Bounds = {classifier: {} for classifier in classifiers}
    impossible = set()

    def add(x: Classifier, weight: Fraction, y: Classifier) -> None:
        bounds[x][y] = min(weight, bounds[x].get(y, weight))

    for relationship in relationships:
        x, y = relationship.source, relationship.target
        if relationship.kind is Relation.GENERALIZATION and x and y:
            add(x, Fraction(1), y)
        elif len(relationship.ends) == 2:
            for own, other in (relationship.ends, relationship.ends[::-1]):
                if own.classifier is None:
                    continue
                if other.upper is not None and other.lower > other.upper:
                    impossible.add(own.classifier)
                elif other.lower and own.upper == 0:  # it needs links, and nobody can have them
                    impossible.add(own.classifier)
                elif other.lower and own.upper is not None and other.classifier is not None:
                    add(own.classifier, Fraction(own.upper, other.lower), other.classifier)
    return bounds, impossible


def _is_contradictory(component: list[Classifier], bounds: Bounds) -> bool:
    """Whether some cycle multiplies to less than 1 (Bellman-Ford, with products)."""
    members = set(component)
    edges = [(x, w, y) for x in component for y, w in bounds[x].items() if y in members]
    if all(w >= 1 for _, w, _ in edges):
        return False
    most: dict[Classifier, Fraction] = defaultdict(lambda: Fraction(1))
    for _ in range(len(component)):
        changed = False
        for x, w, y in edges:
            if w * most[y] < most[x]:
                most[x], changed = w * most[y], True
        if not changed:
            return False
    return True

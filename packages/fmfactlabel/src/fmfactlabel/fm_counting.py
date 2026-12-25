"""The exact number of configurations, without enumerating them nor using a solver.

It is the algorithm of https://github.com/jmhorcas/mtg_variability: dynamic programming over the
tree. The configurations of a subtree are grouped by what the constraints still need to know about
them, and only the size of each group is kept. The constraints are written as clauses ("A or B or
not C"), of which every configuration must satisfy all, so what matters of a subtree is:

- which of the clauses not decided yet it already satisfies;
- the partial value of each sum that a pending clause compares.

Two features that no constraint tells apart fall in the same group, so a space of 10^80 may need
only a few thousand groups. A clause is decided as soon as the subtree covers everything that it
mentions: the groups that do not satisfy it are removed, and it is forgotten, so that groups merge
again. In the worst case, the groups are exponential in the number of features that the constraints
relate: hence the time limit.

A group is an integer: one bit per clause in the low part, and one field of a fixed width per sum
above them. Joining two subtrees is an "or" of the bits and adding the sums.

The meaning of the constraints is that of the Z3 plugin of Flamapy: a feature that is not selected
has the value 0. What this module does not understand raises `CannotCount`: a wrong number is worse
than none.
"""
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable, Iterable, NoReturn, Optional, Sequence, Union

from flamapy.core.exceptions import OperationTimeout
from flamapy.core.models.ast import ASTOperation, Node
from flamapy.metamodels.fm_metamodel.models import (AttributeType, Feature, FeatureModel,
                                                    FeatureType, Relation)

Groups = dict[int, int]        # key of the group -> number of configurations
Comparison = tuple[int, ASTOperation, int]            # (index of the sum, operation, constant)
Literal = tuple[Union[str, Comparison], bool]         # (a feature or a comparison, must it hold?)
Clause = frozenset[Literal]

COMPARISONS: dict[ASTOperation, Callable[[Any, Any], bool]] = {
    ASTOperation.EQUALS: lambda a, b: a == b,
    ASTOperation.NOT_EQUALS: lambda a, b: a != b,
    ASTOperation.LOWER: lambda a, b: a < b,
    ASTOperation.LOWER_EQUALS: lambda a, b: a <= b,
    ASTOperation.GREATER: lambda a, b: a > b,
    ASTOperation.GREATER_EQUALS: lambda a, b: a >= b,
}
MAX_VALUES = 1_000_000         # of a feature
MAX_CLAUSES = 100_000          # a single constraint may have an exponential number of them
MAX_COMPARED_CLAUSES = 1_000   # to look for those that others imply
BITS_OF_A_SUM = 4              # an unfinished sum has about 2^4 partial values; a clause, 2
MAX_STARTS = 50                # orders that are tried to join the relations of the root
FIRST_ATTEMPT = 30_000         # products allowed at first to each of those orders


class CannotCount(ValueError):
    """The model has something that this algorithm does not consider."""


def count_configurations(model: FeatureModel, seconds: float = math.inf) -> int:
    """Raises `CannotCount`, or `OperationTimeout` after those seconds."""
    return ExactCounter(model, seconds).count()


Settler = Callable[[int], Optional[int]]  # the key once settled, or None if it is not valid


@dataclass
class _Linear:
    """constant + what each selected feature adds: `fixed` + `factor` · its value."""
    constant: Fraction = Fraction(0)
    fixed: dict[str, Fraction] = field(default_factory=dict)
    factor: dict[str, Fraction] = field(default_factory=dict)

    def plus(self, other: '_Linear', times: Fraction) -> '_Linear':
        def add(one: dict[str, Fraction], two: dict[str, Fraction]) -> dict[str, Fraction]:
            total = {n: one.get(n, Fraction(0)) + two.get(n, Fraction(0)) * times
                     for n in one | two}
            return {n: v for n, v in total.items() if v}
        return _Linear(self.constant + other.constant * times, add(self.fixed, other.fixed),
                       add(self.factor, other.factor))

    @property
    def is_constant(self) -> bool:
        return not self.fixed and not self.factor


@dataclass
class _Sum:
    """What each selected feature adds to an expression, and the constants it is compared to."""
    fixed: dict[str, int]
    factor: dict[str, int]
    shift: int = 0
    mask: int = 0
    limit: Optional[int] = None  # larger partial sums can be discarded at once
    comparisons: list[tuple[ASTOperation, int]] = field(default_factory=list)

    @property
    def members(self) -> set[str]:
        return {*self.fixed, *self.factor}


@dataclass
class _Plan:
    """What can be settled in a part of the tree, given the features that it covers."""
    sums: int = 0     # the complete ones
    clauses: int = 0  # the decided ones
    facts: int = 0    # estimated size: bits to remember about it
    alike: list[int] = field(default_factory=list)  # sets of started clauses that miss the same
    # If one of the first set fails, the second one is not needed.
    implied: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class _Table:
    """Groups of configurations of a part of the tree. The sets are the bits of an integer."""
    groups: Groups
    covered: int      # features
    sums: int = 0     # already turned into satisfied clauses
    clauses: int = 0  # already applied


@dataclass
class _Join:
    """How the table of a feature was obtained, to walk it backwards."""
    parts: list[_Table]    # those of its relations
    order: Sequence[int]
    tables: list[_Table]   # the feature alone, and after each part


@dataclass
class _Choice:
    """The same for a relation."""
    children: list[tuple[Feature, _Table, Optional[int], list[Groups]]] = field(
        default_factory=list)  # with their absent key, and what was chosen before each one
    chosen: list[Groups] = field(default_factory=list)  # at the end, by the number of children
    lowest: int = 0                                     # the valid ones start here
    # With one more child, from which numbers each one is reached.
    sources: list[list[int]] = field(default_factory=list)
    settler: Optional[Settler] = None


class ExactCounter:
    def __init__(self, model: FeatureModel, seconds: float = math.inf) -> None:
        self._deadline = time.monotonic() + seconds
        self._model = model
        self._features = {f.name: f for f in model.get_features()}
        self._subtree: dict[str, frozenset[str]] = {}
        self._sums: list[_Sum] = []
        self._domains: dict[str, Sequence[int]] = {}
        self._texts = {'': 0}
        self._clauses = self._read_constraints()
        self._read_domains()
        self._clauses = self._without_implied(self._clauses)
        self._place = {name: 1 << i for i, name in enumerate(self._features)}
        self._cover: dict[str, int] = {}
        self._plans: dict[int, _Plan] = {}
        self._joins: dict[str, _Join] = {}
        self._orders: dict[str, Sequence[int]] = {}  # those already known
        self._choices: dict[int, _Choice] = {}  # by the identifier of the relation
        self._place_sums()
        self._read_clauses()
        self._total: Optional[_Table] = None
        self._selected = 1  # what the selection of a feature multiplies the number by

    def count(self) -> int:
        if self._total is None:
            self._total = self._table(self._model.root)
        return sum(self._total.groups.values())

    def count_with_each_feature(self) -> dict[str, int]:
        """The number of configurations that select each feature.

        The count is walked backwards, from the root to the leaves: for each group of each table,
        in how many ways it can be completed with the rest of the model. It takes about twice as
        much as the count, for all the features together."""
        self.count()
        assert self._total is not None
        self._found = dict.fromkeys(self._features, 0)
        self._complete(self._model.root, dict.fromkeys(self._total.groups, 1))
        return self._found

    def count_by_size(self) -> list[int]:
        """The number of configurations with 0, 1, 2... selected features.

        They are all in one integer, each one in its own bits: selecting a feature moves them, and
        the rest of the count is the same. They do not overflow: a group with more configurations
        than the whole model cannot be completed."""
        width = self.count().bit_length() + 1
        joins, choices = self._joins, self._choices
        self._orders = {name: join.order for name, join in joins.items()}
        self._joins, self._choices, self._selected = {}, {}, 1 << width
        try:
            packed = sum(self._table(self._model.root).groups.values())
        finally:
            self._joins, self._choices, self._selected, self._orders = joins, choices, 1, {}
        mask = (1 << width) - 1
        return [packed >> width * i & mask for i in range(len(self._features) + 1)]

    def _check_time(self) -> None:
        if time.monotonic() > self._deadline:
            raise OperationTimeout('the exact count of the configurations took too long.')

    # -- constraints -----------------------------------------------------------------------------

    def _read_constraints(self) -> list[Clause]:
        clauses: list[Clause] = []
        for constraint in self._model.get_constraints():
            clauses.extend(self._as_clauses(constraint.ast.root, True))
        return clauses

    def _as_clauses(self, node: Node, holds: bool) -> list[Clause]:
        """The clauses that hold when the expression is true (or false, without `holds`)."""
        operation, left, right = node.data, node.left, node.right
        if operation is ASTOperation.NOT:
            return self._as_clauses(left if left is not None else right, not holds)
        if operation in COMPARISONS:
            compared = self._comparison(node)
            if isinstance(compared, bool):
                return [] if compared is holds else [frozenset()]
            return [frozenset({(compared, holds)})]
        if node.is_term():
            if node.is_literal() or node.data not in self._features:
                _cannot(node)
            return [frozenset({(node.data, holds)})]

        def both(a: bool, b: bool) -> list[Clause]:
            return self._as_clauses(left, a) + self._as_clauses(right, b)

        def either(a: bool, b: bool) -> list[Clause]:
            one, other = self._as_clauses(left, a), self._as_clauses(right, b)
            if len(one) * len(other) > MAX_CLAUSES:
                raise CannotCount('A constraint is too complex to count the configurations')
            self._check_time()
            joined = (x | y for x in one for y in other)
            return [c for c in joined if not any((fact, not true) in c for fact, true in c)]

        if operation is ASTOperation.AND:
            return both(True, True) if holds else either(False, False)
        if operation is ASTOperation.OR:
            return either(True, True) if holds else both(False, False)
        if operation in (ASTOperation.IMPLIES, ASTOperation.REQUIRES):
            return either(False, True) if holds else both(True, False)
        if operation is ASTOperation.EXCLUDES:
            return either(False, False) if holds else both(True, True)
        if operation in (ASTOperation.XOR, ASTOperation.EQUIVALENCE):
            different = holds is (operation is ASTOperation.XOR)
            return either(True, different) + either(False, not different)
        return _cannot(node)

    def _comparison(self, node: Node) -> Union[bool, Comparison]:
        """The comparison as "sum <op> constant", or its truth if it does not depend on anything.

        The numbers become integers without common factors: 0.5 a + b < 3 is a + 2 b < 6."""
        total = self._text_comparison(node)
        if total is None:
            total = self._linear(node.left).plus(self._linear(node.right), Fraction(-1))
        if total.is_constant:
            return COMPARISONS[node.data](total.constant, 0)
        amounts = [*total.fixed.values(), *total.factor.values(), total.constant]
        scale = math.lcm(*(a.denominator for a in amounts))
        fixed = {n: int(v * scale) for n, v in total.fixed.items()}
        factor = {n: int(v * scale) for n, v in total.factor.items()}
        constant = -int(total.constant * scale)
        index = next((i for i, s in enumerate(self._sums)
                      if s.fixed == fixed and s.factor == factor), len(self._sums))
        if index == len(self._sums):
            self._sums.append(_Sum(fixed, factor))
        return index, node.data, constant

    def _text_comparison(self, node: Node) -> Optional[_Linear]:
        """Each text that is compared with a String feature is a number, and 0 the empty one."""
        if node.data not in (ASTOperation.EQUALS, ASTOperation.NOT_EQUALS):
            return None
        for one, other in ((node.left, node.right), (node.right, node.left)):
            feature = self._features.get(one.data) if one.is_term() else None
            if feature is not None and not one.is_literal() and other.is_literal() \
                    and feature.feature_type == FeatureType.STRING \
                    and isinstance(other.data, str):
                number = self._texts.setdefault(other.data.strip('\'"'), len(self._texts))
                return _Linear(Fraction(-number), factor={feature.name: Fraction(1)})
        return None

    def _linear(self, node: Node) -> _Linear:
        operation = node.data
        if operation in (ASTOperation.ADD, ASTOperation.SUB):
            sign = Fraction(1 if operation is ASTOperation.ADD else -1)
            return self._linear(node.left).plus(self._linear(node.right), sign)
        if operation in (ASTOperation.MUL, ASTOperation.DIV):
            left, right = self._linear(node.left), self._linear(node.right)
            if operation is ASTOperation.MUL and left.is_constant:
                left, right = right, left
            if not right.is_constant or operation is ASTOperation.DIV and not right.constant:
                _cannot(node)
            times = right.constant if operation is ASTOperation.MUL else 1 / right.constant
            return _Linear().plus(left, times)
        if operation is ASTOperation.SUM:
            return self._attribute_sum(node)
        if not node.is_term():
            _cannot(node)
        if isinstance(node.data, (int, float)) and not isinstance(node.data, bool):
            return _Linear(_number(node.data))
        if node.is_literal():
            _cannot(node)
        if feature := self._features.get(node.data):
            if feature.feature_type != FeatureType.INTEGER:
                _cannot(node)
            return _Linear(factor={feature.name: Fraction(1)})
        # Feature.attribute, and both names may have dots. The value of an attribute that the
        # feature does not declare is free, and it would have to be decided.
        for i, character in enumerate(node.data):
            if character == '.' and (feature := self._features.get(node.data[:i])):
                for attribute in feature.get_attributes():
                    if attribute.name == node.data[i + 1:]:
                        return _Linear(fixed={feature.name: _value(attribute)})
        return _cannot(node)

    def _attribute_sum(self, node: Node) -> _Linear:
        """sum(attribute), or sum(attribute, Feature) for a subtree."""
        root = self._model.root
        if node.right is not None:
            if node.right.data not in self._features:
                _cannot(node)
            root = self._features[node.right.data]
        fixed = {name: _value(attribute) for name in self._subtree_of(root)
                 for attribute in self._features[name].get_attributes()
                 if attribute.name == node.left.data}
        if not fixed and self._model.get_attribute_by_name(node.left.data) is None:
            _cannot(node)
        return _Linear(fixed={n: v for n, v in fixed.items() if v})

    def _without_implied(self, clauses: list[Clause]) -> list[Clause]:
        """Without the repeated clauses, nor those that a shorter one implies."""
        unique = sorted(set(clauses), key=lambda c: (len(c), sorted(map(repr, c))))
        if len(unique) > MAX_COMPARED_CLAUSES:
            return unique
        return [c for i, c in enumerate(unique) if not any(other < c for other in unique[:i])]

    # -- values of the features ------------------------------------------------------------------

    def _read_domains(self) -> None:
        """The values of each Integer or String feature, from the clauses that are only about them.

        Those clauses are then settled, but for the features that they force: without a guard,
        "X >= 1" also says that X is selected, since otherwise its value is 0."""
        of_feature: dict[str, list[Clause]] = defaultdict(list)
        others = []
        for clause in self._clauses:
            name = self._only_feature(clause)
            if name is None:
                others.append(clause)
            else:
                of_feature[name].append(clause)
        for name, feature in self._features.items():
            if feature.feature_type == FeatureType.BOOLEAN:
                continue
            if feature.feature_type not in (FeatureType.INTEGER, FeatureType.STRING):
                raise CannotCount(f'{name!r} is a {feature.feature_type.value} feature')
            self._domains[name] = self._values(name, of_feature[name])
            if any((name, False) not in clause and not self._holds(clause, 0)
                   for clause in of_feature[name]):
                others.append(frozenset({(name, True)}))
        self._clauses = others

    def _only_feature(self, clause: Clause) -> Optional[str]:
        """The feature whose value decides the clause: X < 3 | X > 5, or !X | X < 3"""
        names = set()
        for fact, holds in clause:
            if isinstance(fact, str):
                if holds:
                    return None
                names.add(fact)
            else:
                names |= self._sums[fact[0]].members
        compares = any(not isinstance(fact, str) for fact, _ in clause)
        if not compares or len(names) != 1:
            return None
        name = next(iter(names))
        is_value = self._features[name].feature_type != FeatureType.BOOLEAN and not any(
            self._sums[fact[0]].fixed for fact, _ in clause if not isinstance(fact, str))
        return name if is_value else None

    def _holds(self, clause: Clause, value: int) -> bool:
        """For a clause of `_only_feature`, with the feature selected."""
        return any(
            not isinstance(fact, str) and holds is COMPARISONS[fact[1]](
                next(iter(self._sums[fact[0]].factor.values())) * value, fact[2])
            for fact, holds in clause)

    def _values(self, name: str, clauses: list[Clause]) -> Sequence[int]:
        # The clauses only change at the constants, so a value of each interval is enough.
        limits = sorted({
            math.floor(Fraction(fact[2], next(iter(self._sums[fact[0]].factor.values())))) + extra
            for clause in clauses for fact, _ in clause if not isinstance(fact, str)
            for extra in (0, 1)})

        def is_value(value: int) -> bool:
            return all(self._holds(clause, value) for clause in clauses)

        if not limits or is_value(limits[0] - 1) or is_value(limits[-1] + 1):
            raise CannotCount(f'The feature {name!r} has no limits')
        parts = [range(low, high) for low, high in zip(limits, [*limits[1:], limits[-1] + 1])
                 if is_value(low)]
        if sum(map(len, parts)) > MAX_VALUES:
            raise CannotCount(f'The feature {name!r} has too many values')
        if parts and all(a.stop == b.start for a, b in zip(parts, parts[1:])):
            return range(parts[0].start, parts[-1].stop)
        return [value for part in parts for value in part]

    # -- keys ------------------------------------------------------------------------------------

    def _extremes(self, total: _Sum) -> list[int]:
        """The smallest and the largest amounts that each member adds."""
        amounts = [0]
        for name in total.members:
            fixed, factor = total.fixed.get(name, 0), total.factor.get(name, 0)
            values = self._domains[name] if factor else (0,)
            for value in (values[0], values[-1]) if values else ():
                amounts.append(fixed + factor * value)
        return amounts

    def _place_sums(self) -> None:
        """Give each sum a field of the key, those with a limit first.

        A field may be negative and then borrows from the next one, so it is read from the
        lowest up. The fields with a limit never are, and can be read alone."""
        used = {fact[0] for clause in self._clauses for fact, _ in clause
                if not isinstance(fact, str)}
        self._used = sorted(used)  # without those of the values of a feature, already settled
        for clause in self._clauses:
            for fact, holds in clause if len(clause) == 1 else ():
                if holds and not isinstance(fact, str) and fact[1] in (
                        ASTOperation.LOWER, ASTOperation.LOWER_EQUALS):
                    total = self._sums[fact[0]]
                    limit = fact[2] - (fact[1] is ASTOperation.LOWER)
                    if min(self._extremes(total)) >= 0:
                        total.limit = limit if total.limit is None else min(total.limit, limit)
        shift = len(self._clauses)
        self._reading_order = sorted(self._used, key=lambda i: self._sums[i].limit is None)
        for total in (self._sums[i] for i in self._reading_order):
            largest = sum(abs(a) for a in self._extremes(total)) + 1
            width = largest.bit_length() + 1
            total.shift, total.mask = shift, (1 << width) - 1
            shift += width
        self._limits = [(s.shift, s.mask, s.limit) for s in self._sums if s.limit is not None]

    def _read_clauses(self) -> None:
        """The clauses that each fact satisfies, when it is true and when it is false."""
        self._bits = (1 << len(self._clauses)) - 1
        self._satisfied: dict[Literal, int] = defaultdict(int)
        self._sum_cover = [self._places(s.members) for s in self._sums]
        self._literals: list[list[tuple[Literal, int]]] = []  # with the features that decide them
        self._of_feature: dict[int, list[int]] = defaultdict(list)  # clauses of each feature
        for index, clause in enumerate(self._clauses):
            for literal in clause:
                self._satisfied[literal] |= 1 << index
                fact = literal[0]
                if not isinstance(fact, str):
                    comparisons = self._sums[fact[0]].comparisons
                    if fact[1:] not in comparisons:
                        comparisons.append(fact[1:])
            self._literals.append([
                (literal, self._place[literal[0]] if isinstance(literal[0], str)
                 else self._sum_cover[literal[0][0]]) for literal in clause])
        self._clause_cover = [0] * len(self._clauses)
        for index, literals in enumerate(self._literals):
            for _, cover in literals:
                self._clause_cover[index] |= cover

    def _places(self, names: Iterable[str]) -> int:
        result = 0
        for name in names:
            result |= self._place[name]
        return result

    def _plan(self, covered: int) -> _Plan:
        if covered in self._plans:
            return self._plans[covered]
        self._check_time()
        plan = _Plan()
        for index in self._used:
            cover = self._sum_cover[index]
            if not cover & ~covered:
                plan.sums |= 1 << index
            elif cover & covered:
                plan.facts += BITS_OF_A_SUM
        missing: dict[Clause, int] = defaultdict(int)
        for index, cover in enumerate(self._clause_cover):
            if not cover & ~covered:
                plan.clauses |= 1 << index
            elif cover & covered:
                literals = self._literals[index]
                left = frozenset(literal for literal, c in literals if c & ~covered)
                if len(left) < len(literals):
                    missing[left] |= 1 << index
        plan.alike = [clauses for clauses in missing.values() if clauses & clauses - 1]
        if len(missing) <= MAX_COMPARED_CLAUSES:
            plan.implied = [(a, b) for one, a in missing.items()
                            for other, b in missing.items() if one < other]
        plan.facts += len(missing)
        self._plans[covered] = plan
        return plan

    def _read_sums(self, key: int) -> list[int]:
        found = [0] * len(self._sums)
        for index in self._reading_order:
            total = self._sums[index]
            half = total.mask + 1 >> 1
            digit = ((key >> total.shift) + half & total.mask) - half
            found[index] = digit
            key -= digit << total.shift
        return found

    # -- tables ----------------------------------------------------------------------------------

    def _subtree_of(self, feature: Feature) -> frozenset[str]:
        if feature.name not in self._subtree:
            self._subtree[feature.name] = frozenset({feature.name}).union(
                *(self._subtree_of(child) for child in feature.get_children()))
        return self._subtree[feature.name]

    def _table(self, feature: Feature) -> _Table:
        """The configurations of the subtree of the feature, given that it is selected.

        The order in which its relations are joined does not change the result, only the work, by
        more than ten times at the root. There, an order per starting relation is tried, and each
        one is abandoned as soon as it takes more work than the best one so far."""
        parts = [self._relation(relation) for relation in feature.get_relations()]
        # Those that no pending constraint mentions only multiply the size of the groups.
        facts = [self._plan(part.covered).facts for part in parts]
        free = [i for i in range(len(parts)) if not facts[i]]
        bound = [i for i in range(len(parts)) if facts[i]]
        starts: list[Optional[int]] = [None]
        if feature is self._model.root and len(bound) > 2:
            starts = [*sorted(bound, key=facts.__getitem__)[:MAX_STARTS]]
        orders = list(dict.fromkeys(
            (*free, *self._order(feature, parts, bound, start)) for start in starts))
        if feature.name in self._orders:
            orders = [tuple(self._orders[feature.name])]
        most_work = FIRST_ATTEMPT if len(orders) > 1 else None
        best = None
        while best is None:
            for order in orders:
                tables, work = self._joined(feature, parts, order, most_work)
                if tables is not None:
                    best, most_work = tables[-1], work
                    self._joins[feature.name] = _Join(parts, order, tables)
            if best is None and most_work is not None:
                most_work *= 3
        return best

    def _order(self, feature: Feature, parts: list[_Table], bound: list[int],
               start: Optional[int]) -> list[int]:
        """Next, always the part that leaves fewest facts to remember, and then the smallest."""
        order = [] if start is None else [start]
        covered = self._place[feature.name]
        for i in order:
            covered |= parts[i].covered
        waiting = [i for i in bound if i != start]
        while waiting:
            following = min(waiting, key=lambda i: (
                self._plan(covered | parts[i].covered).facts, len(parts[i].groups)))
            waiting.remove(following)
            order.append(following)
            covered |= parts[following].covered
        return order

    def _joined(self, feature: Feature, parts: list[_Table], order: Iterable[int],
                most_work: Optional[int]) -> tuple[Optional[list[_Table]], int]:
        """Join a feature and its parts, and count the products that it takes. There are no tables
        if they would be `most_work` or more."""
        is_root = feature is self._model.root
        tables = [self._settle(self._own_groups(feature), self._place[feature.name], 0, 0)]
        work = 0
        for i in order:
            table, other = tables[-1], parts[i]
            work += len(table.groups) * len(other.groups)
            if most_work is not None and work >= most_work:
                return None, work
            covered = table.covered | other.covered
            sums, clauses = table.sums | other.sums, table.clauses | other.clauses
            settler = self._settler(covered, sums, clauses, is_root)
            if settler is not None and self._selected > 1:
                plan = self._plan(covered)
                tables.append(_Table(self._settled_product(table.groups, other.groups, settler),
                                     covered, plan.sums, plan.clauses))
            else:
                tables.append(self._settle(self._product(table.groups, other.groups),
                                           covered, sums, clauses, is_root))
        return tables, work

    def _own_groups(self, feature: Feature) -> Groups:
        name = feature.name
        sums = [self._sums[i] for i in self._used]
        base = self._satisfied.get((name, True), 0) + sum(
            s.fixed[name] << s.shift for s in sums if name in s.fixed)
        if name not in self._domains:
            return {base: self._selected}
        values = self._domains[name]
        sums = [s for s in sums if name in s.factor]
        if not sums:
            return {base: len(values) * self._selected} if values else {}
        return {base + sum(s.factor[name] * v << s.shift for s in sums): self._selected
                for v in values}

    def _relation(self, relation: Relation) -> _Table:
        """Choose between `card_min` and `card_max` children."""
        children = list(dict.fromkeys(relation.children))
        highest = len(children)
        if relation.card_max != -1:
            highest = min(relation.card_max, highest)
        chosen: list[Groups] = [{0: 1}] + [{} for _ in range(highest)]
        covered = sums = clauses = 0
        choice = self._choices[id(relation)] = _Choice()
        # Any number above the minimum is the same when there is no maximum.
        lowest = relation.card_min
        together = lowest if highest == len(children) and lowest <= highest else None
        choice.sources = [([amount - 1] if amount else []) + [amount] * (amount == together)
                          for amount in range((highest if together is None else together) + 1)]
        for child in children:
            table = self._table(child)
            absent = self._absent(child)
            covered |= table.covered
            sums |= table.sums
            clauses |= table.clauses
            choice.children.append((child, table, absent, list(chosen)))
            for amount in reversed(range(len(choice.sources))):
                result: Groups = {}
                if absent is not None and chosen[amount]:
                    result = (dict(chosen[amount]) if absent == 0
                              else dict(self._product(chosen[amount], {absent: 1})))
                for source in choice.sources[amount]:
                    for key, n in self._product(chosen[source], table.groups).items():
                        result[key] = result.get(key, 0) + n
                chosen[amount] = result
        joined: Groups = defaultdict(int)
        for groups in chosen[lowest:]:
            for key, n in groups.items():
                joined[key] += n
        choice.chosen, choice.lowest = chosen, lowest
        choice.settler = self._settler(covered, sums, clauses)
        return self._settle(joined, covered, sums, clauses)

    def _absent(self, feature: Feature) -> Optional[int]:
        """The key of the subtree when it is not selected, or None if a constraint forbids it."""
        satisfied = covered = 0
        for name in self._subtree_of(feature):
            satisfied |= self._satisfied.get((name, False), 0)
            covered |= self._place[name]
        return next(iter(self._settle({satisfied: 1}, covered, 0, 0).groups), None)

    def _product(self, left: Groups, right: Groups) -> Groups:
        joined: Groups = defaultdict(int)
        bits = self._bits
        split = [(b & bits, b & ~bits, m) for b, m in right.items()]
        for a, n in left.items():
            self._check_time()
            satisfied, sums = a & bits, a & ~bits
            for b, more, m in split:
                joined[(satisfied | b) + sums + more] += n * m
        for shift, mask, limit in self._limits:
            joined = {key: n for key, n in joined.items() if key >> shift & mask <= limit}
        return joined

    def _settled_product(self, left: Groups, right: Groups, settler: Settler) -> Groups:
        """The same as settling the product, with fewer multiplications: for each group of the
        left, those of the right that end in the same group are added first. It is faster when
        the numbers are huge."""
        joined: Groups = defaultdict(int)
        bits = self._bits
        split = [(b & bits, b & ~bits, m) for b, m in right.items()]
        ends: dict[int, Optional[int]] = {}
        for a, n in left.items():
            self._check_time()
            satisfied, sums = a & bits, a & ~bits
            added: Groups = defaultdict(int)
            for b, more, m in split:
                key = (satisfied | b) + sums + more
                if key not in ends:
                    exceeds = any(key >> shift & mask > limit
                                  for shift, mask, limit in self._limits)
                    ends[key] = None if exceeds else settler(key)
                end = ends[key]
                if end is not None:
                    added[end] += m
            for end, m in added.items():
                joined[end] += n * m
        return joined

    def _settle(self, groups: Groups, covered: int, sums: int, clauses: int,
                reduce: bool = False) -> _Table:
        """Decide what is already known in this part of the tree, and forget it.

        With `reduce`, the clauses that miss the same are also merged. A key then says what is
        still needed, no longer which clauses the part satisfies. That is only correct in one of
        the two tables of a join, so it is limited to the one of the root, where all the others,
        which are never reduced, are joined one by one."""
        plan = self._plan(covered)
        settled = self._settler(covered, sums, clauses, reduce)
        if settled is None:
            return _Table(groups, covered, plan.sums, plan.clauses)
        found: Groups = defaultdict(int)
        for key, n in groups.items():
            end = settled(key)
            if end is not None:
                found[end] += n
        return _Table(found, covered, plan.sums, plan.clauses)

    def _settler(self, covered: int, sums: int, clauses: int,
                 reduce: bool = False) -> Optional[Settler]:
        """What `_settle` does with each key, or None if they do not change."""
        plan = self._plan(covered)
        ready = [i for i in self._used if plan.sums & ~sums & 1 << i]
        decided = plan.clauses & ~clauses
        alikes, implied = (plan.alike, plan.implied) if reduce else ([], [])
        if not ready and not decided and not alikes and not implied:
            return None

        def settled(key: int) -> Optional[int]:
            if ready:
                values = self._read_sums(key)
                for index in ready:
                    total, value = self._sums[index], values[index]
                    key -= value << total.shift
                    for operation, constant in total.comparisons:
                        holds = COMPARISONS[operation](value, constant)
                        key |= self._satisfied.get(((index, operation, constant), holds), 0)
            if decided & ~key:
                return None  # it violates a constraint
            key &= ~decided
            for alike in alikes:
                if alike & ~key:
                    key &= ~alike  # one of them fails: the same is missing
            for one, other in implied:
                if one & ~key:
                    key |= other   # what is missing for one satisfies the other
            return key

        return settled

    # -- backwards -------------------------------------------------------------------------------

    # Here a Groups has, for each group, the number of ways to complete it.

    def _complete(self, feature: Feature, ways: Groups) -> None:
        """Given those of the table of the feature, count its subtree."""
        join = self._joins[feature.name]
        self._found[feature.name] = sum(
            n * ways.get(key, 0) for key, n in join.tables[-1].groups.items())
        if not self._found[feature.name]:
            return  # neither are there any with the features below
        relations = feature.get_relations()
        is_root = feature is self._model.root
        for i, table in zip(reversed(join.order), reversed(join.tables[:-1])):
            part = join.parts[i]
            settler = self._settler(table.covered | part.covered, table.sums | part.sums,
                                    table.clauses | part.clauses, is_root)
            ways, of_part = self._divide(table.groups, part.groups, ways, settler)
            self._complete_relation(relations[i], of_part)

    def _complete_relation(self, relation: Relation, ways: Groups) -> None:
        choice = self._choices[id(relation)]
        after: list[Groups] = [
            self._before(groups, 0, ways, choice.settler) if amount >= choice.lowest else {}
            for amount, groups in enumerate(choice.chosen)]
        for child, table, absent, chosen in reversed(choice.children):
            of_child: Groups = defaultdict(int)
            before: list[Groups] = [defaultdict(int) for _ in chosen]
            for amount, sources in enumerate(choice.sources):
                if not after[amount]:
                    continue
                if absent is not None:
                    _add(before[amount], self._before(chosen[amount], absent, after[amount], None))
                for source in sources:
                    left, right = self._divide(chosen[source], table.groups, after[amount], None)
                    _add(before[source], left)
                    _add(of_child, right)
            after = before
            self._complete(child, of_child)

    def _before(self, groups: Groups, other: int, ways: Groups,
                settler: Optional[Settler]) -> Groups:
        """The ways of the groups, given those of joining them with the other key."""
        return {key: n for key in groups if (n := self._ways_of(key, other, ways, settler))}

    def _divide(self, left: Groups, right: Groups, ways: Groups,
                settler: Optional[Settler]) -> tuple[Groups, Groups]:
        """The ways of the groups of each side, given those of their product once settled."""
        of_left: Groups = defaultdict(int)
        of_right: Groups = defaultdict(int)
        bits = self._bits
        known: Groups = {}
        split = [(b, b & bits, b & ~bits, m) for b, m in right.items()]
        for a, n in left.items():
            self._check_time()
            satisfied, sums = a & bits, a & ~bits
            for b, more, others, m in split:
                key = (satisfied | more) + sums + others
                if key not in known:
                    known[key] = self._ways_of(key, 0, ways, settler)
                if found := known[key]:
                    of_left[a] += m * found
                    of_right[b] += n * found
        return of_left, of_right

    def _ways_of(self, key: int, other: int, ways: Groups, settler: Optional[Settler]) -> int:
        bits = self._bits
        key = (key & bits | other & bits) + (key & ~bits) + (other & ~bits)
        if any(key >> shift & mask > limit for shift, mask, limit in self._limits):
            return 0
        end = key if settler is None else settler(key)
        return 0 if end is None else ways.get(end, 0)


def _add(groups: Groups, others: Groups) -> None:
    for key, n in others.items():
        groups[key] += n


def _number(value: Any) -> Fraction:
    return Fraction(str(value))


def _value(attribute: Any) -> Fraction:
    value = attribute.default_value
    if (attribute.attribute_type not in (AttributeType.INTEGER, AttributeType.REAL)
            or isinstance(value, bool) or not isinstance(value, (int, float))):
        raise CannotCount(f'The attribute {attribute.name!r} is not a number')
    return _number(value)


def _cannot(node: Node) -> NoReturn:
    raise CannotCount(f'The configurations cannot be counted with the expression {node}')

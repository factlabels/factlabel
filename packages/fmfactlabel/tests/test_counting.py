"""The exact count against the enumeration of all the configurations with Z3."""
import random
import time

import pytest
from flamapy.core.exceptions import FlamaException, OperationTimeout
from flamapy.metamodels.fm_metamodel.transformations import UVLReader
from flamapy.metamodels.z3_metamodel.operations import Z3Configurations
from flamapy.metamodels.z3_metamodel.transformations import FmToZ3

from fmfactlabel import fm_solvers
from fmfactlabel.fm_counting import CannotCount, ExactCounter, count_configurations


@pytest.fixture
def read(tmp_path):
    def read_text(text):
        path = tmp_path / 'model.uvl'
        path.write_text(text)
        return UVLReader(str(path)).transform()
    return read_text


def with_z3(model):
    return len(enumerate_with_z3(model))


def enumerate_with_z3(model):
    return Z3Configurations().execute(FmToZ3(model).transform()).get_result()


def numbers(*constraints, features=('Integer X', 'Integer Y', 'A {w 1, c 0.5}', 'B {w 2}')):
    return ('features\n    R\n        optional\n'
            + ''.join(f'            {feature}\n' for feature in features)
            + 'constraints\n' + ''.join(f'    {c}\n' for c in constraints))


@pytest.mark.parametrize('constraints, expected', [
    # X: not selected, or 4 values; Y: always selected, with 2
    (['X => (X >= 0 & X <= 3)', 'Y > 0 & Y < 3'], 5 * 2 * 4),
    (['X == 2 | X == 5 | X == 7', 'Y => 2*Y == 4'], 3 * 2 * 4),
    (['X => (X >= 0 & X <= 3)', 'Y => (Y >= 0 & Y <= 3)', 'X + Y == 3'], 24),
    (['X >= 1 & X <= 3', 'Y == 1', 'sum(w) + X <= 4'], 9),
    (['X == 1', 'Y == 1', 'sum(c) < 0.5'], 2),
    (['X == 1', 'Y == 1', 'A.c * 2 == 1'], 2),
    (['X >= 3 & X <= 1', 'Y == 1'], 0),
])
def test_numbers(read, constraints, expected):
    model = read(numbers(*constraints))
    assert count_configurations(model) == with_z3(model) == expected


def test_texts_with_listed_values(read):
    model = read(numbers("T => (T == 'a' | T == 'b' | T == 'c')", "A => T != 'a'", "T == 'b' => B",
                         features=('String T', 'A', 'B')))
    assert count_configurations(model) == with_z3(model) == 4 + 2 + 2 + 4


@pytest.mark.parametrize('constraints', [
    ['X >= 0', 'Y == 1'],                      # infinite values
    ['X == 1', 'Y == 1', 'X * Y == 1'],        # not linear
    ['X == 1', 'Y == 1', 'floor(X) == 1'],
    ['X == 1', 'Y == 1', 'avg(w) == 1'],
    ['X == 1', 'Y == 1', 'B.c == 1'],          # an attribute that B does not have
])
def test_what_is_not_understood_is_not_ignored(read, constraints):
    with pytest.raises(CannotCount):
        count_configurations(read(numbers(*constraints)))


def test_huge_numbers_are_exact(read):
    names = [f'F{i}' for i in range(300)]
    limits = [f'X{i} => (X{i} >= 1 & X{i} <= 9)' for i in range(100)]
    text = numbers(*limits, 'F0 => F1', features=[*names, *(f'Integer X{i}' for i in range(100))])
    assert count_configurations(read(text)) == 3 * 2 ** 298 * 10 ** 100


def test_time_limit(read):
    names = [f'F{i}' for i in range(60)]
    rng = random.Random(1)
    clauses = [' | '.join(rng.sample(names, 3)) for _ in range(150)]
    model = read(numbers(*clauses, features=names))
    start = time.monotonic()
    with pytest.raises(OperationTimeout):
        count_configurations(model, 0.5)
    assert time.monotonic() - start < 5


def test_the_enumeration_stops_without_processes(read, monkeypatch):
    monkeypatch.setattr(fm_solvers, 'processes_available', lambda: False)
    model = read(numbers('X => (X >= 0 & X <= 300)', 'Y => (Y >= 0 & Y <= 300)'))
    start = time.monotonic()
    with pytest.raises(OperationTimeout, match='more than [1-9]'):
        fm_solvers.z3_enumeration(model, 0.5)
    assert time.monotonic() - start < 5


def random_model(rng):
    """A tree of Boolean features and small numbers with random constraints."""
    booleans, integers = [], []
    lines = ['features', '    Root {w 1, c 0.5}']

    def grow(depth, tabs):
        for _ in range(rng.randint(1, 2)):
            size = rng.randint(1, 3)
            low = rng.randint(0, size)
            group = rng.choice(['optional', 'mandatory', 'or', 'alternative', f'[{low}..*]',
                                f'[{low}..{rng.randint(max(1, low), size)}]'])
            lines.append('    ' * tabs + group)
            for _ in range(size):
                if rng.random() < 0.25 and len(integers) < 2:
                    integers.append(f'N{len(integers)}')
                    lines.append('    ' * (tabs + 1) + f'Integer {integers[-1]}')
                    continue
                booleans.append(f'B{len(booleans)}')
                attributes = rng.choice([' {w 1}', ' {w 2}', ' {w 1, c 0.25}', '', ' {w -1}'])
                lines.append('    ' * (tabs + 1) + booleans[-1] + attributes)
                if depth and rng.random() < 0.5 and len(booleans) < 6:
                    grow(depth - 1, tabs + 2)

    grow(2, 2)
    rules = []
    for name in integers:
        low = rng.randint(-1, 2)
        limits = f'{name} >= {low} & {name} <= {low + rng.randint(0, 2)}'
        rules.append(rng.choice([f'{name} => ({limits})', limits]))

    def linear():
        terms = [rng.choice([n, f'2*{n}']) for n in integers if rng.random() < 0.7]
        if not terms or rng.random() < 0.5:
            root = rng.choice(['Root', *booleans])
            terms.append(rng.choice([f'sum(w, {root})', 'sum(c)', 'Root.w']))
        return rng.choice([' + ', ' - ']).join(terms)

    for _ in range(rng.randint(1, 4)):
        a, b = rng.choice(booleans + integers + ['Root']), rng.choice(booleans + integers + ['Root'])
        rules.append(rng.choice([
            f'{a} => !{b}', f'{a} <=> {b}', f'({a} & {b}) => ({linear()} == {rng.randint(0, 2)})',
            f'({linear()}) <= {rng.randint(0, 4)}', f'({linear()}) < {rng.choice([1.5, 2.75])}',
            f'{a} => (({linear()}) >= ({linear()}))', f'(({linear()}) > 1) => {b}']))
    return '\n'.join([*lines, 'constraints', *('    ' + rule for rule in rules)]) + '\n'


@pytest.mark.parametrize('seed', range(80))
def test_random_models(read, seed):
    text = random_model(random.Random(seed))
    model = read(text)
    counter = ExactCounter(model)
    if counter.count() > 400:
        pytest.skip('too many configurations to enumerate them in a test')
    configurations = enumerate_with_z3(model)
    assert counter.count() == len(configurations), text
    selected = [[f for f, value in c.elements.items() if value is not False]
                for c in configurations]
    expected = fm_solvers.Exact(
        len(configurations),
        {f.name: sum(f.name in features for features in selected) for f in model.get_features()},
        [sum(len(features) == size for features in selected)
         for size in range(len(model.get_features()) + 1)])
    assert fm_solvers.exact_count(model, 60, True) == expected, text
    assert fm_solvers.z3_enumeration(model, 60) == expected, text


def test_real_values_are_infinite_unless_they_are_fixed(read):
    text = numbers('X => (X == 0.5 | X == 1.5)', features=('Real X', 'A'))
    assert fm_solvers.z3_enumeration(read(text), 60).configurations == 6
    with pytest.raises(FlamaException, match='infinite'):
        fm_solvers.z3_enumeration(read(numbers('X => (X > 0 & X < 1)', features=('Real X', 'A'))), 60)

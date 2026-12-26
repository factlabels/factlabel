import asyncio
import json
import multiprocessing
import pathlib
import time

import pytest

from factlabel import FactLabelError
from factlabel import label as label_module
from fmfactlabel import FMCharacterization, feature_models, fm_solvers

MODELS = pathlib.Path(__file__).parent / 'models'

BOOLEAN = ['JHipster', 'MobilePhone', 'Pizzas', 'Truck', 'mixed_relations']
TYPED = ['Electricity', 'Pizza_z3']


@pytest.mark.parametrize('model', BOOLEAN + TYPED)
def test_every_feature_is_root_solitary_or_grouped(label, model):
    p = label(model)
    parts = [p[name]['value'] for name in ('Root feature', 'Solitary features', 'Grouped features')]
    assert sorted(sum(parts, [])) == sorted(p['Features']['value'])
    solitary = p['Mandatory features']['value'] + p['Optional features']['value']
    assert sorted(solitary) == sorted(p['Solitary features']['value'])


def test_mandatory_lists_the_features_and_not_their_parents(label):
    p = label('Pizzas')
    assert p['Mandatory features']['value'] == ['Topping', 'Size', 'Dough']
    assert p['Optional features']['value'] == ['CheesyCrust']


def test_mandatory_and_optional_ratios_are_over_solitary_features(label):
    p = label('JHipster')
    assert (p['Mandatory features']['size'], p['Mandatory features']['ratio']) == (8, 0.44)
    assert (p['Optional features']['size'], p['Optional features']['ratio']) == (10, 0.56)


def test_solitary_features_whose_parent_also_has_a_group(label):
    p = label('mixed_relations')
    assert p['Solitary features']['value'] == ['A', 'B']
    assert p['Grouped features']['value'] == ['C', 'D']


@pytest.mark.parametrize('model', BOOLEAN + TYPED + ['void'])
def test_ratios_are_shares(label, model):
    assert all(0 <= p['ratio'] <= 1 for p in label(model).values() if p['ratio'] is not None)


@pytest.mark.parametrize('model, configurations', [
    ('JHipster', '26256'), ('MobilePhone', '14'), ('Pizzas', '42'), ('mixed_relations', '4')])
def test_number_of_configurations(label, model, configurations):
    assert label(model)['Configurations']['value'] == configurations


def test_median_absolute_deviation_is_a_median(label):
    # The mean of the deviations, which was reported before, is 1.55.
    assert label('JHipster')['Median absolute deviation']['value'] == 1


def test_large_model_is_complete_or_falls_back(label):
    p = label('busybox_simple')
    assert (p['Core features']['size'], p['Dead features']['size'],
            p['Variant features']['size']) == (119, 0, 989)
    assert p['Configurations']['value'] in ('3.92e196',) or p['Configurations']['value'][0] == '≤'


def test_the_label_is_completed_without_the_bdd(monkeypatch):
    monkeypatch.setattr(fm_solvers, 'bdd_metrics', lambda *_: time.sleep(60))
    start = time.monotonic()
    data = FMCharacterization.from_path(str(MODELS / 'Truck.uvl'), time_limit=1).to_json()
    assert data['out_of_time'] and time.monotonic() - start < 10
    p = {entry['name']: entry for entry in data['analysis']}
    assert p['Satisfiable (valid)']['value'] == 'Yes'
    assert p['Core features']['size'] > 0
    assert p['Configurations']['value'].startswith('≤')
    assert 'Homogeneity' not in p


def light_label(model, monkeypatch):
    for solver in ('FmToBDD', 'FmToZ3', 'IsolatedCall'):
        monkeypatch.setattr(fm_solvers, solver, None)  # calling it would fail
    return FMCharacterization.from_path(str(MODELS / f'{model}.uvl'), light=True).to_json()


@pytest.mark.parametrize('model', ['Truck', 'JHipster', 'Electricity', 'void'])
def test_light_label_has_the_quick_analysis(model, label, monkeypatch):
    monkeypatch.setattr(label_module, 'LIGHT_TIME_LIMIT', 60)  # for busy computers
    light = light_label(model, monkeypatch)
    names = [p['name'] for p in light['analysis']]
    assert {'Satisfiable (valid)', 'Core features', 'Dead features', 'Variant features',
            'Configurations', 'Total variability', 'Partial variability'} <= set(names)
    assert not {'Homogeneity', 'Unique features', 'Mean'} & set(names)
    for p in light['metrics'] + light['analysis']:
        # Without a BDD, those of the Boolean part of a typed model may be estimated.
        if model != 'Electricity' or p['name'] not in ('Total variability', 'Partial variability',
                                                       'Boolean configurations'):
            assert p == label(model)[p['name']]


def test_light_label_estimates_what_is_not_quick(label, monkeypatch):
    monkeypatch.setattr(label_module, 'LIGHT_TIME_LIMIT', 0)
    data = light_label('busybox_simple', monkeypatch)
    p = {entry['name']: entry for entry in data['analysis']}
    assert p['Core features'] == label('busybox_simple')['Core features']
    assert p['Configurations']['value'].startswith('≤')
    assert 'out_of_time' not in data  # the time limit has nothing to do with it


def test_light_label_does_not_guess_the_typed_models(monkeypatch):
    p = {entry['name']: entry for entry in light_label('Pizza_z3', monkeypatch)['analysis']}
    assert 'Core features' not in p and p['Configurations']['value'].startswith('≈')


def test_model_without_configurations(label):
    p = label('void')
    assert p['Satisfiable (valid)']['value'] == 'No'
    assert p['Configurations']['value'] == '0'


def test_typed_model_with_large_domains_is_counted_without_enumerating(label):
    p = label('Electricity')
    # USEP, DEMAND, DAY, MONTH, YEAR, DAY_NAME, INFORMATION_TYPE, Period and 3 optional features
    assert 1001 * 101 * 31 * 12 * 5 * 7 * 4 * 2 * 2 ** 3 == 84_245_441_280
    assert p['Configurations']['value'] == '8.42e10'
    assert p['Boolean configurations']['value'] == '32'


def test_typed_model_is_counted_exactly_when_it_is_small(label):
    assert label('Pizzas_z3_groupcardinality')['Configurations']['value'] == '3531'


def test_small_typed_models_are_also_exact_in_the_browser(monkeypatch):
    # Without processes. Its String feature has a constraint about its length: only Z3 counts it.
    monkeypatch.setattr(fm_solvers, 'processes_available', lambda: False)
    label = FMCharacterization.from_path(str(MODELS / 'Pizza_z3.uvl'))
    assert str(label['Configurations'].value) == '105' and not label.out_of_time


@pytest.mark.parametrize('model', BOOLEAN + TYPED + ['void'])
def test_variability_is_at_most_100(label, model):
    p = label(model)
    for name in ('Total variability', 'Partial variability'):
        assert 0 <= float(p[name]['value'].rstrip('%')) <= 100


def test_partial_variability_of_free_features_is_100(tmp_path):
    path = tmp_path / 'free.uvl'
    path.write_text('features\n    Root\n        optional\n            A\n            B\n')
    data = FMCharacterization.from_path(str(path)).to_json()
    p = {entry['name']: entry['value'] for entry in data['analysis']}
    assert (p['Configurations'], p['Partial variability']) == ('4', '100.0%')


def test_partial_variability_of_typed_models_is_about_boolean_configurations(label):
    # Z3 finds 5 variant features, but the 32 Boolean configurations are over 6 of them.
    assert label('Electricity')['Partial variability']['value'] == '50.0%'


def test_estimated_configurations_do_not_exceed_the_variant_combinations(tmp_path, monkeypatch):
    # 20 optional features, 19 of them forbidden: 2 configurations, structural estimation 2^20
    names = [f'F{i}' for i in range(20)]
    path = tmp_path / 'dead.uvl'
    path.write_text('features\n    Root\n        optional\n'
                    + ''.join(f'            {n}\n' for n in names)
                    + 'constraints\n' + ''.join(f'    !{n}\n' for n in names[1:]))
    monkeypatch.setattr(fm_solvers, 'bdd_metrics', None)  # it fails
    assert str(FMCharacterization.from_path(str(path))['Configurations'].value) == '2'
    monkeypatch.setattr(fm_solvers, 'exact_count', lambda *_: None)  # only SAT is left
    data = FMCharacterization.from_path(str(path)).to_json()
    p = {entry['name']: entry['value'] for entry in data['analysis']}
    assert (p['Configurations'], p['Partial variability']) == ('≤ 2', '100.0%')


def test_text_without_quotes_is_explained(tmp_path):
    path = tmp_path / 'unquoted.uvl'
    path.write_text((MODELS / 'Pizza_z3.uvl').read_text().replace("'Margherita'", 'Margherita'))
    with pytest.raises(FactLabelError) as error:
        FMCharacterization.from_path(str(path))
    message = str(error.value)
    assert "(line 26)" in message and "between single quotes in the model: 'Margherita'" in message
    assert 'allow_malformed_model' not in message


@pytest.mark.parametrize('model', BOOLEAN + TYPED + ['void'])
def test_the_result_is_strict_json(model):
    data = FMCharacterization.from_path(str(MODELS / f'{model}.uvl')).to_json()
    json.dumps(data, allow_nan=False)
    names = [p['name'] for section in ('metadata', 'metrics', 'analysis')
             for p in data[section]]
    assert len(names) == len(set(names))
    assert set(names) <= {p.name for p in feature_models.properties}


def test_an_attribute_in_a_constraint_involves_its_feature(label):
    involved = label('Pizza_z3')['Features in constraints']
    assert involved['value'] == ['Big', 'CheesyCrust', 'Ham', 'Name', 'Neapolitan', 'Salami',
                                 'Sicilian', 'SpicyLvl']
    assert involved['ratio'] <= 1
    assert label('Pizza_z3')['Max features per constraint']['value'] == 3


@pytest.mark.parametrize('model', ['Electricity', 'numbers', 'void_numbers'])
def test_the_counts_say_the_same_as_z3_about_the_features(model, tmp_path, monkeypatch):
    path = MODELS / f'{model}.uvl'
    if not path.exists():
        path = tmp_path / f'{model}.uvl'
        path.write_text('features\n    R\n        optional\n            Integer X\n            A\n'
                        '                optional\n                    B\n            C\n'
                        'constraints\n    X >= 1 & X <= 3\n    A => X > 1\n    A => B\n    !C\n'
                        + '    X == 4\n' * (model == 'void_numbers'))
    names = ('Satisfiable (valid)', 'Configurations', 'Core features', 'Dead features',
             'Variant features', 'False-optional features', 'Unbounded features')

    def result():
        label = FMCharacterization.from_path(str(path))
        return {n: sorted(v) if isinstance(v := label[n].value, list) else str(v) for n in names}

    with monkeypatch.context() as patch:
        for task in ('z3_validity', 'z3_false_optional', 'z3_bounds', 'z3_enumeration'):
            patch.setattr(fm_solvers, task, None)  # calling it would fail
        counted = result()
    monkeypatch.setattr(fm_solvers, 'exact_count', lambda *_: None)
    with_z3 = result()
    if model == 'Electricity':  # too many for Z3
        del counted['Configurations'], with_z3['Configurations']
    assert counted == with_z3


def test_what_z3_cannot_answer_in_time_is_left_out(monkeypatch):
    monkeypatch.setattr(fm_solvers, 'z3_validity', lambda model: time.sleep(60))
    monkeypatch.setattr(fm_solvers, 'z3_bounds', lambda model: time.sleep(60))
    start = time.monotonic()
    label = FMCharacterization.from_path(str(MODELS / 'Pizza_z3.uvl'), time_limit=2)
    assert label.out_of_time and time.monotonic() - start < 10
    # The Boolean part is not an answer about the whole model, that could even be void.
    for name in ('Satisfiable (valid)', 'Core features', 'Unbounded features'):
        assert name not in label
    assert label['Configurations'].value.approximation == '≈'
    for name in ('Unique features', 'Homogeneity', 'Configuration distribution', 'Mean'):
        assert name not in label


@pytest.mark.parametrize('counted', [True, False])
def test_the_commonality_considers_values_and_constraints(monkeypatch, tmp_path, counted):
    """The configurations are {R}, {R, A}, {R, X = 1} and {R, X = 2}."""
    path = tmp_path / 'model.uvl'
    path.write_text('features\n    R\n        optional\n            Integer X\n            A\n'
                    'constraints\n    X => (X >= 1 & X <= 2)\n    A => !X\n')
    if not counted:
        monkeypatch.setattr(fm_solvers, 'exact_count', lambda *_: None)
    label = FMCharacterization.from_path(str(path))
    assert str(label['Configurations'].value) == '4'
    assert label['Unique features'].value == ['A']
    assert label['Pure optional features'].value == ['X']
    assert label['Homogeneity'].value.value == pytest.approx((4 + 2 + 1) / (4 * 3))
    assert [label[name].value for name in ('Mean', 'Min', 'Max')] == [1.75, 1, 2]


def test_there_is_no_commonality_with_infinite_values(tmp_path):
    path = tmp_path / 'model.uvl'
    path.write_text('features\n    R\n        optional\n            Integer X\n            A\n'
                    'constraints\n    X > 1\n')
    label = FMCharacterization.from_path(str(path))
    assert 'Homogeneity' not in label and 'Unique features' not in label


def test_a_cancelled_analysis_leaves_no_process(monkeypatch):
    monkeypatch.setattr(fm_solvers, 'z3_bounds', lambda model: time.sleep(60))

    async def cancel():
        task = asyncio.ensure_future(FMCharacterization.from_path_async(
            str(MODELS / 'Pizza_z3.uvl')))
        await asyncio.sleep(1)
        running = len(multiprocessing.active_children())
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return running

    assert asyncio.run(cancel()) >= 1
    assert not multiprocessing.active_children()

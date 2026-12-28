"""The files of yUML, Umbrello and MagicDraw."""
import io
import pathlib
import re
import tarfile
import zipfile

import pytest

from factlabel import FactLabelError, ModelReadError
from umlfactlabel import DiagramType, UMLCharacterization, uml_diagrams
from umlfactlabel.uml_model import Relation
from umlfactlabel.yuml_reader import parse_yuml

MODELS = pathlib.Path(__file__).parent / 'models'
T = DiagramType


def links(diagram):
    return [(link.kind.value, str(link)) for link in diagram.relationships]


def write(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return str(path)


# What each tool does not have, or draws in another way, of the same diagram in PlantUML.
DIFFERENCES = {
    'shop_magicdraw.mdxml': set(), 'state_machine_magicdraw.mdxml': set(),
    'sequence_magicdraw.mdxml': set(),
    'shop_yuml.yuml': {'Packages', 'Depth of packages', 'Abstract operations'},
    'use_case_yuml.yuml': {'Subjects'},
    'shop_umbrello.xmi': set(), 'shop_umbrello2.xmi': set(), 'object_umbrello.xmi': set(),
    'communication_umbrello.xmi': set(),
    'use_case_umbrello.xmi': {'Subjects'}, 'use_case_umbrello2.xmi': {'Subjects'},
    # The decisions have no name, and there are no partitions
    'activity_umbrello.xmi': {'Activity nodes', 'Decisions', 'Partitions', 'Flows', 'Guarded flows'},
    # An association with a port, and the dependencies have no name in this one
    'component_umbrello.xmi': {'Relationships', 'Associations', 'Required interfaces', 'Connectors'},
    'deployment_umbrello.xmi': {'Devices', 'Execution environments', 'Depth of nodes',
                                'Connected groups'},
    'sequence_umbrello.xmi': {'Activations', 'Asynchronous messages', 'Replies'},
    'state_machine_umbrello.xmi': {'Simple states', 'Composite states', 'Depth of states'},
}


@pytest.mark.parametrize('name', DIFFERENCES)
def test_the_same_diagram_as_in_plantuml(name):
    def values(path):
        label = UMLCharacterization.from_path(str(path)).to_json()
        return {p['name']: sorted(map(plain, p['value'])) if isinstance(p['value'], list)
                else p['value'] for section in ('metrics', 'analysis') for p in label[section]}

    def plain(text):  # neither the packages nor the `: ` of a lifeline that only has a class
        return re.sub(r'\w+::|(?<![\w)]): (?=\w)', '', text)

    base = name.rpartition('_')[0].replace('shop', 'shop_plantuml')
    a, b = values(MODELS / f'{base}.puml'), values(MODELS / name)
    assert a.keys() == b.keys()
    assert {key for key in a if a[key] != b[key]} == DIFFERENCES[name]


# -- yUML ----------------------------------------------------------------------------------------

@pytest.mark.parametrize('text, type_', [
    ('// {type:usecase}\n[A]^[B]', T.USE_CASE), ('// {type:class}\n[A]^[B]', T.CLASS),
    ('// {type:package}\n[A]->[B]', T.PACKAGE), ('// {type:deployment}\n[A]-[B]', T.DEPLOYMENT),
    ('[A]->[B]', T.CLASS), ('[A|+x;+y|z()]', T.CLASS), ('[A]1-0..*>[B]', T.CLASS),
    ('[A{bg:green}]^-.-[B]', T.CLASS), ('[Customer]-(Buy)\n(Buy)>(Log in)', T.USE_CASE),
    ('(start)->(Cook)->(end)', T.ACTIVITY), ('(start)-><a>[yes]->(Cook)', T.ACTIVITY),
    ('(start)->[Idle]-go->[Running]->(end)', T.STATE_MACHINE),
    ('[A]-go->[B]', T.STATE_MACHINE), ('[A]ask>>[B]', T.SEQUENCE), ('[A]ok-->[B]', T.SEQUENCE),
    ('https://yuml.me/diagram/scruffy/usecase/[A]-(B)', T.USE_CASE),
    ('https://app.yuml.me/diagram/v1/activity/clean/(start)-%3E(A).svg', T.ACTIVITY),
    ('<img src="http://yuml.me/diagram/scruffy/class/[A]-&gt;[B]" >', T.CLASS)])
def test_the_type_of_a_yuml_diagram(text, type_):
    diagram = parse_yuml(text)
    assert (diagram.type, diagram.format) == (type_, 'yUML')


@pytest.mark.parametrize('line, expected', [
    ('[A]->[B]', ('association', 'A → B')), ('[A]<-[B]', ('association', 'B → A')),
    ('[A]<>->[B]', ('aggregation', 'A → B')), ('[A]+->[B]', ('aggregation', 'A → B')),
    ('[A]++-1>[B]', ('composition', 'A → B')), ('[A]^[B]', ('generalization', 'B → A')),
    ('[A]^-[B]', ('generalization', 'B → A')), ('[<<A>>]^-.-[B]', ('realization', 'B → A')),
    ('[A]-.->[B]', ('dependency', 'A → B')), ('[A]uses -.->[B]', ('dependency', 'A → B'))])
def test_yuml_class_relationships(line, expected):
    assert links(parse_yuml(f'// {{type:class}}\n{line}')) == [expected]


def test_yuml_classes():
    diagram = parse_yuml('[note: Hi{bg:beige}]-[A|+x: Int;-y|+f();#g(a: Int): Int]\n'
                         '[A]1-owns 0..*>[B], [A]-[C]')
    a = diagram.classifiers[0]
    assert [c.name for c in diagram.classifiers] == ['A', 'B', 'C']
    assert ([x.name for x in a.attributes], [f.name for f in a.operations]) == (['x', 'y'], ['f', 'g'])
    assert [(e.lower, e.upper) for e in diagram.relationships[0].ends] == [(1, 1), (0, None)]


def test_yuml_use_cases():
    assert links(parse_yuml('[Admin]^[User]\n[User]-(Buy)\n(Buy)>(Pay)\n(Buy)<(Coupon)')) == [
        ('generalization', 'Admin → User'), ('association', 'User → Buy'),
        ('include', 'Buy → Pay'), ('extend', 'Coupon → Buy')]


def test_yuml_activities():
    diagram = parse_yuml('(start)->|a|->(A)->|b|,|a|->(B)->|b|->(C)->[Bill]->(D)->(end)')
    assert [n.kind for n in diagram.elements] == ['initial', 'fork', 'action', 'join', 'action',
                                                  'action', 'object node', 'action', 'final']
    assert sum(link.kind is Relation.OBJECT_FLOW for link in diagram.relationships) == 2


def test_yuml_transitions():
    first, second = parse_yuml('// {type:state}\n[A]-pay [x > 1] / receipt->[B]\n'
                               '(A)[go / warn]->(C)').relationships
    assert (first.name, first.guard, first.effect) == ('pay', 'x > 1', 'receipt')
    assert (second.name, second.effect, second.source) == ('go', 'warn', first.source)


@pytest.mark.parametrize('text, message', [
    ('', 'empty'), ('// {type:mindmap}\n[A]', 'not a UML diagram'), ('// {type:x}\n[A]', "'x' is not a type"),
    ('[A]->[B]\n[C]->', 'line 2 is not understood'), ('// {type:sequence}\n{end}', 'line 2'),
    ('// {type:sequence}\n{loop}\n[A]a>[B]', 'not closed')])
def test_yuml_errors(text, message):
    with pytest.raises(FactLabelError, match=message):
        parse_yuml(text)


# -- Umbrello ------------------------------------------------------------------------------------

@pytest.mark.parametrize('name, version', [('shop_umbrello.xmi', '1.2'), ('shop_umbrello2.xmi', '2.1')])
def test_the_versions_of_umbrello(name, version):
    assert uml_diagrams.read(str(MODELS / name)).format == f'Umbrello (XMI {version})'


@pytest.mark.parametrize('suffix, mode', [('.xmi.tgz', 'w:gz'), ('.xmi.tar.bz2', 'w:bz2')])
def test_compressed_files_of_umbrello(tmp_path, suffix, mode):
    path = tmp_path / f'shop{suffix}'
    with tarfile.open(path, mode) as archive:
        archive.add(MODELS / 'shop_umbrello.xmi', 'shop.xmi')
    assert links(uml_diagrams.read(str(path))) == links(
        uml_diagrams.read(str(MODELS / 'shop_umbrello.xmi')))
    with pytest.raises(ModelReadError, match='not a valid compressed file'):
        uml_diagrams.read(write(tmp_path, f'bad{suffix}', b'x' * 600))
    with tarfile.open(tmp_path / f'empty{suffix}', mode) as archive:
        archive.addfile(tarfile.TarInfo('x.txt'), io.BytesIO())
    with pytest.raises(ModelReadError, match='no .xmi file'):
        uml_diagrams.read(str(tmp_path / f'empty{suffix}'))


def test_other_xmi_1_files_are_rejected(tmp_path):
    with pytest.raises(ModelReadError, match='XMI 1'):
        uml_diagrams.read(write(tmp_path, 'old.xmi', '<XMI xmi.version="1.2"><XMI.content/></XMI>'))


def test_nested_fragments_of_umbrello():
    """They are only drawn one inside the other."""
    diagram = uml_diagrams.read(str(MODELS / 'sequence_umbrello.xmi'))
    assert {str(e) for e in diagram.elements if e.kind in ('alt', 'loop', 'opt')} == {
        '(loop)', '(alt)', '(alt)::(opt)'}


# -- MagicDraw -----------------------------------------------------------------------------------

def state_machine():
    return (MODELS / 'state_machine_magicdraw.mdxml').read_text(encoding='utf-8')


def test_projects_of_magicdraw(tmp_path):
    shared = ('<xmi:XMI xmlns:uml="http://www.omg.org/spec/UML/20131001" '
              'xmlns:xmi="http://www.omg.org/spec/XMI/20131001"><uml:Package xmi:type="uml:Package" '
              'xmi:id="shared" name="Shared"><packagedElement xmi:type="uml:Class" xmi:id="Base" '
              'name="Base"/></uml:Package></xmi:XMI>')
    shop = (MODELS / 'shop_magicdraw.mdxml').read_text(encoding='utf-8').replace(
        'xmi:id="Log" name="Log"/>',
        'xmi:id="Log" name="Log"><generalization xmi:id="g9" general="Base"/></packagedElement>')
    for name, parts in {
            'new.mdzip': {'com.nomagic.ci.metamodel.project': 'x',
                          'com.nomagic.magicdraw.uml_model.model': shop,
                          'com.nomagic.magicdraw.uml_model.shared_model': shared},
            'old.mdzip': {'shop.mdxml': shop}}.items():
        with zipfile.ZipFile(tmp_path / name, 'w') as file:
            for part, content in parts.items():
                file.writestr(part, content)
    new, old = (uml_diagrams.read(str(tmp_path / f'{name}.mdzip')) for name in ('new', 'old'))
    assert new.format == old.format == 'MagicDraw (UML 2 XMI)'
    assert ('generalization', 'Log → Shared::Base') in links(new)
    assert ('generalization', 'Log → (external)') in links(old)
    with pytest.raises(ModelReadError):
        uml_diagrams.read(write(tmp_path, 'bad.mdzip', b'not a zip'))


def test_the_metaclasses_of_magicdraw(tmp_path):
    """Their identifiers say nothing: the names are in an extension."""
    original = (MODELS / 'profile_xmi.uml').read_text(encoding='utf-8')
    text = re.sub(r'<type xmi:type="uml:Class" href="[^"]*#(\w+)"/>',
                  r'''<type href="UML_Standard_Profile.mdzip#_9_0_1"><xmi:Extension extender="MagicDraw">
                  <referenceExtension referentPath="UML Standard Profile::UML2 Metamodel::\1"/>
                  </xmi:Extension></type>''', original)
    assert text != original
    assert links(uml_diagrams.read(write(tmp_path, 'p.mdxml', text))) == links(
        uml_diagrams.read(str(MODELS / 'profile_xmi.uml')))


def test_the_type_of_a_magicdraw_model_is_that_of_its_diagrams(tmp_path):
    """Although the model has more elements that are not drawn."""
    classes = ''.join(f'<packagedElement xmi:type="uml:Class" xmi:id="c{i}" name="C{i}"/>'
                      for i in range(99))
    text = state_machine().replace('</uml:Model>', f'{classes}</uml:Model>')
    diagram = uml_diagrams.read(write(tmp_path, 'm.mdxml', text))
    assert (diagram.type, diagram.others) == (T.STATE_MACHINE, [T.CLASS])
    text = text.replace('State Machine Diagram', 'Class Diagram')
    assert uml_diagrams.read(write(tmp_path, 'm.xmi', text)).type is T.CLASS

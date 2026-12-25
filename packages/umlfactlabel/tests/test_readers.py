import pathlib

import pytest

from factlabel import FactLabelError, ModelReadError
from umlfactlabel import UMLCharacterization, class_diagrams
from umlfactlabel.mermaid_reader import parse_mermaid

MODELS = pathlib.Path(__file__).parent / 'models'
XMI = '''<xmi:XMI xmlns:xmi="http://schema.omg.org/spec/XMI/2.1" xmlns:uml="http://schema.omg.org/spec/UML/2.1">
<uml:Model xmi:type="uml:Model" name="m">{}</uml:Model></xmi:XMI>'''


def read_xmi(tmp_path, body, document=XMI):
    path = tmp_path / 'model.xmi'
    path.write_text(document.replace('{}', body), encoding='utf-8')
    return class_diagrams.read(str(path))


def relations(diagram):
    return [(r.kind.value, str(r)) for r in diagram.relationships]


def test_the_same_diagram_in_both_formats():
    mermaid, xmi = (UMLCharacterization.from_path(str(MODELS / name)).to_json()
                    for name in ('shop.mmd', 'shop_xmi.uml'))
    for section in ('metrics', 'analysis'):
        for a, b in zip(mermaid[section], xmi[section], strict=True):
            if isinstance(a['value'], list):
                a, b = a | {'value': sorted(a['value'])}, b | {'value': sorted(b['value'])}
            assert a == b


def test_eclipse_paths_without_identifiers():
    diagram = class_diagrams.read(str(MODELS / 'eclipse_paths.uml'))
    assert relations(diagram) == [('association', 'Post → User')]
    assert [(e.lower, e.upper) for e in diagram.relationships[0].ends] == [(1, 1), (0, None)]
    assert not any(c.attributes for c in diagram.classifiers)  # they are the ends


def test_references_in_child_elements(tmp_path):
    diagram = read_xmi(tmp_path, '''
        <packagedElement xmi:type="uml:Interface" xmi:id="i" name="I"/>
        <packagedElement xmi:type="uml:Class" xmi:id="a" name="A">
          <generalization xmi:type="uml:Generalization" xmi:id="g"><general xmi:idref="b"/></generalization>
          <generalization xmi:id="g2"><general xmi:type="uml:Class" href="other.uml#X"/></generalization>
          <ownedAttribute xmi:id="p"><type xmi:idref="b"/></ownedAttribute>
          <ownedAttribute xmi:id="q" name="q"><type xmi:idref="b"/></ownedAttribute>
        </packagedElement>
        <packagedElement xmi:type="uml:Class" xmi:id="b" name="B"/>
        <packagedElement xmi:type="uml:AssociationClass" xmi:id="ac" name="AC">
          <memberEnd xmi:idref="p"/><memberEnd xmi:idref="e"/>
          <ownedEnd xmi:id="e"><type xmi:idref="a"/></ownedEnd>
        </packagedElement>
        <packagedElement xmi:type="uml:InterfaceRealization" xmi:id="r">
          <client xmi:idref="b"/><supplier xmi:idref="i"/></packagedElement>''')
    assert relations(diagram) == [('generalization', 'A → B'), ('generalization', 'A → (external)'),
                                  ('association', 'A → B'), ('realization', 'B → I')]
    a, association = diagram.classifiers[1], diagram.classifiers[3]
    assert [x.name for x in a.attributes] == ['q']  # p is an end, although it does not say so
    assert association.is_association


def test_the_part_and_the_whole_of_a_composition(tmp_path):
    diagram = read_xmi(tmp_path, '''
        <packagedElement xmi:type="uml:Class" xmi:id="car" name="Car">
          <ownedAttribute xmi:id="w" type="wheel" aggregation="composite" association="x">
            <upperValue xmi:type="uml:LiteralUnlimitedNatural" value="*"/></ownedAttribute></packagedElement>
        <packagedElement xmi:type="uml:Class" xmi:id="wheel" name="Wheel"/>
        <packagedElement xmi:type="uml:Association" xmi:id="x" memberEnd="w c">
          <ownedEnd xmi:id="c" type="car" association="x"/></packagedElement>''')
    [composition] = diagram.relationships
    assert (composition.kind.value, str(composition)) == ('composition', 'Car → Wheel')
    whole, part = sorted(composition.ends, key=lambda end: end.classifier.name)
    assert (whole.is_whole, whole.lower, whole.upper) == (True, 1, 1)
    assert (part.is_whole, part.lower, part.upper) == (False, 1, None)


@pytest.mark.parametrize('document, message', [
    ('nothing', 'not valid XML'),
    ('<XMI xmi.version="1.2" xmlns:UML="org.omg.xmi.namespace.UML"/>', 'XMI 1.x'),
    (XMI, 'no classes nor interfaces')])
def test_what_is_not_a_class_diagram(tmp_path, document, message):
    with pytest.raises(ModelReadError, match=message):
        read_xmi(tmp_path, '', document)


@pytest.mark.parametrize('line, kind, relation', [
    ('A <|-- B', 'generalization', 'B → A'), ('A --|> B', 'generalization', 'A → B'),
    ('A <|.. B', 'realization', 'B → A'), ('A ..|> B', 'realization', 'A → B'),
    ('A *-- B', 'composition', 'A → B'), ('A --* B', 'composition', 'B → A'),
    ('A o-- B', 'aggregation', 'A → B'), ('A --o B', 'aggregation', 'B → A'),
    ('A --> B', 'association', 'A → B'), ('A <-- B : uses', 'association', 'B → A'),
    ('A -- B', 'association', 'A → B'), ('A<-->B', 'association', 'A → B'),
    ('A ..> B', 'dependency', 'A → B'), ('A <.. B', 'dependency', 'B → A'),
    ('A ()-- B', 'realization', 'B → A'), ('A~T~ "1" *-- "0..n" B~Map~K, V~~', 'composition', 'A → B'),
    ('`My class` "1"-->"*" n-b:::red : x', 'association', 'My class → n-b')])
def test_mermaid_relations(line, kind, relation):
    assert relations(parse_mermaid(f'classDiagram\n{line}')) == [(kind, relation)]


@pytest.mark.parametrize('text, bounds', [
    ('1', (1, 1)), ('*', (0, None)), ('0..1', (0, 1)), ('1..*', (1, None)), ('2 .. n', (2, None)),
    ('many', (0, None))])
def test_mermaid_multiplicities(text, bounds):
    end = parse_mermaid(f'classDiagram\nA "{text}" --> B').relationships[0].ends[0]
    assert (end.lower, end.upper) == bounds


def test_mermaid_members():
    diagram = parse_mermaid('''%%{init: {"theme":
    "dark"}}%%
    classDiagram-v2
    class A["Label"]:::style {
        +String name$
        -age: int = 3
        #run(Map~String, B~ x, int y)* List~B~
        ~stop()$
        plain
    }
    A : +B another
    <<Abstract>> A
    class Colour { <<enumeration>>; RED; GREEN }
    note for A "It has a : colon"
    accDescr {
        class NotThis
    }
    B''')
    a, colour, b = diagram.classifiers
    assert a.abstract and (a.name, colour.kind.value, b.name) == ('A', 'enumeration', 'B')
    assert [(x.name, x.visibility, x.static) for x in a.attributes] == [
        ('name', 'public', True), ('age', 'private', False), ('plain', None, False),
        ('another', 'public', False)]
    assert [(o.name, o.visibility, o.static, o.abstract, o.parameters) for o in a.operations] == [
        ('run', 'protected', False, True, 2), ('stop', 'package', True, False, 0)]
    assert a.operations[0].types == a.attributes[-1].types == [b]
    assert not colour.attributes and not colour.operations


@pytest.mark.parametrize('text, message', [
    ('flowchart LR\nA --> B', "not a class diagram, but 'flowchart'"), ('', 'empty'),
    ('classDiagram\n\n  A ==> B', r'line 3 is not understood: A ==> B')])
def test_mermaid_errors(text, message):
    with pytest.raises(FactLabelError, match=message):
        parse_mermaid(text)

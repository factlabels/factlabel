"""The diagrams that are not of classes: how their type is known, how they are read and what is
known about them. Their complete results are those of the reference."""
import json
import pathlib
import zipfile

import pytest

from factlabel import DatasetLabel, FactLabelError
from umlfactlabel import DiagramType, UMLCharacterization, service, uml_diagrams
from umlfactlabel.mermaid_reader import parse_mermaid
from umlfactlabel.plantuml_reader import parse_plantuml
from umlfactlabel.uml_model import Relation

MODELS = pathlib.Path(__file__).parent / 'models'
T = DiagramType


def plantuml(text):
    return UMLCharacterization.from_model(parse_plantuml(f'@startuml\n{text}\n@enduml'), 'test')


def mermaid(text):
    return UMLCharacterization.from_model(parse_mermaid(text), 'test')


def type_of(text):
    return parse_plantuml(f'@startuml\n{text}\n@enduml').type


def links(diagram):
    return [(link.kind.value, str(link)) for link in diagram.relationships]


# -- the types -----------------------------------------------------------------------------------

@pytest.mark.parametrize('type_', T, ids=lambda t: t.name.lower())
def test_every_type_has_reference_models_in_plantuml_and_xmi(type_):
    name = 'shop' if type_ is T.CLASS else type_.name.lower()
    plantuml_name = 'shop_plantuml.puml' if type_ is T.CLASS else f'{name}.puml'
    for file in (plantuml_name, f'{name}_xmi.uml'):
        label = UMLCharacterization.from_path(str(MODELS / file))
        assert label['Diagram type'].value == type_.value
        assert label['Classification'].value == type_.classification


def test_the_classification_is_that_of_uml():
    of = {name: {t.name for t in T if t.classification == name}
          for name in {t.classification for t in T}}
    assert of == {
        'Structural diagram': {'CLASS', 'COMPONENT', 'OBJECT', 'DEPLOYMENT', 'PACKAGE',
                               'COMPOSITE_STRUCTURE', 'PROFILE'},
        'Behavioral diagram': {'USE_CASE', 'ACTIVITY', 'STATE_MACHINE'},
        'Behavioral diagram / Interaction diagram': {
            'SEQUENCE', 'COMMUNICATION', 'INTERACTION_OVERVIEW', 'TIMING'}}


ONLY_IN_ONE_FORMAT = {
    'timing': {'Timeline states', 'Duration'},           # XMI has neither the moments nor `has`
    'sequence_mermaid': {'Interaction uses'},
}


@pytest.mark.parametrize('name', [f'{t.name.lower()}_xmi.uml' for t in T if t is not T.CLASS]
                         + ['state_machine_mermaid.mmd', 'sequence_mermaid.mmd'])
def test_the_same_diagram_in_every_format(name):
    stem = name.partition('.')[0]
    base = stem.removesuffix('_xmi').removesuffix('_mermaid')
    written, other = (UMLCharacterization.from_path(str(MODELS / file)).to_json()
                      for file in (f'{base}.puml', name))
    ignored = ONLY_IN_ONE_FORMAT.get(stem, ONLY_IN_ONE_FORMAT.get(base, set())
                                     if stem.endswith('_xmi') else set())
    for section in ('metrics', 'analysis'):
        a, b = ({p['name']: sorted(p['value']) if isinstance(p['value'], list) else p['value']
                 for p in label[section] if p['name'] not in ignored} for label in (written, other))
        assert a == b


@pytest.mark.parametrize('text, type_', [
    ('Alice -> Bob: hello', T.SEQUENCE), ('A --> B', T.SEQUENCE),
    ('actor Bob\nBob -> Shop : buy', T.SEQUENCE),
    ('actor Bob\ndatabase DB\nBob -> DB : 1: query', T.SEQUENCE),
    ('actor Bob\nBob --> (Buy)', T.USE_CASE), (':Bob: -- (Buy)', T.USE_CASE),
    ('[A] --> [B]', T.COMPONENT), ('[A] - HTTP', T.COMPONENT),
    ('component A\nartifact a.jar\na.jar ..> A', T.COMPONENT),
    ('node N\nN -- [A]', T.DEPLOYMENT), ('artifact a.jar', T.DEPLOYMENT),
    ('object a\nobject b\na -- b', T.OBJECT),
    ('object a\nobject b\na -- b : 1: go()', T.COMMUNICATION),
    ('package a {\n}\npackage b {\n}\na ..> b', T.PACKAGE),
    ('state A\nA --> B', T.STATE_MACHINE), ('[*] --> A', T.STATE_MACHINE),
    ('start\n:Go;\nstop', T.ACTIVITY), ('(*) --> "Go"', T.ACTIVITY),
    (':ref A;\n:ref B;', T.INTERACTION_OVERVIEW),
    ('concise "Lamp" as L\n@0\nL is on', T.TIMING),
    ('component Car {\n port p\n component "e : Engine" as e\n}', T.COMPOSITE_STRUCTURE),
    ('stereotype Table\nmetaclass Class\nTable --> Class', T.PROFILE),
    ('A <|-- B', T.CLASS), ('class A\nclass B\nA --> B', T.CLASS),
    # The words of the language may also be the names of the classes.
    ('Object <|-- Node', T.CLASS), ('Node "1" *-- "2" Artifact', T.CLASS),
    ('Group : name\nGroup <|-- Loop', T.CLASS), ('State <|-- Start', T.CLASS),
    ('Actor <|-- Component', T.CLASS), ('class A\nobject a {\n x = 1\n}', T.CLASS)])
def test_the_type_of_a_plantuml_diagram(text, type_):
    assert type_of(text) is type_


def test_a_comment_may_say_the_type():
    text = 'component Car {\n port p\n component engine\n}'
    assert type_of(text) is T.COMPONENT
    assert type_of(f"' uml: Composite Structure\n{text}") is T.COMPOSITE_STRUCTURE
    assert type_of("' UML: interaction-overview diagram\n:Pay;") is T.INTERACTION_OVERVIEW
    assert type_of("' uml: component diagram\nrectangle A\nrectangle B\nA --> B") is T.COMPONENT


def test_the_type_of_the_only_diagram_of_enterprise_architect(tmp_path):
    path = tmp_path / 'model.xmi'
    path.write_text('''<xmi:XMI xmlns:xmi="http://schema.omg.org/spec/XMI/2.1" xmlns:uml="http://schema.omg.org/spec/UML/2.1">
        <uml:Model xmi:type="uml:Model" name="m">
          <packagedElement xmi:type="uml:Class" xmi:id="a" name="A"/>
          <packagedElement xmi:type="uml:Class" xmi:id="b" name="B"/>
          <packagedElement xmi:type="uml:Actor" xmi:id="c" name="C"/>
          <packagedElement xmi:type="uml:UseCase" xmi:id="u" name="U"/>
          <packagedElement xmi:type="uml:Class" xmi:id="d" name="D"/></uml:Model>
        <xmi:Extension extender="Enterprise Architect"><diagrams><diagram xmi:id="x">
          <properties name="d" type="Use Case"/></diagram></diagrams></xmi:Extension></xmi:XMI>''')
    diagram = uml_diagrams.read(str(path))
    assert diagram.type is T.USE_CASE and diagram.others == [T.CLASS]
    path.write_text(path.read_text().replace('type="Use Case"', ''))
    assert uml_diagrams.read(str(path)).type is T.CLASS  # it is what it has the most of


def test_a_label_only_has_the_metrics_of_its_type():
    label = plantuml('[*] --> A')
    assert 'States' in label and 'Classes' not in label and 'Finitely satisfiable' not in label
    assert 'Also in the model' not in label


def test_a_dataset_with_different_diagrams(tmp_path):
    path = tmp_path / 'several.zip'
    with zipfile.ZipFile(path, 'w') as file:
        for name in ('shop.mmd', 'sequence.puml', 'sequence_mermaid.mmd'):
            file.write(MODELS / name, name)
    label = DatasetLabel.from_zip(UMLCharacterization, str(path)).to_json()
    metadata = {p['name']: p['value'] for p in label['metadata']}
    assert metadata['Diagram type'] == 'Sequence diagram (2); Class diagram (1)'
    lifelines = next(p for p in label['metrics'] if p['name'] == 'Lifelines')
    assert lifelines['summary'][0]['value'] == '2 of 3'


def test_the_labels_saved_when_it_was_only_for_class_diagrams():
    label = json.loads((MODELS.parent / 'reference' / 'shop.json').read_text())
    assert service.load_characterization(label | {'kind': 'UML class diagram'})['name'] == 'shop'


# -- structural diagrams and use cases -----------------------------------------------------------

@pytest.mark.parametrize('line, expected', [
    ('[A] - I', ('provided interface', 'A → I')), ('I - [A]', ('provided interface', 'A → I')),
    ('[A] ..> I : use', ('required interface', 'A → I')), ('[A] --( I', ('required interface', 'A → I')),
    ('[A] --() I', ('provided interface', 'A → I')), ('[A] -(0- [B]', ('connector', 'A → B')),
    ('[A] --> [B]', ('dependency', 'A → B')), ('[A] <.. [B]', ('dependency', 'B → A')),
    ('[A] -- [B]', ('connector', 'A → B')), ('[A] -[#red]left-> [B]', ('dependency', 'A → B')),
    ('[A] ..|> I', ('provided interface', 'A → I')), ('[A] --|> [B]', ('generalization', 'A → B'))])
def test_component_relationships(line, expected):
    [(kind, text)] = links(parse_plantuml(f'@startuml\n{line}\n@enduml'))
    assert (kind, text.partition(':')[0]) == expected


@pytest.mark.parametrize('line, expected', [
    ('(A) ..> (B) : <<include>>', 'include'), ('(A) .> (B) : include', 'include'),
    ('(A) <.. (B) : <<extends>>', 'extend'), ('(A) <|-- (B)', 'generalization'),
    ('u -- (A)', 'association'), ('u --> (A) : does', 'association')])
def test_use_case_relationships(line, expected):
    assert links(parse_plantuml(f'@startuml\nactor u\n{line}\n@enduml'))[0][0] == expected


def test_the_rules_of_the_use_cases():
    label = plantuml('''actor a\nactor b\na -- b\na -- (A)\n(A) ..> (B) : include
        (B) ..> (A) : include\n(A) -- (C)\n(D) ..> (B) : extend\n(E) <|-- (F)''')
    assert label['Wrong associations'].value == ['a → b', 'A → C']
    assert label['Use cases in inclusion cycles'].value == ['A', 'B']
    assert label['Use cases without actors'].value == ['E', 'F']
    assert not label['Well-formed'].value


def test_dependencies_through_interfaces():
    label = plantuml('[A] ..> I : use\n[B] -- I\n[B] --> [C]\n[C] --> [A]\n[D] --> [A]')
    assert label['Elements in dependency cycles'].value == ['A', 'B', 'C']
    assert (label['Max fan-in'].value, label['Max fan-out'].value) == (2, 1)


def test_objects_and_maps():
    diagram = parse_plantuml('''@startuml
        object "a : A" as a {
          x = 1
          y => 2
        }
        map M {
          k => v
          l *-> a
        }
        a : z = 3
        @enduml''')
    a, m = diagram.elements
    assert (a.name, a.type, a.details) == ('a', 'A', ['x', 'y', 'z'])
    assert m.details == ['k', 'l'] and links(diagram) == [('link', 'M → a : A')]


# -- activities ----------------------------------------------------------------------------------

def flows(text):
    diagram = parse_plantuml(f'@startuml\n{text}\n@enduml')
    return [f'{link.source.label} → {link.target.label}' + (f' [{link.guard}]' if link.guard else '')
            for link in diagram.relationships]


@pytest.mark.parametrize('text, expected', [
    ('start\nif (x?) then (yes)\n:A;\nendif\nstop',
     ['(initial) → x?', 'x? → A [yes]', 'A → (merge)', 'x? → (merge) [else]', '(merge) → (final)']),
    ('if (x?) then (1)\n:A;\nelseif (y?) then (2)\n:B;\nelse (3)\nstop\nendif\n:C;',
     ['x? → A [1]', 'x? → y? [else]', 'y? → B [2]', 'y? → (final) [3]', 'A → (merge)', 'B → (merge)',
      '(merge) → C']),
    ('repeat\n:A;\nbackward:B;\nrepeat while (more?) is (yes) not (no)\n:C;',
     ['(merge) → A', 'A → more?', 'more? → B [yes]', 'B → (merge)', 'more? → C [no]']),
    ('while (x?) is (yes)\n:A;\nbreak\nendwhile (no)\n:B;',
     ['(merge) → x?', 'x? → A [yes]', 'x? → B [no]', 'A → B']),
    ('switch (x?)\ncase (1)\n:A;\ncase (2)\n:B;\nendswitch',
     ['x? → A [1]', 'x? → B [2]', 'A → (merge)', 'B → (merge)']),
    ('split\n:A;\nkill\nsplit again\n:B;\nend split\n:C;',
     ['(fork) → A', '(fork) → B', 'B → (join)', '(join) → C']),
    (':A;\n-> then;\n:several\nlines;', ['A → several lines']),
    (':A;\n(X)\ndetach\n(X)\n:B;', ['A → X', 'X → B']),
    ('(*) --> "A"\nif "x?" then\n-->[yes] "B"\n--> ===S===\nelse\n-->[no] "C"\n--> ===S===\nendif\n'
     '--> (*)',
     ['(initial) → A', 'A → x?', 'x? → B [yes]', 'B → S', 'x? → C [no]', 'C → S', 'S → (final)'])])
def test_the_flows_of_an_activity(text, expected):
    assert flows(text) == expected


def test_the_analysis_of_an_activity():
    label = plantuml('start\n:A;\nwhile (true)\n:B;\nendwhile\n-[hidden]->\ndetach\n:C;\nstop')
    assert label['Unreachable nodes'].value == ['C', '(final)']
    label = plantuml('(*) --> "A"\n"A" --> "B"\n"B" --> "A"')
    assert label['Nodes in endless loops'].value == ['(initial)', 'A', 'B']
    assert label['Cyclomatic complexity'].value == 1


# -- state machines ------------------------------------------------------------------------------

def test_the_analysis_of_a_state_machine():
    label = plantuml('''[*] --> A
        state A {
          [*] --> B
          B --> C : go
          --
          [*] --> D
        }
        A --> E : e [x > 1] / f()
        A --> F : e [x > 1]
        F --> G
        E --> [*]
        [*] --> H
        G -> G
        E --> A[H] : back
        E : entry / open
        E : a comment''')
    assert label['Orthogonal states'].value == ['A']
    assert label['Unreachable nodes'].value == []
    assert label['States without exit'].value == ['G', 'H']  # C and D are left when A is
    assert label['Conflicting transitions'].value == ['A → E: e', 'A → F: e']
    assert label['Wrong control nodes'].value == ['(initial)']  # it has two ways out
    assert label['Internal activities'].value == ['E.entry / open']


def test_a_state_machine_of_mermaid():
    label = mermaid('''---
title: Something
---
stateDiagram-v2
    direction LR
    classDef bad fill:#f00
    state "A long name" as s1
    s1:::bad --> s2 : go %% comment
    state c <<choice>>
    s2 --> c
    c --> s1: [again]
    c --> [*]
    note right of s1
        With --> arrows
    end note
    note left of s2 : a short one
    state s2 {
        x --> y
        --
        z
    }''')
    assert label['States'].value == ['A long name', 's2', '(final)', 's2::x', 's2::y', 's2::z']
    assert label['Transitions with guard'].value == ['(choice) → A long name'.replace('(choice)', 'c')]
    assert label['Orthogonal states'].value == ['s2'] and label['Well-formed'].value


# -- interactions --------------------------------------------------------------------------------

@pytest.mark.parametrize('line, kind, text', [
    ('A -> B : x', 'synchronous message', 'A → B: x'), ('A <- B', 'synchronous message', 'B → A'),
    ('A ->> B', 'asynchronous message', 'A → B'), ('A -\\ B', 'asynchronous message', 'A → B'),
    ('A --> B', 'reply', 'A → B'), ('A <-- B', 'reply', 'B → A'),
    ('[-> A : x', 'synchronous message', '(external) → A: x'),
    ('A ->] : x', 'synchronous message', 'A → (external): x'),
    ('A ->x B', 'synchronous message', 'A → (external)'),
    ('A -[#red]> B ++ : x', 'synchronous message', 'A → B: x'),
    ('A -> B ** : new', 'creation', 'A → B: new'), ('A -> B !! : end', 'destruction', 'A → B: end'),
    ('"A b" -> "C d" as C : x', 'synchronous message', 'A b → C d: x')])
def test_plantuml_messages(line, kind, text):
    diagram = parse_plantuml(f'@startuml\nparticipant Z\n{line}\n@enduml')
    assert links(diagram) == [(kind, text)]


@pytest.mark.parametrize('line, kind', [
    ('A->>B: x', 'synchronous message'), ('A->>+B: x', 'synchronous message'),
    ('A-)B: x', 'asynchronous message'), ('A-->>-B: x', 'reply'), ('A->B: x', 'synchronous message')])
def test_mermaid_messages(line, kind):
    assert links(parse_mermaid(f'sequenceDiagram\n{line}')) == [(kind, 'A → B: x')]


def test_the_analysis_of_a_sequence():
    label = plantuml('''participant A\nparticipant "A : Shop" as S\nparticipant Idle
        A -> S ++ : buy
        return done
        S --> C : unexpected
        A -> D : end
        destroy D
        A -> D : late
        group strict
          par
            A -> S
          else
            A -> S
          end
        end''')
    assert label['Lifelines'].value == ['A', 'A : Shop', 'Idle', 'C', 'D']
    assert label['Replies'].size == 2 and label['Replies without a call'].size == 1
    assert label['Lifelines without activity'].value == ['Idle']
    assert label['Depth of fragments'].value == 2 and label['Parallels'].size == 1
    label = plantuml('A -> D : end\ndestroy D\nA -> D : late')
    assert label['Messages after the destruction'].value == ['A → D: late']


def test_the_numbers_of_a_communication():
    label = plantuml('object A\nobject B\nA -- B : 1: a\\n1.2: b <\\n2a: c\\n2b: d\\n4: e\\n4: f')
    assert label['Links'].size == 1
    assert label['Messages'].value[1] == 'B → A: 1.2: b'
    assert label['Wrong sequence numbers'].value == ['B → A: 1.2: b', 'A → B: 4: e', 'A → B: 4: f']


def test_the_moments_of_a_timing_diagram():
    diagram = parse_plantuml('''@startuml
        clock clk with period 50
        robust "Door" as D
        @10
        D is open
        @+5
        D is closed
        @D
        0 is {-}
        +100 is open
        D@10 <-> @15 : {5}
        @enduml''')
    assert diagram.duration == 100
    assert links(diagram) == [('transition', 'Door::open → Door::closed'),
                              ('transition', 'Door::closed → Door::open')]


@pytest.mark.parametrize('text, message', [
    ('participant A\nloop x\nA -> A', 'not closed'), ('participant A\nend', 'does not close anything'),
    ('start\nif (x) then\n:A;', '`if` is not closed'), ('start\nendwhile', 'not inside while'),
    ('state A\nA --> B\n???', 'line 4 is not understood'),
    ('concise L\n@0\nM is on', 'not declared'), ("' uml: sequence\nstate A\nA --> B\nclass X", 'line')])
def test_errors(text, message):
    with pytest.raises(FactLabelError, match=message):
        parse_plantuml(f'@startuml\n{text}\n@enduml')


def test_every_relation_of_the_model_is_used():
    used = {link.kind for path in MODELS.iterdir()
            for link in uml_diagrams.read(str(path)).relationships}
    assert set(Relation) - used == {Relation.OBJECT_FLOW, Relation.DESTRUCTION}

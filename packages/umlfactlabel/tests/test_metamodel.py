"""The reader of XMI against PyEcore, that reads the models with the official metamodel of UML."""
import pathlib
from collections import Counter

import pytest

from umlfactlabel import DiagramType, uml_diagrams
from umlfactlabel.uml_model import Relation

pytest.importorskip('pyecore')

from pyecore import ecore  # noqa: E402
from pyecore.resources import URI, ResourceSet, global_registry  # noqa: E402

HERE = pathlib.Path(__file__).parent
TYPES = 'http://www.eclipse.org/uml2/5.0.0/Types'
CLASSES = {'Class', 'AssociationClass', 'Component'}
DATA_TYPES = {'DataType', 'PrimitiveType'}


@pytest.fixture(scope='module')
def uml():
    types = ecore.EPackage(name='types', nsURI=TYPES, nsPrefix='types')
    for name, kind, read in (
            ('String', str, str), ('Integer', int, int), ('Real', float, float),
            ('Boolean', bool, lambda text: text == 'true'),
            ('UnlimitedNatural', int, lambda text: -1 if text == '*' else int(text))):
        types.eClassifiers.append(ecore.EDataType(name=name, eType=kind, from_string=read))
    global_registry[TYPES], global_registry[ecore.nsURI] = types, ecore
    return resources().get_resource(URI(str(HERE / 'metamodel' / 'UML.ecore'))).contents[0]


def resources():
    result = ResourceSet()
    plugin = 'platform:/plugin/org.eclipse.'
    result.uri_mapper[plugin + 'emf.ecore/model/Ecore.ecore'] = ecore.nsURI
    result.uri_mapper[plugin + 'uml2.types/model/Types.ecore'] = TYPES
    return result


MODELS = sorted((HERE / 'models').glob('*.uml'))
OF_CLASSES = [path for path in MODELS if path.stem in ('shop_xmi', 'eclipse_paths')]
# The kinds of the elements and of the relationships of the other diagrams -> their metaclasses
KINDS = {
    'component': ['Component'], 'interface': ['Interface'], 'artifact': ['Artifact'],
    'port': ['Port'], 'device': ['Device'], 'execution environment': ['ExecutionEnvironment'],
    'stereotype': ['Stereotype'], 'use case': ['UseCase'], 'state': ['State'],
    'action': ['OpaqueAction'], 'interaction use': ['CallBehaviorAction', 'InteractionUse'],
    'decision': ['DecisionNode'], 'merge': ['MergeNode'], 'fork': ['ForkNode'],
    'join': ['JoinNode'], 'partition': ['ActivityPartition'], 'initial': ['InitialNode', 'Pseudostate'],
    'final': ['ActivityFinalNode', 'FinalState'], 'time constraint': ['DurationConstraint'],
    'activation': ['BehaviorExecutionSpecification'],
}
RELATIONS = {
    Relation.PROVIDED: 'InterfaceRealization', Relation.REQUIRED: 'Usage',
    Relation.CONNECTOR: 'Connector', Relation.COMMUNICATION_PATH: 'CommunicationPath',
    Relation.DEPLOYMENT: 'Deployment', Relation.IMPORT: 'PackageImport',
    Relation.MERGE: 'PackageMerge', Relation.EXTENSION: 'Extension', Relation.INCLUDE: 'Include',
    Relation.EXTEND: 'Extend', Relation.GENERALIZATION: 'Generalization',
    Relation.FLOW: 'ControlFlow', Relation.DEPENDENCY: 'Dependency',
}


def read_with_metamodel(uml, path):
    reader = resources()
    reader.metamodel_registry[uml.nsURI] = uml
    model = reader.get_resource(URI(str(path))).contents[0]
    return [model, *model.eAllContents()]


@pytest.mark.parametrize('path', [p for p in MODELS if p not in OF_CLASSES], ids=lambda p: p.stem)
def test_the_other_diagrams_have_what_the_metamodel_says(uml, path):
    expected = Counter(element.eClass.name for element in read_with_metamodel(uml, path))
    diagram = uml_diagrams.read(str(path))
    kinds = Counter(element.kind for element in diagram.elements)
    relations = Counter(link.kind for link in diagram.relationships)
    for kind, names in KINDS.items():
        if kinds[kind]:
            assert kinds[kind] == sum(expected[name] for name in names), kind
    for relation, name in RELATIONS.items():
        if relations[relation]:
            assert relations[relation] == expected[name], relation
    assert sum(relations[r] for r in relations if r.is_message) == expected['Message']
    if diagram.type is DiagramType.STATE_MACHINE:
        assert relations[Relation.TRANSITION] == expected['Transition']
    if diagram.type.is_interaction and expected['Lifeline']:
        assert sum(kinds[k] for k in ('actor', 'lifeline')) == expected['Lifeline']


@pytest.mark.parametrize('path', OF_CLASSES, ids=lambda p: p.stem)
def test_the_reader_finds_what_the_metamodel_says(uml, path):
    elements = read_with_metamodel(uml, path)
    expected = Counter(element.eClass.name for element in elements)
    properties = [e for e in elements if e.eClass.name == 'Property']

    diagram = uml_diagrams.read(str(path))
    kinds = Counter(classifier.kind.value for classifier in diagram.classifiers)
    relations = Counter(relation.kind.value for relation in diagram.relationships)
    assert kinds['class'] == sum(expected[name] for name in CLASSES)
    assert kinds['interface'] == expected['Interface']
    assert kinds['enumeration'] == expected['Enumeration']
    assert kinds['data type'] == sum(expected[name] for name in DATA_TYPES)
    assert sum(len(c.attributes) for c in diagram.classifiers) == sum(
        p.association is None for p in properties)
    assert sum(len(c.operations) for c in diagram.classifiers) == expected['Operation']
    assert relations['generalization'] == expected['Generalization']
    associations = [r for r in diagram.relationships if r.kind.is_association]
    assert len(associations) == expected['Association'] + expected['AssociationClass']
    assert relations['composition'] == sum(str(p.aggregation) == 'composite' for p in properties)
    assert relations['aggregation'] == sum(str(p.aggregation) == 'shared' for p in properties)
    assert len(diagram.packages) == expected['Package']

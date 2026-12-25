"""The reader of XMI against PyEcore, that reads the models with the official metamodel of UML."""
import pathlib
from collections import Counter

import pytest

from umlfactlabel import class_diagrams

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


@pytest.mark.parametrize('path', sorted((HERE / 'models').glob('*.uml')), ids=lambda p: p.stem)
def test_the_reader_finds_what_the_metamodel_says(uml, path):
    reader = resources()
    reader.metamodel_registry[uml.nsURI] = uml
    model = reader.get_resource(URI(str(path))).contents[0]
    elements = [model, *model.eAllContents()]
    expected = Counter(element.eClass.name for element in elements)
    properties = [e for e in elements if e.eClass.name == 'Property']

    diagram = class_diagrams.read(str(path))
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

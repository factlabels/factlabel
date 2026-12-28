"""The diagrams of a UML 2 model in XMI.

The file has the elements of the model, but not always what diagrams show them. If the tool says it
(MagicDraw, Enterprise Architect), it is one of those. If there are several, or it does not say it,
it is that of most of the elements."""
import re
from collections import Counter, defaultdict
from itertools import product
from typing import Callable, Optional

from factlabel import FactLabelError

from .uml_model import ClassDiagram, Diagram, DiagramType, Element, Relation
from .xmi_document import Document, Node, flag, local, qualified, type_of
from .xmi_reader import read_classes

# The types that the files omit, because the feature can only have one.
DEFAULT_TYPES = {
    'region': 'Region', 'transition': 'Transition', 'connectionPoint': 'Pseudostate',
    'lifeline': 'Lifeline', 'message': 'Message', 'operand': 'InteractionOperand',
    'include': 'Include', 'extend': 'Extend', 'extensionPoint': 'ExtensionPoint',
    'ownedUseCase': 'UseCase', 'ownedConnector': 'Connector', 'ownedPort': 'Port',
    'ownedAttribute': 'Property', 'slot': 'Slot', 'packageImport': 'PackageImport',
    'packageMerge': 'PackageMerge', 'ownedStereotype': 'Stereotype', 'deployment': 'Deployment',
    'generalization': 'Generalization', 'interfaceRealization': 'InterfaceRealization',
    'elementImport': 'ElementImport', 'metaclassReference': 'ElementImport',
    'realization': 'ComponentRealization', 'ownedRule': 'Constraint', 'trigger': 'Trigger',
}
OBJECT_NODES = {'CentralBufferNode', 'DataStoreNode', 'ActivityParameterNode', 'ObjectNode',
                'ExpansionNode'}
CONTROL_NODES = {'InitialNode': 'initial', 'ActivityFinalNode': 'final', 'FlowFinalNode': 'final',
                 'DecisionNode': 'decision', 'MergeNode': 'merge', 'ForkNode': 'fork',
                 'JoinNode': 'join'}
PSEUDOSTATES = {'deepHistory': 'deep history', 'shallowHistory': 'history',
                'entryPoint': 'entry point', 'exitPoint': 'exit point'}
STRUCTURED = {'StructuredActivityNode', 'LoopNode', 'ConditionalNode', 'SequenceNode',
              'ExpansionRegion'}
FRAGMENTS = {'CombinedFragment', 'ConsiderIgnoreFragment'}
CONSTRAINTS = {'TimeConstraint', 'DurationConstraint'}
MESSAGE_SORTS = {'asynchCall': Relation.ASYNCHRONOUS, 'asynchSignal': Relation.ASYNCHRONOUS,
                 'createMessage': Relation.CREATION, 'deleteMessage': Relation.DESTRUCTION,
                 'reply': Relation.REPLY}
DEPENDENCIES = {'Dependency', 'Usage', 'Abstraction', 'Substitution', 'Realization',
                'InterfaceRealization', 'ComponentRealization', 'Manifestation'}
NUMBERED = re.compile(r'(\d+(?:\.\d+)*[a-z]?)\s*:\s*(.*)', re.DOTALL)

# What each diagram has, besides what is read in its own way.
KINDS = {
    DiagramType.COMPONENT: {'Component': 'component', 'Interface': 'interface', 'Port': 'port',
                            'Artifact': 'artifact', 'Class': 'class', 'Package': 'package'},
    DiagramType.OBJECT: {'InstanceSpecification': 'object', 'Package': 'package'},
    DiagramType.DEPLOYMENT: {
        'Node': 'node', 'Device': 'device', 'ExecutionEnvironment': 'execution environment',
        'Artifact': 'artifact', 'DeploymentSpecification': 'artifact', 'Component': 'component',
        'Package': 'package'},
    DiagramType.PACKAGE: {'Package': 'package', 'Model': 'package', 'Profile': 'package'},
    DiagramType.PROFILE: {'Stereotype': 'stereotype', 'Profile': 'profile',
                          'Package': 'package'},
    DiagramType.USE_CASE: {'UseCase': 'use case', 'Actor': 'actor', 'Package': 'package',
                           'ExtensionPoint': 'extension point'},
}
# How MagicDraw calls them, that is as UML, and how Enterprise Architect does.
DECLARED = {type_.value.lower(): type_ for type_ in DiagramType} | {
    'protocol state machine diagram': DiagramType.STATE_MACHINE,
    'logical': DiagramType.CLASS, 'class': DiagramType.CLASS, 'component': DiagramType.COMPONENT,
    'object': DiagramType.OBJECT, 'deployment': DiagramType.DEPLOYMENT,
    'package': DiagramType.PACKAGE, 'compositestructure': DiagramType.COMPOSITE_STRUCTURE,
    'use case': DiagramType.USE_CASE, 'activity': DiagramType.ACTIVITY,
    'statechart': DiagramType.STATE_MACHINE, 'sequence': DiagramType.SEQUENCE,
    'collaboration': DiagramType.COMMUNICATION, 'communication': DiagramType.COMMUNICATION,
    'interactionoverview': DiagramType.INTERACTION_OVERVIEW, 'timing': DiagramType.TIMING,
}


def _declared_types(document: Document) -> set[DiagramType]:
    """Those of the diagrams of the file, if it says them."""
    found = set()
    for element in document.root.iter():
        tag = local(element.tag)
        if tag == 'DiagramRepresentationObject':  # those of SysML are, for UML, one of its own
            found.add(element.get('umlType') or element.get('type', ''))
        elif tag == 'diagram':
            found.update(c.get('type', '') for c in element if local(c.tag) == 'properties')
    return {DECLARED[name.lower()] for name in found if name.lower() in DECLARED}


def read_document(document: Document) -> ClassDiagram | Diagram:
    model = Model(document)
    sizes = model.sizes()
    if not sizes:
        raise FactLabelError('it has no elements of any UML diagram')
    # `max` gives the first one of those with the same size.
    main = max([t for t in sizes if t in model.declared] or sizes, key=lambda t: sizes[t])
    diagram = read_classes(document) if main is DiagramType.CLASS else model.read(main)
    diagram.others = [type_ for type_ in model.main_types() if type_ is not main]
    return diagram


class Model:
    def __init__(self, document: Document) -> None:
        self.document = document
        self.declared = _declared_types(document)
        self.types: dict[Node, str] = {}     # in the order of the file
        self.parents: dict[Node, Node] = {}
        self.elements: dict[Node, Element] = {}
        self.models = set(document.models)
        pending = list(reversed(document.models))
        while pending:
            node = pending.pop()
            self.types[node] = (local(node.tag) if node in self.models else
                                type_of(node) or DEFAULT_TYPES.get(local(node.tag), ''))
            children = [c for c in node if local(c.tag) not in ('Extension', 'eAnnotations')
                        and c.get('href') is None and qualified(c, 'idref') is None]
            self.parents.update(dict.fromkeys(children, node))
            pending += reversed(children)
        self.order = {node: i for i, node in enumerate(self.types)}
        self.diagram = Diagram(DiagramType.CLASS, document.format)

    # -- which diagram it is ---------------------------------------------------------------------

    def main_types(self) -> list[DiagramType]:
        """Those that the model has, without those that are only an aid for others."""
        sizes = self.sizes()
        return [type_ for type_ in DiagramType if type_ in sizes and not self.is_auxiliary(type_)]

    def sizes(self) -> dict[DiagramType, int]:
        """The number of elements of each diagram that the model has."""
        count = Counter(self.types.values())

        def total(*types: str) -> int:
            return sum(count[type_] for type_ in types)

        in_use_cases = sum({self.types.get(e) for e in self._ends_of(node)} <= {'Actor', 'UseCase'}
                           for node in self._all('Association')) if count['UseCase'] else 0
        interactions = {self._interaction_type(): total('Lifeline', 'Message')}
        activities = {self._activity_type(): sum(
            t in CONTROL_NODES or t in OBJECT_NODES or t in ('ControlFlow', 'ObjectFlow')
            or t.endswith('Action') for t in self.types.values())}
        classes = total('Class', 'AssociationClass')
        structure = total('Connector', 'Port') - self._connectors_of_messages()
        sizes = {
            DiagramType.CLASS: classes + total('Enumeration', 'DataType', 'PrimitiveType'),
            DiagramType.COMPONENT: count['Component'],
            DiagramType.COMPOSITE_STRUCTURE: 0,
            DiagramType.OBJECT: total('InstanceSpecification', 'Slot'),
            DiagramType.DEPLOYMENT: total('Node', 'Device', 'ExecutionEnvironment', 'Artifact',
                                          'Deployment', 'CommunicationPath'),
            DiagramType.PROFILE: 2 * total('Stereotype', 'Extension'),
            DiagramType.USE_CASE: in_use_cases + total('UseCase', 'Actor', 'Include', 'Extend'),
            DiagramType.STATE_MACHINE: total('State', 'FinalState', 'Pseudostate', 'Transition'),
            **interactions, **activities,
        }
        # What the diagrams of classes and of components have in common goes to one of them.
        associations = count['Association'] - in_use_cases
        if count['Component'] and count['Component'] >= classes:
            sizes[DiagramType.COMPONENT] += count['Interface'] + associations + structure
        else:
            sizes[DiagramType.CLASS] += count['Interface'] + associations
            if count['Connector'] and structure > 0:
                sizes[DiagramType.COMPOSITE_STRUCTURE] = structure + len(self._parts())
        found = {type_: size for type_, size in sizes.items() if size > 0}
        if not found and count['Package']:
            return {DiagramType.PACKAGE: count['Package']}
        return found

    def is_auxiliary(self, type_: DiagramType) -> bool:
        """Whether the model only has the elements of that diagram that others also use: the actor
        of a sequence, the component that is deployed, or the artifact of a component."""
        count = Counter(self.types.values())
        return (type_ is DiagramType.USE_CASE and not count['UseCase']
                or type_ is DiagramType.COMPONENT and not (count['Interface'] or count['Port'])
                or type_ is DiagramType.DEPLOYMENT and not (
                    count['Node'] or count['Device'] or count['ExecutionEnvironment']))

    def _all(self, *types: str) -> list[Node]:
        return [node for node, type_ in self.types.items() if type_ in types]

    def _interaction_type(self) -> DiagramType:
        """They share the metamodel, and only differ in the notation."""
        declared = self.declared & {DiagramType.SEQUENCE, DiagramType.COMMUNICATION,
                                    DiagramType.TIMING}
        if len(declared) == 1:
            return next(iter(declared))
        if self._all('StateInvariant') and self._all(*CONSTRAINTS, 'TimeObservation'):
            return DiagramType.TIMING
        if self._connectors_of_messages() and not self._all(*FRAGMENTS):
            return DiagramType.COMMUNICATION
        return DiagramType.SEQUENCE

    def _activity_type(self) -> DiagramType:
        declared = self.declared & {DiagramType.ACTIVITY, DiagramType.INTERACTION_OVERVIEW}
        if len(declared) == 1:
            return next(iter(declared))
        actions = [n for n, type_ in self.types.items() if type_.endswith('Action')]
        uses = sum(self._is_interaction(node) for node in actions)
        return (DiagramType.INTERACTION_OVERVIEW if uses and 2 * uses >= len(actions)
                else DiagramType.ACTIVITY)

    def _is_interaction(self, action: Node) -> bool:
        return any(self.types.get(behavior) == 'Interaction'
                   for behavior in self._references(action, 'behavior'))

    def _connectors_of_messages(self) -> int:
        return len({connector for message in self._all('Message')
                    for connector in self._references(message, 'connector')})

    def _parts(self) -> list[Node]:
        """The properties of the classifiers with an internal structure whose type is another
        classifier, or that are connected."""
        owners = {self.parents.get(n) for n in self._all('Connector', 'Port')}
        ends = {role for connector in self._all('Connector') for end in connector
                for role in self._references(end, 'role')}
        return [node for node in self._all('Property') if self.parents[node] in owners and (
            node in ends or any(self.types.get(t) in ('Class', 'Component', 'Interface', 'Node')
                                for t in self._references(node, 'type')))]

    # -- references ------------------------------------------------------------------------------

    def _references(self, node: Node, feature: str) -> list[Node]:
        return [found for found in self.document.references(node, feature) if found is not None]

    def _reference(self, node: Node, feature: str) -> Optional[Node]:
        return next(iter(self._references(node, feature)), None)

    def _element(self, node: Optional[Node]) -> Optional[Element]:
        """The one of the diagram, or that which contains it: the action of a pin."""
        while node is not None and node not in self.elements:
            node = self.parents.get(node)
        return self.elements[node] if node is not None else None

    def _name(self, node: Optional[Node]) -> str:
        return node.get('name', '') if node is not None else ''

    def _name_of(self, node: Node, feature: str) -> str:
        """That of what the feature refers to, also if it is in another file."""
        if name := self._name(self._reference(node, feature)):
            return name
        child = next((c for c in node if local(c.tag) == feature), None)
        if child is None:
            return ''
        for extension in child.iter():
            if path := extension.get('referentPath'):  # MagicDraw: Profile::Package::Name
                return path.rpartition('::')[2]
        address = child.get('href', '')
        return address.rpartition('#')[2].rpartition('/')[2]

    def _text(self, node: Node, feature: str) -> str:
        """The expression of a guard, of an effect..., or its name."""
        found = next((c for c in node if local(c.tag) == feature and c.get('href') is None
                      and qualified(c, 'idref') is None), None)
        if found is None:
            found = self._reference(node, feature)
        for inner in found.iter() if found is not None else ():
            if inner.get('value') or inner.get('body') or inner.get('symbol'):
                return inner.get('value') or inner.get('body') or inner.get('symbol') or ''
            if local(inner.tag) in ('body', 'value') and (inner.text or '').strip():
                return (inner.text or '').strip()
        return self._name(found)

    def _ends_of(self, association: Node) -> list[Optional[Node]]:
        """The types of the ends."""
        ends = dict.fromkeys([*self._references(association, 'memberEnd'),
                              *(c for c in association if local(c.tag) == 'ownedEnd')])
        return [self._reference(end, 'type') for end in ends]

    # -- the elements ----------------------------------------------------------------------------

    def read(self, type_: DiagramType) -> Diagram:
        self.diagram = Diagram(type_, self.document.format)
        readers: dict[DiagramType, Callable[[], None]] = {
            DiagramType.COMPOSITE_STRUCTURE: self._read_composite_structure,
            DiagramType.OBJECT: self._read_objects,
            DiagramType.PROFILE: self._read_profile,
            DiagramType.USE_CASE: self._read_use_cases,
            DiagramType.ACTIVITY: self._read_activity,
            DiagramType.INTERACTION_OVERVIEW: self._read_activity,
            DiagramType.STATE_MACHINE: self._read_state_machine,
            DiagramType.SEQUENCE: self._read_interaction,
            DiagramType.COMMUNICATION: self._read_interaction,
            DiagramType.TIMING: self._read_interaction,
        }
        readers.get(type_, self._read_structure)()
        return self.diagram

    def _add(self, node: Node, kind: str, name: Optional[str] = None, **options: object) -> Element:
        self.elements[node] = self.diagram.add(
            kind, self._name(node) if name is None else name,
            self._element(self.parents.get(node)), **options)
        return self.elements[node]

    def _add_kinds(self, type_: DiagramType) -> None:
        for node, name in self.types.items():
            kind = KINDS[type_].get(name)
            if kind and (node not in self.models or name == 'Profile'
                         and type_ is DiagramType.PROFILE):
                self._add(node, kind, abstract=flag(node, 'isAbstract'))

    def _add_scopes(self, *types: str) -> None:
        """What contains the rest, only if there are several to tell apart."""
        nodes = self._all(*types)
        if len(nodes) > 1:
            for node in nodes:
                self._add(node, 'scope')

    def _read_structure(self) -> None:
        self._add_kinds(self.diagram.type)
        self._read_relationships()

    def _link(self, kind: Relation, sources: list[Node], targets: list[Node],
              **options: str) -> None:
        """Between those of the diagram: one of them may be in another file."""
        for source, target in product(sources or [None], targets or [None]):
            ends = self.elements.get(source), self.elements.get(target)  # type: ignore
            if any(ends):
                self.diagram.link(kind, *ends, **options)

    def _read_relationships(self) -> None:
        """Those of the structural diagrams and of the use cases."""
        for node, type_ in list(self.types.items()):
            parent = self.parents.get(node)
            owner = [parent] if parent is not None else []
            if type_ in DEPENDENCIES:
                clients = self._references(node, 'client') or owner
                suppliers = [*self._references(node, 'supplier'),
                             *self._references(node, 'contract')]
                if type_ == 'ComponentRealization':
                    clients = self._references(node, 'realizingClassifier') or clients
                    suppliers = suppliers or owner
                self._link(self._dependency(type_, suppliers), clients,
                           list(dict.fromkeys(suppliers)), name=self._name(node))
            elif type_ == 'Generalization':
                self._link(Relation.GENERALIZATION, owner, self._references(node, 'general'))
            elif type_ == 'Association':
                self._associate(Relation.ASSOCIATION, node)
            elif type_ == 'CommunicationPath':
                self._associate(Relation.COMMUNICATION_PATH, node)
            elif type_ == 'Connector':
                self._connect(node)
            elif type_ == 'Deployment':
                artifacts = (self._references(node, 'deployedArtifact')
                             or self._references(node, 'supplier'))
                self._link(Relation.DEPLOYMENT, artifacts,
                           self._references(node, 'location') or self._references(node, 'client')
                           or owner)
            elif type_ == 'PackageImport' and self.diagram.type is DiagramType.PACKAGE:
                self._link(Relation.IMPORT, owner, self._references(node, 'importedPackage'))
            elif type_ == 'PackageMerge' and self.diagram.type is DiagramType.PACKAGE:
                self._link(Relation.MERGE, owner, self._references(node, 'mergedPackage'))
            elif type_ == 'Include':
                self._link(Relation.INCLUDE, owner, self._references(node, 'addition'))
            elif type_ == 'Extend':
                self._link(Relation.EXTEND, owner, self._references(node, 'extendedCase'))

    def _dependency(self, type_: str, suppliers: list[Node]) -> Relation:
        of_interface = any(self.types.get(s) == 'Interface' for s in suppliers)
        if self.diagram.type is DiagramType.COMPONENT and of_interface:
            if type_ == 'Usage':
                return Relation.REQUIRED
            if type_ in ('InterfaceRealization', 'Realization'):
                return Relation.PROVIDED
        return (Relation.REALIZATION if type_.endswith('Realization') else Relation.DEPENDENCY)

    def _associate(self, kind: Relation, node: Node) -> None:
        ends = self._ends_of(node)
        if len(ends) == 2 and any(end in self.elements for end in ends):
            self.diagram.link(kind, *(self.elements.get(end) for end in ends),  # type: ignore
                              name=self._name(node))

    def _connect(self, connector: Node) -> None:
        ends = [self._element(self._reference(end, 'role')) for end in connector
                if local(end.tag) == 'end']
        if len(ends) == 2 and any(ends):
            self.diagram.link(Relation.CONNECTOR, ends[0], ends[1], name=self._name(connector))

    def _read_composite_structure(self) -> None:
        parts = set(self._parts())
        owners = {self.parents.get(n) for n in (*parts, *self._all('Connector', 'Port'))}
        for node, type_ in self.types.items():
            if type_ == 'Port':
                self._add(node, 'port')
            elif node in parts:
                self._add(node, 'part', type=self._name_of(node, 'type'))
            elif node in owners:
                self._add(node, 'structured classifier')
        for connector in self._all('Connector'):
            self._connect(connector)

    def _read_objects(self) -> None:
        links = []
        for node, type_ in self.types.items():
            if type_ == 'InstanceSpecification':
                classifiers = self._references(node, 'classifier')
                if any(self.types.get(c) in ('Association', 'AssociationClass')
                       for c in classifiers):
                    links.append(node)
                    continue
                self._add(node, 'object', type=self._name_of(node, 'classifier'), details=[
                    self._name_of(slot, 'definingFeature') for slot in node
                    if self.types.get(slot) == 'Slot'])
            elif type_ == 'Package':
                self._add(node, 'package')
        for link in links:
            ends = [instance for slot in link for value in slot
                    for instance in self._references(value, 'instance')]
            if len(ends) == 2:
                self._link(Relation.LINK, ends[:1], ends[1:], name=self._name(link))
        self._read_relationships()

    def _read_profile(self) -> None:
        self._add_kinds(DiagramType.PROFILE)
        metaclasses: dict[str, Element] = {}

        def metaclass(name: str) -> Element:
            if name not in metaclasses:
                metaclasses[name] = self.diagram.add('metaclass', name)
            return metaclasses[name]

        for node, type_ in self.types.items():
            if type_ == 'ElementImport' and (name := self._name_of(node, 'importedElement')):
                metaclass(name)
            elif type_ == 'Constraint':
                self._add(node, 'constraint')
            elif type_ == 'Stereotype':
                self.elements[node].details += [
                    self._name(c) for c in node if self.types.get(c) == 'Property'
                    and not self._name(c).startswith('base_') and c.get('association') is None]
            elif type_ == 'Extension':
                properties = [*self._references(node, 'memberEnd'),
                              *(c for c in node if local(c.tag) == 'ownedEnd')]
                stereotype = next((self.elements[t] for p in properties
                                   for t in [self._reference(p, 'type'), self.parents.get(p)]
                                   if self.types.get(t) == 'Stereotype'), None)  # type: ignore
                bases = [self._name_of(p, 'type') or self._name(p).removeprefix('base_')
                         for p in properties if self._name(p).startswith('base_')]
                for base in bases:
                    self.diagram.link(Relation.EXTENSION, stereotype, metaclass(base))
        self._read_relationships()

    def _read_use_cases(self) -> None:
        subjects = {subject for use_case in self._all('UseCase') for subject in
                    (*self._references(use_case, 'subject'), self.parents.get(use_case))}
        for node, type_ in self.types.items():
            if node in subjects and type_ in ('Class', 'Component'):
                self._add(node, 'subject')
            elif type_ in KINDS[DiagramType.USE_CASE] and node not in self.models:
                self._add(node, KINDS[DiagramType.USE_CASE][type_],
                          abstract=flag(node, 'isAbstract'))
        for use_case in self._all('UseCase'):
            subject = self._reference(use_case, 'subject')
            if subject in self.elements:
                self.elements[use_case].parent = self.elements[subject]  # type: ignore
        self._read_relationships()

    def _read_activity(self) -> None:
        self._add_scopes('Activity')
        for node, type_ in self.types.items():
            if type_ in CONTROL_NODES:
                self._add(node, CONTROL_NODES[type_])
            elif type_ in OBJECT_NODES:
                self._add(node, 'object node')
            elif type_.endswith('Action') or type_ in STRUCTURED:
                is_use = self._is_interaction(node)
                self._add(node, 'interaction use' if is_use else 'action',
                          self._name(node) or self._name_of(node, 'behavior')
                          or self._name_of(node, 'operation') or self._name_of(node, 'signal'))
            elif type_ == 'ActivityPartition':
                self._add(node, 'partition')
        for node, element in self.elements.items():
            if element.kind != 'partition' and (
                    partition := self.elements.get(
                        self._reference(node, 'inPartition'))):  # type: ignore
                element.parent = partition
        for node in self._all('ActivityPartition'):  # it may be only in the partition
            for member in self._references(node, 'node'):
                if member in self.elements:
                    self.elements[member].parent = self.elements[node]
        for node, type_ in self.types.items():
            if type_ in ('ControlFlow', 'ObjectFlow'):
                self.diagram.link(
                    Relation.FLOW if type_ == 'ControlFlow' else Relation.OBJECT_FLOW,
                    self._element(self._reference(node, 'source')),
                    self._element(self._reference(node, 'target')),
                    guard=self._guard(node))

    def _guard(self, node: Node) -> str:
        text = self._text(node, 'guard')
        return '' if text.lower() == 'true' else text  # the one by default

    def _read_state_machine(self) -> None:
        self._add_scopes('StateMachine')
        for node, type_ in self.types.items():
            if type_ == 'State':
                behaviours = [f'{feature} / {self._text(node, name)}' for name, feature in
                              (('entry', 'entry'), ('doActivity', 'do'), ('exit', 'exit'))
                              if self._text(node, name)]
                self._add(node, 'state', details=behaviours,
                          parts=sum(self.types.get(child) == 'Region' for child in node))
            elif type_ == 'FinalState':
                self._add(node, 'final')
            elif type_ == 'Pseudostate':
                kind = node.get('kind', 'initial')
                self._add(node, PSEUDOSTATES.get(kind, kind))
        for node in self._all('Transition'):
            triggers = [self._event(c) for c in node if self.types.get(c) == 'Trigger']
            self.diagram.link(
                Relation.TRANSITION, self._element(self._reference(node, 'source')),
                self._element(self._reference(node, 'target')),
                name=', '.join(t for t in triggers if t), guard=self._guard(node),
                effect=self._text(node, 'effect'))

    def _event(self, trigger: Node) -> str:
        event = self._reference(trigger, 'event')
        return (self._name(trigger) or self._name(event) or (
            self._name_of(event, 'signal') or self._name_of(event, 'operation')
            if event is not None else ''))

    # -- interactions ----------------------------------------------------------------------------

    def _read_interaction(self) -> None:
        self._add_scopes('Interaction')
        covering: dict[Node, Element] = {}  # an occurrence -> its lifeline
        for node, type_ in self.types.items():
            if type_ == 'Lifeline':
                role = self._reference(node, 'represents')
                type_name = self._name_of(role, 'type') if role is not None else ''
                is_actor = role is not None and self.types.get(
                    self._reference(role, 'type')) == 'Actor'  # type: ignore
                element = self._add(node, 'actor' if is_actor else 'lifeline',
                                    self._name(node) or self._name(role),
                                    type='' if type_name == self._name(node) else type_name)
                covering.update(dict.fromkeys(self._references(node, 'coveredBy'), element))
        activations: dict[Optional[Element], int] = defaultdict(int)
        for node, type_ in self.types.items():
            for lifeline in self._references(node, 'covered'):
                if lifeline in self.elements:
                    covering.setdefault(node, self.elements[lifeline])
            if type_ in FRAGMENTS:
                self._add(node, node.get('interactionOperator', 'seq'), parts=sum(
                    self.types.get(child) == 'InteractionOperand' for child in node))
            elif type_ in ('InteractionUse', 'PartDecomposition'):
                self._add(node, 'interaction use',
                          self._name(node) or self._name_of(node, 'refersTo'))
            elif type_.endswith('ExecutionSpecification') and node in covering:
                activations[covering[node]] += 1
                self.diagram.add('activation', str(activations[covering[node]]), covering[node])
            elif type_ in CONSTRAINTS:
                self._add(node, 'time constraint')
        self._read_messages(covering)
        if self.diagram.type is DiagramType.TIMING:
            self._read_timeline(covering)

    def _read_messages(self, covering: dict[Node, Element]) -> None:
        def when(message: Node) -> int:
            events = [*self._references(message, 'sendEvent'),
                      *self._references(message, 'receiveEvent')]
            return min((self.order.get(e, 0) for e in events), default=self.order[message])

        connectors: set[Node] = set()
        for message in sorted(self._all('Message'), key=when):
            ends = [covering.get(self._reference(message, feature))  # type: ignore
                    for feature in ('sendEvent', 'receiveEvent')]
            name = self._name(message) or self._name_of(message, 'signature')
            numbered = NUMBERED.fullmatch(name)
            number, name = numbered.groups() if numbered else ('', name)
            connector = self._reference(message, 'connector')
            if (self.diagram.type is DiagramType.COMMUNICATION and connector is not None
                    and connector not in connectors):
                connectors.add(connector)
                self.diagram.link(Relation.LINK, *ends)
            self.diagram.link(
                MESSAGE_SORTS.get(message.get('messageSort', ''), Relation.SYNCHRONOUS), *ends,
                name=name, number=number)

    def _read_timeline(self, covering: dict[Node, Element]) -> None:
        states: dict[tuple[Element, str], Element] = {}
        current: dict[Element, Element] = {}
        for node in self._all('StateInvariant'):
            lifeline = covering.get(node)
            if lifeline is None:
                continue
            name = self._text(node, 'invariant') or self._name(node)
            if (lifeline, name) not in states:
                states[lifeline, name] = self.diagram.add('timeline state', name, lifeline)
            state = states[lifeline, name]
            if lifeline in current and current[lifeline] is not state:
                self.diagram.link(Relation.TRANSITION, current[lifeline], state)
            current[lifeline] = state

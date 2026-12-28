"""The semantics of the diagrams: whether they follow the rules of UML 2.5.1, and what can be known
about what they describe."""
from collections import Counter
from typing import Any, Callable, Iterable, Optional

from factlabel import UNAVAILABLE, Context, Property

from .element_metrics import (actors, activity_nodes, all_states, composite, flows,
                              lifeline_diagrams, lifelines, ports, states, stereotypes, use_case,
                              use_cases)
from .graphs import in_cycles, reachable
from .link_metrics import dependencies_of, dependents, groups, messages, transitions
from .satisfiability import unsatisfiable
from .uml_metrics import classifiers, relationships
from .uml_model import (ClassDiagram, Classifier, Diagram, DiagramType, Element, Kind, Link,
                        Relation, Relationship)
from .uml_reader import AnyDiagram, class_diagram, only_of, uml_diagrams
from .uml_structure import Structure, structure

T = DiagramType
STRUCTURAL = tuple(t for t in T if not t.is_behavioral and t is not T.CLASS)
WITH_NODES = (T.ACTIVITY, T.INTERACTION_OVERVIEW, T.STATE_MACHINE)
analysis = uml_diagrams.analysis

# -- the rules of UML ----------------------------------------------------------------------------

Check = Callable[[Any], Iterable[Any]]
_checks: dict[str, dict[DiagramType, Check]] = {}


@uml_diagrams.resource
async def problems(context: Context) -> dict[str, list[str]]:
    """What breaks each rule that the type of the diagram has."""
    diagram: AnyDiagram = context.model
    subject = await context.get(structure) if diagram.type is T.CLASS else diagram
    return {name: [str(found) for found in checks[diagram.type](subject)]
            for name, checks in _checks.items() if diagram.type in checks}


@analysis('Well-formed', 'The diagram follows the rules of UML that are checked, those below.',
          needs=[problems])
def well_formed(found: dict[str, list[str]]) -> Any:
    return not any(found.values()) if found else UNAVAILABLE


def _rule(name: str, description: str, ratio_of: Optional[Property],
          checks: dict[DiagramType, Check]) -> None:
    _checks[name] = checks
    analysis(name, description, parent=well_formed, ratio_of=ratio_of, needs=[problems])(
        lambda found: found.get(name, UNAVAILABLE))


def _cyclic(s: Structure) -> list[Classifier]:
    cyclic = in_cycles(s.parents)
    return [c for c in s.parents if c in cyclic]


def _in_cycles(diagram: Diagram, *kinds: Relation) -> list[Element]:
    graph: dict[Element, list[Element]] = {e: [] for e in diagram.elements}
    for link in diagram.relationships:
        if link.kind in kinds and link.source is not None and link.target is not None:
            graph[link.source].append(link.target)
    cyclic = in_cycles(graph)
    return [e for e in diagram.elements if e in cyclic]


_rule('Classifiers in inheritance cycles', 'Classifiers that inherit from themselves.', classifiers,
      {T.CLASS: _cyclic} | dict.fromkeys(
          (T.COMPONENT, T.DEPLOYMENT, T.PROFILE, T.USE_CASE),
          lambda diagram: _in_cycles(diagram, Relation.GENERALIZATION)))


def _repeated(s: Structure) -> list[Classifier]:
    # In UML, two elements of different kinds may have the same name.
    times = Counter((c.package, c.name, c.kind) for c in s.parents if c.name)
    return [c for c in s.parents if times[c.package, c.name, c.kind] > 1]


def _repeated_elements(diagram: Diagram) -> list[Element]:
    named = [e for e in diagram.elements if e.name and e.kind != 'constraint']
    times = Counter((e.parent, e.name, e.kind) for e in named)
    return [e for e in named if times[e.parent, e.name, e.kind] > 1]


_rule('Repeated names', 'Elements of the same kind with the same name in the same package, or '
      'inside the same element.', classifiers,
      {T.CLASS: _repeated} | dict.fromkeys((*STRUCTURAL, T.USE_CASE), _repeated_elements))


def _wrong(s: Structure) -> list[Relationship]:
    return [r for r in s.relationships
            if any((end.upper is not None and end.lower > end.upper)
                   or (end.is_whole and end.upper != 1) for end in r.ends)]


_rule('Wrong multiplicities', 'Associations with a minimum greater than the maximum, or '
      'compositions in which a part may belong to several wholes.', relationships,
      {T.CLASS: _wrong})


def _without_metaclass(diagram: Diagram) -> list[Element]:
    """Those that do not extend a metaclass, nor inherit from one that does."""
    up: dict[Element, list[Element]] = {e: [] for e in diagram.elements}
    external = set()  # what they extend is in another file
    for link in diagram.relationships:
        if link.kind in (Relation.EXTENSION, Relation.GENERALIZATION) and link.source is not None:
            if link.target is None:
                external.add(link.source)
            else:
                up[link.source].append(link.target)
    return [e for e in diagram.of('stereotype') if not e.abstract and not any(
        other.kind == 'metaclass' or other in external for other in reachable(up, [e]))]


_rule('Stereotypes without metaclass', 'Stereotypes that do not extend anything of UML, neither '
      'directly nor by inheritance.', stereotypes, {T.PROFILE: _without_metaclass})


def _wrong_associations(diagram: Diagram) -> list[Link]:
    def is_wrong(link: Link) -> bool:
        if link.source is None or link.target is None:
            return False
        a, b = link.source, link.target
        return (a.kind == b.kind == 'actor'
                or a.kind == b.kind == 'use case' and a.parent is b.parent)
    return [link for link in diagram.relationships
            if link.kind is Relation.ASSOCIATION and is_wrong(link)]


_rule('Wrong associations', 'Associations between two actors, or between two use cases of the same '
      'system.', relationships, {T.USE_CASE: _wrong_associations})
_rule('Use cases in inclusion cycles', 'Use cases that include themselves, directly or not.',
      use_cases, {T.USE_CASE: lambda diagram: _in_cycles(diagram, Relation.INCLUDE)})


def _wrong_nodes(diagram: Diagram) -> list[Element]:
    entering: Counter = Counter(link.target for link in diagram.relationships)
    leaving: Counter = Counter(link.source for link in diagram.relationships)
    is_activity = diagram.type is not T.STATE_MACHINE

    def is_wrong(e: Element) -> bool:
        into, out = entering[e], leaving[e]
        if e.kind == 'initial':
            return into > 0 or not is_activity and out > 1
        if e.kind in ('final', 'terminate'):
            return out > 0
        if e.kind == 'fork':
            return into != 1 or out < (1 if is_activity else 2)
        if e.kind == 'join':
            return out != 1 or into < (1 if is_activity else 2)
        if e.kind == 'merge':
            return out != 1
        if e.kind == 'decision':
            return not 1 <= into <= 2 or not out
        return e.kind in ('choice', 'junction') and not (into and out)
    return [e for e in diagram.elements if is_wrong(e)]


_rule('Wrong control nodes', 'Initial, final, decision, merge, fork, join... with more or fewer '
      'arrows than allowed. For instance, nothing can leave a final node, and a fork has only one '
      'way in.', None, dict.fromkeys(WITH_NODES, _wrong_nodes))


def _unexpected_replies(diagram: Diagram) -> list[Link]:
    called, wrong = set(), []
    for link in diagram.relationships:
        if link.kind is Relation.REPLY:
            if link.source is not None and link.target is not None and (
                    link.target, link.source) not in called:
                wrong.append(link)
        elif link.kind.is_message:
            called.add((link.source, link.target))
    return wrong


_rule('Replies without a call', 'Replies to who had not sent a message before.', messages,
      {T.SEQUENCE: _unexpected_replies})


def _after_destruction(diagram: Diagram) -> list[Link]:
    if diagram.of('alt', 'opt', 'break', 'par'):
        return []  # the end and the message may be in different ways
    ended, wrong = set(), []
    for link in diagram.relationships:
        if {link.source, link.target} & ended:
            wrong.append(link)
        if link.kind is Relation.DESTRUCTION and link.target is not None:
            ended.add(link.target)
    return wrong


_rule('Messages after the destruction', 'Messages of participants that no longer exist. It is not '
      'checked if there are alternatives.', messages, {T.SEQUENCE: _after_destruction})


def _wrong_numbers(diagram: Diagram) -> list[Link]:
    numbered = [link for link in diagram.relationships if link.number]
    times = Counter(link.number for link in numbered)

    def previous(number: str) -> Optional[str]:
        """1.3 -> 1.2, 1.1 -> 1, 2 -> 1. The letters are for what is concurrent: 1a, 1b."""
        before, _, last = number.rstrip('abcdefghijklmnopqrstuvwxyz').rpartition('.')
        if int(last) > 1:
            return f'{before}.{int(last) - 1}' if before else str(int(last) - 1)
        return before or None

    known = {number.rstrip('abcdefghijklmnopqrstuvwxyz') for number in times}
    return [link for link in numbered if times[link.number] > 1
            or (before := previous(link.number)) is not None and before not in known]


_rule('Wrong sequence numbers', 'Messages whose number is repeated, or without the previous one: '
      '1.3 needs 1.2.', messages, {T.COMMUNICATION: _wrong_numbers})

# -- class diagrams ------------------------------------------------------------------------------


@uml_diagrams.resource
async def without_instances(context: Context) -> Any:
    diagram: ClassDiagram = await context.get(class_diagram)
    if diagram is UNAVAILABLE:
        return UNAVAILABLE
    await context.report(60, 'Satisfiability of the multiplicities')
    return [c for c in unsatisfiable(diagram.classifiers, diagram.relationships)
            if c.kind in (Kind.CLASS, Kind.INTERFACE)]


@analysis('Finitely satisfiable', 'Every class can have instances in a finite system, according to '
          'the multiplicities of the binary associations and to the generalizations.',
          needs=[without_instances])
def finitely_satisfiable(found: list[Classifier]) -> bool:
    return not found


@analysis('Unsatisfiable classes', 'Classes that can never have instances, because their '
          'multiplicities contradict each other.', parent=finitely_satisfiable,
          ratio_of=classifiers, needs=[without_instances])
def unsatisfiable_classes(found: list[Classifier]) -> list[str]:
    return [str(c) for c in found]


# -- the other diagrams --------------------------------------------------------------------------

def _quality(name: str, description: str, detail: str, detail_description: str, needs: Any,
             find: Callable[[Any], Any], ratio_of: Optional[Property] = None) -> None:
    """A yes or no, and under it the elements that explain a no."""
    @uml_diagrams.resource
    async def found(context: Context) -> Any:
        diagram = await context.get(needs)
        return UNAVAILABLE if diagram is UNAVAILABLE else find(diagram)

    whole = analysis(name, description, needs=[found])(lambda elements: not elements)
    analysis(detail, detail_description, parent=whole, ratio_of=ratio_of, needs=[found])(
        lambda elements: [str(element) for element in elements])


def _dependency_cycles(diagram: Diagram) -> list[Element]:
    graph: dict[Element, list[Element]] = {e: [] for e in diagram.elements}
    for source, target in dependencies_of(diagram):
        graph[source].append(target)
    cyclic = in_cycles(graph)
    return [e for e in diagram.elements if e in cyclic]


_quality('Acyclic dependencies', 'No component or package depends on itself through others: each '
         'one can be built, tested and reused with only those that it needs (R. C. Martin).',
         'Elements in dependency cycles', 'Components or packages that depend on themselves.',
         dependents, _dependency_cycles)

connectable = only_of(T.DEPLOYMENT, T.OBJECT, T.COMPOSITE_STRUCTURE, T.COMPONENT, T.COMMUNICATION)


@analysis('Connected', 'All the elements are related, directly or through others.',
          needs=[connectable])
def connected(diagram: Diagram) -> bool:
    return len(groups(diagram)) <= 1


@analysis('Connected groups', 'Groups of elements without relationships between them.',
          parent=connected, needs=[connectable])
def connected_groups(diagram: Diagram) -> int:
    return len(groups(diagram))


def _unconnected_ports(diagram: Diagram) -> list[Element]:
    used = {end for link in diagram.relationships for end in (link.source, link.target)}
    return [port for port in diagram.of('port') if port not in used]


_quality('Ports connected', 'Every port has some connector.', 'Unconnected ports',
         'Ports that nothing uses.', composite, _unconnected_ports, ports)


def _without_actors(diagram: Diagram) -> list[Element]:
    """Those that no actor starts, neither directly nor as part, extension or special case of
    another one."""
    graph: dict[Element, list[Element]] = {e: [] for e in diagram.elements}
    starts = []
    for link in diagram.relationships:
        source, target = link.source, link.target
        if source is None or target is None:
            continue
        if 'actor' in (source.kind, target.kind) and source.kind != target.kind:
            starts.append(target if source.kind == 'actor' else source)
        elif link.kind is Relation.INCLUDE:
            graph[source].append(target)
        elif link.kind in (Relation.EXTEND, Relation.GENERALIZATION):
            graph[target].append(source)
            if link.kind is Relation.GENERALIZATION:
                graph[source].append(target)
        elif source.kind == target.kind == 'use case':
            graph[source].append(target)
    related = reachable(graph, starts)
    return [e for e in diagram.of('use case') if e not in related]


_quality('Use cases with actors', 'Some actor takes part in every use case, directly or through '
         'the inclusions, the extensions and the generalizations.', 'Use cases without actors',
         'Use cases that no actor needs.', use_case, _without_actors, use_cases)


def _idle_actors(diagram: Diagram) -> list[Element]:
    used = {end for link in diagram.relationships for end in (link.source, link.target)}
    return [actor for actor in diagram.of('actor') if actor not in used]


@analysis('Actors without use cases', 'Actors without any relationship.', ratio_of=actors,
          needs=[use_case])
def idle_actors(diagram: Diagram) -> list[str]:
    return [str(actor) for actor in _idle_actors(diagram)]


CONTAINERS = ('partition', 'scope')


def _ways(diagram: Diagram) -> tuple[dict[Element, list[Element]], list[Element]]:
    """The nodes that go after each one, and those where it starts. To enter a composite state is
    to enter its initial states, and to be in a state is also to be in those that contain it."""
    nodes = [e for e in diagram.elements if e.kind not in CONTAINERS]
    graph: dict[Element, list[Element]] = {e: [] for e in nodes}
    entering: Counter = Counter()
    for link in diagram.relationships:
        if link.source in graph and link.target in graph:
            graph[link.source].append(link.target)
            entering[link.target] += link.source is not link.target
    inside: dict[Optional[Element], list[Element]] = {}
    for e in nodes:
        parent = e.parent if e.parent in graph else None
        if parent is None and e.parent is not None and e.parent.kind == 'scope':
            parent = e.parent
        inside.setdefault(parent, []).append(e)
        if parent in graph:
            graph[e].append(parent)
    starts = []
    for container, contents in inside.items():
        first = ([e for e in contents if e.kind == 'initial']
                 or [e for e in contents if not entering[e] and e.kind != 'final']
                 or contents[:1])
        if container in graph:
            graph[container] += first
        else:
            starts += first
    return graph, starts


def _unreachable(diagram: Diagram) -> list[Element]:
    graph, starts = _ways(diagram)
    found = reachable(graph, starts)
    return [e for e in graph if e not in found]


ways = only_of(*WITH_NODES)
_quality('Everything is reachable', 'There is a way from the start to every node, or state, '
         'whatever the conditions are.', 'Unreachable nodes',
         'Nodes, or states, where it is never possible to arrive.', ways, _unreachable)


def _endless(diagram: Diagram) -> list[Element]:
    """The nodes from which only a loop can be followed."""
    after: dict[Element, list[Element]] = {}
    for e in diagram.elements:
        if e.kind not in CONTAINERS:
            after[e] = []
    before: dict[Element, list[Element]] = {e: [] for e in after}
    for link in diagram.relationships:
        if link.source in after and link.target in after:
            after[link.source].append(link.target)
            before[link.target].append(link.source)
    ends = [e for e in after if not after[e]]
    finishing = reachable(before, ends)
    return [e for e in after if e not in finishing]


_quality('Always able to finish', 'It is possible to finish from every node.',
         'Nodes in endless loops', 'Nodes from which the activity can never finish.', flows,
         _endless, activity_nodes)


@analysis('Decisions without guards', 'Decisions with some way out that does not say its '
          'condition.', ratio_of=None, needs=[flows])
def without_guards(diagram: Diagram) -> list[str]:
    missing = {link.source for link in diagram.relationships
               if link.source is not None and link.source.kind == 'decision' and not link.guard}
    return [str(e) for e in diagram.of('decision') if e in missing]


def _dead_ends(diagram: Diagram) -> list[Element]:
    leaving = {link.source for link in diagram.relationships if link.source is not link.target}
    containers = {e.parent for e in diagram.elements}
    return [e for e in diagram.of('state')
            if e not in containers and not any(state in leaving for state in e.path)]


_quality('Without deadlocks', 'Every state that is not final can be left.', 'States without exit',
         'States, not final, that no transition leaves, neither from those that contain them.',
         states, _dead_ends, all_states)


def _conflicts(diagram: Diagram) -> list[Link]:
    candidates = [link for link in diagram.relationships
                  if link.source is not None and link.source.kind == 'state']
    times = Counter((link.source, link.name, link.guard) for link in candidates)
    return [link for link in candidates if times[link.source, link.name, link.guard] > 1]


_quality('Deterministic', 'The same event never triggers two transitions of the same state with '
         'the same guard.', 'Conflicting transitions',
         'Transitions of the same state with the same event and guard.', states, _conflicts,
         transitions)


def _silent(diagram: Diagram) -> list[Element]:
    used = {end for link in diagram.relationships if link.kind.is_message
            or diagram.type is T.TIMING for end in (link.source, link.target)}
    used |= {end.parent for end in used if end is not None}
    return [e for e in diagram.of('lifeline', 'actor') if e not in used]


_quality('All the participants take part', 'Every lifeline sends or receives some message, or '
         'changes its state in a timing diagram.', 'Lifelines without activity',
         'Lifelines that do nothing.', lifeline_diagrams, _silent, lifelines)

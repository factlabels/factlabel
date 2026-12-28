"""The relationships, the flows, the transitions and the messages of the diagrams that are not of
classes. Those that they share with the class diagrams are in uml_metrics."""
from collections import Counter
from typing import Any, Iterable, Optional

from factlabel import Property

from .element_metrics import (FRAGMENTS, LIFELINES, deployment, flows,
                              lifeline_diagrams, objects, profile, sequence, states, timing,
                              use_case)
from .graphs import connected_components
from .uml_metrics import relationships
from .uml_model import Diagram, DiagramType, Element, Link, Relation
from .uml_reader import only_of, uml_diagrams

T = DiagramType
package = only_of(T.PACKAGE)
with_components = only_of(T.COMPONENT, T.DEPLOYMENT)
communication = only_of(T.COMMUNICATION)
connected = only_of(T.COMPONENT, T.DEPLOYMENT, T.COMPOSITE_STRUCTURE)
dependents = only_of(T.COMPONENT, T.PACKAGE)
structural = only_of(T.COMPONENT, T.OBJECT, T.DEPLOYMENT, T.PACKAGE, T.COMPOSITE_STRUCTURE,
                     T.PROFILE, T.USE_CASE)
flow_graph = only_of(T.ACTIVITY, T.INTERACTION_OVERVIEW, T.STATE_MACHINE, T.SEQUENCE)
metric = uml_diagrams.metric


def _links(needs: Any, name: str, description: str, *kinds: Relation,
           parent: Optional[Property] = None) -> Property:
    return metric(name, description, parent=parent, needs=[needs])(
        lambda diagram: [str(link) for link in diagram.relationships if link.kind in kinds])


def _texts(links: Iterable[Link]) -> list[str]:
    return [str(link) for link in links]


R = Relation
_links(with_components, 'Provided interfaces', 'Interfaces that a component offers.', R.PROVIDED,
       parent=relationships)
_links(with_components, 'Required interfaces', 'Interfaces that a component needs.', R.REQUIRED,
       parent=relationships)
_links(connected, 'Connectors', 'Lines that connect components, parts or ports.', R.CONNECTOR,
       parent=relationships)
_links(objects, 'Links between objects', 'Instances of the associations.', R.LINK,
       parent=relationships)
_links(deployment, 'Communication paths', 'Connections between nodes.', R.COMMUNICATION_PATH,
       parent=relationships)
_links(deployment, 'Deployments', 'Relationships from an artifact to the node where it is '
       'deployed. Those that are drawn inside the node are not counted.', R.DEPLOYMENT,
       parent=relationships)
_links(package, 'Package imports', 'Packages whose names another one uses (import, access).',
       R.IMPORT, parent=relationships)
_links(package, 'Package merges', 'Packages whose contents another one extends (merge).', R.MERGE,
       parent=relationships)
_links(profile, 'Extensions', 'Relationships from a stereotype to the metaclass that it extends.',
       R.EXTENSION, parent=relationships)
_links(use_case, 'Inclusions', 'Use cases that are always part of another one (include).',
       R.INCLUDE, parent=relationships)
_links(use_case, 'Use case extensions', 'Use cases that may add something to another one (extend).',
       R.EXTEND, parent=relationships)


@metric('Avg actors per use case', 'Mean number of actors associated with a use case.',
        needs=[use_case])
def avg_actors(diagram: Diagram) -> float:
    cases = diagram.of('use case')
    associated = {frozenset((link.source, link.target)) for link in diagram.relationships
                  if link.kind is R.ASSOCIATION
                  and {e.kind for e in (link.source, link.target) if e} == {'actor', 'use case'}}
    return len(associated) / len(cases) if cases else 0.0


def dependencies_of(diagram: Diagram) -> set[tuple[Element, Element]]:
    """Who needs whom, once: also through an interface."""
    providers: dict[Element, list[Element]] = {}
    for link in diagram.relationships:
        if link.kind is R.PROVIDED and link.source and link.target:
            providers.setdefault(link.target, []).append(link.source)
    result = set()
    for link in diagram.relationships:
        if link.source is None or link.target is None or link.kind not in (
                R.DEPENDENCY, R.REQUIRED, R.IMPORT, R.MERGE):
            continue
        result.update((link.source, other) for other in
                      (providers.get(link.target, []) if link.kind is R.REQUIRED
                       else [link.target]) if other is not link.source)
    return result


@metric('Max fan-out', 'Others that the component or package that depends on the most needs, '
        'directly or through their interfaces.', needs=[dependents])
def max_fan_out(diagram: Diagram) -> int:
    return max(Counter(source for source, _ in dependencies_of(diagram)).values(), default=0)


@metric('Max fan-in', 'Others that need the component or package that is needed by the most.',
        needs=[dependents])
def max_fan_in(diagram: Diagram) -> int:
    return max(Counter(target for _, target in dependencies_of(diagram)).values(), default=0)


all_flows = _links(flows, 'Flows', 'Arrows between the nodes.', R.FLOW, R.OBJECT_FLOW)
_links(flows, 'Object flows', 'Flows of objects or data.', R.OBJECT_FLOW, parent=all_flows)


@metric('Guarded flows', 'Flows that are only followed if a condition is met.', parent=all_flows,
        needs=[flows])
def guarded_flows(diagram: Diagram) -> list[str]:
    return [f'{link} [{link.guard}]' for link in diagram.relationships if link.guard]


transitions = _links(states, 'Transitions', 'Changes from a state to another one.', R.TRANSITION)
for name, description, condition in (
        ('Transitions with event', 'Transitions that wait for an event.', lambda t: t.name),
        ('Transitions with guard', 'Transitions that depend on a condition.', lambda t: t.guard),
        ('Transitions with effect', 'Transitions that do something.', lambda t: t.effect),
        ('Self transitions', 'Transitions from a state to itself.',
         lambda t: t.source is not None and t.source is t.target)):
    metric(name, description, parent=transitions, needs=[states])(
        lambda diagram, condition=condition: _texts(
            link for link in diagram.relationships if condition(link)))

links = _links(communication, 'Links', 'Connections between the participants.', R.LINK)


@metric('Messages', 'Messages between the participants.', needs=[lifeline_diagrams])
def messages(diagram: Diagram) -> list[str]:
    return _texts(link for link in diagram.relationships if link.kind.is_message)


_links(lifeline_diagrams, 'Synchronous messages', 'Calls that wait for the answer.', R.SYNCHRONOUS,
       parent=messages)
_links(lifeline_diagrams, 'Asynchronous messages', 'Messages that do not wait for an answer.',
       R.ASYNCHRONOUS, parent=messages)
_links(lifeline_diagrams, 'Replies', 'Answers to a call.', R.REPLY, parent=messages)
_links(sequence, 'Creations', 'Messages that create a participant.', R.CREATION, parent=messages)
_links(sequence, 'Destructions', 'Messages that end a participant.', R.DESTRUCTION,
       parent=messages)


@metric('Self messages', 'Messages of a participant to itself.', parent=messages,
        needs=[lifeline_diagrams])
def self_messages(diagram: Diagram) -> list[str]:
    return _texts(link for link in diagram.relationships if link.kind.is_message
                  and link.source is not None and link.source is link.target)


@metric('Nested messages', 'Messages that are sent while another one is being answered: 1.1',
        parent=messages, needs=[communication])
def nested_messages(diagram: Diagram) -> list[str]:
    return _texts(link for link in diagram.relationships if '.' in link.number)


def _messages_of_each(diagram: Diagram) -> dict[Element, int]:
    count = Counter(end for link in diagram.relationships if link.kind.is_message
                    for end in {link.source, link.target} if end is not None)
    return {lifeline: count[lifeline] for lifeline in diagram.of(*LIFELINES)}


@metric('Avg messages per lifeline', 'Mean number of messages that a participant sends or receives.',
        parent=messages, needs=[lifeline_diagrams])
def avg_messages(diagram: Diagram) -> float:
    values = _messages_of_each(diagram).values()
    return sum(values) / len(values) if values else 0.0


@metric('Max messages per lifeline', 'Messages of the participant that sends or receives the most.',
        parent=messages, needs=[lifeline_diagrams])
def max_messages(diagram: Diagram) -> int:
    return max(_messages_of_each(diagram).values(), default=0)


_links(timing, 'State changes', 'Changes of the state, or value, of a lifeline.', R.TRANSITION)


@metric('Cyclomatic complexity', 'Decisions plus one: a node with n alternative ways out counts as '
        'n - 1 decisions, and so do the alternatives, options and loops of a sequence '
        '(T. J. McCabe, 1976).', needs=[flow_graph])
def cyclomatic_complexity(diagram: Diagram) -> int:
    if diagram.type is T.SEQUENCE:
        return 1 + sum(max(f.parts - 1, 1) if f.kind == 'alt' else 1
                       for f in diagram.of(*FRAGMENTS) if f.kind in ('alt', 'opt', 'loop', 'break'))
    leaving = Counter(link.source for link in diagram.relationships
                      if link.source is not None and link.source.kind != 'fork'
                      and link.kind is not R.OBJECT_FLOW)
    if diagram.type is not T.STATE_MACHINE:  # in UML, the flows that leave an action are parallel
        leaving = Counter({e: n for e, n in leaving.items() if e.kind == 'decision'})
    return 1 + sum(ways - 1 for ways in leaving.values())


def groups(diagram: Diagram) -> list[list[Element]]:
    """The elements that are related, also because one contains the other."""
    graph: dict[Element, list[Element]] = {e: [] for e in diagram.elements}
    for link in diagram.relationships:
        if link.source is not None and link.target is not None:
            graph[link.source].append(link.target)
    for element in diagram.elements:
        if element.parent is not None and (
                diagram.type is T.PACKAGE or element.parent.kind not in ('package', 'subject')):
            graph[element].append(element.parent)
    return [group for group in connected_components(graph)
            if any(e.kind not in ('package', 'subject', 'profile', 'constraint') for e in group)
            or diagram.type is T.PACKAGE]


@metric('Isolated elements', 'Elements without any relationship, that neither contain others nor are inside another one, '
        'not counting the packages and the systems.',
        needs=[structural])
def isolated_elements(diagram: Diagram) -> list[str]:
    return [str(group[0]) for group in groups(diagram) if len(group) == 1]

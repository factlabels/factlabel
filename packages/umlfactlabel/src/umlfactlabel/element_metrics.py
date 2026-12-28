"""What the diagrams that are not of classes have. The relationships are in link_metrics."""
from typing import Any, Callable, Iterable, Optional

from factlabel import Property, UNAVAILABLE

from .uml_model import Diagram, DiagramType, Element
from .uml_reader import only_of, uml_diagrams

T = DiagramType
component, composite, objects = (only_of(t) for t in (
    T.COMPONENT, T.COMPOSITE_STRUCTURE, T.OBJECT))
deployment, profile, use_case = (only_of(t) for t in (T.DEPLOYMENT, T.PROFILE, T.USE_CASE))
flows = only_of(T.ACTIVITY, T.INTERACTION_OVERVIEW)
overview, states = only_of(T.INTERACTION_OVERVIEW), only_of(T.STATE_MACHINE)
sequence, timing = only_of(T.SEQUENCE), only_of(T.TIMING)
lifeline_diagrams = only_of(T.SEQUENCE, T.COMMUNICATION, T.TIMING)

NODES = ('node', 'device', 'execution environment')
PSEUDOSTATES = ('initial', 'choice', 'junction', 'fork', 'join', 'history', 'deep history',
                'entry point', 'exit point', 'terminate')
CONTROL_NODES = ('initial', 'final', 'decision', 'merge', 'fork', 'join')
INTERACTIONS = ('interaction use', 'interaction')
LIFELINES = ('lifeline', 'actor', 'clock')
FRAGMENTS = ('alt', 'opt', 'loop', 'par', 'break', 'critical', 'neg', 'assert', 'strict', 'seq',
             'ignore', 'consider')


def names(elements: Iterable[Element]) -> list[str]:
    return [str(element) for element in elements]


def _elements(needs: Any, name: str, description: str, *kinds: str,
              parent: Optional[Property] = None,
              condition: Callable[[Element], Any] = lambda _: True) -> Property:
    """A metric with the elements of some kinds."""
    return uml_diagrams.metric(name, description, parent=parent, needs=[needs])(
        lambda diagram: names(e for e in diagram.of(*kinds) if condition(e)))


def _details(diagram: Diagram, *kinds: str) -> list[str]:
    return [f'{element}.{detail}' for element in diagram.of(*kinds) for detail in element.details]


def _depth(diagram: Diagram, *kinds: str) -> int:
    return max((sum(e.kind in kinds for e in element.path) for element in diagram.of(*kinds)),
               default=0)


def _mean(total: int, among: int) -> float:
    return total / among if among else 0.0


# -- structural diagrams -------------------------------------------------------------------------

components = _elements(component, 'Components', 'Components of the diagram.', 'component')
_elements(component, 'Nested components', 'Components inside another one.', 'component',
          parent=components, condition=lambda e: any(p.kind == 'component' for p in e.path[:-1]))


@uml_diagrams.metric('Depth of components', 'Maximum number of components, one inside another.',
                     parent=components, needs=[component])
def depth_of_components(diagram: Diagram) -> int:
    return _depth(diagram, 'component')


_elements(only_of(T.COMPONENT, T.DEPLOYMENT), 'Component interfaces', 'Interfaces that the components provide or require.',
          'interface')
_elements(component, 'Component ports', 'Points of interaction of the components.', 'port')
_elements(component, 'Component artifacts', 'Files that implement the components.', 'artifact')

_elements(composite, 'Structured classifiers', 'Classifiers whose internal structure is shown.',
          'structured classifier')
parts = _elements(composite, 'Parts', 'Elements of the internal structure of a classifier.', 'part')
_elements(composite, 'Typed parts', 'Parts that say their classifier.', 'part', parent=parts,
          condition=lambda e: e.type)
ports = _elements(composite, 'Ports', 'Points of interaction of the classifiers and of their parts.',
                  'port')

objects_ = _elements(objects, 'Objects', 'Instances of the diagram.', 'object')
_elements(objects, 'Anonymous objects', 'Objects without a name.', 'object', parent=objects_,
          condition=lambda e: not e.name)
_elements(objects, 'Objects without classifier', 'Objects that do not say of which class they are.',
          'object', parent=objects_, condition=lambda e: not e.type)


@uml_diagrams.metric('Instantiated classifiers', 'Different classifiers that the objects have.',
                     needs=[objects])
def instantiated(diagram: Diagram) -> list[str]:
    return list(dict.fromkeys(e.type for e in diagram.of('object') if e.type))


@uml_diagrams.metric('Slots', 'Attributes of the objects that have a value.', needs=[objects])
def slots(diagram: Diagram) -> list[str]:
    return _details(diagram, 'object')


@uml_diagrams.metric('Avg slots per object', 'Mean number of attributes with a value.',
                     parent=slots, needs=[objects])
def avg_slots(diagram: Diagram) -> float:
    return _mean(len(_details(diagram, 'object')), len(diagram.of('object')))


nodes = _elements(deployment, 'Nodes', 'Computational resources where the artifacts are deployed.',
                  *NODES)
_elements(deployment, 'Devices', 'Physical nodes.', 'device', parent=nodes)
_elements(deployment, 'Execution environments', 'Nodes that are software, such as a server of '
          'applications or a container.', 'execution environment', parent=nodes)


@uml_diagrams.metric('Depth of nodes', 'Maximum number of nodes, one inside another.', parent=nodes,
                     needs=[deployment])
def depth_of_nodes(diagram: Diagram) -> int:
    return _depth(diagram, *NODES)


_elements(deployment, 'Artifacts', 'Files that are deployed.', 'artifact')
_elements(deployment, 'Deployed components', 'Components of the diagram.', 'component')

_elements(profile, 'Profiles', 'Extensions of UML that the diagram defines.', 'profile')
stereotypes = _elements(profile, 'Stereotypes', 'Concepts that the profile adds to UML.',
                        'stereotype')
_elements(profile, 'Abstract stereotypes', 'Stereotypes that cannot be applied, but specialised.',
          'stereotype', parent=stereotypes, condition=lambda e: e.abstract)
_elements(profile, 'Metaclasses', 'Concepts of UML that the stereotypes extend.', 'metaclass')


@uml_diagrams.metric('Tagged values', 'Attributes of the stereotypes.', needs=[profile])
def tagged_values(diagram: Diagram) -> list[str]:
    return _details(diagram, 'stereotype')


# -- use cases -----------------------------------------------------------------------------------

use_cases = _elements(use_case, 'Use cases', 'What the system does for its actors.', 'use case')
actors = _elements(use_case, 'Actors', 'Who interacts with the system: persons or other systems.',
                   'actor')
_elements(use_case, 'Subjects', 'Systems that the use cases belong to.', 'subject')

# -- activities ----------------------------------------------------------------------------------

activity_nodes = _elements(flows, 'Activity nodes', 'Actions, objects and control nodes.',
                           'action', 'object node', *INTERACTIONS, *CONTROL_NODES)
_elements(overview, 'Interactions', 'Interactions that the diagram coordinates.', *INTERACTIONS,
          parent=activity_nodes)
_elements(flows, 'Actions', 'Steps of the activity.', 'action', parent=activity_nodes)
_elements(flows, 'Object nodes', 'Objects or data that flow between the actions.', 'object node',
          parent=activity_nodes)
decisions = _elements(flows, 'Decisions', 'Nodes where only one of the ways is followed.',
                      'decision', parent=activity_nodes)
_elements(flows, 'Merges', 'Nodes where alternative ways meet.', 'merge', parent=activity_nodes)
_elements(flows, 'Forks', 'Nodes where several ways start at the same time.', 'fork',
          parent=activity_nodes)
_elements(flows, 'Joins', 'Nodes that wait for several concurrent ways.', 'join',
          parent=activity_nodes)
_elements(flows, 'Initial nodes', 'Where the activity starts.', 'initial', parent=activity_nodes)
_elements(flows, 'Final nodes', 'Where the activity, or one of its ways, ends.', 'final',
          parent=activity_nodes)
_elements(flows, 'Partitions', 'Groups of actions (swimlanes), such as those of the same '
          'responsible.', 'partition')

# -- state machines ------------------------------------------------------------------------------

all_states = _elements(states, 'States', 'States of the machine, also the final ones.', 'state',
                       'final')
_elements(states, 'Simple states', 'States without others inside.', 'state', parent=all_states,
          condition=lambda e: not e.parts)
_elements(states, 'Composite states', 'States with others inside.', 'state', parent=all_states,
          condition=lambda e: e.parts)
_elements(states, 'Orthogonal states', 'Composite states with several concurrent regions.',
          'state', parent=all_states, condition=lambda e: e.parts > 1)
_elements(states, 'Final states', 'States in which a region has finished.', 'final',
          parent=all_states)


@uml_diagrams.metric('Depth of states', 'Maximum number of states, one inside another.',
                     parent=all_states, needs=[states])
def depth_of_states(diagram: Diagram) -> int:
    return _depth(diagram, 'state')


_elements(states, 'Pseudostates', 'Nodes in which the machine does not stay: initial, choice, '
          'junction, fork, join, history, entry, exit and terminate.', *PSEUDOSTATES)


@uml_diagrams.metric('Internal activities', 'What is done in a state without leaving it: entry, '
                     'do, exit...', needs=[states])
def internal_activities(diagram: Diagram) -> list[str]:
    return _details(diagram, 'state')


# -- interactions --------------------------------------------------------------------------------

lifelines = _elements(lifeline_diagrams, 'Lifelines', 'Participants of the interaction.',
                      *LIFELINES)
_elements(lifeline_diagrams, 'Lifelines of actors', 'Participants that are not part of the system.',
          'actor', parent=lifelines)
_elements(sequence, 'Activations', 'Periods in which a participant is doing something, if they '
          'are explicit.', 'activation')
fragments = _elements(sequence, 'Combined fragments', 'Parts of the interaction with an operator.',
                      *FRAGMENTS)
_elements(sequence, 'Alternatives', 'Fragments of which one operand is followed (alt).', 'alt',
          parent=fragments)
_elements(sequence, 'Options', 'Fragments that may not happen (opt, break).', 'opt', 'break',
          parent=fragments)
_elements(sequence, 'Loops', 'Fragments that are repeated (loop).', 'loop', parent=fragments)
_elements(sequence, 'Parallels', 'Fragments whose operands are concurrent (par).', 'par',
          parent=fragments)


@uml_diagrams.metric('Depth of fragments', 'Maximum number of fragments, one inside another.',
                     parent=fragments, needs=[sequence])
def depth_of_fragments(diagram: Diagram) -> int:
    return _depth(diagram, *FRAGMENTS)


_elements(sequence, 'Interaction uses', 'References to other interactions (ref).',
          'interaction use')
_elements(timing, 'Timeline states', 'States, or values, of the lifelines.', 'timeline state')
_elements(timing, 'Time constraints', 'Restrictions on the moments or on the durations.',
          'time constraint')


@uml_diagrams.metric('Duration', 'Time between the first moment and the last one, in the unit of '
                     'the diagram.', needs=[timing])
def duration(diagram: Diagram) -> Any:
    return UNAVAILABLE if diagram.duration is None else diagram.duration

# UML Fact Label

The fact label of a UML diagram: a summary of its structure and of its semantics.

## Diagrams
The 14 types of UML 2.5. The label says the type and its classification.

| Classification | Diagram | XMI, MagicDraw | PlantUML | Mermaid | yUML | Umbrello |
|---|---|:-:|:-:|:-:|:-:|:-:|
| Structural | Class | ✓ | ✓ | ✓ | ✓ | ✓ |
| Structural | Component | ✓ | ✓ | | | ✓ |
| Structural | Object | ✓ | ✓ | | | ✓ |
| Structural | Deployment | ✓ | ✓ | | ✓ | ✓ |
| Structural | Package | ✓ | ✓ | | ✓ | ✓ |
| Structural | Composite structure | ✓ | ✓ | | | |
| Structural | Profile | ✓ | ✓ | ✓ (`<<stereotype>>` and `<<metaclass>>` in a class diagram) | | |
| Behavioral | Use case | ✓ | ✓ | | ✓ | ✓ |
| Behavioral | Activity | ✓ | ✓ | | ✓ | ✓ |
| Behavioral | State machine | ✓ | ✓ | ✓ | ✓ | ✓ |
| Behavioral / Interaction | Sequence | ✓ | ✓ | ✓ | ✓ | ✓ |
| Behavioral / Interaction | Communication | ✓ | ✓ | | | ✓ |
| Behavioral / Interaction | Interaction overview | ✓ | ✓ | | | |
| Behavioral / Interaction | Timing | ✓ | ✓ | | | |

## Formats
- `.uml`, `.xmi`: UML 2 in XMI, as Eclipse UML2 and Papyrus save it, and as other tools export it. XMI 1.x (UML 1) is only supported for Umbrello.
- `.puml`, `.pu`, `.plantuml`: [PlantUML](https://plantuml.com), one diagram per file. The included files (`!include`) and the macros are ignored.
- `.mmd`, `.mermaid`: [Mermaid](https://mermaid.js.org). Its other diagrams, such as the flowcharts, are not of UML.
- `.yuml`: [yUML](https://yuml.me), as in [its specification](https://app.yuml.me/dsl/v1/spec) and in [its extension](https://github.com/jaime-olivares/vscode-yuml) of Visual Studio Code, which adds the deployment and package diagrams. The file may also have only the link of a diagram, `https://yuml.me/diagram/scruffy/class/[A]->[B]`. Its other diagrams, such as the mind maps, are not of UML.
- `.xmi`, `.xmi.tgz`, `.xmi.tar.bz2`: [Umbrello](https://uml.sourceforge.io), in both of its formats (UML 1.4 in XMI 1.2, and UML 2 in XMI 2.1). Its entity relationship diagrams are not of UML.
- `.mdzip`, `.mdxml`: [MagicDraw](https://www.3ds.com/products/catia/no-magic/magicdraw) and the tools of its family, such as Cameo Systems Modeler, and also the `.xmi` and `.uml` files that they export. Of the SysML models, only what they have of UML is read.
- `.zip`: several of them, to obtain their statistics. They may be of different types.

### How the type is known
- **Mermaid** says it.
- **PlantUML** does not. It is known by what the diagram has: a `node` makes it a deployment diagram, a `usecase` a use case diagram... Some types have no syntax of their own, and are recognised by these conventions:
  - Communication: objects or rectangles whose links have numbered messages, `A -- B : 1.1: pay() >`. Several in the same link are separated with `\n`.
  - Interaction overview: an activity diagram whose actions are mostly interactions, `:ref Pay;` or `:sd Pay;`.
  - Composite structure: components with ports and with parts named `engine : Engine`.
  - Profile: a class diagram with `stereotype` and `metaclass`.

  If the result is not the expected one, a comment says it: `' uml: composite structure diagram`.
- **yUML** says it in the first line, `// {type:class}`, or in the link. Without that, it is known by the shapes and the arrows. When they are not enough, as in `[Admin]^[User]`, it is a class diagram.
- **Umbrello** saves the model and its diagrams. The type is that of the diagram with the most elements, or of all the diagrams of the same type together.
- **MagicDraw** also says the types of its diagrams. The type is the one of them with the most elements in the model.
- **XMI** has the model, but usually not its diagrams. The type is that of most of its elements, and the others are listed in *Also in the model*. If the file was exported by Enterprise Architect with a single diagram, its type is that one. As the metamodel does not distinguish the interactions, one is a timing diagram if it has states of the lifelines and time constraints, a communication diagram if its messages go through connectors, and otherwise a sequence diagram.

### What some tools do not have
The same diagram has the same fact label in all the formats, except what the tool cannot say:

- **yUML**: neither packages in the class diagrams, nor subjects of the use cases, nor states or packages inside others.
- **Umbrello**: the decisions have no name; there are no partitions, replies, activations nor subjects; the ports are joined by associations and not by connectors; and the nodes and the states are not nested, except the states that have their own diagram.

## Use
`pip install umlfactlabel`

- Command line: `umlfactlabel shop.uml`, with `-o label.json` to store it, and `-h` to see the other options.
- Python:

  ```python
  from umlfactlabel import UMLCharacterization

  label = UMLCharacterization.from_path('shop.uml')
  print(label)
  label['Depth of inheritance'].value
  ```
- Web: `FACTLABEL_KIND=uml python server/flask_app.py`. See the [README of the repository](../../README.md).

## Metrics
Each type of diagram has its own ones. The label shows their description. In general:

- **Structural**: how many elements of each kind there are, their relationships and their nesting. The cyclomatic complexity of the activities, of the state machines and of the sequences is the number of decisions plus one.
- **Well-formed**: whether the diagram follows the rules of UML that are checked, listed under it. For instance, nothing can leave a final node, a use case cannot include itself, and a stereotype has to extend a metaclass. It is not a complete validation.
- **Other analyses**: unreachable nodes and states, endless loops, states without exit, transitions in conflict, use cases without actors, cycles of dependencies between components or packages, lifelines without messages... They are not errors of UML, but usually deserve a look.

They are about the drawn structure: the guards, the events and the times are not interpreted.

### Class diagrams
The structural ones are the usual measures of the literature, such as the number of classes, attributes, operations and relationships, the depth of inheritance (DIT), the number of children (NOC) and the coupling (CBO). The ends of the associations are not counted as attributes.

The semantic ones are:

- **Well-formed**: there are no cycles of inheritance, repeated names nor wrong multiplicities.
- **Finitely satisfiable**: every class can have instances. For instance, if each department has 2 bosses, each person is the boss of 1 department, and there are as many people as departments, there cannot be any department. It considers the multiplicities of the binary associations and the generalizations, but not OCL, disjoint or complete hierarchies, nor that a composition cannot have cycles. The method is explained in [satisfiability.py](src/umlfactlabel/satisfiability.py).

In PlantUML and Mermaid, a multiplicity that is not written may be anything. In UML it is 1.

## Metamodel
The concepts are those of the metamodel of UML 2.5 of the OMG, only the part that the metrics need: [uml_model.py](src/umlfactlabel/uml_model.py). The models are read directly instead of with [PyEcore](https://github.com/pyecore/pyecore) and the whole metamodel (256 classifiers), which has to be loaded before the first model and is not needed for the metrics. [Some tests](tests/test_metamodel.py) check that the reader finds the same elements as PyEcore with the official metamodel, `UML.ecore`.

The inheritance between associations and the parameters of templates are not counted.

To add metrics, see [the guide](../../docs/extending.md).

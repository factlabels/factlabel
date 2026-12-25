# UML Fact Label

The fact label of a UML class diagram: a summary of its structure and of its semantics.

## Formats
- `.uml`, `.xmi`: UML 2 in XMI, as Eclipse UML2 and Papyrus save it, and as other tools export it. XMI 1.x (UML 1) is not supported.
- `.puml`, `.pu`, `.plantuml`: [class diagrams of PlantUML](https://plantuml.com/class-diagram), one per file. The included files (`!include`) and the macros are ignored.
- `.mmd`, `.mermaid`: [class diagrams of Mermaid](https://mermaid.js.org/syntax/classDiagram.html).
- `.zip`: several of them, to obtain their statistics.

Only the class diagrams are analysed: classes, interfaces, enumerations and data types, with their attributes, operations and relationships.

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
The structural ones are the usual measures of the literature, such as the number of classes, attributes, operations and relationships, the depth of inheritance (DIT), the number of children (NOC) and the coupling (CBO). The ends of the associations are not counted as attributes.

The semantic ones are:

- **Well-formed**: there are no cycles of inheritance, repeated names nor wrong multiplicities.
- **Finitely satisfiable**: every class can have instances. For instance, if each department has 2 bosses, each person is the boss of 1 department, and there are as many people as departments, there cannot be any department. It considers the multiplicities of the binary associations and the generalizations, but not OCL, disjoint or complete hierarchies, nor that a composition cannot have cycles. The method is explained in [satisfiability.py](src/umlfactlabel/satisfiability.py).

In PlantUML and Mermaid, a multiplicity that is not written may be anything. In UML it is 1.

## Metamodel
The concepts are those of the metamodel of UML 2.5 of the OMG, only the part that the metrics need: [uml_model.py](src/umlfactlabel/uml_model.py). The models are read directly instead of with [PyEcore](https://github.com/pyecore/pyecore) and the whole metamodel (256 classifiers), which has to be loaded before the first model and is not needed for the metrics. [A test](tests/test_metamodel.py) checks that the reader finds the same elements as PyEcore with the official metamodel, `UML.ecore`.

The inheritance between associations and the parameters of templates are not counted.

To add metrics, see [the guide](../../docs/extending.md).

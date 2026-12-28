# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.0] - Unreleased

### Added

- The 14 types of diagram of UML 2.5, and not only the class diagrams: component, object, deployment, package, composite structure, profile, use case, activity, state machine, sequence, communication, interaction overview and timing diagrams. Each one has its own metrics and analysis.
- Metadata: the type of the diagram, its classification (structural, behavioral, interaction), and the other diagrams whose elements are in the same XMI file.
- All of them in UML 2 (XMI) and PlantUML. In Mermaid, also the sequence and state diagrams.
- Diagrams of yUML (`.yuml`): class, use case, activity, state machine, sequence, deployment and package.
- Models of Umbrello (`.xmi`, `.xmi.tgz`, `.xmi.tar.bz2`): class, component, object, deployment, package, use case, activity, state machine, sequence and communication diagrams.
- Models of MagicDraw and Cameo (`.mdzip`, `.mdxml`), with all the types of UML 2 (XMI).

### Changed

- The kind of the labels is now `UML diagram`. Those saved as `UML class diagram` can still be opened.
- In Python, `class_diagrams` is now `uml_diagrams`.
- An XMI file with as many components as classes, or more, is now a component diagram. Before, its components were counted as classes.

## [0.2.0] - 2026-12-25

### Added

- Class diagrams of PlantUML (`.puml`, `.pu`, `.plantuml`).

## [0.1.0] - 2026-12-25

### Added

- Fact label of the class diagrams in UML 2 (XMI) and in Mermaid.

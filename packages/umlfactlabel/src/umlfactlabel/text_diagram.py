"""What is common to the languages that describe a class diagram as a text."""
import re
from typing import Mapping, Optional

from .uml_model import (Attribute, ClassDiagram, Classifier, End, Kind, Operation, Relation,
                        Relationship)

VISIBILITY = {'+': 'public', '-': 'private', '#': 'protected', '~': 'package'}
ANNOTATIONS = {'interface': Kind.INTERFACE, 'enumeration': Kind.ENUMERATION,
               'enum': Kind.ENUMERATION, 'datatype': Kind.DATA_TYPE, 'primitive': Kind.DATA_TYPE}


class TextDiagram:
    """The class diagram while it is being read."""

    def __init__(self, format: str) -> None:
        self.diagram = ClassDiagram(format)
        self.types: list[tuple[Attribute, str]] = []

    def add_package(self, package: tuple[str, ...]) -> None:
        if package not in self.diagram.packages:
            self.diagram.packages.append(package)

    def annotate(self, classifier: Classifier, text: str) -> None:
        for annotation in re.findall(r'<<\s*(.*?)\s*>>', text):
            annotation = annotation.lower().replace(' ', '')
            classifier.kind = ANNOTATIONS.get(annotation, classifier.kind)
            classifier.abstract |= annotation == 'abstract'
            if annotation in ('stereotype', 'metaclass'):
                classifier.role = annotation

    def add_member(self, classifier: Classifier, text: str, static: bool, abstract: bool) -> None:
        """An operation if it has parentheses, else an attribute: "+Type name", "+name: Type"."""
        visibility = VISIBILITY.get(text[:1])
        text = text[1:].strip() if visibility else text
        if not text:
            return
        member: Attribute
        if operation := re.fullmatch(r'(.*?)\((.*)\)([^)]*)', text):
            before, parameters, _ = operation.groups()
            member = Operation(before.split()[-1] if before.split() else '', visibility, static,
                               [], _count(parameters), abstract)
            classifier.operations.append(member)
        else:
            text = text.split('=')[0].strip()
            named = text.partition(':')[0].split() if ':' in text else text.split()
            member = Attribute(named[-1] if named else '', visibility, static)
            classifier.attributes.append(member)
        self.types.append((member, text.replace(member.name, ' ', 1) if member.name else text))

    def relate(self, a: Classifier, b: Classifier, left: str, right: str, dashed: bool,
               many_a: Optional[str], many_b: Optional[str]) -> None:
        """The relationship "a left--right b", where the marks of the ends are <| < * o () or
        nothing, and |> or > on the right."""
        ends = [_end(a, many_a), _end(b, many_b)]
        # The first end is the parent, the whole or the supplier.
        if '<|' in left or '|>' in right:
            kind = Relation.REALIZATION if dashed else Relation.GENERALIZATION
            source, target = (b, a) if '<|' in left else (a, b)
        elif '()' in (left, right):  # a lollipop: the interface is on that side
            kind = Relation.REALIZATION
            source, target = (b, a) if left == '()' else (a, b)
            target.kind = Kind.INTERFACE
        elif '*' in (left, right) or 'o' in (left, right):
            mark = '*' if '*' in (left, right) else 'o'
            kind = Relation.COMPOSITION if mark == '*' else Relation.AGGREGATION
            whole = 0 if left == mark else 1
            source, target = (a, b) if whole == 0 else (b, a)
            given = (many_b if whole else many_a) is not None
            ends[whole].is_whole = mark == '*' and given
        else:
            kind = Relation.DEPENDENCY if dashed else Relation.ASSOCIATION
            source, target = (b, a) if left == '<' and right != '>' else (a, b)
        self.diagram.relationships.append(
            Relationship(kind, source, target, ends if kind.is_association else []))

    def finish(self, classifiers: Mapping[str, Classifier]) -> ClassDiagram:
        """Find the classes that the members use, once all of them are known by their name."""
        for member, text in self.types:
            names = dict.fromkeys(re.findall(r'\w+', text))
            member.types = [classifiers[n] for n in names if n in classifiers]
        for classifier in self.diagram.classifiers:
            if classifier.kind is Kind.ENUMERATION:
                classifier.attributes = []  # they are its literals
        return self.diagram


def _count(parameters: str) -> int:
    """The parameters are separated by the commas that are not in a type: Map~String, int~"""
    outside = re.sub(r'~.*~|<.*>|\(.*\)', '', parameters)
    return outside.count(',') + 1 if parameters.strip() else 0


def _end(classifier: Classifier, text: Optional[str]) -> End:
    """A multiplicity that is not given, or that is not a number, may be anything."""
    lower, separator, upper = (text or '').replace(' ', '').partition('..')
    if not separator:
        upper = lower
    return End(classifier, int(lower) if lower.isdecimal() else 0,
               int(upper) if upper.isdecimal() else None)

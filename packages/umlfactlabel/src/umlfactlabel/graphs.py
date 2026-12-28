"""What the metrics need of the graphs whose nodes are classifiers. Without recursion: a
hierarchy may be deeper than what Python allows."""
from typing import Hashable, Iterable, TypeVar

Node = TypeVar('Node', bound=Hashable)
Graph = dict[Node, Iterable[Node]]  # each node -> those that it points to


def strong_components(graph: Graph) -> list[list[Node]]:
    """Tarjan: a component goes after those that it points to."""
    index: dict[Node, int] = {}
    lowest: dict[Node, int] = {}
    stack: list[Node] = []
    in_stack: set[Node] = set()
    result = []
    for root in graph:
        if root in index:
            continue
        index[root] = lowest[root] = len(index)
        stack.append(root)
        in_stack.add(root)
        pending = [(root, iter(graph[root]))]
        while pending:
            node, following = pending[-1]
            for other in following:
                if other not in index:
                    index[other] = lowest[other] = len(index)
                    stack.append(other)
                    in_stack.add(other)
                    pending.append((other, iter(graph[other])))
                    break
                if other in in_stack:
                    lowest[node] = min(lowest[node], index[other])
            else:
                pending.pop()
                if pending:
                    parent = pending[-1][0]
                    lowest[parent] = min(lowest[parent], lowest[node])
                if lowest[node] == index[node]:
                    position = stack.index(node)
                    result.append(stack[position:])
                    in_stack.difference_update(stack[position:])
                    del stack[position:]
    return result


def in_cycles(graph: Graph) -> set[Node]:
    return {node for component in strong_components(graph) for node in component
            if len(component) > 1 or node in graph[node]}


def depths(graph: Graph) -> dict[Node, int]:
    """The longest path from each node. What is in a cycle, or leads to it, has no depth."""
    cyclic = in_cycles(graph)
    result: dict[Node, int] = {}
    for component in strong_components(graph):
        for node in component:
            if node not in cyclic and all(other in result for other in graph[node]):
                result[node] = max((1 + result[other] for other in graph[node]), default=0)
    return result


def connected_components(graph: Graph) -> list[list[Node]]:
    """The components whatever the direction of the edges."""
    neighbours: dict[Node, list[Node]] = {node: [] for node in graph}
    for node, others in graph.items():
        for other in others:
            neighbours[node].append(other)
            neighbours[other].append(node)
    result, seen = [], set()
    for root in graph:
        if root in seen:
            continue
        seen.add(root)
        component = [root]
        for node in component:  # it grows meanwhile
            new = [other for other in dict.fromkeys(neighbours[node]) if other not in seen]
            seen.update(new)
            component += new
        result.append(component)
    return result


def reachable(graph: Graph, starts: Iterable[Node]) -> set[Node]:
    """The nodes that can be reached from some of them, and themselves."""
    found = set(starts)
    pending = list(found)
    while pending:
        new = [other for other in graph[pending.pop()] if other not in found]
        found.update(new)
        pending += new
    return found

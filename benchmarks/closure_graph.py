"""Four algorithms for the loop-inclusive closure graph of finite permutations."""

from collections import defaultdict, deque
from itertools import combinations_with_replacement


def generated_group(n, generators):
    """Enumerate all elements by right multiplication, starting at the identity."""
    identity = tuple(range(n))
    found = {identity}
    frontier = deque([identity])
    while frontier:
        current = frontier.popleft()
        for generator in generators:
            product = tuple(current[image] for image in generator)
            if product not in found:
                found.add(product)
                frontier.append(product)
    return found


def edges_by_enumeration(n, generators):
    group = generated_group(n, generators)
    # Inversion supplies the opposite orientation of every group image.
    return frozenset(
        (x, y) for permutation in group for x, y in enumerate(permutation) if x <= y
    )


def edges_by_components(n, generators):
    neighbours = [set() for _ in range(n)]
    for generator in generators:
        for x, y in enumerate(generator):
            if x != y:
                neighbours[x].add(y)
                neighbours[y].add(x)

    visited = bytearray(n)
    edges = set()
    for vertex in range(n):
        if visited[vertex]:
            continue
        stack = [vertex]
        visited[vertex] = 1
        component = []
        while stack:
            x = stack.pop()
            component.append(x)
            for y in neighbours[x]:
                if not visited[y]:
                    visited[y] = 1
                    stack.append(y)
        edges.update(combinations_with_replacement(sorted(component), 2))
    return frozenset(edges)


def edges_by_union_find(n, generators):
    """Unite generator images, then emit the labelled clique of each class."""
    parent = list(range(n))
    size = [1] * n

    def find(vertex):
        while parent[vertex] != vertex:
            parent[vertex] = parent[parent[vertex]]
            vertex = parent[vertex]
        return vertex

    for generator in generators:
        for x, y in enumerate(generator):
            if x == y:
                continue
            a, b = find(x), find(y)
            if a == b:
                continue
            if size[a] < size[b]:
                a, b = b, a
            parent[b] = a
            size[a] += size[b]

    classes = defaultdict(list)
    for vertex in range(n):
        classes[find(vertex)].append(vertex)
    edges = set()
    for members in classes.values():
        # Vertices were appended in label order, so every pair is canonical.
        edges.update(combinations_with_replacement(members, 2))
    return frozenset(edges)


def edges_by_orbits(n, generators):
    """Follow generator images directly, using a growing list as the orbit queue."""
    seen = bytearray(n)
    edges = set()
    for start in range(n):
        if seen[start]:
            continue
        orbit = [start]
        seen[start] = 1
        # A list iterator also visits points appended during this loop.
        for point in orbit:
            for generator in generators:
                image = generator[point]
                if not seen[image]:
                    seen[image] = 1
                    orbit.append(image)
        edges.update(combinations_with_replacement(sorted(orbit), 2))
    return frozenset(edges)

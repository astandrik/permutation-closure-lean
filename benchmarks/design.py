"""Deterministic fixtures and balanced timing orders for the four-method study."""

import itertools
import random

from closure_graph import (
    edges_by_components,
    edges_by_enumeration,
    edges_by_orbits,
    edges_by_union_find,
)


METHODS = {
    "enum": edges_by_enumeration,
    "components": edges_by_components,
    "union_find": edges_by_union_find,
    "orbits": edges_by_orbits,
}
GRAPH_METHODS = ("components", "union_find", "orbits")
SIZES = (32, 128, 512)
BLOCK_SIZES = (*SIZES, 4096)
SESSIONS = 12
SEED = 46638
TARGET_NS = 20_000_000


def controlled_input(n, swaps, one_cycle=False):
    """Cycle each block, then repeat the same j disjoint swaps in every octet."""
    if n < 8 or n % 8 or swaps not in (1, 2, 3):
        raise ValueError("This design uses octets and one to three swaps per octet.")
    width = n if one_cycle else 8
    identity = list(range(n))
    cycle = identity.copy()
    parts = []
    for left in range(0, n, width):
        part = identity[left:left + width]
        parts.append(part)
        cycle[left:left + width] = part[1:] + part[:1]
    involution = identity.copy()
    for left in range(0, n, 8):
        for a in range(left, left + 2 * swaps, 2):
            involution[a], involution[a + 1] = a + 1, a
    family = "single" if one_cycle else "blocks"
    return {
        "name": f"{family}_{n}_j{swaps}",
        "n": n,
        "generators": [identity, cycle, involution],
        "components": parts,
        "expected_order": None if one_cycle else 40320,
        "matched_graph": None,
    }


def timed_cases(fixtures):
    """The original ten, two extra S8 controls, and graph-only size extensions."""
    original = list(fixtures["timed"])
    s8 = next(record for record in original if record["name"] == "symmetric8")
    if s8["generators"] != controlled_input(8, 1)["generators"]:
        raise ValueError("The archived S8 input must be the first controlled case.")
    cases = original + [controlled_input(8, j) for j in (2, 3)]
    for n in BLOCK_SIZES:
        cases.extend(controlled_input(n, j) for j in (1, 2, 3))
        if n in SIZES:
            cases.append(controlled_input(n, 1, one_cycle=True))
    return cases


def methods_for(spec):
    return tuple(METHODS) if spec["n"] <= 8 else GRAPH_METHODS


def case_order(cases, session, pass_number):
    order = list(range(len(cases)))
    random.Random(SEED + 1000 * pass_number + session).shuffle(order)
    return order


def block_orders(spec, session, case_index, pass_number):
    """Each method occupies each position equally often within a session."""
    names = methods_for(spec)
    if len(names) == 4:
        # Six patterns up to cyclic relabelling. Two six-session cycles give
        # every one of the 24 orders twice, with four blocks per session.
        patterns = tuple(itertools.permutations(range(1, 4)))
        pattern = (0,) + patterns[(session + case_index + pass_number) % len(patterns)]
        orders = [tuple(names[(i + shift) % 4] for i in pattern) for shift in range(4)]
    else:
        orders = list(itertools.permutations(names))
    seed = SEED * 100_000 + pass_number * 10000 + session * 100 + case_index
    random.Random(seed).shuffle(orders)
    return orders

"""Run the matched-input benchmark or verify its archived measurements (standard library)."""

import argparse
import csv
import gc
import hashlib
import itertools
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from closure_graph import generated_group
from design import (
    BLOCK_SIZES, GRAPH_METHODS, METHODS, SEED, SESSIONS, TARGET_NS,
    block_orders, case_order, methods_for, timed_cases,
)


HERE = Path(__file__).resolve().parent
FORMAL_BASE = "https://github.com/astandrik/permutation-closure-lean/tree/0f05d944f8a0837093a5b8edd244a15202a21f30"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def edge_hash(edges):
    encoded = json.dumps(sorted(edges), separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def as_input(spec):
    n = spec["n"]
    generators = tuple(tuple(g) for g in spec["generators"])
    require(n >= 0 and all(sorted(g) == list(range(n)) for g in generators), spec["name"])
    require(len(set(generators)) == len(generators), "Repeated generator in fixture")
    return n, generators


def image_edges(permutations):
    return frozenset((min(x, y), max(x, y)) for g in permutations for x, y in enumerate(g))


def literal_rounds(n, generators):
    """Multiply every pair in A_r, as in the identity-seeded specification."""
    elements = set(generators) | {tuple(range(n))}
    round_index = 0
    while True:
        products = {
            tuple(left[right[i]] for i in range(n))
            for left in elements for right in elements
        }
        larger = elements | products
        if larger == elements:
            return elements, round_index
        elements = larger
        round_index += 1


def small_cases():
    for n in range(5):
        permutations = list(itertools.permutations(range(n)))
        max_generators = len(permutations) if n < 4 else 2
        for size in range(max_generators + 1):
            for index, generators in enumerate(itertools.combinations(permutations, size)):
                yield {"name": f"exhaustive{n}_{size}_{index}", "n": n, "generators": generators}


def named_edges(spec):
    parts = spec["components"]
    n = spec["n"]
    require(sorted(x for part in parts for x in part) == list(range(n)), "Invalid partition")
    return frozenset((x, y) for part in parts for x in part for y in part if x <= y)


def operation_counts(n, generators):
    labels = list(range(n))
    attempted = successful = 0

    def root(i):
        while i != labels[i]:
            i = labels[i]
        return i

    for permutation in generators:
        for i, j in enumerate(permutation):
            if i == j:
                continue
            attempted += 1
            a, b = root(i), root(j)
            if a != b:
                successful += 1
                labels[b] = a
    return attempted, successful


def check_all(fixtures):
    cases = timed_cases(fixtures)
    rows = []
    seen = set()
    matched = {}
    controls = {}
    for section, specs in (("small", small_cases()), ("seeded", fixtures["seeded_checks"]),
                           ("timed", cases)):
        for spec in specs:
            name = spec["name"]
            n, generators = as_input(spec)
            key = n, tuple(sorted(generators))
            require(key not in seen, f"Duplicate input {name}")
            seen.add(key)
            methods = methods_for(spec)
            rounds = None
            if "enum" in methods:
                group = generated_group(n, generators)
                order = len(group)
                expected = image_edges(group)
                if order <= 24:
                    from_rounds, rounds = literal_rounds(n, generators)
                    require(from_rounds == group and image_edges(from_rounds) == expected, f"Round control: {name}")
                if section == "timed":
                    require(order == spec["expected_order"], f"Wrong group order on {name}")
                    require(expected == named_edges(spec), f"Wrong partition on {name}")
            else:
                order = None
                expected = named_edges(spec)
            hashes = {}
            for method in methods:
                edges = METHODS[method](n, generators)
                require(isinstance(edges, frozenset) and edges == expected, f"Edge mismatch on {name}: {method}")
                hashes[method] = edge_hash(edges)
            require(all(0 <= x <= y < n for x, y in expected), f"Invalid endpoints on {name}")
            require(sum(x == y for x, y in expected) == n, f"Missing diagonal on {name}")
            tried, merged = operation_counts(n, generators)
            if section == "timed":
                require(merged == n - len(spec["components"]), f"Unexpected merge count: {name}")
                if spec["matched_graph"]:
                    matched.setdefault(spec["matched_graph"], []).append(
                        (n, len(generators), image_edges(generators), expected)
                    )
                if name == "symmetric8" or name.startswith("blocks_"):
                    controls.setdefault(n, []).append((tried, image_edges(generators), expected))
                    if n > 8:
                        for start in range(0, n, 8):
                            block = tuple(tuple(g[i] - start for i in range(start, start + 8)) for g in generators)
                            require(block == tuple(tuple(g[:8]) for g in generators), "Octets must act identically")
            rows.append({"section": section, "case": name, "n": n, "k": len(generators),
                         "enumerated_group_order": order, "edge_count": len(expected),
                         "attempted_unions": tried, "successful_unions": merged, "redundant_unions": tried - merged,
                         "edge_sha256": edge_hash(expected), "method_edge_sha256": hashes,
                         "literal_first_fixed_round": rounds})
    for pair, values in matched.items():
        require(len(values) == 2 and values[0] == values[1], f"Unmatched graphs: {pair}")
    for n in (8, *BLOCK_SIZES):
        variants = controls[n]
        require([v[0] for v in variants] == [n + j * n // 4 for j in (1, 2, 3)], f"Swaps at {n}")
        require(all(v[1:] == variants[0][1:] for v in variants), f"Unmatched controlled graphs at {n}")
    return {"cases": rows, "distinct_inputs": len(seen), "matched_graph_pairs": sorted(matched),
            "four_method_cases": sum(len(row["method_edge_sha256"]) == 4 for row in rows),
            "literal_cases": sum(row["literal_first_fixed_round"] is not None for row in rows)}


def measure(function, n, generators, calls):
    """Time full materialization and release, retaining only the last edge count."""
    gc.collect()
    gc.enable()
    cpu_start = time.process_time_ns()
    wall_start = time.perf_counter_ns()
    for _ in range(calls):
        count = len(function(n, generators))
    wall = time.perf_counter_ns() - wall_start
    cpu = time.process_time_ns() - cpu_start
    return count, wall, cpu


def calibrate(cases):
    counts = {}
    for spec in cases:
        n, generators = as_input(spec)
        expected = len(named_edges(spec))
        for name in methods_for(spec):
            calls = 1
            while True:
                count, elapsed, _ = measure(METHODS[name], n, generators, calls)
                require(count == expected, "Calibration edge count mismatch")
                if elapsed >= 4_000_000 or calls >= 131_072:
                    break
                calls *= 2
            counts[spec["name"] + "/" + name] = max(1, min(131_072, round(TARGET_NS * calls / elapsed)))
    return counts


def run_worker(cases, counts, session, pass_number):
    rows = []
    for sequence, index in enumerate(case_order(cases, session, pass_number)):
        spec = cases[index]
        n, generators = as_input(spec)
        expected = named_edges(spec)
        digest = edge_hash(expected)
        orders = block_orders(spec, session, index, pass_number)
        for method in orders[-1]:
            require(METHODS[method](n, generators) == expected, f"Warm-up mismatch: {spec['name']}")
        for block, methods in enumerate(orders):
            for position, method in enumerate(methods):
                calls = counts[spec["name"] + "/" + method]
                count, wall, cpu = measure(METHODS[method], n, generators, calls)
                require(count == len(expected), f"Edge count mismatch: {spec['name']}")
                rows.append({"session": session, "sequence": sequence, "case": spec["name"],
                             "block": block, "position": position, "method": method, "calls": calls,
                             "wall_ns": wall, "cpu_ns": cpu, "expected_edge_sha256": digest})
        for method in orders[0]:
            require(METHODS[method](n, generators) == expected, f"Post-timing mismatch: {spec['name']}")
    return rows


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def describe(values):
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {"median": statistics.median(values), "q1": q1, "q3": q3,
            "min": min(values), "max": max(values)}


def summarize(cases, rows, counts, pass_number):
    keys = {(r["case"], int(r["session"]), int(r["block"]), r["method"]): r for r in rows}
    expected_count = sum(len(methods_for(spec)) * len(block_orders(spec, 0, i, pass_number))
                         for i, spec in enumerate(cases)) * SESSIONS
    require(len(keys) == len(rows) == expected_count, "Missing or duplicate rows")
    result = []
    session_rows = []
    for i, spec in enumerate(cases):
        case = spec["name"]
        expected = edge_hash(named_edges(spec))
        names = methods_for(spec)
        comparisons = [("components", "union_find"), ("orbits", "components"), ("orbits", "union_find")]
        if "enum" in names:
            comparisons.extend(("enum", method) for method in GRAPH_METHODS)
        sessions = []
        for s in range(SESSIONS):
            expected_order = case_order(cases, s, pass_number)
            orders = block_orders(spec, s, i, pass_number)
            means = {}
            for method in names:
                block_rows = [keys[(case, s, block, method)] for block in range(len(orders))]
                for block, r in enumerate(block_rows):
                    position = orders[block].index(method)
                    require(int(r["position"]) == position and int(r["sequence"]) == expected_order.index(i),
                            "Block order differs from the protocol")
                    require(0 < int(r["calls"]) == counts[case + "/" + method]
                            and r["expected_edge_sha256"] == expected, "Batch size or digest differs")
                    require(int(r["wall_ns"]) > 0 and int(r["cpu_ns"]) > 0, "Invalid timing")
                for clock in ("wall", "cpu"):
                    per_call = [int(r[clock + "_ns"]) / int(r["calls"]) for r in block_rows]
                    means[method + "_" + clock + "_us"] = statistics.mean(per_call) / 1000
                session_rows.append({"case": case, "session": s, "method": method,
                                     "wall_us": means[method + "_wall_us"], "cpu_us": means[method + "_cpu_us"]})
            for numerator, denominator in comparisons:
                for clock in ("wall", "cpu"):
                    key = f"{numerator}_over_{denominator}_{clock}"
                    means[key] = means[f"{numerator}_{clock}_us"] / means[f"{denominator}_{clock}_us"]
            sessions.append(means)
        result.append({"case": case, **{key: describe([x[key] for x in sessions]) for key in sessions[0]}})
    return result, session_rows


def system_output(command):
    try:
        return subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def snapshot():
    power = system_output(["pmset", "-g", "batt"])
    settings = system_output(["pmset", "-g"]) or ""
    mode = re.search(r"(?m)^\s*powermode\s+(\d+)", settings)
    return {"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "power_source": power.splitlines()[0] if power else None,
            "powermode": int(mode[1]) if mode else None,
            "load_average": list(os.getloadavg()) if hasattr(os, "getloadavg") else None}


def source_hashes():
    return {f: file_hash(HERE / f) for f in ("benchmark.py", "closure_graph.py", "design.py", "inputs.json")}


def run_study(out, fixtures, pass_number):
    out.mkdir(parents=True, exist_ok=False)
    cases = timed_cases(fixtures)
    check = check_all(fixtures)
    save_json(out / "checks.json", check)
    counts = calibrate(cases)
    save_json(out / "batches.json", counts)
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    metadata = {"python": sys.version, "implementation": platform.python_implementation(),
                "system": platform.system(), "machine": platform.machine(), "release": platform.release(),
                "macos_version": platform.mac_ver()[0], "logical_cpus": os.cpu_count(),
                "cpu": system_output(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor(),
                "memory_bytes": system_output(["sysctl", "-n", "hw.memsize"]),
                "nice": os.getpriority(os.PRIO_PROCESS, 0) if hasattr(os, "getpriority") else None,
                "pass_number": pass_number, "source_sha256": source_hashes(),
                "pythonhashseed_for_workers": "0", "seed": SEED, "sessions": SESSIONS,
                "calibration_target_ns": TARGET_NS, "clock": vars(time.get_clock_info("perf_counter")),
                "formal_spec": FORMAL_BASE, "sessions_observed": []}
    all_rows = []
    for s in range(SESSIONS):
        start = snapshot()
        command = [sys.executable, "-B", str(HERE / "benchmark.py"), "worker", str(out), str(s),
                   "--pass-number", str(pass_number)]
        proc = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE, check=True)
        all_rows.extend(json.loads(proc.stdout))
        metadata["sessions_observed"].append({"session": s, "start": start, "end": snapshot()})
        print(f"Session {s + 1}/{SESSIONS} complete", flush=True)
    write_csv(out / "observations.csv", all_rows)
    summary, sessions = summarize(cases, all_rows, counts, pass_number)
    save_json(out / "summary.json", summary)
    write_csv(out / "sessions.csv", sessions)
    save_json(out / "environment.json", metadata)


def audit(out, fixtures):
    metadata = json_file(out / "environment.json")
    require(metadata["source_sha256"] == source_hashes(), "Source or fixture hash differs")
    checks = check_all(fixtures)
    require(checks == json_file(out / "checks.json"), "Correctness replay differs")
    with (out / "observations.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    summary, sessions = summarize(timed_cases(fixtures), rows, json_file(out / "batches.json"),
                                  metadata["pass_number"])
    require(summary == json_file(out / "summary.json"), "Summary disagrees with raw times")
    with (out / "sessions.csv").open(newline="", encoding="utf-8") as stream:
        archived = list(csv.DictReader(stream))
    require(archived == [{k: str(v) for k, v in row.items()} for row in sessions], "Session means differ")
    print(f"{checks['four_method_cases']} four-method cases, {checks['distinct_inputs']} total edge sets, "
          f"{checks['literal_cases']} round controls, {len(rows)} timed batches verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="action", required=True)
    cli.add_parser("check", help="compare labelled edge sets and small-group controls")
    for action in ("run", "audit", "worker"):
        sub = cli.add_parser(action)
        sub.add_argument("out", type=Path)
        if action in ("run", "worker"):
            sub.add_argument("--pass-number", type=int, default=1, choices=(1, 2))
        if action == "worker":
            sub.add_argument("session", type=int)
    args = parser.parse_args()
    fixtures = json_file(HERE / "inputs.json")
    if args.action == "check":
        data = check_all(fixtures)
        print(f"{data['four_method_cases']} four-method cases, {data['distinct_inputs']} total edge sets "
              f"and {data['literal_cases']} literal-round controls verified")
    elif args.action == "run":
        run_study(args.out.resolve(), fixtures, args.pass_number)
    elif args.action == "audit":
        audit(args.out.resolve(), fixtures)
    else:
        print(json.dumps(run_worker(timed_cases(fixtures), json_file(args.out / "batches.json"),
                                    args.session, args.pass_number)))


if __name__ == "__main__":
    main()

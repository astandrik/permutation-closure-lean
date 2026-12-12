"""Verify the frozen protocol and rebuild the reader-facing tables from raw batches."""

import argparse
import csv
import io
import itertools
import json
import statistics
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import benchmark as bench
from design import BLOCK_SIZES, GRAPH_METHODS, SESSIONS, methods_for, timed_cases


ROOT = Path(__file__).resolve().parent
OLD = ROOT / "historical/two-method.zip"
OLD_SHA256 = "ddedd05e7e1c634a29d17572eb1b6a5ebe04a31f1028b1011b2e928b1b885712"


def csv_data(rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def check_order_balance(cases, raw):
    groups = {}
    for row in raw:
        key = row["case"], int(row["session"]), int(row["block"])
        groups.setdefault(key, {})[int(row["position"])] = row["method"]
    for spec in cases:
        methods = methods_for(spec)
        name = spec["name"]
        counts = Counter()
        for s in range(SESSIONS):
            orders = [tuple(row[i] for i in range(len(methods))) for (case, session, _), row in groups.items()
                      if case == name and session == s]
            counts.update(orders)
            for position in range(len(methods)):
                tally = Counter(order[position] for order in orders)
                bench.require(len(tally) == len(methods) and len(set(tally.values())) == 1, "Position imbalance")
        bench.require(set(counts) == set(itertools.permutations(methods)), "Missing method order")
        bench.require(len(set(counts.values())) == 1, "Order imbalance")


def historical_row():
    bench.require(bench.file_hash(OLD) == OLD_SHA256, "The original two-method archive has changed")
    prefix = "permutation-closure-benchmark/"
    with ZipFile(OLD) as archive:
        bench.require(archive.read(prefix + "inputs.json") == (ROOT / "inputs.json").read_bytes(),
                      "Different original input file")
        raw = archive.read(prefix + "primary/observations.csv").decode()
        records = [r for r in csv.DictReader(io.StringIO(raw)) if r["case"] == "symmetric8"]
    bench.require(len(records) == 32, "Unexpected historical sample size")
    ratios = []
    for s in range(8):
        means = {}
        for method in ("enum", "components"):
            batch = [r for r in records if int(r["session"]) == s and r["method"] == method]
            bench.require(len(batch) == 2, "Historical pair is incomplete")
            means[method] = statistics.mean(int(r["wall_ns"]) / int(r["calls"]) for r in batch)
        ratios.append(means["enum"] / means["components"])
    return {"series": "earlier_two_method", "numerator": "enum", "denominator": "components",
            "sessions": len(ratios), **bench.describe(ratios)}


def controlled_name(n, j):
    if n == 8 and j == 1:
        return "symmetric8"
    return f"blocks_{n}_j{j}"


def compare_runs(times):
    """Keep the original side-by-side CSV layout for the two AC runs."""
    later = {(r["case"], r["method"]): r for r in times if r["run"] == 2}
    for first in times:
        if first["run"] != 1:
            continue
        second = later[first["case"], first["method"]]
        result = {k: first[k] for k in ("case", "method", "n", "k")}
        result.update(group_order=first["enumerated_group_order"], edges=first["edge_count"])
        for index, row in enumerate((first, second), 1):
            for q in ("median", "q1", "q3"):
                result[f"ac{index}_wall_{q}_us"] = row[f"wall_{q}_us"]
        a, b = first["wall_median_us"], second["wall_median_us"]
        result["ac2_minus_ac1_us"] = b - a
        result["ac2_change_percent"] = 100 * (b / a - 1)
        yield result


def contrasts(run, times, clock):
    """Keep the difference of gaps paired inside a session."""
    for n in (8, *BLOCK_SIZES):
        gaps = []
        for j in (1, 2, 3):
            name = controlled_name(n, j)
            gaps.append([times[name, s, "union_find"][clock] - times[name, s, "components"][clock]
                         for s in range(SESSIONS)])
        changes = [high - low for low, high in zip(gaps[0], gaps[2])]
        dist = bench.describe(changes)
        yield {"run": run, "clock": clock, "n": n, "sessions": len(changes),
               "gap_j1_us": statistics.median(gaps[0]), "gap_j2_us": statistics.median(gaps[1]),
               "gap_j3_us": statistics.median(gaps[2]), "delta_us": dist["median"],
               "delta_q1_us": dist["q1"], "delta_q3_us": dist["q3"],
               "delta_min_us": dist["min"], "delta_max_us": dist["max"],
               "positive": sum(v > 0 for v in changes),
               "strict_order": sum(a < b < c for a, b, c in zip(*gaps))}


def exports():
    fixtures = bench.json_file(ROOT / "inputs.json")
    cases = timed_cases(fixtures)
    plan = bench.json_file(ROOT / "protocol.json")
    bench.require(plan["source_sha256"] == bench.source_hashes(), "Unfrozen measurement source")
    bench.require(plan["case_names"] == [case["name"] for case in cases], "Different fixture plan")
    all_times, all_changes, all_ratios = [], [], []
    for run in (1, 2):
        folder = ROOT / f"run{run}"
        bench.audit(folder, fixtures)
        meta = bench.json_file(folder / "environment.json")
        bench.require(meta["pass_number"] == run and len(meta["sessions_observed"]) == SESSIONS,
                      "Wrong pass or session count")
        raw = read_csv(folder / "observations.csv")
        bench.require(len(raw) == plan["timed_batches_per_run"], "Unexpected batch count")
        check_order_balance(cases, raw)
        checks = {r["case"]: r for r in bench.json_file(folder / "checks.json")["cases"]}
        summary = {r["case"]: r for r in bench.json_file(folder / "summary.json")}
        times = {(r["case"], int(r["session"]), r["method"]): {
            clock: float(r[clock + "_us"]) for clock in ("wall", "cpu")
        } for r in read_csv(folder / "sessions.csv")}
        for spec in cases:
            name = spec["name"]
            chk = checks[name]
            methods = methods_for(spec)
            wins = Counter(min(methods, key=lambda m: times[name, s, m]["wall"]) for s in range(SESSIONS))
            for method in methods:
                row = {"run": run, "case": name, "method": method, "n": spec["n"],
                       "k": chk["k"], "edge_count": chk["edge_count"], "orbits": len(spec["components"]),
                       "enumerated_group_order": chk["enumerated_group_order"],
                       "attempted_unions": chk["attempted_unions"], "successful_unions": chk["successful_unions"],
                       "redundant_unions": chk["redundant_unions"], "fastest_wall_sessions": wins[method]}
                for clock in ("wall", "cpu"):
                    for q, value in summary[name][method + "_" + clock + "_us"].items():
                        row[f"{clock}_{q}_us"] = value
                all_times.append(row)
        for clock in ("wall", "cpu"):
            all_changes.extend(contrasts(run, times, clock))
        for method in GRAPH_METHODS:
            all_ratios.append({"series": f"run{run}", "numerator": "enum", "denominator": method,
                               "sessions": SESSIONS, **summary["symmetric8"]["enum_over_" + method + "_wall"]})
    all_ratios.append(historical_row())
    return {"times.csv": csv_data(all_times), "ac-comparison.csv": csv_data(list(compare_runs(all_times))),
            "controlled-gaps.csv": csv_data(all_changes),
            "s8-ratios.csv": csv_data(all_ratios),
            "timed-inputs.json": (json.dumps(cases, separators=(",", ":")) + "\n").encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="regenerate derived tables and the expanded inputs")
    args = parser.parse_args()
    for filename, body in exports().items():
        path = ROOT / filename
        if args.write:
            path.write_bytes(body)
        else:
            bench.require(path.read_bytes() == body, f"Derived output differs: {filename}")
    print("Both runs, order balance, controlled gaps, expanded inputs and S8 historical row verified.")


if __name__ == "__main__":
    main()

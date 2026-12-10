"""Non-browser entry point: importable solver API + command-line runner.

Uses exactly the same engine and defaults as the Streamlit app (``src.cvrp.solver``).

    python solver.py instance.vrp                  # Default Benchmark Mode (30 s, seed 42)
    python solver.py instance.vrp --routes --json result.json

    from solver import parse_vrp, solve_benchmark
    res = solve_benchmark(parse_vrp(open("instance.vrp", "rb").read()))
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace

from src.cvrp.construction import CONSTRUCTORS
from src.cvrp.parser import Instance, VRPParseError, parse_vrp  # noqa: F401  (re-export)
from src.cvrp.scenarios import scenario_instance
from src.cvrp.solver import DEFAULTS, HARD_TIME_LIMIT_S, SolverParams, solve, solve_benchmark  # noqa: F401

__all__ = ["parse_vrp", "solve", "solve_benchmark", "DEFAULTS", "SolverParams", "HARD_TIME_LIMIT_S"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Solve a CVRP .vrp file. Without options this is the Default Benchmark "
                    "Mode (original capacity, unlimited fleet, 30 s, seed 42) used by the app.")
    ap.add_argument("vrp_file", help="path to a TSPLIB/CVRPLIB .vrp file (EUC_2D)")
    ap.add_argument("--time-limit", type=float, default=DEFAULTS.time_limit_s, help="seconds (capped at 30)")
    ap.add_argument("--seed", type=int, default=DEFAULTS.seed)
    ap.add_argument("--capacity", type=int, default=None, help="scenario: override capacity")
    ap.add_argument("--max-vehicles", type=int, default=None, help="scenario: fleet cap")
    ap.add_argument("--max-route-distance", type=int, default=None, help="scenario: route length limit")
    ap.add_argument("--construction", choices=CONSTRUCTORS, default=DEFAULTS.construction)
    ap.add_argument("--max-iterations", type=int, default=None,
                    help="stop after N kicks (machine-independent reproducibility)")
    ap.add_argument("--max-no-improve", type=int, default=None, help="stop after N kicks without improvement")
    ap.add_argument("--json", metavar="OUT", help="write the full result to this JSON file")
    ap.add_argument("--routes", action="store_true", help="print every route")
    a = ap.parse_args(argv)

    with open(a.vrp_file, "rb") as fh:
        raw = fh.read()
    try:
        inst = parse_vrp(raw, fallback_name=a.vrp_file)
        if a.capacity is not None:
            inst = scenario_instance(inst, capacity=a.capacity)
    except VRPParseError as e:
        print(f"Invalid input: {e}", file=sys.stderr)
        return 2
    params = DEFAULTS if a.construction == DEFAULTS.construction else replace(DEFAULTS, construction=a.construction)
    is_bench = (a.time_limit == DEFAULTS.time_limit_s and a.seed == DEFAULTS.seed and a.capacity is None
                and a.max_vehicles is None and a.max_route_distance is None and a.max_iterations is None
                and a.max_no_improve is None and params is DEFAULTS)
    res = solve(inst, time_limit=a.time_limit, seed=a.seed, max_vehicles=a.max_vehicles,
                max_route_distance=a.max_route_distance, max_iterations=a.max_iterations,
                max_no_improve=a.max_no_improve, params=params)
    v = res["validation"]
    print(f"Mode                : {'DEFAULT BENCHMARK' if is_bench else 'SCENARIO / custom'}")
    print(f"Instance            : {inst.name}  ({inst.n_customers} customers, capacity {inst.capacity})")
    print(f"Feasible (validator): {res['feasible']}")
    for e in v["errors"]:
        print(f"  ERROR: {e}")
    print(f"Total distance      : {res['total_distance']}")
    print(f"Vehicles used       : {res['vehicles_used']}")
    print(f"Elapsed (opt.)      : {res['elapsed_s']:.3f} s   (limit {res['settings']['time_limit_s']} s)")
    print(f"Time to best        : {res['time_to_best_s']} s")
    print(f"Kicks (iterations)  : {res['iterations']}   stop: {res['stop_reason']}")
    print(f"Construction        : {res['construction_method']} {res['construction_distance']} "
          f"({res['construction_vehicles']} routes) -> after local search {res['after_local_search_distance']}")
    if a.routes:
        for k, r in enumerate(res["routes"], 1):
            print(f"Route {k:>3} (load {v['route_loads'][k-1]}, dist {v['route_distances'][k-1]}): "
                  + " ".join(map(str, r)))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)
    return 0 if res["feasible"] else 1


if __name__ == "__main__":
    sys.exit(main())

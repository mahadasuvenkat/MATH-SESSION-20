"""Parser, validator and solver checks. Run: .venv/Scripts/python.exe tests/test_core.py"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from solver import solve  # noqa: E402  (root entry point = same engine as the app)
from src.cvrp.parser import VRPParseError, parse_vrp  # noqa: E402
from src.cvrp.scenarios import VehicleType, assign_vehicle_types, scenario_instance  # noqa: E402
from src.cvrp.validator import validate_solution  # noqa: E402
from tests.synthetic import make_vrp  # noqa: E402

GOOD = make_vrp()


def expect_error(text, fragment):
    try:
        parse_vrp(text)
    except VRPParseError as e:
        assert fragment.lower() in str(e).lower(), (fragment, str(e))
        return str(e)
    raise AssertionError(f"no error raised (expected '{fragment}')")


def test_parser_errors():
    msgs = [
        expect_error(b"", "empty"),
        expect_error(b"\x00\x01\x02binary", "binary"),
        expect_error("hello world", "unexpected content"),
        expect_error(GOOD.replace("EUC_2D", "GEO"), "only EUC_2D"),
        expect_error(GOOD.replace("CAPACITY : 200", "CAPACITY : 0"), "positive"),
        expect_error(GOOD.replace("CAPACITY : 200\n", ""), "CAPACITY is missing"),
        expect_error(GOOD.replace("DIMENSION : 121", "DIMENSION : 130"), "NODE_COORD_SECTION has"),
        expect_error(GOOD.replace(" -1\n", ""), "terminated by -1"),
        expect_error(GOOD.split("DEMAND_SECTION")[0] + "DEPOT_SECTION\n 1\n -1\nEOF\n", "DEMAND_SECTION is missing"),
        expect_error(GOOD.replace("CAPACITY : 200", "CAPACITY : 5"), "above vehicle capacity"),
        expect_error(GOOD.replace("TYPE : CVRP", "TYPE : TSP"), "only CVRP"),
        expect_error(GOOD.replace("DEPOT_SECTION\n 1\n", "DEPOT_SECTION\n 1\n 2\n"), "single-depot"),
        expect_error(GOOD.replace("\n5 ", "\n5 abc "), "not a number"),
    ]
    return msgs


def test_validator_catches_errors():
    inst = parse_vrp(GOOD)
    d = inst.depot_id
    cust = inst.node_ids[1:]
    # one customer per route: always feasible
    routes = [[d, c, d] for c in cust]
    ok = validate_solution(inst.node_ids, inst.coords, inst.demands, d, inst.capacity, routes)
    assert ok["feasible"], ok["errors"]
    # exact integer edge sum, recomputed by hand
    xy = dict(zip(inst.node_ids, inst.coords))
    manual = sum(2 * int(math.floor(math.hypot(xy[c][0] - xy[d][0], xy[c][1] - xy[d][1]) + 0.5)) for c in cust)
    assert ok["total_distance"] == manual
    bad = {
        "missing": routes[1:],
        "duplicate": routes + [[d, cust[0], d]],
        "overload": [[d] + cust + [d]],
        "no depot start": [[cust[0], d]] + routes[1:],
        "unknown id": routes + [[d, 999999, d]],
        "wrong distance": routes,
    }
    for name, r in bad.items():
        rep = validate_solution(inst.node_ids, inst.coords, inst.demands, d, inst.capacity, r,
                                reported_distance=manual + 1 if name == "wrong distance" else None)
        assert not rep["feasible"], name


def test_solver_and_reproducibility():
    inst = parse_vrp(GOOD)
    a = solve(inst, time_limit=30, seed=42, max_iterations=25000)
    b = solve(inst, time_limit=30, seed=42, max_iterations=25000)
    assert a["feasible"] and b["feasible"]
    assert a["routes"] == b["routes"] and a["total_distance"] == b["total_distance"]
    t = solve(inst, time_limit=2, seed=1)
    assert t["feasible"] and t["elapsed_s"] <= 2.0, t["elapsed_s"]
    # fleet cap at the capacity lower bound + 1
    k = inst.min_vehicles_lb + 1
    f = solve(inst, time_limit=3, seed=42, max_vehicles=k)
    assert f["status"] == "ok" and f["feasible"] and f["vehicles_used"] <= k
    # impossible fleet cap is reported, never labelled feasible
    g = solve(inst, time_limit=2, seed=42, max_vehicles=max(1, inst.min_vehicles_lb - 1))
    assert not g["feasible"]
    # scenario copy leaves the original untouched
    s = scenario_instance(inst, capacity=300, demand_scale_pct=110)
    assert inst.capacity == 200 and s.capacity == 300 and s.demands[1] == math.ceil(inst.demands[1] * 1.1 - 1e-9)
    return a, t, f, g


def test_scenario_features():
    inst = parse_vrp(GOOD)
    # route-distance limit respected and independently validated
    base = solve(inst, time_limit=2, seed=42)
    from src.cvrp.validator import euc2d
    round_trip = max(2 * euc2d(inst.coords[0], xy) for xy in inst.coords[1:])
    limit = max(round_trip, int(max(base["validation"]["route_distances"]) * 0.9))
    r = solve(inst, time_limit=3, seed=42, max_route_distance=limit)
    assert r["feasible"] and max(r["validation"]["route_distances"]) <= limit
    # validator flags a route-limit violation
    bad = validate_solution(inst.node_ids, inst.coords, inst.demands, inst.depot_id, inst.capacity,
                            base["routes"], max_route_distance=1)
    assert not bad["feasible"]
    # excluded customers: removed from the scenario, not visited
    excl = inst.node_ids[1:6]
    s = scenario_instance(inst, excluded_ids=excl)
    rs = solve(s, time_limit=2, seed=42)
    visited = {c for route in rs["routes"] for c in route[1:-1]}
    assert rs["feasible"] and not (visited & set(excl)) and len(visited) == inst.n_customers - 5
    # vehicle-type assignment: cheapest type that fits, failure reported
    types = [VehicleType("S", 50, None, 10, 1.0), VehicleType("L", 200, 1, 30, 1.0)]
    a = assign_vehicle_types([40, 150, 120], [100, 100, 100], types)
    assert not a["ok"] and a["assignment"][0] == "S" and a["unassigned_routes"] == [3]
    # per-route type capacity check in the validator
    caps = [1] * len(base["routes"])
    assert not validate_solution(inst.node_ids, inst.coords, inst.demands, inst.depot_id, inst.capacity,
                                 base["routes"], route_capacities=caps)["feasible"]
    return limit, r


if __name__ == "__main__":
    msgs = test_parser_errors()
    print(f"parser: {len(msgs)} malformed inputs rejected with messages, e.g.:")
    for m in msgs[:4]:
        print("   -", m)
    test_validator_catches_errors()
    print("validator: feasible plan accepted; 6 corrupted plans rejected")
    a, t, f, g = test_solver_and_reproducibility()
    print(f"solver: reproducible (iteration-bounded) distance {a['total_distance']}; 2 s run elapsed "
          f"{t['elapsed_s']} s; fleet cap {f['vehicles_used']} veh feasible; impossible cap -> feasible={g['feasible']}")
    limit, r = test_scenario_features()
    print(f"scenarios: route limit {limit} respected (max route {max(r['validation']['route_distances'])}); "
          "excluded customers not visited; vehicle-type assignment and per-type capacity checks work")
    print("ALL CORE TESTS PASSED")

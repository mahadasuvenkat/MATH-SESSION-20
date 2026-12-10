"""Independent post-run CVRP solution validator.

Deliberately shares no code with the solver: distances are recomputed from the parsed
coordinates with ``math`` (TSPLIB EUC_2D: ``floor(sqrt(dx^2 + dy^2) + 0.5)`` per edge),
and every check is made against the parsed input data only.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Dict, List, Optional, Sequence


def euc2d(a, b) -> int:
    return int(math.floor(math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) + 0.5))


def validate_solution(node_ids: Sequence[int], coords: Sequence, demands: Sequence[int],
                      depot_id: int, capacity: int, routes: Sequence[Sequence[int]],
                      reported_distance: Optional[int] = None,
                      max_vehicles: Optional[int] = None,
                      max_route_distance: Optional[int] = None,
                      route_capacities: Optional[Sequence[int]] = None,
                      required_customers: Optional[Sequence[int]] = None) -> Dict:
    """Validate ``routes`` (lists of node IDs, each starting and ending at the depot).

    Returns a dict with ``feasible`` (True only if every check passes), ``errors``,
    ``warnings``, the recomputed ``total_distance`` and per-route ``route_distances`` /
    ``route_loads``. Optional scenario checks: ``max_route_distance`` (per route),
    ``route_capacities`` (capacity of the vehicle type assigned to each route) and
    ``required_customers`` (defaults to every non-depot node of the input).
    """
    errors: List[str] = []
    warnings: List[str] = []
    xy = {nid: tuple(map(float, c)) for nid, c in zip(node_ids, coords)}
    dem = {nid: int(d) for nid, d in zip(node_ids, demands)}
    if depot_id not in xy:
        errors.append(f"Depot id {depot_id} is not a node of the instance.")
        return _result(False, errors, warnings, None, [], [], 0)
    customers = [nid for nid in node_ids if nid != depot_id] if required_customers is None \
        else list(required_customers)

    visits: Counter = Counter()
    route_distances: List[int] = []
    route_loads: List[int] = []
    used = 0
    for k, route in enumerate(routes, start=1):
        r = list(route)
        if len(r) < 2 or r[0] != depot_id or r[-1] != depot_id:
            errors.append(f"Route {k} does not start and end at depot {depot_id}.")
        inner = r[1:-1] if len(r) >= 2 else r
        if any(n == depot_id for n in inner):
            errors.append(f"Route {k} passes through the depot mid-route.")
        unknown = [n for n in r if n not in xy]
        if unknown:
            errors.append(f"Route {k} contains unknown node ID(s) {unknown[:5]}.")
            route_distances.append(0)
            route_loads.append(0)
            continue
        cust = [n for n in inner if n != depot_id]
        if not cust:
            warnings.append(f"Route {k} is empty (no customers) and is not counted as a vehicle.")
        else:
            used += 1
        visits.update(cust)
        load = sum(dem[n] for n in cust)
        dist = sum(euc2d(xy[a], xy[b]) for a, b in zip(r, r[1:]))
        route_loads.append(load)
        route_distances.append(dist)
        if load > capacity:
            errors.append(f"Route {k} load {load} exceeds capacity {capacity}.")
        if route_capacities is not None and k - 1 < len(route_capacities) \
                and load > route_capacities[k - 1]:
            errors.append(f"Route {k} load {load} exceeds its vehicle type capacity {route_capacities[k - 1]}.")
        if max_route_distance is not None and dist > max_route_distance:
            errors.append(f"Route {k} distance {dist} exceeds the route limit {max_route_distance}.")

    cset = set(customers)
    extra = [c for c in visits if c not in cset]
    if extra:
        errors.append(f"{len(extra)} visited node(s) are not required customers, e.g. {extra[:5]}.")
    missing = [c for c in customers if visits[c] == 0]
    repeated = [c for c in customers if visits[c] > 1]
    if missing:
        errors.append(f"{len(missing)} customer(s) not visited, e.g. {missing[:5]}.")
    if repeated:
        errors.append(f"{len(repeated)} customer(s) visited more than once, e.g. {repeated[:5]}.")
    total = sum(route_distances)
    if reported_distance is not None and int(reported_distance) != total:
        errors.append(f"Reported distance {reported_distance} differs from recomputed {total}.")
    if max_vehicles is not None and used > max_vehicles:
        errors.append(f"{used} vehicles used but the fleet cap is {max_vehicles}.")
    return _result(not errors, errors, warnings, total, route_distances, route_loads, used)


def _result(ok, errors, warnings, total, rd, rl, used):
    return {"feasible": bool(ok), "errors": errors, "warnings": warnings,
            "total_distance": total, "route_distances": rd, "route_loads": rl,
            "vehicles_used": used}

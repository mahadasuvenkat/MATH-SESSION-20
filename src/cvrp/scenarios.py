"""What-if scenario engine: hypothetical instance copies, operating costs, vehicle types.

Scenario results are always hypothetical and are kept separate from the Default Benchmark.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional

from .parser import Instance, VRPParseError


@dataclass(frozen=True)
class VehicleType:
    name: str
    capacity: int
    available: Optional[int]   # None = unlimited
    fixed_cost: float          # per dispatched vehicle
    cost_per_distance: float   # per distance unit


def scenario_instance(inst: Instance, capacity: Optional[int] = None,
                      demand_scale_pct: float = 100.0,
                      excluded_ids: Iterable[int] = ()) -> Instance:
    """Hypothetical copy of ``inst`` with a new capacity, scaled demands (rounded up) and/or
    some customers removed (e.g. served by a partner). The benchmark never uses this."""
    cap = inst.capacity if capacity is None else int(capacity)
    if cap <= 0:
        raise VRPParseError("Scenario capacity must be positive.")
    excluded = set(int(x) for x in excluded_ids)
    if inst.depot_id in excluded:
        raise VRPParseError("The depot cannot be excluded.")
    unknown = excluded - set(inst.node_ids)
    if unknown:
        raise VRPParseError(f"Unknown customer ID(s) to exclude: {sorted(unknown)[:5]}.")
    keep = [i for i, nid in enumerate(inst.node_ids) if i == 0 or nid not in excluded]
    if len(keep) < 2:
        raise VRPParseError("At least one customer must remain in the scenario.")
    f = demand_scale_pct / 100.0
    dem = [0] + [int(math.ceil(inst.demands[i] * f - 1e-9)) for i in keep[1:]]
    worst = max(dem[1:])
    if worst > cap:
        raise VRPParseError(
            f"In this scenario the largest customer demand ({worst}) exceeds the vehicle "
            f"capacity ({cap}); without split deliveries no feasible plan exists.")
    return replace(inst, capacity=cap, demands=dem,
                   node_ids=[inst.node_ids[i] for i in keep],
                   coords=[inst.coords[i] for i in keep],
                   warnings=list(inst.warnings))


def operating_cost(route_distances: List[int], fixed_cost: float, cost_per_distance: float) -> float:
    """Homogeneous fleet: fixed cost per dispatched vehicle + variable cost per distance unit."""
    return fixed_cost * len(route_distances) + cost_per_distance * sum(route_distances)


def assign_vehicle_types(route_loads: List[int], route_distances: List[int],
                         types: List[VehicleType]) -> Dict:
    """Assign one vehicle type to each route (largest loads first), choosing the cheapest
    available type that can carry the load. Greedy heuristic; reports failure honestly."""
    remaining = {t.name: t.available for t in types}
    assignment: List[Optional[str]] = [None] * len(route_loads)
    capacities: List[int] = [0] * len(route_loads)
    costs: List[float] = [0.0] * len(route_loads)
    unassigned = []
    for k in sorted(range(len(route_loads)), key=lambda i: (-route_loads[i], i)):
        options = [t for t in types if t.capacity >= route_loads[k]
                   and (remaining[t.name] is None or remaining[t.name] > 0)]
        if not options:
            unassigned.append(k + 1)
            continue
        t = min(options, key=lambda t: (t.fixed_cost + t.cost_per_distance * route_distances[k],
                                        t.capacity, t.name))
        assignment[k] = t.name
        capacities[k] = t.capacity
        costs[k] = t.fixed_cost + t.cost_per_distance * route_distances[k]
        if remaining[t.name] is not None:
            remaining[t.name] -= 1
    counts = {t.name: sum(1 for a in assignment if a == t.name) for t in types}
    return {"ok": not unassigned, "assignment": assignment, "capacities": capacities,
            "route_costs": costs, "total_cost": sum(costs), "unassigned_routes": unassigned,
            "counts": counts}

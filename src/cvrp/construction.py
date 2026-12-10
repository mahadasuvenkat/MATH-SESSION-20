"""Stage 1 — construction heuristics (own implementations).

All constructors work on internal indices (depot = 0, customers 1..n-1), respect vehicle
capacity and, when given, a maximum route distance ``max_dist``.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np

from .distance import route_cost


def savings_list(Dn: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Positive Clarke-Wright savings s_ij = d0i + d0j - dij (i < j), sorted descending."""
    n = Dn.shape[0]
    d0 = Dn[0]
    iu, ju = np.triu_indices(n, k=1)
    keep = iu >= 1
    iu, ju = iu[keep], ju[keep]
    sav = d0[iu] + d0[ju] - Dn[iu, ju]
    pos = sav > 0
    iu, ju, sav = iu[pos], ju[pos], sav[pos]
    order = np.lexsort((ju, iu, -sav))  # deterministic tie-breaking
    return iu[order], ju[order], sav[order]


def clarke_wright(Dn: np.ndarray, dem: List[int], cap: int, max_dist: Optional[int] = None,
                  log: Optional[list] = None) -> List[List[int]]:
    """Parallel savings. If ``log`` is a list, every accepted merge is appended to it as
    (i, j, saving, merged_load, merged_distance) for the transparency view."""
    n = len(dem)
    if n == 2:
        return [[1]]
    d0 = Dn[0].tolist()
    iu, ju, sav = savings_list(Dn)
    route_of = list(range(n))
    routes: Dict[int, List[int]] = {c: [c] for c in range(1, n)}
    load = {c: dem[c] for c in range(1, n)}
    cost = {c: 2 * d0[c] for c in range(1, n)}
    for i, j, s in zip(iu.tolist(), ju.tolist(), sav.tolist()):
        ri, rj = route_of[i], route_of[j]
        if ri == rj or load[ri] + load[rj] > cap:
            continue
        new_cost = cost[ri] + cost[rj] - s
        if max_dist is not None and new_cost > max_dist:
            continue
        A, B = routes[ri], routes[rj]
        if A[-1] == i and B[0] == j:
            new = A + B
        elif A[0] == i and B[-1] == j:
            new = B + A
        elif A[-1] == i and B[-1] == j:
            new = A + B[::-1]
        elif A[0] == i and B[0] == j:
            new = A[::-1] + B
        else:
            continue
        routes[ri] = new
        load[ri] += load[rj]
        cost[ri] = new_cost
        del routes[rj], load[rj], cost[rj]
        for c in B:
            route_of[c] = ri
        if log is not None:
            log.append((i, j, s, load[ri], new_cost))
    return list(routes.values())


def nearest_neighbour(D, dem: List[int], cap: int, max_dist: Optional[int] = None) -> List[List[int]]:
    """Open a route at the depot, repeatedly visit the nearest feasible unvisited customer."""
    n = len(dem)
    left = set(range(1, n))
    routes = []
    while left:
        r, load, cur, length = [], 0, 0, 0
        while True:
            best, bd = None, None
            for c in left:
                if load + dem[c] > cap:
                    continue
                if max_dist is not None and length + D[cur][c] + D[c][0] > max_dist:
                    continue
                if bd is None or D[cur][c] < bd or (D[cur][c] == bd and c < best):
                    best, bd = c, D[cur][c]
            if best is None:
                break
            r.append(best)
            left.discard(best)
            load += dem[best]
            length += bd
            cur = best
        if not r:  # cannot happen for validated inputs; avoid an endless loop
            raise ValueError("A customer cannot be served by any single vehicle.")
        routes.append(r)
    return routes


def sweep(coords, D, dem: List[int], cap: int, max_dist: Optional[int] = None) -> List[List[int]]:
    """Sort customers by polar angle around the depot and cut routes when full."""
    x0, y0 = coords[0]
    order = sorted(range(1, len(dem)),
                   key=lambda c: (math.atan2(coords[c][1] - y0, coords[c][0] - x0), c))
    routes, r, load = [], [], 0
    for c in order:
        ok = load + dem[c] <= cap
        if ok and max_dist is not None and r:
            ok = route_cost(r + [c], D) <= max_dist
        if not ok and r:
            routes.append(r)
            r, load = [], 0
        r.append(c)
        load += dem[c]
    if r:
        routes.append(r)
    return routes


def _best_insertion(c, routes, loads, D, dem, cap, max_dist=None):
    best = None
    for ri, r in enumerate(routes):
        if loads[ri] + dem[c] > cap:
            continue
        rc = route_cost(r, D) if max_dist is not None else 0
        prev = 0
        for p, nxt in enumerate(r + [0]):
            delta = D[prev][c] + D[c][nxt] - D[prev][nxt]
            if (max_dist is None or rc + delta <= max_dist) and (best is None or delta < best[0]):
                best = (delta, ri, p)
            prev = nxt
    return best


def reduce_fleet(routes, D, dem, cap, max_vehicles, max_dist=None) -> Optional[List[List[int]]]:
    """Try to bring the number of routes down to ``max_vehicles`` (feasibly).

    Route elimination (smallest load first, roll back on failure), then a first-fit-decreasing
    packing fallback. Returns ``None`` if neither succeeds (not a proof of infeasibility).
    """
    routes = [list(r) for r in routes if r]
    loads = [sum(dem[c] for c in r) for r in routes]
    while len(routes) > max_vehicles:
        k = min(range(len(routes)), key=lambda i: (loads[i], len(routes[i])))
        trial = [list(r) for i, r in enumerate(routes) if i != k]
        tloads = [l for i, l in enumerate(loads) if i != k]
        ok = True
        for c in sorted(routes[k], key=lambda x: -dem[x]):
            b = _best_insertion(c, trial, tloads, D, dem, cap, max_dist)
            if b is None:
                ok = False
                break
            _, ri, p = b
            trial[ri].insert(p, c)
            tloads[ri] += dem[c]
        if not ok:
            break
        routes, loads = trial, tloads
    if len(routes) <= max_vehicles:
        return routes
    bins: List[List[int]] = []
    bl: List[int] = []
    for c in sorted(range(1, len(dem)), key=lambda x: -dem[x]):
        for b in range(len(bins)):
            if bl[b] + dem[c] <= cap:
                bins[b].append(c)
                bl[b] += dem[c]
                break
        else:
            bins.append([c])
            bl.append(dem[c])
    if len(bins) > max_vehicles:
        return None
    out = []
    for b in bins:
        left, cur, seq = set(b), 0, []
        while left:
            cur = min(left, key=lambda x: (D[cur][x], x))
            seq.append(cur)
            left.remove(cur)
        out.append(seq)
    if max_dist is not None and any(route_cost(r, D) > max_dist for r in out):
        return None
    return out


CONSTRUCTORS = ("clarke_wright", "nearest_neighbour", "sweep")


def construct(method: str, Dn, D, coords, dem, cap, max_dist=None) -> List[List[int]]:
    if method == "clarke_wright":
        return clarke_wright(Dn, dem, cap, max_dist)
    if method == "nearest_neighbour":
        return nearest_neighbour(D, dem, cap, max_dist)
    if method == "sweep":
        return sweep(coords, D, dem, cap, max_dist)
    raise ValueError(f"Unknown construction method '{method}'.")

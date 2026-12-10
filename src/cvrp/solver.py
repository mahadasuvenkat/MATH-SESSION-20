"""CVRP metaheuristic engine (own implementation) — four stages inside one monotonic budget.

Stage 1  Construct : Clarke-Wright savings (default) / Nearest Neighbour / Sweep.
Stage 2  Improve   : granular local search (2-opt, Or-opt, relocate 1-0, swap 1-1, 2-opt*).
Stage 3  Escape    : iterated "kicks" — ruin-and-recreate (remove strings of neighbouring
                     customers from adjacent routes, or occasionally dissolve a whole route,
                     then greedy reinsertion with blinks) accepted by simulated annealing
                     (controlled threshold), with periodic Stage-2 polishing of the best plan.
Stage 4  Stop      : time budget (<= 30 s, monotonic clock, started before the distance
                     matrix), optional iteration cap, optional cap on non-improving kicks.

Every intermediate plan respects capacity (and the fleet cap / route-distance limit when
set), so the incumbent is always feasible. No external solver or routing library is used.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import asdict, dataclass
from typing import Callable, Dict, List, Optional

from .construction import construct, reduce_fleet
from .distance import distance_matrix, neighbour_lists, route_cost
from .local_search import local_search
from .parser import Instance
from .validator import validate_solution

HARD_TIME_LIMIT_S = 30.0     # absolute maximum per optimisation run (requirement)
SAFETY_MARGIN_S = 0.10       # stop the search slightly early so the run ends within the limit


@dataclass(frozen=True)
class SolverParams:
    """Algorithm settings. ``DEFAULTS`` is identical for every instance (benchmark mode)."""
    time_limit_s: float = 30.0
    seed: int = 42
    construction: str = "clarke_wright"
    granular_k: int = 30          # neighbour-list size for the local search
    insert_k: int = 40            # neighbours defining candidate routes for reinsertion
    avg_removed: float = 10.0     # average number of customers removed per kick
    max_string_len: int = 10      # maximum string length removed from one route
    split_rate: float = 0.5       # probability of a "split string" removal
    dissolve_rate: float = 0.05   # probability that a kick dissolves a whole (small) route
    blink_rate: float = 0.01      # probability of skipping an insertion position
    temp_start: float = 1.0       # start temperature as a fraction of the mean edge length
    temp_end: float = 0.01        # final temperature as a fraction of the mean edge length
    ls_interval_s: float = 1.0    # minimum seconds between local-search polishes of the best
    ls_interval_iters: int = 10000  # same, in iterations, when a run is iteration-bounded


DEFAULTS = SolverParams()


def solve(instance: Instance, time_limit: float = DEFAULTS.time_limit_s,
          seed: int = DEFAULTS.seed, max_vehicles: Optional[int] = None,
          max_route_distance: Optional[int] = None,
          max_iterations: Optional[int] = None, max_no_improve: Optional[int] = None,
          params: SolverParams = DEFAULTS,
          progress: Optional[Callable[[float, int], None]] = None) -> Dict:
    """Solve a CVRP instance from scratch (no cached state, no warm start).

    ``instance.capacity`` / ``instance.demands`` are used as given (scenarios pass a modified
    copy). Returns routes as node IDs (depot at both ends), the validated distance, timing
    (``elapsed_s``, ``time_to_best_s``), the convergence history and the validation report.
    """
    t0 = time.monotonic()
    limit = max(0.5, min(float(time_limit), HARD_TIME_LIMIT_S))
    deadline = t0 + limit - SAFETY_MARGIN_S
    rng = random.Random(seed)
    mono = time.monotonic
    L = None if max_route_distance is None else int(max_route_distance)

    dem = list(instance.demands)
    cap = int(instance.capacity)
    n = len(dem)
    Dn = distance_matrix(instance.coords)
    D = Dn.tolist()
    nbr_all = neighbour_lists(Dn)
    nbr_ls = [row[:params.granular_k] for row in nbr_all]
    nbr_ins = [row[:params.insert_k] for row in nbr_all]
    t_pre = mono() - t0

    meta = {"t_pre": t_pre, "construction_cost": None, "construction_routes": None,
            "construction_s": None, "after_ls_cost": None, "convergence": [],
            "iterations": 0, "accepted": 0, "kicks_since_best": 0, "stop_reason": None}
    common = dict(time_limit=time_limit, seed=seed, max_vehicles=max_vehicles,
                  max_route_distance=L, max_iterations=max_iterations,
                  max_no_improve=max_no_improve, params=params)

    if L is not None and any(2 * D[0][c] > L for c in range(1, n)):
        meta["stop_reason"] = "a customer's round trip exceeds the route-distance limit"
        return _package(instance, None, None, "no_feasible_found", mono() - t0, None, meta, common)

    # ---------------- Stage 1: construct ----------------
    status = "ok"
    routes = construct(params.construction, Dn, D, instance.coords, dem, cap, L)
    meta["construction_cost"] = sum(route_cost(r, D) for r in routes)
    meta["construction_routes"] = len(routes)
    if max_vehicles is not None and len(routes) > max_vehicles:
        routes = reduce_fleet(routes, D, dem, cap, max_vehicles, L)
        if routes is None:
            status = "no_feasible_found"
    if status == "ok" and sorted(c for r in routes for c in r) != list(range(1, n)):
        status = "no_feasible_found"  # defensive coverage guard; should never trigger
    meta["construction_s"] = mono() - t0

    # ---------------- Stage 2: improve ----------------
    if status == "ok":
        routes = local_search(routes, D, dem, cap, nbr_ls, deadline, None, L)
        if max_vehicles is not None and len(routes) > max_vehicles:
            status = "no_feasible_found"
    if status != "ok":
        meta["stop_reason"] = "no feasible starting plan under the scenario limits"
        return _package(instance, None, None, status, mono() - t0, None, meta, common)

    cur = routes
    cur_cost = sum(route_cost(r, D) for r in cur)
    meta["after_ls_cost"] = cur_cost
    best, best_cost = list(cur), cur_cost
    t_best = mono() - t0
    conv = meta["convergence"]
    conv.append((round(t_best, 3), best_cost, 0))
    cur_rc = [route_cost(r, D) for r in cur]
    route_of = [0] * n
    for ri, r in enumerate(cur):
        for c in r:
            route_of[c] = ri

    mean_edge = cur_cost / (n - 1 + len(cur))
    T0 = params.temp_start * mean_edge
    Tf = params.temp_end * mean_edge
    t_search0 = mono()
    span = max(1e-9, deadline - t_search0)
    last_ls, last_ls_iter = mono(), 0
    best_dirty = False
    log_keep = math.log(1.0 - params.blink_rate) if params.blink_rate > 0 else None
    c_bar = params.avg_removed
    d0 = D[0]
    last_progress = 0.0
    iterations = accepted = since_best = 0
    stop_reason = "time limit reached"

    # ---------------- Stage 3: escape (kicks) until Stage 4 stops ----------------
    while True:
        now = mono()
        if now >= deadline:
            break
        if max_iterations is not None and iterations >= max_iterations:
            stop_reason = "iteration cap reached"
            break
        if max_no_improve is not None and since_best >= max_no_improve:
            stop_reason = f"{max_no_improve} kicks without improvement"
            break
        iterations += 1
        since_best += 1
        frac = (iterations / max_iterations) if max_iterations else (now - t_search0) / span
        T = T0 * (Tf / T0) ** min(1.0, frac)

        # ruin
        new_routes: Dict[int, List[int]] = {}
        removed: List[int] = []
        if params.dissolve_rate > 0 and rng.random() < params.dissolve_rate and len(cur) > 1:
            # dissolve one of the three lightest routes
            light = sorted(range(len(cur)), key=lambda i: (len(cur[i]), i))[:3]
            ri = light[rng.randrange(len(light))]
            removed = list(cur[ri])
            new_routes[ri] = []
        else:
            nonempty = sum(1 for r in cur if r)
            ls_max = min(float(params.max_string_len), (n - 1) / max(1, nonempty))
            ks_max = 4.0 * c_bar / (1.0 + ls_max) - 1.0
            k_s = int(rng.uniform(1.0, ks_max + 1.0))
            seed_c = rng.randrange(1, n)
            for c in [seed_c] + nbr_all[seed_c]:
                if len(new_routes) >= k_s:
                    break
                ri = route_of[c]
                if ri in new_routes:
                    continue
                t = cur[ri]
                tl = len(t)
                Ls = int(rng.uniform(1.0, min(tl, ls_max) + 1.0))
                pc = t.index(c)
                if rng.random() < params.split_rate and Ls < tl:
                    m = 1
                    while Ls + m < tl and rng.random() < 0.5:
                        m += 1
                    seglen = Ls + m
                    start = rng.randint(max(0, pc - seglen + 1), min(pc, tl - seglen))
                    off = rng.randint(0, Ls)
                    seg = t[start:start + seglen]
                    gone = seg[:off] + seg[off + m:]
                    new_routes[ri] = t[:start] + seg[off:off + m] + t[start + seglen:]
                else:
                    start = rng.randint(max(0, pc - Ls + 1), min(pc, tl - Ls))
                    gone = t[start:start + Ls]
                    new_routes[ri] = t[:start] + t[start + Ls:]
                removed.extend(gone)

        # recreate
        work = list(cur)
        load_known: Dict[int, int] = {}
        cost_known: Dict[int, int] = {}
        for ri, r in new_routes.items():
            work[ri] = r
        rof = route_of[:]
        for c in removed:
            rof[c] = -1
        owned = set(new_routes)
        nonempty_w = sum(1 for r in work if r)

        def load_of(ri):
            v = load_known.get(ri)
            if v is None:
                v = sum(dem[x] for x in work[ri])
                load_known[ri] = v
            return v

        def cost_of(ri):
            v = cost_known.get(ri)
            if v is None:
                v = route_cost(work[ri], D) if (ri in owned or ri >= len(cur_rc)) else cur_rc[ri]
                cost_known[ri] = v
            return v

        w = rng.random() * 11.0
        if w < 4.0:
            rng.shuffle(removed)
        elif w < 8.0:
            removed.sort(key=lambda x: -dem[x])
        elif w < 10.0:
            removed.sort(key=lambda x: -d0[x])
        else:
            removed.sort(key=lambda x: d0[x])

        skip = int(math.log(1.0 - rng.random()) / log_keep) if log_keep else 1 << 30
        failed = False
        for c in removed:
            dc = dem[c]
            Dc = D[c]
            cand = {rof[v] for v in nbr_ins[c]}
            cand.discard(-1)
            best_d, best_r, best_p = None, -1, -1
            for attempt in (0, 1):
                pool = cand if attempt == 0 else range(len(work))
                for ri in pool:
                    if load_of(ri) + dc > cap:
                        continue
                    room = None if L is None else L - cost_of(ri)
                    r = work[ri]
                    prev = 0
                    p = 0
                    for nxt in r:
                        if skip:
                            skip -= 1
                            d = Dc[prev] + Dc[nxt] - D[prev][nxt]
                            if (best_d is None or d < best_d) and (room is None or d <= room):
                                best_d, best_r, best_p = d, ri, p
                        else:
                            skip = int(math.log(1.0 - rng.random()) / log_keep) if log_keep else 1 << 30
                        prev = nxt
                        p += 1
                    d = Dc[prev] + Dc[0] - D[prev][0]
                    if (best_d is None or d < best_d) and (room is None or d <= room):
                        best_d, best_r, best_p = d, ri, p
                if best_d is not None:
                    break
            if best_d is None:
                if max_vehicles is not None and nonempty_w >= max_vehicles:
                    failed = True
                    break
                work.append([c])
                k = len(work) - 1
                load_known[k] = dc
                cost_known[k] = 2 * d0[c]
                owned.add(k)
                rof[c] = k
                nonempty_w += 1
                continue
            if best_r not in owned:
                cost_of(best_r)
                work[best_r] = list(work[best_r])
                owned.add(best_r)
            elif best_r not in cost_known:
                cost_of(best_r)
            if not work[best_r]:
                nonempty_w += 1
            work[best_r].insert(best_p, c)
            load_known[best_r] = load_of(best_r) + dc
            cost_known[best_r] = cost_known[best_r] + best_d
            rof[c] = best_r
        if failed:
            continue

        # acceptance (simulated annealing threshold)
        new_rc = {ri: route_cost(work[ri], D) for ri in owned}
        delta = sum(cst - (cur_rc[ri] if ri < len(cur_rc) else 0) for ri, cst in new_rc.items())
        cand_cost = cur_cost + delta
        if cand_cost < cur_cost - T * math.log(1.0 - rng.random()) or delta < 0:
            accepted += 1
            rc = cur_rc + [0] * (len(work) - len(cur_rc))
            for ri, cst in new_rc.items():
                rc[ri] = cst
            if any(not r for r in work):
                keep_idx = [i for i, r in enumerate(work) if r]
                work = [work[i] for i in keep_idx]
                rc = [rc[i] for i in keep_idx]
                for ri, r in enumerate(work):
                    for c in r:
                        route_of[c] = ri
            else:
                for ri in owned:
                    for c in work[ri]:
                        route_of[c] = ri
            cur, cur_rc, cur_cost = work, rc, cand_cost
            if cur_cost < best_cost:
                best, best_cost = list(cur), cur_cost
                t_best = mono() - t0
                conv.append((round(t_best, 3), best_cost, iterations))
                best_dirty = True
                since_best = 0

        # periodic Stage-2 polish of the best plan
        if max_iterations:  # deterministic trigger for exact reproducibility
            ls_due = iterations - last_ls_iter >= params.ls_interval_iters
        else:
            ls_due = mono() - last_ls >= params.ls_interval_s
        if best_dirty and ls_due and mono() < deadline:
            last_ls_iter = iterations
            polished = local_search(best, D, dem, cap, nbr_ls, deadline, rng, L)
            last_ls = mono()
            best_dirty = False
            pc_cost = sum(route_cost(r, D) for r in polished)
            if pc_cost < best_cost and (max_vehicles is None or len(polished) <= max_vehicles):
                best, best_cost = polished, pc_cost
                t_best = mono() - t0
                conv.append((round(t_best, 3), best_cost, iterations))
                since_best = 0
                cur, cur_cost = list(best), best_cost
                cur_rc = [route_cost(r, D) for r in cur]
                for ri, r in enumerate(cur):
                    for c in r:
                        route_of[c] = ri

        if progress is not None and now - last_progress > 0.25:
            last_progress = now
            progress(min(1.0, (now - t0) / limit), best_cost)

    elapsed = mono() - t0
    meta.update(iterations=iterations, accepted=accepted, stop_reason=stop_reason)
    return _package(instance, best, best_cost, status, elapsed, t_best, meta, common)


def _package(inst, best, best_cost, status, elapsed, t_best, meta, common) -> Dict:
    ids = inst.node_ids
    routes_ids = [] if best is None else [[ids[0]] + [ids[c] for c in r] + [ids[0]]
                                         for r in best if r]
    # Independent validation (post-run, outside the optimisation timer).
    validation = validate_solution(ids, inst.coords, inst.demands, inst.depot_id, inst.capacity,
                                   routes_ids, best_cost, common["max_vehicles"],
                                   common["max_route_distance"])
    if best is None:
        validation["feasible"] = False
        if "round trip" in (meta["stop_reason"] or ""):
            validation["errors"] = [f"No feasible plan exists: {meta['stop_reason']}."]
        else:
            validation["errors"] = ["No feasible solution was found within the limits "
                                    f"({meta['stop_reason']}); this is not a proof that none exists."]
    p = common["params"]
    return {
        "instance_name": inst.name,
        "status": status,
        "routes": routes_ids,
        "total_distance": validation["total_distance"] if best is not None else None,
        "solver_reported_distance": best_cost,
        "vehicles_used": len(routes_ids),
        "feasible": bool(validation["feasible"]),
        "validation": validation,
        "elapsed_s": round(elapsed, 4),
        "time_to_best_s": None if t_best is None else round(t_best, 4),
        "preprocessing_s": round(meta["t_pre"], 4),
        "iterations": meta["iterations"],
        "accepted_moves": meta["accepted"],
        "stop_reason": meta["stop_reason"],
        "construction_method": p.construction,
        "construction_distance": meta["construction_cost"],
        "construction_vehicles": meta["construction_routes"],
        "after_local_search_distance": meta["after_ls_cost"],
        "convergence": meta["convergence"],   # (seconds, best distance, kick number)
        "capacity": inst.capacity,
        "settings": {
            "time_limit_s": min(float(common["time_limit"]), HARD_TIME_LIMIT_S),
            "seed": common["seed"],
            "max_vehicles": common["max_vehicles"],
            "max_route_distance": common["max_route_distance"],
            "max_iterations": common["max_iterations"],
            "max_no_improve": common["max_no_improve"],
            "capacity": inst.capacity,
            "timer": "time.monotonic",
            "params": asdict(p),
        },
    }


def solve_benchmark(instance: Instance, progress=None) -> Dict:
    """Default Benchmark Mode: original capacity, unrestricted homogeneous fleet, total integer
    distance, no optional constraints, 30-second limit, seed 42 (``DEFAULTS``)."""
    return solve(instance, time_limit=DEFAULTS.time_limit_s, seed=DEFAULTS.seed,
                 params=DEFAULTS, progress=progress)

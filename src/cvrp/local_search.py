"""Stage 2 — local search (own implementation).

* Intra-route: 2-opt and Or-opt (move a segment of 1-3 customers, either orientation).
* Inter-route (granular: only pairs (u, v) where v is among u's nearest neighbours):
  relocate (1-0), swap (1-1), 2-opt* tail exchange and two 2-opt* reversal variants.

Every move is evaluated in O(1) from the precomputed distance matrix (plus O(1) prefix-load
look-ups for capacity), and only capacity-feasible moves are applied. With a route-distance
limit the two modified routes are re-measured before a move is accepted.
"""
from __future__ import annotations

import time
from typing import List, Optional

from .distance import route_cost


def intra_route_opt(r: List[int], D) -> List[int]:
    """2-opt + Or-opt (segments of 1-3, both orientations) inside one route."""
    if len(r) < 3:
        return list(r)
    s = [0] + list(r) + [0]
    while True:
        if _two_opt_step(s, D):
            continue
        s2 = _or_opt_step(s, D)
        if s2 is None:
            break
        s = s2
    return s[1:-1]


def _two_opt_step(s, D) -> bool:
    m = len(s)
    for i in range(m - 3):
        a, b = s[i], s[i + 1]
        Da, Db = D[a], D[b]
        dab = Da[b]
        for j in range(i + 2, m - 1):
            c, d = s[j], s[j + 1]
            if Da[c] + Db[d] - dab - D[c][d] < 0:
                s[i + 1:j + 1] = s[i + 1:j + 1][::-1]
                return True
    return False


def _or_opt_step(s, D):
    m = len(s)
    for L in (1, 2, 3):
        for i in range(1, m - L):
            p, q, f, l = s[i - 1], s[i + L], s[i], s[i + L - 1]
            rem = D[p][f] + D[l][q] - D[p][q]
            Df, Dl = D[f], D[l]
            for k in range(m - 1):
                if i - 1 <= k <= i + L - 1:
                    continue
                x, y = s[k], s[k + 1]
                dxy = D[x][y]
                a1 = Df[x] + Dl[y] - dxy
                a2 = Dl[x] + Df[y] - dxy
                if min(a1, a2) - rem < 0:
                    seg = s[i:i + L]
                    if a2 < a1:
                        seg = seg[::-1]
                    rest = s[:i] + s[i + L:]
                    kk = k if k < i else k - L
                    return rest[:kk + 1] + seg + rest[kk + 1:]
    return None


def local_search(routes, D, dem, cap, nbr, deadline, rng=None,
                 max_dist: Optional[int] = None) -> List[List[int]]:
    """Granular first-improvement local search. Returns new, compacted routes."""
    routes = [intra_route_opt(r, D) for r in routes if r]
    n = len(dem)
    R = len(routes)
    route_of = [-1] * n
    pos = [0] * n
    loads = [0] * R
    pref: List[List[int]] = [[] for _ in range(R)]

    def refresh(ri):
        acc, p = 0, []
        for idx, c in enumerate(routes[ri]):
            route_of[c] = ri
            pos[c] = idx
            acc += dem[c]
            p.append(acc)
        loads[ri] = acc
        pref[ri] = p

    for ri in range(R):
        refresh(ri)
    customers = list(range(1, n))
    if rng is not None:
        rng.shuffle(customers)
    mono = time.monotonic
    improved = True
    while improved:
        improved = False
        touched = set()
        for u in customers:
            if mono() > deadline:
                improved = False
                break
            ru = route_of[u]
            A = routes[ru]
            i = pos[u]
            du = dem[u]
            ap = A[i - 1] if i > 0 else 0
            an = A[i + 1] if i + 1 < len(A) else 0
            Du = D[u]
            rem_u = D[ap][u] + Du[an] - D[ap][an]
            la = loads[ru]
            pa = pref[ru][i]
            pa_prev = pa - du
            for v in nbr[u]:
                rv = route_of[v]
                if rv == ru:
                    continue
                B = routes[rv]
                j = pos[v]
                dv = dem[v]
                bp = B[j - 1] if j > 0 else 0
                bn = B[j + 1] if j + 1 < len(B) else 0
                lb = loads[rv]
                newA = newB = None
                # relocate u next to v
                if lb + du <= cap:
                    if Du[v] + Du[bn] - D[v][bn] - rem_u < 0:
                        newA = A[:i] + A[i + 1:]
                        newB = B[:j + 1] + [u] + B[j + 1:]
                    elif D[bp][u] + Du[v] - D[bp][v] - rem_u < 0:
                        newA = A[:i] + A[i + 1:]
                        newB = B[:j] + [u] + B[j:]
                # swap u and v
                if newA is None and la - du + dv <= cap and lb - dv + du <= cap:
                    Dv = D[v]
                    delta =(D[ap][v] + Dv[an] - D[ap][u] - Du[an]
                             + D[bp][u] + Du[bn] - D[bp][v] - Dv[bn])
                    if delta < 0:
                        newA = A[:i] + [v] + A[i + 1:]
                        newB = B[:j] + [u] + B[j + 1:]
                if newA is None:
                    pb = pref[rv][j]
                    # 2-opt* tail exchange: (u,an),(v,bn) -> (u,bn),(v,an)
                    if (pa + lb - pb <= cap and pb + la - pa <= cap
                            and Du[bn] + D[v][an] - Du[an] - D[v][bn] < 0):
                        newA = A[:i + 1] + B[j + 1:]
                        newB = B[:j + 1] + A[i + 1:]
                    # 2-opt* with reversal: (u,an),(v,bn) -> (u,v),(an,bn)
                    elif (pa + pb <= cap and la - pa + lb - pb <= cap
                            and Du[v] + D[an][bn] - Du[an] - D[v][bn] < 0):
                        newA = A[:i + 1] + B[:j + 1][::-1]
                        newB = A[i + 1:][::-1] + B[j + 1:]
                    else:
                        pb_prev = pb - dv
                        # 2-opt* with reversal: (ap,u),(bp,v) -> (u,v),(ap,bp)
                        if (pa_prev + pb_prev <= cap and la - pa_prev + lb - pb_prev <= cap
                                and Du[v] + D[ap][bp] - D[ap][u] - D[bp][v] < 0):
                            newA = A[:i] + B[:j][::-1]
                            newB = A[i:][::-1] + B[j:]
                if newA is not None and max_dist is not None and (
                        route_cost(newA, D) > max_dist or route_cost(newB, D) > max_dist):
                    newA = None
                if newA is not None:
                    routes[ru], routes[rv] = newA, newB
                    refresh(ru)
                    refresh(rv)
                    touched.add(ru)
                    touched.add(rv)
                    improved = True
                    break
        for ri in touched:
            routes[ri] = intra_route_opt(routes[ri], D)
            refresh(ri)
    return [r for r in routes if r]

"""Distance matrix and neighbour lists (TSPLIB EUC_2D, vectorised with NumPy)."""
from __future__ import annotations

from typing import List

import numpy as np


def distance_matrix(coords) -> np.ndarray:
    """Symmetric integer matrix: floor(sqrt(dx^2 + dy^2) + 0.5) for every pair of nodes."""
    xy = np.asarray(coords, dtype=np.float64)
    diff = xy[:, None, :] - xy[None, :, :]
    return np.floor(np.sqrt((diff ** 2).sum(axis=2)) + 0.5).astype(np.int64)


def neighbour_lists(Dn: np.ndarray) -> List[List[int]]:
    """For every node, all customers (index >= 1, excluding itself) sorted by distance."""
    order = np.argsort(Dn, axis=1, kind="stable")
    return [[int(c) for c in row if c != i and c != 0] for i, row in enumerate(order.tolist())]


def route_cost(r: List[int], D) -> int:
    """Integer length of depot -> r[0] -> ... -> r[-1] -> depot (internal indices, depot = 0)."""
    if not r:
        return 0
    c = D[0][r[0]] + D[r[-1]][0]
    for a, b in zip(r, r[1:]):
        c += D[a][b]
    return c

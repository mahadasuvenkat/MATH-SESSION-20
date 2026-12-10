"""Generate a random, compatible CVRP instance as text (for tests; nothing is written to disk)."""
import random


def make_vrp(n_customers=120, capacity=200, seed=7, depot_id=1, name="synthetic_test"):
    rng = random.Random(seed)
    ids = list(range(1, n_customers + 2))
    lines = [f"NAME : {name}", "COMMENT : synthetic test instance", "TYPE : CVRP",
             f"DIMENSION : {len(ids)}", "EDGE_WEIGHT_TYPE : EUC_2D", f"CAPACITY : {capacity}",
             "NODE_COORD_SECTION"]
    for i in ids:
        lines.append(f"{i} {rng.randint(0, 500)} {rng.randint(0, 500)}")
    lines.append("DEMAND_SECTION")
    for i in ids:
        lines.append(f"{i} {0 if i == depot_id else rng.randint(1, 30)}")
    lines += ["DEPOT_SECTION", f" {depot_id}", " -1", "EOF"]
    return "\n".join(lines) + "\n"

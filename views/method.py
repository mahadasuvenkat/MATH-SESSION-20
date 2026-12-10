"""Assumptions & Method — model, scenario semantics and the solution method."""
import streamlit as st

from src.cvrp import ui
from src.cvrp.app_common import ctx

c = ctx()
inst = c.get("inst")
from src.cvrp.app_common import status_pill  # noqa: E402

ui.topbar(["Workspace", "Assumptions & Method"], [status_pill()])
depot = f"node {inst.depot_id}" if inst else "read from DEPOT_SECTION"
cap = f"{inst.capacity}" if inst else "read from CAPACITY"
with st.container(border=True):
    st.markdown("#### Modelling assumptions")
    st.markdown(f"""
- **Problem:** classical single-depot Capacitated Vehicle Routing Problem (CVRP). One depot ({ui.e(depot)}), identical vehicles in the benchmark.
- **Objective:** minimise total travel distance. Each edge is the TSPLIB EUC_2D integer
  `floor(√((xᵢ−xⱼ)² + (yᵢ−yⱼ)²) + 0.5)`, including depot-to-first and last-to-depot legs; the total is the sum of integer edges.
  Distances are straight-line on the supplied coordinates, not road distances.
- **Constraints:** every customer visited exactly once (no split deliveries); every route starts and ends at the depot;
  route load ≤ vehicle capacity. No time windows.
- **Default Benchmark Mode:** capacity from the file ({ui.e(cap)}), unlimited fleet, 30-second limit, seed 42, identical
  algorithm settings for every instance.
- **Operating cost** = fixed cost × vehicles + cost per distance unit × distance (sidebar). Reported only; the benchmark
  objective remains distance. Cost figures are user-entered assumptions.
- **Scenarios (hypothetical):** capacity, load buffer, demand scaling (rounded up), fleet cap, route-distance limit,
  excluded customers (their demand is reported as unserved), tiered vehicle types, time limit, seed, early stop.
  With tiered types the routes are optimised for distance using the largest type's capacity, then each route is assigned
  the cheapest available type that can carry its load (greedy, largest loads first); if the assignment fails the plan is
  reported as not feasible. If no feasible plan is found under limits, that is *not* proof that none exists.
- **Feasibility label:** shown as feasible only if the independent validator (separate code, recomputing distances from
  coordinates) confirms coverage, node IDs, depot start/end, loads, scenario limits and the exact distance.
""")
with st.container(border=True):
    st.markdown("#### Solution method (implemented from scratch)")
    st.markdown("""
1. **Construct:** Clarke-Wright parallel savings (Nearest Neighbour and Sweep are available for comparison).
2. **Improve:** granular local search on nearby customer pairs — relocate (1-0), swap (1-1) and 2-opt* between routes;
   2-opt and Or-opt within routes; only capacity-feasible moves are applied; O(1) move evaluation from the distance matrix.
3. **Escape:** repeated *kicks* — remove short strings of neighbouring customers from a few adjacent routes (or, 5% of the
   time, dissolve one of the lightest routes) and greedily reinsert them at the cheapest feasible positions; simulated
   annealing accepts some worse plans early on; the best plan is re-polished with step 2 about once per second.
4. **Stop:** at the time limit (monotonic clock started before the distance matrix; ≤ 30 s) or optional kick limits; the
   best feasible plan and the exact time it was found are returned.

No commercial or open-source optimisation solver, routing library or published solution is used.
""")
if c.get("bench"):
    with st.expander("Benchmark run settings"):
        st.json(c["bench"]["result"]["settings"], expanded=False)

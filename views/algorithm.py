"""Algorithm Transparency — construction comparison, savings breakdown, convergence."""
import time

import pandas as pd
import streamlit as st

from src.cvrp import ui
from src.cvrp.app_common import available_plans, plan_picker, require_instance
from src.cvrp.construction import clarke_wright, nearest_neighbour, savings_list, sweep
from src.cvrp.distance import distance_matrix, route_cost
from src.cvrp.visuals import convergence_figure, savings_figure

inst = require_instance(["Monitoring", "Algorithm Transparency"])
if inst is None:
    st.stop()
with st.container(border=True):
    st.markdown("**Stage 1 – Construct** (Clarke-Wright savings) → **Stage 2 – Improve** (2-opt, Or-opt, relocate, "
                "swap, 2-opt*) → **Stage 3 – Escape** (kicks: ruin-and-recreate / route dissolution, annealing "
                "acceptance, periodic local search) → **Stage 4 – Stop** (time limit ≤ 30 s or kick limits).")
    st.caption("The analyses on this page are explanatory and are computed separately from the benchmark run.")
    if st.button("Analyse construction heuristics", key="cmp_btn", type="primary"):
        Dn = distance_matrix(inst.coords)
        D = Dn.tolist()
        log, out = [], []
        for name, fn in (("Clarke-Wright savings", lambda: clarke_wright(Dn, inst.demands, inst.capacity, log=log)),
                         ("Nearest neighbour", lambda: nearest_neighbour(D, inst.demands, inst.capacity)),
                         ("Sweep (polar angle)", lambda: sweep(inst.coords, D, inst.demands, inst.capacity))):
            t1 = time.monotonic()
            routes = fn()
            out.append({"Method": name, "Distance": sum(route_cost(r, D) for r in routes),
                        "Vehicles": len(routes), "Time (s)": round(time.monotonic() - t1, 3)})
        iu, ju, sv = savings_list(Dn)
        ids = inst.node_ids
        top_i, top_j = iu[:25].tolist(), ju[:25].tolist()
        top = pd.DataFrame({"Customer i": [ids[i] for i in top_i], "Customer j": [ids[j] for j in top_j],
                            "Depot→i": [int(Dn[0, i]) for i in top_i], "Depot→j": [int(Dn[0, j]) for j in top_j],
                            "i→j": [int(Dn[i, j]) for i, j in zip(top_i, top_j)], "Saving": sv[:25].tolist()})
        merges = pd.DataFrame([{"Merge #": k + 1, "Customer i": ids[i], "Customer j": ids[j], "Saving": s,
                                "Merged load": ld, "Merged route distance": dist}
                               for k, (i, j, s, ld, dist) in enumerate(log)])
        st.session_state["construction_cmp"] = {"cmp": pd.DataFrame(out), "top": top, "merges": merges,
                                                "n_pairs": int(len(sv))}
cc = st.session_state.get("construction_cmp")
if cc:
    with st.container(border=True):
        st.markdown("##### Construction heuristics compared (before any improvement)")
        st.dataframe(cc["cmp"], hide_index=True, width="stretch")
        st.markdown(f"##### Clarke-Wright savings breakdown — {cc['n_pairs']:,} customer pairs with positive saving")
        st.caption("Saving = (depot→i) + (depot→j) − (i→j): the distance avoided by serving i and j on one route instead "
                   "of two. Pairs are merged largest-saving first when capacity allows and both customers are route ends.")
        a, b = st.columns(2)
        a.dataframe(cc["top"], hide_index=True, width="stretch", height=320)
        if not cc["merges"].empty:
            b.plotly_chart(savings_figure(cc["merges"]), width="stretch", key="sav_fig")
            with st.expander(f"All {len(cc['merges'])} accepted merges"):
                st.dataframe(cc["merges"], hide_index=True, width="stretch")
else:
    ui.empty("Press “Analyse construction heuristics” to compare Clarke-Wright, Nearest Neighbour and Sweep "
             "and inspect the savings.")
with st.container(border=True):
    st.markdown("##### Convergence: solution quality vs computational effort")
    cplans = available_plans()
    if cplans:
        cp = plan_picker("conv_plan", cplans)
        axis = st.radio("Horizontal axis", ["Elapsed time", "Kicks"], horizontal=True, key="conv_axis")
        if cp["result"]["convergence"]:
            st.plotly_chart(convergence_figure(cp["result"], "time" if axis == "Elapsed time" else "kicks"),
                            width="stretch", key="conv_fig")
            conv = pd.DataFrame(cp["result"]["convergence"], columns=["Seconds", "Best distance", "Kick"])
            with st.expander(f"Improvement history ({len(conv)} new best plans)"):
                st.dataframe(conv, hide_index=True, width="stretch")
    else:
        st.info("Run the Default Benchmark first (Route Planning page).")

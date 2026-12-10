"""What-if Scenarios — hypothetical operating conditions compared with the Default Benchmark."""
import math

import pandas as pd
import streamlit as st

from src.cvrp import ui
from src.cvrp.analytics import comparison_table
from src.cvrp.app_common import BENCH_LABEL, MAX_SCENARIOS, ctx, require_instance, run_with_progress
from src.cvrp.parser import VRPParseError
from src.cvrp.scenarios import VehicleType, scenario_instance
from src.cvrp.solver import DEFAULTS, HARD_TIME_LIMIT_S, solve
from src.cvrp.visuals import compare_bars

inst = require_instance(["Operations", "What-if Scenarios"])
if inst is None:
    st.stop()
c = ctx()
bench, scenarios, costs = c.get("bench"), c.get("scenarios", []), c["costs"]
ui.panel_title("What-if scenario explorer", "Scenario plans are hypothetical, kept separate from the Default "
               "Benchmark and never overwrite or mix with benchmark results.", "Hypothetical", "bad")
default_fleet = bench["kpi"]["vehicles"] if bench and bench["kpi"]["vehicles"] else inst.min_vehicles_lb

with st.form("scenario_form", border=True):
    st.markdown('<div class="fld-label">Fleet & capacity</div>', unsafe_allow_html=True)
    s1, s2, s3 = st.columns(3)
    cap_s = s1.number_input("Vehicle capacity", min_value=1, value=int(inst.capacity), step=1)
    buf = s2.slider("Plan vehicles to at most (% of capacity)", 50, 100, 100,
                    help="Capacity buffer: 90% keeps 10% of each vehicle free for demand surprises.")
    dscale = s3.slider("Customer demand (% of file values)", 50, 200, 100, step=5)
    s4, s5, s6 = st.columns(3)
    cap_fleet = s4.checkbox("Cap the fleet size", value=False)
    fleet = s4.number_input("Maximum vehicles", min_value=1, value=int(default_fleet), step=1)
    lim_dist = s5.checkbox("Limit route distance", value=False)
    max_rd = s5.number_input("Maximum distance per route", min_value=1,
                             value=int(bench["table"]["Distance"].max()) if bench and len(bench["table"]) else 1000,
                             step=50)
    excluded = s6.multiselect("Exclude customers (e.g. served by a partner)", inst.node_ids[1:], default=[])
    st.markdown('<div class="fld-label">Vehicle types & operating costs (optional tiered fleet)</div>',
                unsafe_allow_html=True)
    use_types = st.checkbox("Use tiered vehicle types instead of one vehicle type", value=False)
    types_df = st.data_editor(pd.DataFrame([
        {"Type": "Small", "Capacity": int(inst.capacity * 0.6), "Available (0 = unlimited)": 0,
         "Fixed cost": costs["fixed"] * 0.6, "Cost per distance": costs["var"] * 0.8},
        {"Type": "Standard", "Capacity": int(inst.capacity), "Available (0 = unlimited)": 0,
         "Fixed cost": costs["fixed"], "Cost per distance": costs["var"]},
        {"Type": "Large", "Capacity": int(inst.capacity * 1.5), "Available (0 = unlimited)": 5,
         "Fixed cost": costs["fixed"] * 1.5, "Cost per distance": costs["var"] * 1.25}]),
        num_rows="dynamic", hide_index=True, key="types_editor", width="stretch")
    st.markdown('<div class="fld-label">Search settings</div>', unsafe_allow_html=True)
    s7, s8, s9 = st.columns(3)
    tlim = s7.slider("Time limit (seconds)", 1, int(HARD_TIME_LIMIT_S), int(DEFAULTS.time_limit_s))
    seed = s8.number_input("Random seed", min_value=0, value=int(DEFAULTS.seed), step=1)
    no_imp = s9.number_input("Stop after N kicks without improvement (0 = off)", min_value=0, value=0, step=1000)
    name = st.text_input("Scenario name (optional)", "")
    go_btn = st.form_submit_button("▶ Run scenario", type="primary")

if go_btn:
    problems, types = [], None
    if use_types:
        types = []
        for _, t in types_df.dropna(subset=["Type", "Capacity"]).iterrows():
            if int(t["Capacity"]) <= 0:
                continue
            avail = int(t.get("Available (0 = unlimited)", 0) or 0)
            types.append(VehicleType(str(t["Type"]), int(t["Capacity"]), avail or None,
                                     float(t.get("Fixed cost", 0) or 0), float(t.get("Cost per distance", 0) or 0)))
        if not types:
            problems.append("Define at least one vehicle type with a positive capacity.")
    solve_cap = max(t.capacity for t in types) if types else int(cap_s)
    planning_cap = int(math.floor(solve_cap * buf / 100.0))
    fleet_cap = int(fleet) if cap_fleet else None
    if types and all(t.available for t in types):
        total_avail = sum(t.available for t in types)
        fleet_cap = total_avail if fleet_cap is None else min(fleet_cap, total_avail)
    sinst = None
    try:
        sinst = scenario_instance(inst, capacity=planning_cap, demand_scale_pct=float(dscale), excluded_ids=excluded)
    except VRPParseError as err:
        problems.append(str(err))
    if problems:
        for p in problems:
            st.error(f"Scenario not solvable as specified: {p}")
    else:
        st.session_state["scn_counter"] += 1
        label = name.strip() or f"Scenario {st.session_state['scn_counter']}"
        existing = {r["label"] for r in st.session_state["scenarios"]} | {BENCH_LABEL}
        while label in existing:
            label += "*"
        excl = set(excluded)
        unserved = sum(int(math.ceil(d * dscale / 100.0 - 1e-9))
                       for nid, d in zip(inst.node_ids, inst.demands) if nid in excl)
        notes = [("types " + ", ".join(f"{t.name} {t.capacity}" for t in types)) if types else f"capacity {cap_s}",
                 f"plan to ≤{buf}%", f"demand {dscale}%", f"fleet cap {fleet_cap}" if fleet_cap else "unlimited fleet",
                 f"route limit {int(max_rd)}" if lim_dist else "no route limit", f"{len(excluded)} customers excluded",
                 f"{tlim} s", f"seed {seed}"]
        res = run_with_progress(
            lambda cb: solve(sinst, time_limit=tlim, seed=int(seed), max_vehicles=fleet_cap,
                             max_route_distance=int(max_rd) if lim_dist else None,
                             max_no_improve=int(no_imp) or None, progress=cb), f"Optimising {label}")
        st.session_state["scenarios"].append({
            "label": label, "kind": "scenario", "inst": sinst, "full_inst": inst, "result": res,
            "capacity": int(cap_s) if not types else solve_cap, "buffer_pct": buf, "vehicle_types": types,
            "max_vehicles": fleet_cap, "max_route_distance": int(max_rd) if lim_dist else None,
            "unserved_demand": unserved, "notes": notes})
        st.session_state["scenarios"] = st.session_state["scenarios"][-MAX_SCENARIOS:]
        st.rerun()

if scenarios:
    with st.container(border=True):
        ui.opt_head("Saved scenarios", f"{len(scenarios)} of max {MAX_SCENARIOS}")
        for p in scenarios:
            ok = p["kpi"]["feasible"]
            st.markdown(f"**{ui.e(p['label'])}** — {ui.e(', '.join(p['notes']))} — "
                        + ("✅ feasible plan (validated)" if ok else "❌ no feasible plan"))
            if not ok:
                for err in p["result"]["validation"]["errors"] + p["extra_errors"]:
                    st.caption(f"• {err}")
    if bench is None:
        st.info("Run the Default Benchmark (Route Planning page) to see the side-by-side comparison.")
    else:
        with st.container(border=True):
            st.markdown("##### Benchmark vs scenarios")
            cmp = comparison_table(bench, scenarios)
            st.dataframe(cmp, width="stretch")
            st.download_button("⬇ Scenario comparison (CSV)", cmp.to_csv().encode("utf-8"),
                               file_name="scenario_comparison.csv", mime="text/csv", key="dl_cmp")
        allp = [bench] + [p for p in scenarios if p["kpi"]["distance"]]
        g1, g2, g3 = st.columns(3)
        for col, metric, title, key in ((g1, "distance", "Total distance", "cmp_d"),
                                        (g2, "operating_cost", "Operating cost", "cmp_c"),
                                        (g3, "vehicles", "Vehicles used", "cmp_v")):
            with col, st.container(border=True):
                st.plotly_chart(compare_bars(allp, metric, title), width="stretch", key=key)
        st.caption("For a visual route overlay, open Route Planning, choose a scenario plan and overlay the benchmark.")
    if st.button("Clear all scenarios", key="clear_scn"):
        st.session_state["scenarios"] = []
        st.rerun()
else:
    ui.empty(f"Set the conditions above and press “Run scenario”. Up to {MAX_SCENARIOS} recent scenarios are kept.")

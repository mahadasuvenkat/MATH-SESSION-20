"""Streamlit decision-support app for the Capacitated Vehicle Routing Problem (CVRP).

Uploads are parsed in memory and kept only in this browser session's ``st.session_state``;
nothing is written to disk, logged, cached across sessions or sent to external services.
The optimisation engine is the same ``src.cvrp.solver.solve`` used by ``solver.py`` (CLI).
"""
from __future__ import annotations

import hashlib
import math
import time

import pandas as pd
import streamlit as st

from src.cvrp.analytics import comparison_table, insights, kpis, plan_json, route_table, stop_details
from src.cvrp.construction import clarke_wright, nearest_neighbour, savings_list, sweep
from src.cvrp.distance import distance_matrix, route_cost
from src.cvrp.parser import VRPParseError, parse_vrp
from src.cvrp.scenarios import VehicleType, assign_vehicle_types, operating_cost, scenario_instance
from src.cvrp.solver import DEFAULTS, HARD_TIME_LIMIT_S, solve, solve_benchmark
from src.cvrp.validator import validate_solution
from src.cvrp.visuals import (compare_bars, convergence_figure, distance_bars, fleet_bars, route_map,
                              savings_figure)

st.set_page_config(page_title="CVRP Route Planner", page_icon="🚚", layout="wide")

STATE_KEYS = ("file_id", "inst", "parse_error", "bench", "scenarios", "scn_counter", "construction_cmp")
MAX_SCENARIOS = 4
BENCH_LABEL = "Default Benchmark"


def reset_session_data():
    for k in STATE_KEYS:
        st.session_state.pop(k, None)


def run_with_progress(fn, label):
    bar = st.progress(0.0, text=label)

    def cb(frac, best):
        bar.progress(min(1.0, frac), text=f"{label} — best distance so far: {best:,}")

    res = fn(cb)
    bar.empty()
    return res


def build_plan(rec, costs):
    """Turn a stored run record into a display plan (tables, KPIs, costs) for this rerun."""
    inst, res = rec["inst"], rec["result"]
    v = res["validation"]
    types = rec.get("vehicle_types")
    errors = []
    feasible = res["feasible"]
    if types and res["routes"]:
        planning = [VehicleType(t.name, int(math.floor(t.capacity * rec["buffer_pct"] / 100.0)), t.available,
                                t.fixed_cost, t.cost_per_distance) for t in types]
        a = assign_vehicle_types(v["route_loads"], v["route_distances"], planning)
        phys = {t.name: t.capacity for t in types}
        caps = [phys[n] if n else 0 for n in a["assignment"]]
        plan_caps = [c if a["assignment"][i] else 0 for i, c in enumerate(a["capacities"])]
        chk = validate_solution(inst.node_ids, inst.coords, inst.demands, inst.depot_id, inst.capacity,
                                res["routes"], res["total_distance"], rec.get("max_vehicles"),
                                rec.get("max_route_distance"), route_capacities=plan_caps)
        if not a["ok"]:
            errors.append(f"Vehicle-type assignment failed for route(s) {a['unassigned_routes'][:8]}: "
                          "not enough vehicles of a type large enough.")
        errors += chk["errors"]
        feasible = feasible and a["ok"] and chk["feasible"]
        table = route_table(inst, res, rec["capacity"], route_capacities=caps,
                            vehicle_types=a["assignment"], route_costs=a["route_costs"])
        op_cost = a["total_cost"] if a["ok"] else None
        cap_label = " / ".join(f"{t.name} {t.capacity}" for t in types)
    else:
        rc = [costs["fixed"] + costs["var"] * d for d in v["route_distances"]]
        table = route_table(inst, res, rec["capacity"], route_costs=rc)
        op_cost = operating_cost(v["route_distances"], costs["fixed"], costs["var"]) if res["routes"] else None
        cap_label = f"{rec['capacity']:,}" + (f" (plan ≤{rec['buffer_pct']}%)" if rec.get("buffer_pct", 100) < 100 else "")
    k = kpis(res, table, op_cost, rec.get("unserved_demand", 0), inst.n_customers)
    k["feasible"] = bool(feasible)
    return {**rec, "table": table, "kpi": k, "extra_errors": errors, "capacity_label": cap_label}


# ---------------------------------------------------------------------------------------
# sidebar: upload + cost assumptions
# ---------------------------------------------------------------------------------------
with st.sidebar:
    st.header("1 · Upload instance")
    st.caption("🔒 Please do not upload confidential or personal data. Files are processed in "
               "memory for your session only and are discarded when removed or replaced.")
    upload = st.file_uploader("CVRP file (TSPLIB .vrp, EUC_2D)", type=["vrp", "txt"],
                              accept_multiple_files=False, key="uploader")
    st.header("2 · Cost assumptions")
    st.caption("Used only to *report* operating cost (the benchmark objective stays total distance).")
    fixed_cost = st.number_input("Fixed cost per dispatched vehicle", min_value=0.0, value=100.0, step=10.0)
    var_cost = st.number_input("Cost per distance unit", min_value=0.0, value=1.0, step=0.1)
COSTS = {"fixed": float(fixed_cost), "var": float(var_cost)}

if upload is None:
    if "file_id" in st.session_state:
        reset_session_data()
    st.title("🚚 CVRP Route Planner")
    st.info("**Upload a CVRP instance to begin.** Use the sidebar to upload a standard TSPLIB/CVRPLIB "
            "`.vrp` file (any filename) with `EDGE_WEIGHT_TYPE : EUC_2D`, `CAPACITY`, "
            "`NODE_COORD_SECTION`, `DEMAND_SECTION` and `DEPOT_SECTION`. "
            "No instance files are bundled with this app.")
    st.markdown(
        "**What this tool does**\n"
        "- Builds a minimum-distance delivery plan from one depot, respecting vehicle capacity, "
        "within a 30-second optimisation limit (own heuristic: savings → local search → kicks).\n"
        "- Independently checks every plan (each customer exactly once, routes start/end at the depot, "
        "loads within capacity, distance recomputed from the coordinates).\n"
        "- Lets you compare hypothetical *what-if* scenarios (capacity, fleet, vehicle types, costs, "
        "route limits, excluded customers) with the default benchmark plan, and export the results.")
    st.stop()

raw = upload.getvalue()
file_id = hashlib.sha256(raw).hexdigest() + "|" + upload.name
if st.session_state.get("file_id") != file_id:
    reset_session_data()
    st.session_state["file_id"] = file_id
    try:
        st.session_state["inst"] = parse_vrp(raw, fallback_name=upload.name)
    except VRPParseError as e:
        st.session_state["parse_error"] = str(e)
    except Exception as e:  # defensive: never crash on odd input
        st.session_state["parse_error"] = f"Could not read the file ({type(e).__name__})."
del raw

st.title("🚚 CVRP Route Planner")
if st.session_state.get("parse_error"):
    st.error(f"**This file cannot be used:** {st.session_state['parse_error']}")
    st.caption("Fix the file and upload it again. Expected: TSPLIB CVRP format with EUC_2D coordinates.")
    st.stop()

inst = st.session_state["inst"]
st.session_state.setdefault("scenarios", [])
st.session_state.setdefault("scn_counter", 0)

c = st.columns(6)
c[0].metric("Instance", inst.name)
c[1].metric("Customers", f"{inst.n_customers:,}")
c[2].metric("Vehicle capacity", f"{inst.capacity:,}")
c[3].metric("Total demand", f"{inst.total_demand:,}")
c[4].metric("Min. vehicles (capacity bound)", inst.min_vehicles_lb)
c[5].metric("Depot node ID", inst.depot_id)
for w in inst.warnings:
    st.warning(w)

bench = build_plan(st.session_state["bench"], COSTS) if st.session_state.get("bench") else None
scenarios = [build_plan(r, COSTS) for r in st.session_state["scenarios"]]

tabs = st.tabs(["📊 Benchmark dashboard", "🗺️ Route map", "🚛 Vehicle breakdown", "🔍 Algorithm transparency",
                "🔀 What-if scenarios", "💡 Managerial insights", "📘 Assumptions & method"])


def available_plans():
    plans = [bench] if bench else []
    return plans + [p for p in scenarios if p["result"]["routes"]]


def plan_picker(key, plans=None):
    plans = plans if plans is not None else available_plans()
    if not plans:
        st.info("Run the **Default Benchmark** first (Benchmark dashboard tab).")
        return None
    labels = [p["label"] for p in plans]
    plan = plans[labels.index(st.selectbox("Plan to display", labels, key=key))]
    if plan["kind"] == "scenario":
        st.warning("⚠️ **Hypothetical scenario plan** — not the benchmark result.")
    else:
        st.success("✅ **Default Benchmark Plan** (original capacity, unlimited fleet, 30 s, seed 42).")
    return plan


def kpi_row(plan):
    k = plan["kpi"]
    a = st.columns(5)
    a[0].metric("Total travel distance", "—" if k["distance"] is None else f"{k['distance']:,}")
    a[1].metric("Vehicles used", k["vehicles"])
    a[2].metric("Feasibility (independent check)", "✅ Verified" if k["feasible"] else "❌ Not feasible")
    a[3].metric("Optimisation runtime", f"{k['runtime']:.2f} s")
    a[4].metric("Best plan found at", "—" if k["time_to_best"] is None else f"{k['time_to_best']:.2f} s")
    b = st.columns(5)
    b[0].metric("Average route distance", "—" if k["avg_route"] is None else f"{k['avg_route']:,.0f}")
    b[1].metric("Average capacity utilisation", "—" if k["avg_util"] is None else f"{k['avg_util']:.1f}%")
    b[2].metric("Peak capacity utilisation", "—" if k["peak_util"] is None else f"{k['peak_util']:.1f}%")
    b[3].metric("Operating cost (reported)", "—" if k["operating_cost"] is None else f"{k['operating_cost']:,.2f}")
    b[4].metric("Customers served", f"{k['customers_served']:,}")
    if not k["feasible"]:
        for e in plan["result"]["validation"]["errors"] + plan["extra_errors"]:
            st.error(e)


# ---------------------------------------------------------------------------------------
# 1. benchmark dashboard
# ---------------------------------------------------------------------------------------
with tabs[0]:
    st.subheader("Default Benchmark Mode")
    st.caption("Original capacity from the file · homogeneous vehicles · unlimited fleet · objective = "
               "total integer EUC_2D distance · no optional constraints · 30-second limit · seed 42. "
               "Each run starts from scratch (no cached or warm-started solutions).")
    if st.button("▶ Run Default Benchmark (30 s)", type="primary", key="run_bench"):
        res = run_with_progress(lambda cb: solve_benchmark(inst, progress=cb), "Optimising (Default Benchmark)")
        st.session_state["bench"] = {"label": BENCH_LABEL, "kind": "benchmark", "inst": inst, "full_inst": inst,
                                     "result": res, "capacity": inst.capacity, "buffer_pct": 100, "notes": []}
        st.rerun()
    if bench is None:
        st.info("Press the button to compute the benchmark plan. It takes up to 30 seconds.")
    else:
        kpi_row(bench)
        r = bench["result"]
        st.caption(f"Clarke-Wright start {r['construction_distance']:,} ({r['construction_vehicles']} routes) → "
                   f"after local search {r['after_local_search_distance']:,} → final {r['total_distance']:,} · "
                   f"{r['iterations']:,} kicks · stop: {r['stop_reason']} · monotonic timer, limit "
                   f"{r['settings']['time_limit_s']:.0f} s.")
        g1, g2 = st.columns(2)
        g1.plotly_chart(fleet_bars(bench["table"]), width="stretch", key="b_util")
        g2.plotly_chart(distance_bars(bench["table"]), width="stretch", key="b_dist")
        if r["convergence"]:
            st.plotly_chart(convergence_figure(r, "time"), width="stretch", key="b_conv")

# ---------------------------------------------------------------------------------------
# 2. map
# ---------------------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Interactive route & movement map")
    plan = plan_picker("map_plan")
    if plan is not None:
        nveh = len(plan["result"]["routes"])
        f1, f2, f3 = st.columns([3, 1, 1])
        shown = f1.multiselect("Show vehicles", list(range(1, nveh + 1)), default=list(range(1, nveh + 1)),
                               key=f"map_veh_{plan['label']}",
                               help="Remove vehicles to declutter; colours stay attached to each vehicle.")
        focus = f2.selectbox("Highlight one vehicle", ["None"] + [str(v) for v in shown],
                             key=f"map_focus_{plan['label']}")
        focus = None if focus == "None" else int(focus)
        others = [p for p in available_plans() if p["label"] != plan["label"]]
        ov = f3.selectbox("Overlay another plan", ["None"] + [p["label"] for p in others], key=f"map_ov_{plan['label']}")
        overlay = None if ov == "None" else [p for p in others if p["label"] == ov][0]
        default_arrows = focus is not None or len(shown) <= 5
        arrows = st.checkbox("Show travel direction arrows", value=default_arrows, key=f"map_arr_{plan['label']}",
                             help="On by default when one vehicle is highlighted or at most 5 are shown.")
        st.plotly_chart(route_map(plan, shown, focus, arrows and (focus is not None or len(shown) <= 15), overlay),
                        width="stretch", key="map_fig")
        st.caption("Customer marker size reflects demand. Hover a stop for vehicle, position, customer ID, demand, "
                   "load so far and leg distance. Click legend entries to toggle vehicles. Colours repeat every "
                   "8 vehicles; highlight one vehicle to isolate it. Arrows are drawn for at most 15 routes at once.")

# ---------------------------------------------------------------------------------------
# 3. vehicle breakdown + exports
# ---------------------------------------------------------------------------------------
with tabs[2]:
    st.subheader("Vehicle-wise breakdown")
    plan = plan_picker("tbl_plan")
    if plan is not None:
        tbl = plan["table"]
        st.dataframe(tbl, hide_index=True, width="stretch", height=380, column_config={
            "Utilisation %": st.column_config.ProgressColumn("Utilisation %", min_value=0, max_value=100,
                                                             format="%.1f%%"),
            "Visit sequence": st.column_config.TextColumn("Visit sequence (depot → … → depot)", width="large")})
        d1, d2 = st.columns(2)
        d1.download_button("⬇ Routes & vehicle metrics (CSV)", tbl.to_csv(index=False).encode("utf-8"),
                           file_name="vehicle_routes.csv", mime="text/csv", key=f"dl_csv_{plan['label']}")
        d2.download_button("⬇ Full plan (JSON)", plan_json(plan).encode("utf-8"), file_name="routing_plan.json",
                           mime="application/json", key=f"dl_json_{plan['label']}")
        st.markdown("#### Route inspector")
        v = st.selectbox("Vehicle", tbl["Vehicle"].tolist(), key=f"insp_{plan['label']}")
        row = tbl[tbl["Vehicle"] == v].iloc[0]
        m = st.columns(5)
        m[0].metric("Stops", int(row["Stops"]))
        m[1].metric("Route distance", f"{int(row['Distance']):,}")
        m[2].metric("Load", f"{int(row['Load']):,} / {int(row['Capacity']):,}")
        m[3].metric("Utilisation", f"{row['Utilisation %']:.1f}%")
        m[4].metric("Spare capacity", f"{int(row['Slack']):,}")
        stops = pd.DataFrame(stop_details(plan["inst"], plan["result"]["routes"][v - 1])).drop(columns=["x", "y"])
        st.dataframe(stops, hide_index=True, width="stretch")

# ---------------------------------------------------------------------------------------
# 4. algorithm transparency
# ---------------------------------------------------------------------------------------
with tabs[3]:
    st.subheader("How the plan is built")
    st.markdown("**Stage 1 – Construct** (Clarke-Wright savings) → **Stage 2 – Improve** (2-opt, Or-opt, relocate, "
                "swap, 2-opt*) → **Stage 3 – Escape** (kicks: ruin-and-recreate / route dissolution, annealing "
                "acceptance, periodic local search) → **Stage 4 – Stop** (time limit ≤ 30 s or kick limits).")
    st.caption("The analyses on this tab are explanatory and are computed separately from the benchmark run.")
    if st.button("Analyse construction heuristics", key="cmp_btn"):
        t = time.monotonic()
        Dn = distance_matrix(inst.coords)
        D = Dn.tolist()
        log = []
        out = []
        for name, fn in (("Clarke-Wright savings", lambda: clarke_wright(Dn, inst.demands, inst.capacity, log=log)),
                         ("Nearest neighbour", lambda: nearest_neighbour(D, inst.demands, inst.capacity)),
                         ("Sweep (polar angle)", lambda: sweep(inst.coords, D, inst.demands, inst.capacity))):
            t1 = time.monotonic()
            routes = fn()
            out.append({"Method": name, "Distance": sum(route_cost(r, D) for r in routes),
                        "Vehicles": len(routes), "Time (s)": round(time.monotonic() - t1, 3)})
        iu, ju, sv = savings_list(Dn)
        ids = inst.node_ids
        top = pd.DataFrame({"Customer i": [ids[i] for i in iu[:25].tolist()],
                            "Customer j": [ids[j] for j in ju[:25].tolist()],
                            "Depot→i": [int(Dn[0, i]) for i in iu[:25].tolist()],
                            "Depot→j": [int(Dn[0, j]) for j in ju[:25].tolist()],
                            "i→j": [int(Dn[i, j]) for i, j in zip(iu[:25].tolist(), ju[:25].tolist())],
                            "Saving": sv[:25].tolist()})
        merges = pd.DataFrame([{"Merge #": k + 1, "Customer i": ids[i], "Customer j": ids[j], "Saving": s,
                                "Merged load": ld, "Merged route distance": dist}
                               for k, (i, j, s, ld, dist) in enumerate(log)])
        st.session_state["construction_cmp"] = {"cmp": pd.DataFrame(out), "top": top, "merges": merges,
                                                "n_pairs": int(len(sv))}
    cc = st.session_state.get("construction_cmp")
    if cc:
        st.markdown("##### Construction heuristics compared (before any improvement)")
        st.dataframe(cc["cmp"], hide_index=True, width="stretch")
        st.markdown(f"##### Clarke-Wright savings breakdown — {cc['n_pairs']:,} customer pairs with positive saving")
        st.caption("Saving = (depot→i) + (depot→j) − (i→j): the distance avoided by serving i and j on one route "
                   "instead of two. Pairs are merged largest-saving first when capacity allows and both customers "
                   "are route ends.")
        a, b = st.columns([1, 1])
        a.dataframe(cc["top"], hide_index=True, width="stretch", height=320)
        if not cc["merges"].empty:
            b.plotly_chart(savings_figure(cc["merges"]), width="stretch", key="sav_fig")
            with st.expander(f"All {len(cc['merges'])} accepted merges"):
                st.dataframe(cc["merges"], hide_index=True, width="stretch")
    else:
        st.info("Press the button to compare Clarke-Wright, Nearest Neighbour and Sweep and inspect the savings.")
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

# ---------------------------------------------------------------------------------------
# 5. scenarios
# ---------------------------------------------------------------------------------------
with tabs[4]:
    st.subheader("What-if scenario explorer")
    st.warning("Scenario plans are **hypothetical** and are kept separate from the Default Benchmark. "
               "They never overwrite or mix with benchmark results.")
    default_fleet = bench["kpi"]["vehicles"] if bench and bench["kpi"]["vehicles"] else inst.min_vehicles_lb
    with st.form("scenario_form"):
        st.markdown("**Fleet & capacity**")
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
                                 value=int(bench["table"]["Distance"].max()) if bench else 1000, step=50)
        excluded = s6.multiselect("Exclude customers (e.g. served by a partner)", inst.node_ids[1:], default=[])
        st.markdown("**Vehicle types & operating costs** (optional — tiered fleet)")
        use_types = st.checkbox("Use tiered vehicle types instead of one vehicle type", value=False)
        types_df = st.data_editor(pd.DataFrame([
            {"Type": "Small", "Capacity": int(inst.capacity * 0.6), "Available (0 = unlimited)": 0,
             "Fixed cost": COSTS["fixed"] * 0.6, "Cost per distance": COSTS["var"] * 0.8},
            {"Type": "Standard", "Capacity": int(inst.capacity), "Available (0 = unlimited)": 0,
             "Fixed cost": COSTS["fixed"], "Cost per distance": COSTS["var"]},
            {"Type": "Large", "Capacity": int(inst.capacity * 1.5), "Available (0 = unlimited)": 5,
             "Fixed cost": COSTS["fixed"] * 1.5, "Cost per distance": COSTS["var"] * 1.25}]),
            num_rows="dynamic", hide_index=True, key="types_editor", width="stretch")
        st.markdown("**Search settings**")
        s7, s8, s9 = st.columns(3)
        tlim = s7.slider("Time limit (seconds)", 1, int(HARD_TIME_LIMIT_S), int(DEFAULTS.time_limit_s))
        seed = s8.number_input("Random seed", min_value=0, value=int(DEFAULTS.seed), step=1)
        no_imp = s9.number_input("Stop after N kicks without improvement (0 = off)", min_value=0, value=0, step=1000)
        name = st.text_input("Scenario name (optional)", "")
        go_btn = st.form_submit_button("▶ Run scenario", type="primary")
    if go_btn:
        problems = []
        types = None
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
        try:
            sinst = scenario_instance(inst, capacity=planning_cap, demand_scale_pct=float(dscale),
                                      excluded_ids=excluded)
        except VRPParseError as e:
            problems.append(str(e))
        if problems:
            for p in problems:
                st.error(f"Scenario not solvable as specified: {p}")
        else:
            st.session_state["scn_counter"] += 1
            label = name.strip() or f"Scenario {st.session_state['scn_counter']}"
            existing = {r["label"] for r in st.session_state["scenarios"]} | {BENCH_LABEL}
            while label in existing:
                label += "*"
            unserved = sum(int(math.ceil(d * dscale / 100.0 - 1e-9))
                           for nid, d in zip(inst.node_ids, inst.demands) if nid in set(excluded))
            notes = [("types " + ", ".join(f"{t.name} {t.capacity}" for t in types)) if types else f"capacity {cap_s}",
                     f"plan to ≤{buf}%", f"demand {dscale}%",
                     f"fleet cap {fleet_cap}" if fleet_cap else "unlimited fleet",
                     f"route limit {int(max_rd)}" if lim_dist else "no route limit",
                     f"{len(excluded)} customers excluded", f"{tlim} s", f"seed {seed}"]
            res = run_with_progress(
                lambda cb: solve(sinst, time_limit=tlim, seed=int(seed), max_vehicles=fleet_cap,
                                 max_route_distance=int(max_rd) if lim_dist else None,
                                 max_no_improve=int(no_imp) or None, progress=cb),
                f"Optimising {label}")
            st.session_state["scenarios"].append({
                "label": label, "kind": "scenario", "inst": sinst, "full_inst": inst, "result": res,
                "capacity": int(cap_s) if not types else solve_cap, "buffer_pct": buf, "vehicle_types": types,
                "max_vehicles": fleet_cap, "max_route_distance": int(max_rd) if lim_dist else None,
                "unserved_demand": unserved, "notes": notes})
            st.session_state["scenarios"] = st.session_state["scenarios"][-MAX_SCENARIOS:]
            st.rerun()
    if scenarios:
        for p in scenarios:
            ok = p["kpi"]["feasible"]
            st.markdown(f"**{p['label']}** — {', '.join(p['notes'])} — "
                        + ("✅ feasible plan (validated)" if ok else "❌ no feasible plan"))
            if not ok:
                for e in p["result"]["validation"]["errors"] + p["extra_errors"]:
                    st.caption(f"• {e}")
        if bench is None:
            st.info("Run the Default Benchmark to see the side-by-side comparison.")
        else:
            st.markdown("#### Benchmark vs scenarios")
            cmp = comparison_table(bench, scenarios)
            st.dataframe(cmp, width="stretch")
            st.download_button("⬇ Scenario comparison (CSV)", cmp.to_csv().encode("utf-8"),
                               file_name="scenario_comparison.csv", mime="text/csv", key="dl_cmp")
            allp = [bench] + [p for p in scenarios if p["kpi"]["distance"]]
            g1, g2, g3 = st.columns(3)
            g1.plotly_chart(compare_bars(allp, "distance", "Total distance"), width="stretch", key="cmp_d")
            g2.plotly_chart(compare_bars(allp, "operating_cost", "Operating cost"), width="stretch", key="cmp_c")
            g3.plotly_chart(compare_bars(allp, "vehicles", "Vehicles used"), width="stretch", key="cmp_v")
            st.caption("For a visual route overlay, open the Route map tab, pick a scenario and overlay the benchmark.")
        if st.button("Clear all scenarios", key="clear_scn"):
            st.session_state["scenarios"] = []
            st.rerun()
    else:
        st.info(f"Set the conditions above and press **Run scenario**. Up to {MAX_SCENARIOS} recent scenarios are kept.")

# ---------------------------------------------------------------------------------------
# 6. insights
# ---------------------------------------------------------------------------------------
with tabs[5]:
    st.subheader("Managerial insights")
    plan = plan_picker("ins_plan")
    if plan is not None:
        ins = insights(plan["inst"], plan["result"], plan["table"], plan["capacity"])
        st.markdown("##### Key findings")
        for s in ins["findings"]:
            st.markdown(f"- {s}")
        a, b = st.columns(2)
        with a:
            st.markdown("##### Longest routes (bottlenecks)")
            for s in ins["bottlenecks"] or ["None"]:
                st.markdown(f"- {s}")
        with b:
            st.markdown("##### Under-utilised vehicles (< 60% loaded)")
            for s in ins["underused"] or ["None — every vehicle is at least 60% loaded."]:
                st.markdown(f"- {s}")
        st.markdown("##### Suggested interventions")
        for s in ins["actions"]:
            st.markdown(f"- {s}")
        st.caption("All statements are computed from the uploaded data and the validated plan shown.")

# ---------------------------------------------------------------------------------------
# 7. assumptions
# ---------------------------------------------------------------------------------------
with tabs[6]:
    st.subheader("Modelling assumptions")
    st.markdown(f"""
- **Problem:** classical single-depot Capacitated Vehicle Routing Problem (CVRP). One depot (node {inst.depot_id}), identical vehicles in the benchmark.
- **Objective:** minimise total travel distance. Each edge is the TSPLIB EUC_2D integer
  `floor(√((xᵢ−xⱼ)² + (yᵢ−yⱼ)²) + 0.5)`, including depot-to-first and last-to-depot legs; the total is the sum of integer edges.
  Distances are straight-line on the supplied coordinates, not road distances.
- **Constraints:** every customer visited exactly once (no split deliveries); every route starts and ends at the depot;
  route load ≤ vehicle capacity. No time windows.
- **Default Benchmark Mode:** capacity from the file ({inst.capacity}), unlimited fleet, 30-second limit, seed 42, identical
  algorithm settings for every instance.
- **Operating cost** = fixed cost × vehicles + cost per distance unit × distance. It is reported only; the benchmark
  objective remains distance. Cost figures are user-entered assumptions.
- **Scenarios (hypothetical):** capacity, load buffer, demand scaling (rounded up), fleet cap, route-distance limit,
  excluded customers (their demand is reported as unserved), tiered vehicle types, time limit, seed, early stop.
  With tiered types the routes are optimised for distance using the largest type's capacity, then each route is assigned
  the cheapest available type that can carry its load (greedy, largest loads first); if the assignment fails the plan is
  reported as not feasible. If no feasible plan is found under limits, that is *not* proof that none exists.
- **Feasibility label:** a plan is labelled feasible only if the independent validator (separate code, recomputing distances
  from coordinates) confirms coverage, node IDs, depot start/end, loads, scenario limits and the exact distance.
""")
    st.subheader("Solution method (implemented from scratch)")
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
    if bench:
        st.markdown("**Benchmark run settings**")
        st.json(bench["result"]["settings"], expanded=False)

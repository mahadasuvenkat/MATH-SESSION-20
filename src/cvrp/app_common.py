"""Shared Streamlit helpers for the multipage app (state, plan building, pickers, KPI blocks).

Per-session data lives only in ``st.session_state``. The per-run context (instance, built
plans, cost assumptions) is rebuilt by ``app.py`` on every run and stored under ``_ctx`` so
the page scripts in ``views/`` can read it; nothing is kept in module globals (which would
be shared between sessions).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

import streamlit as st

from . import ui
from .analytics import kpis, route_table
from .scenarios import VehicleType, assign_vehicle_types, operating_cost
from .validator import validate_solution

STATE_KEYS = ("file_id", "inst", "parse_error", "bench", "scenarios", "scn_counter", "construction_cmp")
MAX_SCENARIOS = 4
BENCH_LABEL = "Default Benchmark"


def reset_session_data():
    for k in STATE_KEYS:
        st.session_state.pop(k, None)


def ctx() -> Dict:
    return st.session_state.get("_ctx", {})


def run_with_progress(fn, label):
    bar = st.progress(0.0, text=label)

    def cb(frac, best):
        bar.progress(min(1.0, frac), text=f"{label} — best distance so far: {best:,}")

    res = fn(cb)
    bar.empty()
    return res


def build_plan(rec, costs):
    """Turn a stored run record into a display plan (tables, KPIs, costs) for this run."""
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


def available_plans() -> List[Dict]:
    c = ctx()
    plans = [c["bench"]] if c.get("bench") else []
    return plans + [p for p in c.get("scenarios", []) if p["result"]["routes"]]


def require_instance(crumbs: List[str]) -> Optional[object]:
    """Top bar + upload prompt / parse error. Returns the instance or None."""
    c = ctx()
    inst = c.get("inst")
    status = status_pill()
    ui.topbar(crumbs, [status])
    if c.get("parse_error"):
        st.error(f"**This file cannot be used:** {c['parse_error']}")
        st.caption("Fix the file and upload it again. Expected: TSPLIB CVRP format with EUC_2D coordinates.")
        return None
    if inst is None:
        ui.empty("Upload a CVRP instance to begin — use “Instance file” in the left sidebar. "
                 "Any standard TSPLIB/CVRPLIB .vrp file (EUC_2D) works; no instance files are bundled.")
        st.markdown("")
        st.markdown(
            "**What this tool does**\n"
            "- Builds a minimum-distance delivery plan from one depot within a 30-second optimisation limit "
            "(own heuristic: savings → local search → kicks).\n"
            "- Independently verifies every plan (each customer exactly once, routes start/end at the depot, "
            "loads within capacity, distance recomputed from coordinates).\n"
            "- Compares hypothetical what-if scenarios with the Default Benchmark and exports the results.")
        return None
    return inst


def status_pill():
    c = ctx()
    b = c.get("bench")
    if c.get("inst") is None:
        return ("No instance loaded", "#6E6E76")
    if b is None:
        return ("Benchmark not run", "#6E6E76")
    if b["kpi"]["feasible"]:
        return (f"Benchmark verified · {b['kpi']['distance']:,}", ui.GOOD)
    return ("Benchmark not feasible", ui.BAD)


def plan_picker(key, plans=None, label="Plan to display"):
    plans = plans if plans is not None else available_plans()
    if not plans:
        st.info("Run the **Default Benchmark** first (Route Planning page).")
        return None
    labels = [p["label"] for p in plans]
    plan = plans[labels.index(st.selectbox(label, labels, key=key))]
    if plan["kind"] == "scenario":
        st.warning("⚠️ **Hypothetical scenario plan** — not the benchmark result.")
    return plan


def kpi_metrics(plan):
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

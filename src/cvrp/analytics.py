"""Descriptive analytics for a solved plan: KPIs, route tables, comparisons, insights, exports.

Everything is derived from the parsed instance and the validated solution; nothing is
hard-coded. Distances are the validator's recomputed integer EUC_2D distances.
"""
from __future__ import annotations

import json
import math
from typing import Dict, List, Optional

import pandas as pd

from .validator import euc2d


def route_table(inst, result, physical_capacity: Optional[int] = None,
                route_capacities: Optional[List[int]] = None,
                vehicle_types: Optional[List[Optional[str]]] = None,
                route_costs: Optional[List[float]] = None) -> pd.DataFrame:
    cap = physical_capacity or inst.capacity
    v = result["validation"]
    rows = []
    for k, r in enumerate(result["routes"], start=1):
        load = v["route_loads"][k - 1]
        ck = route_capacities[k - 1] if route_capacities else cap
        row = {"Vehicle": k}
        if vehicle_types:
            row["Vehicle type"] = vehicle_types[k - 1] or "unassigned"
        row.update({
            "Stops": len(r) - 2,
            "Distance": v["route_distances"][k - 1],
            "Load": load,
            "Capacity": ck,
            "Utilisation %": round(100.0 * load / ck, 1) if ck else 0.0,
            "Slack": ck - load,
        })
        if route_costs is not None:
            row["Route cost"] = round(route_costs[k - 1], 2)
        row["Visit sequence"] = " → ".join(map(str, r))
        rows.append(row)
    return pd.DataFrame(rows)


def kpis(result, table: pd.DataFrame, operating_cost: Optional[float] = None,
         unserved_demand: int = 0, customers_served: Optional[int] = None) -> Dict:
    base = {"feasible": bool(result["feasible"]), "runtime": result["elapsed_s"],
            "time_to_best": result["time_to_best_s"], "operating_cost": operating_cost,
            "unserved_demand": unserved_demand, "customers_served": customers_served}
    if table.empty:
        base.update(distance=None, vehicles=0, avg_route=None, avg_util=None, peak_util=None,
                    min_util=None)
        return base
    base.update(
        distance=result["total_distance"],
        vehicles=result["vehicles_used"],
        avg_route=float(table["Distance"].mean()),
        avg_util=float(table["Utilisation %"].mean()),
        peak_util=float(table["Utilisation %"].max()),
        min_util=float(table["Utilisation %"].min()),
    )
    return base


def stop_details(inst, route_ids: List[int]) -> List[Dict]:
    """Per-stop rows for one route: cumulative load and leg distance."""
    idx = {nid: i for i, nid in enumerate(inst.node_ids)}
    out, load, cum = [], 0, 0
    for pos, nid in enumerate(route_ids):
        i = idx[nid]
        seg = 0 if pos == 0 else euc2d(inst.coords[idx[route_ids[pos - 1]]], inst.coords[i])
        cum += seg
        load += inst.demands[i]
        out.append({"Stop #": pos, "Node ID": nid, "Demand": inst.demands[i],
                    "Cumulative load": load, "Leg distance": seg,
                    "Cumulative distance": cum, "x": inst.coords[i][0], "y": inst.coords[i][1]})
    return out


def _fmt(x, nd=1):
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:,.{nd}f}"
    return f"{x:,}" if isinstance(x, int) else str(x)


def comparison_table(base: Dict, others: List[Dict]) -> pd.DataFrame:
    """Side-by-side metrics with deltas against ``base`` (normally the Default Benchmark)."""
    def col(p):
        k = p["kpi"]
        return {
            "Feasible (validated)": "Yes" if k["feasible"] else "No",
            "Total distance": _fmt(k["distance"]),
            "Total operating cost": _fmt(k["operating_cost"], 2),
            "Vehicles used": _fmt(k["vehicles"]),
            "Customers served": _fmt(k["customers_served"]),
            "Unserved demand (excluded)": _fmt(k["unserved_demand"]),
            "Vehicle capacity": p.get("capacity_label", _fmt(p["capacity"])),
            "Avg utilisation %": _fmt(k["avg_util"]),
            "Peak utilisation %": _fmt(k["peak_util"]),
            "Avg route distance": _fmt(k["avg_route"]),
            "Runtime (s)": _fmt(k["runtime"], 2),
            "Best found at (s)": _fmt(k["time_to_best"], 2),
        }
    df = pd.DataFrame({p["label"]: col(p) for p in [base] + others})
    b = base["kpi"]

    def delta(new, old, pct=True, nd=0):
        if new is None or old is None:
            return "n/a"
        d = new - old
        s = f"{d:+,.{nd}f}"
        if pct and old:
            s += f" ({100.0 * d / old:+.2f}%)"
        return s

    for p in others:
        k = p["kpi"]
        df.loc["Δ distance", p["label"]] = delta(k["distance"], b["distance"])
        df.loc["Δ operating cost", p["label"]] = delta(k["operating_cost"], b["operating_cost"], nd=2)
        df.loc["Δ vehicles", p["label"]] = delta(k["vehicles"] if k["distance"] else None, b["vehicles"], pct=False)
        df.loc["Δ avg utilisation (pts)", p["label"]] = delta(k["avg_util"], b["avg_util"], pct=False, nd=1)
    for row in ("Δ distance", "Δ operating cost", "Δ vehicles", "Δ avg utilisation (pts)"):
        if row in df.index:
            df.loc[row, base["label"]] = "— (reference)"
    return df.fillna("—")


def insights(inst, result, table: pd.DataFrame, physical_capacity: Optional[int] = None) -> Dict[str, List[str]]:
    """Dynamically computed managerial findings and suggested interventions."""
    if table.empty or not result["feasible"]:
        return {"findings": ["No validated feasible plan is available, so no insights are computed."],
                "bottlenecks": [], "underused": [], "actions": []}
    cap = physical_capacity or inst.capacity
    total = result["total_distance"]
    nveh = len(table)
    lb = math.ceil(inst.total_demand / cap)
    util = table["Utilisation %"]
    dist = table["Distance"]
    findings, bottlenecks, underused, actions = [], [], [], []

    findings.append(
        f"The plan serves all {inst.n_customers} customers in this plan (total demand {inst.total_demand:,}) with "
        f"{nveh} vehicles and {total:,} distance units. Capacity arithmetic alone requires at least "
        f"{lb} vehicles of capacity {cap}, so the plan uses {nveh - lb} more than that floor.")
    fleet_util = 100.0 * inst.total_demand / max(1, int(table["Capacity"].sum()))
    findings.append(f"Fleet-wide, {fleet_util:.1f}% of the dispatched capacity is used "
                    f"(route utilisation ranges {util.min():.0f}%–{util.max():.0f}%).")
    tight = int((util >= 95).sum())
    if tight:
        findings.append(f"Capacity is tight: {tight} of {nveh} vehicles ({100 * tight / nveh:.0f}%) "
                        "are loaded to 95% or more, leaving little room for demand surprises.")
    idx = {nid: i for i, nid in enumerate(inst.node_ids)}
    legs = sum(euc2d(inst.coords[0], inst.coords[idx[r[1]]]) + euc2d(inst.coords[idx[r[-2]]], inst.coords[0])
               for r in result["routes"])
    leg_share = 100.0 * legs / total
    findings.append(f"Travel between the depot and the first/last customer of each route accounts for "
                    f"{leg_share:.0f}% of total distance.")
    mean_d = dist.mean()
    for _, row in table.sort_values("Distance", ascending=False).head(3).iterrows():
        bottlenecks.append(
            f"Vehicle {int(row['Vehicle'])}: {int(row['Distance']):,} units "
            f"({100 * row['Distance'] / total:.1f}% of total, {row['Distance'] / mean_d:.1f}× the average route), "
            f"{int(row['Stops'])} stops, {row['Utilisation %']:.0f}% loaded.")
    cv = float(dist.std(ddof=0) / mean_d) if mean_d else 0.0
    if cv > 0.35:
        findings.append(f"Route lengths are uneven (coefficient of variation {cv:.2f}); driver workloads differ "
                        "substantially because the objective is total distance only. A route-distance limit "
                        "scenario shows the cost of evening them out.")
    low_thr = 60.0
    low = table[util < low_thr].sort_values("Utilisation %")
    for _, row in low.iterrows():
        underused.append(f"Vehicle {int(row['Vehicle'])}: {row['Utilisation %']:.0f}% loaded "
                         f"({int(row['Slack'])} units spare), {int(row['Stops'])} stops, "
                         f"{int(row['Distance']):,} distance units.")
    if nveh > lb:
        actions.append(f"Fleet sizing: {int(table['Slack'].sum()):,} units of capacity travel empty in total. Test a "
                       f"fleet cap between {lb} and {nveh - 1} vehicles in the scenario tab to see the distance "
                       "cost of running fewer vehicles.")
    if tight / nveh >= 0.5:
        actions.append("Demand risk: most vehicles are almost full. Test a capacity buffer (e.g. plan to 90% "
                       "load) or 5–10% demand growth in the scenario tab before committing to this plan.")
    if not low.empty:
        actions.append(f"Consolidation: {len(low)} vehicle(s) run below {low_thr:.0f}% load — candidates for a "
                       "smaller vehicle type (test tiered vehicle types), merging, or absorbing new customers.")
    if leg_share >= 30:
        actions.append(f"Depot location: {leg_share:.0f}% of distance is depot access/return travel. Larger "
                       "vehicles (fewer trips) or a satellite depot nearer the customer mass would cut these legs.")
    if not actions:
        actions.append("The plan is balanced on the indicators tracked here; no immediate intervention is flagged.")
    return {"findings": findings, "bottlenecks": bottlenecks, "underused": underused, "actions": actions}


def plan_json(plan: Dict) -> str:
    """Exportable JSON for one plan (routes, metrics, settings, validation)."""
    r = plan["result"]
    payload = {
        "plan": plan["label"], "kind": plan["kind"], "instance": r["instance_name"],
        "feasible_validated": r["feasible"], "total_distance": r["total_distance"],
        "vehicles_used": r["vehicles_used"], "operating_cost": plan["kpi"]["operating_cost"],
        "elapsed_s": r["elapsed_s"], "time_to_best_s": r["time_to_best_s"],
        "stop_reason": r["stop_reason"], "scenario_settings": plan.get("notes", []),
        "solver_settings": r["settings"], "validation_errors": r["validation"]["errors"],
        "vehicles": plan["table"].to_dict(orient="records"),
        "routes": r["routes"], "convergence": r["convergence"],
    }
    return json.dumps(payload, indent=1, ensure_ascii=False)

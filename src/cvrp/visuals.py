"""Plotly figure builders for the dashboard.

Categorical colours follow a fixed order and are assigned by vehicle number, so a vehicle
keeps its colour when others are filtered out. Text uses neutral inks, never series colours.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go

from .analytics import stop_details

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MUTED = "#c2c2c2"
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
BENCH_COLOR, SCEN_COLOR = PALETTE[0], PALETTE[1]


def color_for(vehicle: int) -> str:
    return PALETTE[(vehicle - 1) % len(PALETTE)]


def _base_layout(fig, title, height, x_title=None, y_title=None):
    fig.update_layout(title=dict(text=title, font=dict(color=INK, size=15)), height=height,
                      plot_bgcolor="white", paper_bgcolor="white",
                      margin=dict(l=10, r=10, t=45, b=10), font=dict(color=INK2),
                      legend=dict(itemsizing="constant", font=dict(color=INK2)))
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=MUTED, title=x_title)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=MUTED, title=y_title)
    return fig


def route_map(plan: Dict, shown: List[int], focus: Optional[int] = None, arrows: bool = False,
              overlay: Optional[Dict] = None, size_by_demand: bool = True) -> go.Figure:
    inst = plan["inst"]
    routes = plan["result"]["routes"]
    cap_list = list(plan["table"]["Capacity"]) if not plan["table"].empty else []
    fig = go.Figure()
    # every customer of the uploaded instance (excluded customers of a scenario included, as hollow)
    full = plan.get("full_inst", inst)
    in_plan = set(inst.node_ids)
    maxd = max(full.demands[1:]) or 1
    sizes = [5 + 9 * d / maxd if size_by_demand else 6 for d in full.demands[1:]]
    served = [i for i, nid in enumerate(full.node_ids) if i > 0 and nid in in_plan]
    excluded = [i for i, nid in enumerate(full.node_ids) if i > 0 and nid not in in_plan]
    for idxs, name, sym in ((served, "Customers (size = demand)", "circle"),
                            (excluded, "Excluded in this scenario", "circle-open")):
        if not idxs:
            continue
        fig.add_trace(go.Scatter(
            x=[full.coords[i][0] for i in idxs], y=[full.coords[i][1] for i in idxs], mode="markers",
            marker=dict(size=[sizes[i - 1] for i in idxs], color=MUTED, symbol=sym,
                        line=dict(color="white" if sym == "circle" else INK2, width=1)),
            name=name, customdata=[[full.node_ids[i], full.demands[i]] for i in idxs],
            hovertemplate="Customer %{customdata[0]}<br>Demand %{customdata[1]}<extra></extra>"))
    if overlay is not None:  # reference plan drawn underneath as dashed grey lines
        xs, ys = [], []
        oinst = overlay["inst"]
        idx = {nid: i for i, nid in enumerate(oinst.node_ids)}
        for r in overlay["result"]["routes"]:
            for nid in r:
                xs.append(oinst.coords[idx[nid]][0])
                ys.append(oinst.coords[idx[nid]][1])
            xs.append(None)
            ys.append(None)
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name=f"{overlay['label']} (overlay)",
                                 line=dict(color=INK2, width=1.2, dash="dash"), opacity=0.6,
                                 hoverinfo="skip"))
    annotations = []
    for v in shown:
        stops = stop_details(inst, routes[v - 1])
        col = color_for(v)
        dim = focus is not None and v != focus
        seq = " → ".join(str(s["Node ID"]) for s in stops)
        short_seq = seq if len(seq) < 150 else seq[:147] + "…"
        capv = cap_list[v - 1] if cap_list else plan["capacity"]
        fig.add_trace(go.Scatter(
            x=[s["x"] for s in stops], y=[s["y"] for s in stops], mode="lines+markers",
            line=dict(color=MUTED if dim else col, width=1 if dim else (3 if focus else 2)),
            marker=dict(size=4 if dim else 7, color=MUTED if dim else col, line=dict(color="white", width=1)),
            opacity=0.45 if dim else 1.0, name=f"Vehicle {v}",
            customdata=[[v, s["Stop #"], s["Node ID"], s["Demand"], s["Cumulative load"],
                         s["Leg distance"], s["Cumulative distance"]] for s in stops],
            hovertemplate=("<b>Vehicle %{customdata[0]}</b> · stop %{customdata[1]}<br>"
                           "Customer %{customdata[2]} · demand %{customdata[3]}<br>"
                           f"Load so far %{{customdata[4]}} / {capv}<br>"
                           "Leg distance %{customdata[5]} · cumulative %{customdata[6]}<br>"
                           f"<span style='font-size:10px'>Sequence: {short_seq}</span><extra></extra>")))
        if arrows and not dim:
            for a, b in zip(stops, stops[1:]):
                if (a["x"], a["y"]) == (b["x"], b["y"]):
                    continue
                annotations.append(dict(x=b["x"], y=b["y"], ax=a["x"], ay=a["y"], xref="x", yref="y",
                                        axref="x", ayref="y", showarrow=True, arrowhead=3,
                                        arrowsize=1.1, arrowwidth=1.4, arrowcolor=col,
                                        standoff=4, startstandoff=4, text=""))
    dx, dy = inst.coords[0]
    fig.add_trace(go.Scatter(x=[dx], y=[dy], mode="markers", name="Depot",
                             marker=dict(symbol="square", size=16, color=INK, line=dict(color="white", width=2)),
                             hovertemplate=f"<b>Depot</b> (node {inst.depot_id})<extra></extra>"))
    _base_layout(fig, f"{plan['label']}: {len(shown)} of {len(routes)} vehicles shown", 680, "x", "y")
    fig.update_yaxes(scaleanchor="x", scaleratio=1)
    if annotations:
        fig.update_layout(annotations=annotations)
    return fig


def convergence_figure(result: Dict, x_axis: str = "time") -> go.Figure:
    conv = pd.DataFrame(result["convergence"], columns=["Seconds", "Best distance", "Kick"])
    end_x = result["elapsed_s"] if x_axis == "time" else result["iterations"]
    xcol = "Seconds" if x_axis == "time" else "Kick"
    last = conv.iloc[-1].to_dict()
    last[xcol] = end_x
    conv = pd.concat([conv, pd.DataFrame([last])], ignore_index=True)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=conv[xcol], y=conv["Best distance"], mode="lines", name="Best feasible",
                             line=dict(color=BENCH_COLOR, width=2, shape="hv"),
                             hovertemplate=("%{x:,.2f} s" if x_axis == "time" else "kick %{x:,}")
                             + "<br>best distance %{y:,}<extra></extra>"))
    refs = [("Clarke-Wright start" if result["construction_method"] == "clarke_wright"
             else f"{result['construction_method'].replace('_', ' ').title()} start", result["construction_distance"]),
            ("After first local search", result["after_local_search_distance"])]
    for name, val in refs:
        if val is not None:
            fig.add_hline(y=val, line=dict(color=MUTED, width=1, dash="dot"),
                          annotation_text=f"{name}: {val:,}", annotation_font_color=INK2,
                          annotation_position="top right")
    _base_layout(fig, "Best feasible distance vs computational effort", 340,
                 "Elapsed seconds" if x_axis == "time" else "Kicks (perturbation iterations)", "Total distance")
    fig.update_layout(hovermode="x unified", showlegend=False)
    return fig


def fleet_bars(table: pd.DataFrame) -> go.Figure:
    """Utilisation per vehicle, coloured by vehicle; capacity line at 100%."""
    fig = go.Figure(go.Bar(
        x=table["Vehicle"], y=table["Utilisation %"], marker_color=[color_for(v) for v in table["Vehicle"]],
        customdata=table[["Load", "Capacity", "Distance", "Stops"]].values,
        hovertemplate=("Vehicle %{x}<br>Utilisation %{y:.1f}%<br>Load %{customdata[0]} / %{customdata[1]}"
                       "<br>Distance %{customdata[2]:,} · %{customdata[3]} stops<extra></extra>")))
    fig.add_hline(y=100, line=dict(color=INK2, width=1, dash="dot"))
    _base_layout(fig, "Capacity utilisation by vehicle (%)", 300, "Vehicle", "Utilisation %")
    fig.update_layout(bargap=0.15)
    return fig


def distance_bars(table: pd.DataFrame) -> go.Figure:
    mean = table["Distance"].mean()
    fig = go.Figure(go.Bar(x=table["Vehicle"], y=table["Distance"],
                           marker_color=[color_for(v) for v in table["Vehicle"]],
                           hovertemplate="Vehicle %{x}<br>Route distance %{y:,}<extra></extra>"))
    fig.add_hline(y=mean, line=dict(color=INK2, width=1, dash="dot"),
                  annotation_text=f"average {mean:,.0f}", annotation_font_color=INK2)
    _base_layout(fig, "Route distance by vehicle", 300, "Vehicle", "Distance")
    fig.update_layout(bargap=0.15)
    return fig


def compare_bars(plans: List[Dict], metric: str, title: str) -> go.Figure:
    labels = [p["label"] for p in plans]
    vals = [p["kpi"][metric] for p in plans]
    colors = [BENCH_COLOR if p["kind"] == "benchmark" else SCEN_COLOR for p in plans]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors,
                           text=[("—" if v is None else f"{v:,.0f}") for v in vals], textposition="outside",
                           textfont=dict(color=INK2),
                           hovertemplate="%{x}<br>" + title + " %{y:,.2f}<extra></extra>"))
    _base_layout(fig, f"{title} (blue = benchmark, orange = scenario)", 320)
    return fig


def savings_figure(log_df: pd.DataFrame) -> go.Figure:
    """Clarke-Wright merges in acceptance order: saving per merge and cumulative saving."""
    fig = go.Figure()
    fig.add_trace(go.Bar(x=log_df["Merge #"], y=log_df["Saving"], marker_color=BENCH_COLOR, name="Saving",
                         hovertemplate="Merge %{x}<br>customers %{customdata[0]} + %{customdata[1]}"
                                       "<br>saving %{y:,}<extra></extra>",
                         customdata=log_df[["Customer i", "Customer j"]].values))
    _base_layout(fig, "Saving of each accepted Clarke-Wright merge (largest first)", 300,
                 "Merge (in acceptance order)", "Distance saved")
    fig.update_layout(bargap=0.05, showlegend=False)
    return fig

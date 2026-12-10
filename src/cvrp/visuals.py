"""Plotly figure builders (dark console theme).

Map convention: every route is drawn in a muted grey; the selected route is drawn in the
accent yellow with numbered stops (optionally all routes can be coloured by vehicle using the
fixed categorical order — colour follows the vehicle number, never its rank).
"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go

from .analytics import stop_details

# validated dark-mode categorical steps (fixed order)
PALETTE = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
ACCENT = "#F5D547"
SURFACE = "#101013"
PAPER = "#131316"
GRID = "#1E1E23"
AXIS = "#2A2A30"
INK = "#E7E7EA"
INK2 = "#9C9CA3"
ROUTE_MUTED = "#55555D"
CUSTOMER = "#3E3E46"
DEPOT = "#338CED"
BENCH_COLOR, SCEN_COLOR = PALETTE[0], PALETTE[1]
HOVER = dict(bgcolor="#1D1D22", bordercolor="#33333A", font=dict(color=INK, size=12))


def color_for(vehicle: int) -> str:
    return PALETTE[(vehicle - 1) % len(PALETTE)]


def _dark(fig, title, height, x_title=None, y_title=None, surface=PAPER):
    fig.update_layout(title=dict(text=title, font=dict(color=INK, size=14), x=0.01), height=height,
                      plot_bgcolor=surface, paper_bgcolor=PAPER, font=dict(color=INK2, size=12),
                      margin=dict(l=10, r=10, t=44, b=10), hoverlabel=HOVER,
                      legend=dict(itemsizing="constant", font=dict(color=INK2)))
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=AXIS, title=x_title, tickfont=dict(color=INK2))
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=AXIS, title=y_title, tickfont=dict(color=INK2))
    return fig


def _pill(x, y, text, bg, fg="#111111", ax=0, ay=-26, border=None):
    return dict(x=x, y=y, text=f"<b>{text}</b>", showarrow=True, arrowhead=0, arrowwidth=1, arrowcolor=bg,
                ax=ax, ay=ay, bgcolor=bg, bordercolor=border or bg, borderwidth=1, borderpad=4,
                font=dict(color=fg, size=11), xref="x", yref="y")


def route_map(plan: Dict, shown: List[int], focus: Optional[int] = None, arrows: bool = False,
              overlay: Optional[Dict] = None, color_all: bool = False, height: int = 720) -> go.Figure:
    inst = plan["inst"]
    routes = plan["result"]["routes"]
    caps = list(plan["table"]["Capacity"]) if not plan["table"].empty else []
    full = plan.get("full_inst", inst)
    in_plan = set(inst.node_ids)
    maxd = max(full.demands[1:]) or 1
    fig = go.Figure()
    served = [i for i, nid in enumerate(full.node_ids) if i > 0 and nid in in_plan]
    excluded = [i for i, nid in enumerate(full.node_ids) if i > 0 and nid not in in_plan]
    for idxs, sym, col in ((served, "circle", CUSTOMER), (excluded, "x-thin-open", BAD_X)):
        if idxs:
            fig.add_trace(go.Scatter(
                x=[full.coords[i][0] for i in idxs], y=[full.coords[i][1] for i in idxs], mode="markers",
                marker=dict(size=[4 + 7 * full.demands[i] / maxd for i in idxs], color=col, symbol=sym,
                            line=dict(width=1, color=col)),
                customdata=[[full.node_ids[i], full.demands[i]] for i in idxs], showlegend=False,
                hovertemplate=("Customer %{customdata[0]}<br>Demand %{customdata[1]}"
                               + ("<br><i>excluded in this scenario</i>" if sym != "circle" else "")
                               + "<extra></extra>")))
    if overlay is not None:
        xs, ys = [], []
        oi = overlay["inst"]
        idx = {nid: i for i, nid in enumerate(oi.node_ids)}
        for r in overlay["result"]["routes"]:
            for nid in r:
                xs.append(oi.coords[idx[nid]][0])
                ys.append(oi.coords[idx[nid]][1])
            xs.append(None)
            ys.append(None)
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="#8A8A92", width=1, dash="dot"),
                                 opacity=0.7, hoverinfo="skip", showlegend=False))
    annotations = []
    order = [v for v in shown if v != focus] + ([focus] if focus in shown else [])
    for v in order:
        stops = stop_details(inst, routes[v - 1])
        sel = v == focus
        col = ACCENT if sel else (color_for(v) if color_all else ROUTE_MUTED)
        if focus is not None and not sel and color_all:
            col = ROUTE_MUTED
        seq = " → ".join(str(s["Node ID"]) for s in stops)
        short = seq if len(seq) < 140 else seq[:137] + "…"
        capv = caps[v - 1] if caps else plan["capacity"]
        fig.add_trace(go.Scatter(
            x=[s["x"] for s in stops], y=[s["y"] for s in stops],
            mode="lines+markers+text" if sel else "lines+markers",
            line=dict(color=col, width=3.2 if sel else (1.8 if color_all else 1.3), shape="linear"),
            marker=dict(size=[0] + [17] * (len(stops) - 2) + [0] if sel else 4, color=col,
                        line=dict(color=SURFACE, width=1.5 if sel else 0)),
            text=[""] + [str(i) for i in range(1, len(stops) - 1)] + [""] if sel else None,
            textfont=dict(color="#111111", size=9), textposition="middle center",
            opacity=1.0 if sel or focus is None else 0.55, showlegend=False, name=f"Vehicle {v}",
            customdata=[[v, s["Stop #"], s["Node ID"], s["Demand"], s["Cumulative load"], s["Leg distance"],
                         s["Cumulative distance"]] for s in stops],
            hovertemplate=("<b>Vehicle %{customdata[0]}</b> · stop %{customdata[1]}<br>"
                           "Customer %{customdata[2]} · demand %{customdata[3]}<br>"
                           f"Load so far %{{customdata[4]}} / {capv}<br>"
                           "Leg %{customdata[5]} · cumulative %{customdata[6]}<br>"
                           f"<span style='font-size:10px;color:{INK2}'>{short}</span><extra></extra>")))
        if sel and len(stops) > 2:
            mid = stops[len(stops) // 2]
            total = stops[-1]["Cumulative distance"]
            annotations.append(_pill(mid["x"], mid["y"], f"Vehicle {v} · {total:,} · {len(stops) - 2} stops",
                                     ACCENT, ay=-34))
            last = stops[-2]
            annotations.append(_pill(last["x"], last["y"], f"Last stop · {last['Node ID']}", "#1D1D22", INK,
                                     ay=24, border="#3A3A40"))
        if arrows and (sel or focus is None):
            for a, b in zip(stops, stops[1:]):
                if (a["x"], a["y"]) != (b["x"], b["y"]):
                    annotations.append(dict(x=b["x"], y=b["y"], ax=a["x"], ay=a["y"], xref="x", yref="y",
                                            axref="x", ayref="y", showarrow=True, arrowhead=2, arrowsize=1,
                                            arrowwidth=1.3, arrowcolor=col, standoff=7, startstandoff=7, text=""))
    dx, dy = inst.coords[0]
    fig.add_trace(go.Scatter(x=[dx], y=[dy], mode="markers", showlegend=False,
                             marker=dict(size=15, color=DEPOT, line=dict(color="#FFFFFF", width=2.5)),
                             hovertemplate=f"<b>Depot</b> · node {inst.depot_id}<extra></extra>"))
    annotations.append(_pill(dx, dy, f"Depot · node {inst.depot_id}", "#1D1D22", INK, ay=-28, border="#3A3A40"))
    _dark(fig, "", height, surface=SURFACE)
    fig.update_layout(margin=dict(l=0, r=0, t=0, b=0), annotations=annotations, dragmode="pan",
                      paper_bgcolor=SURFACE)
    fig.update_xaxes(showgrid=True, gridcolor="#17171B", showticklabels=False, linecolor=SURFACE, title=None)
    fig.update_yaxes(showgrid=True, gridcolor="#17171B", showticklabels=False, linecolor=SURFACE, title=None,
                     scaleanchor="x", scaleratio=1)
    return fig


BAD_X = "#EB6263"


def convergence_figure(result: Dict, x_axis: str = "time") -> go.Figure:
    conv = pd.DataFrame(result["convergence"], columns=["Seconds", "Best distance", "Kick"])
    xcol = "Seconds" if x_axis == "time" else "Kick"
    last = conv.iloc[-1].to_dict()
    last[xcol] = result["elapsed_s"] if x_axis == "time" else result["iterations"]
    conv = pd.concat([conv, pd.DataFrame([last])], ignore_index=True)
    fig = go.Figure(go.Scatter(x=conv[xcol], y=conv["Best distance"], mode="lines",
                               line=dict(color=ACCENT, width=2, shape="hv"),
                               hovertemplate=("%{x:,.2f} s" if x_axis == "time" else "kick %{x:,}")
                               + "<br>best distance %{y:,}<extra></extra>"))
    start = result["construction_method"].replace("_", " ").title()
    for name, val in ((f"{start} start", result["construction_distance"]),
                      ("After first local search", result["after_local_search_distance"])):
        if val is not None:
            fig.add_hline(y=val, line=dict(color="#4A4A52", width=1, dash="dot"),
                          annotation_text=f"{name}: {val:,}", annotation_font_color=INK2,
                          annotation_position="top right")
    _dark(fig, "Best feasible distance vs computational effort", 340,
          "Elapsed seconds" if x_axis == "time" else "Kicks (perturbation iterations)", "Total distance")
    fig.update_layout(hovermode="x unified", showlegend=False)
    return fig


def fleet_bars(table: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Bar(
        x=table["Vehicle"], y=table["Utilisation %"], marker_color=[color_for(v) for v in table["Vehicle"]],
        marker_line_width=0, customdata=table[["Load", "Capacity", "Distance", "Stops"]].values,
        hovertemplate=("Vehicle %{x}<br>Utilisation %{y:.1f}%<br>Load %{customdata[0]} / %{customdata[1]}"
                       "<br>Distance %{customdata[2]:,} · %{customdata[3]} stops<extra></extra>")))
    fig.add_hline(y=100, line=dict(color=INK2, width=1, dash="dot"))
    _dark(fig, "Capacity utilisation by vehicle (%)", 300, "Vehicle", "Utilisation %")
    fig.update_layout(bargap=0.18)
    return fig


def distance_bars(table: pd.DataFrame) -> go.Figure:
    mean = table["Distance"].mean()
    fig = go.Figure(go.Bar(x=table["Vehicle"], y=table["Distance"], marker_line_width=0,
                           marker_color=[color_for(v) for v in table["Vehicle"]],
                           hovertemplate="Vehicle %{x}<br>Route distance %{y:,}<extra></extra>"))
    fig.add_hline(y=mean, line=dict(color=INK2, width=1, dash="dot"),
                  annotation_text=f"average {mean:,.0f}", annotation_font_color=INK2)
    _dark(fig, "Route distance by vehicle", 300, "Vehicle", "Distance")
    fig.update_layout(bargap=0.18)
    return fig


def compare_bars(plans: List[Dict], metric: str, title: str) -> go.Figure:
    labels = [p["label"] for p in plans]
    vals = [p["kpi"][metric] for p in plans]
    colors = [BENCH_COLOR if p["kind"] == "benchmark" else SCEN_COLOR for p in plans]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors, marker_line_width=0,
                           text=[("—" if v is None else f"{v:,.0f}") for v in vals], textposition="outside",
                           textfont=dict(color=INK2),
                           hovertemplate="%{x}<br>" + title + " %{y:,.2f}<extra></extra>"))
    _dark(fig, f"{title} (blue = benchmark, orange = scenario)", 320)
    return fig


def savings_figure(log_df: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Bar(x=log_df["Merge #"], y=log_df["Saving"], marker_color=ACCENT, marker_line_width=0,
                           customdata=log_df[["Customer i", "Customer j"]].values,
                           hovertemplate="Merge %{x}<br>customers %{customdata[0]} + %{customdata[1]}"
                                         "<br>saving %{y:,}<extra></extra>"))
    _dark(fig, "Saving of each accepted Clarke-Wright merge (largest first)", 300,
          "Merge (in acceptance order)", "Distance saved")
    fig.update_layout(bargap=0.05, showlegend=False)
    return fig

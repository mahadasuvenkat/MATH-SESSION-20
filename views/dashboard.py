"""Benchmark Dashboard — KPIs, fleet utilisation, route distances, convergence."""
import streamlit as st

from src.cvrp import ui
from src.cvrp.app_common import ctx, kpi_metrics, require_instance
from src.cvrp.visuals import convergence_figure, distance_bars, fleet_bars

inst = require_instance(["Operations", "Benchmark Dashboard"])
if inst is None:
    st.stop()
bench = ctx().get("bench")
ui.panel_title("Default Benchmark Mode", "Original capacity · homogeneous vehicles · unlimited fleet · total integer "
               "EUC_2D distance · no optional constraints · 30-second limit · seed 42 · fresh start every run",
               "Benchmark", "accent")
if bench is None:
    ui.empty("No benchmark yet — open Route Planning and press “Run benchmark (30 s)”.")
    st.stop()
kpi_metrics(bench)
r = bench["result"]
st.caption(f"{r['construction_method'].replace('_', ' ').title()} start {r['construction_distance']:,} "
           f"({r['construction_vehicles']} routes) → after local search {r['after_local_search_distance']:,} → final "
           f"{r['total_distance']:,} · {r['iterations']:,} kicks · stop: {r['stop_reason']} · monotonic timer, limit "
           f"{r['settings']['time_limit_s']:.0f} s.")
g1, g2 = st.columns(2)
with g1, st.container(border=True):
    st.plotly_chart(fleet_bars(bench["table"]), width="stretch", key="b_util")
with g2, st.container(border=True):
    st.plotly_chart(distance_bars(bench["table"]), width="stretch", key="b_dist")
if r["convergence"]:
    with st.container(border=True):
        st.plotly_chart(convergence_figure(r, "time"), width="stretch", key="b_conv")

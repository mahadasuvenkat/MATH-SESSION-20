"""Vehicle Breakdown — per-vehicle table, inspector and exports."""
import pandas as pd
import streamlit as st

from src.cvrp import ui
from src.cvrp.analytics import plan_json, stop_details
from src.cvrp.app_common import plan_picker, require_instance

inst = require_instance(["Operations", "Vehicle Breakdown"])
if inst is None:
    st.stop()
plan = plan_picker("tbl_plan")
if plan is None:
    st.stop()
tbl = plan["table"]
if tbl.empty:
    ui.empty("This plan has no feasible routes to show.")
    st.stop()
with st.container(border=True):
    ui.opt_head("Vehicles", f"{len(tbl)} routes · total distance {int(tbl['Distance'].sum()):,}")
    st.dataframe(tbl, hide_index=True, width="stretch", height=380, column_config={
        "Utilisation %": st.column_config.ProgressColumn("Utilisation %", min_value=0, max_value=100, format="%.1f%%"),
        "Visit sequence": st.column_config.TextColumn("Visit sequence (depot → … → depot)", width="large")})
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("⬇ Routes & metrics (CSV)", tbl.to_csv(index=False).encode("utf-8"),
                       file_name="vehicle_routes.csv", mime="text/csv", key=f"dl_csv_{plan['label']}", width="stretch")
    d2.download_button("⬇ Full plan (JSON)", plan_json(plan).encode("utf-8"), file_name="routing_plan.json",
                       mime="application/json", key=f"dl_json_{plan['label']}", width="stretch")
with st.container(border=True):
    st.markdown("##### Route inspector")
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

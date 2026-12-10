"""Managerial Insights — dynamically computed findings and interventions."""
import streamlit as st

from src.cvrp.analytics import insights
from src.cvrp.app_common import plan_picker, require_instance

inst = require_instance(["Monitoring", "Managerial Insights"])
if inst is None:
    st.stop()
plan = plan_picker("ins_plan")
if plan is None:
    st.stop()
ins = insights(plan["inst"], plan["result"], plan["table"], plan["capacity"])
with st.container(border=True):
    st.markdown("##### Key findings")
    for s in ins["findings"]:
        st.markdown(f"- {s}")
a, b = st.columns(2)
with a, st.container(border=True, height=260):
    st.markdown("##### Longest routes (bottlenecks)")
    for s in ins["bottlenecks"] or ["None"]:
        st.markdown(f"- {s}")
with b, st.container(border=True, height=260):
    st.markdown("##### Under-utilised vehicles (< 60% loaded)")
    for s in ins["underused"] or ["None — every vehicle is at least 60% loaded."]:
        st.markdown(f"- {s}")
with st.container(border=True):
    st.markdown("##### Suggested interventions")
    for s in ins["actions"]:
        st.markdown(f"- {s}")
st.caption("All statements are computed from the uploaded data and the validated plan shown.")

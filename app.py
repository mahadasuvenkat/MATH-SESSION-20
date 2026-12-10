"""Streamlit decision-support app for the Capacitated Vehicle Routing Problem (CVRP) — entry point.

Uploads are parsed in memory and kept only in this browser session's ``st.session_state``;
nothing is written to disk, logged, cached across sessions or sent to external services.
The optimisation engine is the same ``src.cvrp.solver.solve`` used by ``solver.py`` (CLI).
Pages live in ``views/``; this script renders the shared sidebar and builds the per-run context.
"""
from __future__ import annotations

import hashlib
import os

import streamlit as st

from src.cvrp import ui
from src.cvrp.app_common import build_plan, reset_session_data
from src.cvrp.parser import VRPParseError, parse_vrp

HERE = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="Route Planner · CVRP", page_icon="🚚", layout="wide",
                   initial_sidebar_state="expanded")
ui.inject_css()
st.logo(os.path.join(HERE, "assets", "logo.svg"), size="large")

pages = {
    "Overview": [st.Page("views/planning.py", title="Route Planning", icon=":material/route:", default=True)],
    "Operations": [st.Page("views/dashboard.py", title="Benchmark Dashboard", icon=":material/space_dashboard:"),
                   st.Page("views/vehicles.py", title="Vehicle Breakdown", icon=":material/local_shipping:"),
                   st.Page("views/scenarios.py", title="What-if Scenarios", icon=":material/alt_route:")],
    "Monitoring": [st.Page("views/insights.py", title="Managerial Insights", icon=":material/insights:"),
                   st.Page("views/algorithm.py", title="Algorithm Transparency", icon=":material/account_tree:")],
    "Workspace": [st.Page("views/method.py", title="Assumptions & Method", icon=":material/menu_book:")],
}
pg = st.navigation(pages, position="sidebar", expanded=True)

# ---- shared sidebar: instance upload + cost assumptions (always rendered, so state persists) ----
with st.sidebar:
    st.markdown('<div class="fld-label">Instance file</div>', unsafe_allow_html=True)
    upload = st.file_uploader("CVRP file (TSPLIB .vrp, EUC_2D)", type=["vrp", "txt"], key="uploader",
                              label_visibility="collapsed")
    st.caption("🔒 Do not upload confidential or personal data. Files stay in memory for this session only "
               "and are discarded when removed or replaced.")
    with st.expander("Cost assumptions", icon=":material/payments:"):
        st.caption("Used only to *report* operating cost; the benchmark objective stays total distance.")
        fixed_cost = st.number_input("Fixed cost per dispatched vehicle", min_value=0.0, value=100.0, step=10.0)
        var_cost = st.number_input("Cost per distance unit", min_value=0.0, value=1.0, step=0.1)
costs = {"fixed": float(fixed_cost), "var": float(var_cost)}

if upload is None:
    if "file_id" in st.session_state:
        reset_session_data()
else:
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

st.session_state.setdefault("scenarios", [])
st.session_state.setdefault("scn_counter", 0)
inst = st.session_state.get("inst")
st.session_state["_ctx"] = {
    "inst": inst,
    "parse_error": st.session_state.get("parse_error"),
    "costs": costs,
    "bench": build_plan(st.session_state["bench"], costs) if st.session_state.get("bench") else None,
    "scenarios": [build_plan(r, costs) for r in st.session_state["scenarios"]],
}
if inst is not None:
    with st.sidebar:
        st.markdown(ui.field(f"{inst.name}", "📦", f"{inst.n_customers} customers"), unsafe_allow_html=True)

pg.run()

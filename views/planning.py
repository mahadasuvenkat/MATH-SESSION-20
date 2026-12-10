"""Route Planning — plan panel (left) + dark route map (right)."""
import streamlit as st

from src.cvrp import ui
from src.cvrp.app_common import BENCH_LABEL, available_plans, ctx, require_instance, run_with_progress
from src.cvrp.solver import solve_benchmark
from src.cvrp.visuals import ACCENT, DEPOT, ROUTE_MUTED, route_map

inst = require_instance(["Operations", "Route Planning", ctx().get("inst").name if ctx().get("inst") else "New plan"])
if inst is None:
    st.stop()

plans = available_plans()
left, right = st.columns([0.37, 0.63], gap="medium")

with left:
    with st.container(border=True, height=790):
        # ---- plan selection & header ----
        plan = None
        if plans:
            labels = [p["label"] for p in plans]
            want = st.session_state.pop("_select_plan", None)
            if want in labels:
                st.session_state["plan_sel"] = want
            choice = st.selectbox("Plan", labels, key="plan_sel", label_visibility="collapsed")
            plan = plans[labels.index(choice)]
        if plan is None:
            ui.panel_title("Plan routes", f"{inst.name} · not solved yet", "Not run")
        elif plan["kind"] == "benchmark":
            ui.panel_title("Plan routes", f"{inst.name} · solved in {plan['kpi']['runtime']:.1f} s · seed 42",
                           "Benchmark", "accent")
        else:
            ui.panel_title("Plan routes", f"{plan['label']} · {', '.join(plan['notes'][:3])}",
                           "Scenario · hypothetical", "bad")

        ui.label("Instance")
        st.markdown(ui.field(f"{inst.name} · {inst.n_customers} customers · demand {inst.total_demand:,}", "📦"),
                    unsafe_allow_html=True)
        ui.label("Depot")
        x0, y0 = inst.coords[0]
        st.markdown(f'<div class="field"><span class="dot" style="background:{DEPOT}"></span>'
                    f'<span>Node {ui.e(inst.depot_id)}</span><span class="muted">({x0:g}, {y0:g})</span></div>',
                    unsafe_allow_html=True)
        ui.fields_grid([("Vehicle capacity", f"{(plan['capacity_label'] if plan else f'{inst.capacity:,}')}"),
                        ("Fleet", "Unlimited · homogeneous" if not plan or plan["kind"] == "benchmark"
                         else (f"Cap {plan['max_vehicles']}" if plan.get("max_vehicles") else "Unlimited"))])
        ui.label("Constraints")
        is_s = plan is not None and plan["kind"] == "scenario"
        ui.checks([("Capacity per vehicle", True), ("Each customer exactly once", True),
                   ("Start & end at depot", True), ("Route-distance limit", bool(is_s and plan.get("max_route_distance"))),
                   ("Fleet-size cap", bool(is_s and plan.get("max_vehicles"))), ("Time windows (not modelled)", False)])

        if plan is not None:
            k = plan["kpi"]
            ui.kpi_grid([("Total distance", "—" if k["distance"] is None else f"{k['distance']:,}"),
                         ("Vehicles", f"{k['vehicles']}"),
                         ("Feasibility", "✓ Verified" if k["feasible"] else "✗ Not feasible"),
                         ("Runtime", f"{k['runtime']:.2f} s"),
                         ("Best found at", "—" if k["time_to_best"] is None else f"{k['time_to_best']:.2f} s"),
                         ("Avg utilisation", "—" if k["avg_util"] is None else f"{k['avg_util']:.1f}%")])
            tbl = plan["table"]
            n = len(tbl)
            if n:
                opts = ["All routes"] + [f"Vehicle {v}" for v in tbl["Vehicle"]]
                sel = st.selectbox("Selected route", opts, index=1, key=f"focus_{plan['label']}")
                focus = None if sel == "All routes" else int(sel.split()[1])
                ui.opt_head("Route options", f"{n} routes found")
                longest = int(tbl.loc[tbl["Distance"].idxmax(), "Vehicle"])
                cards = []
                order = ([focus] if focus else []) + [v for v in tbl["Vehicle"] if v != focus]
                for v in order:
                    r = tbl[tbl["Vehicle"] == v].iloc[0]
                    util = float(r["Utilisation %"])
                    if v == focus:
                        badge, bk = "Selected", "accent"
                    elif v == longest:
                        badge, bk = "Longest", "bad"
                    elif util >= 99:
                        badge, bk = "Full", "good"
                    elif util < 60:
                        badge, bk = "Under-used", ""
                    else:
                        badge, bk = "", ""
                    if util < 60:
                        note, nk = f"Only {util:.0f}% loaded · {int(r['Slack'])} spare", "warn"
                    elif util >= 98:
                        note, nk = f"Within capacity · tight, {int(r['Slack'])} spare", "good"
                    else:
                        note, nk = f"Within capacity · {int(r['Slack'])} spare", "good"
                    seq = r["Visit sequence"].split(" → ")
                    title = f"Vehicle {v} · via {seq[1]}…{seq[-2]}" if len(seq) > 3 else f"Vehicle {v}"
                    cards.append(ui.route_card(title, [("Distance", f"{int(r['Distance']):,}"),
                                                       ("Stops", f"{int(r['Stops'])}"),
                                                       ("Load", f"{int(r['Load'])}/{int(r['Capacity'])}"),
                                                       ("Utilisation", f"{util:.0f}%")],
                                               note, nk, badge, bk, selected=(v == focus)))
                with st.container(height=300, border=False):
                    st.markdown("".join(cards), unsafe_allow_html=True)
            else:
                focus = None
                for e in plan["result"]["validation"]["errors"] + plan["extra_errors"]:
                    st.error(e)
        else:
            focus = None
            st.markdown("")
            ui.empty("Run the Default Benchmark to generate routes: original capacity, unlimited "
                     "homogeneous fleet, total integer distance, 30 s, seed 42.")

        b1, b2 = st.columns([1, 1.25])
        if plan is not None and len(plan["table"]):
            b1.download_button("Export routes", plan["table"].to_csv(index=False).encode("utf-8"),
                               file_name="vehicle_routes.csv", mime="text/csv", width="stretch",
                               key=f"plan_dl_{plan['label']}")
        run = b2.button("▶ Run benchmark (30 s)", type="primary", width="stretch", key="run_bench")

    if run:
        res = run_with_progress(lambda cb: solve_benchmark(inst, progress=cb), "Optimising (Default Benchmark)")
        st.session_state["bench"] = {"label": BENCH_LABEL, "kind": "benchmark", "inst": inst, "full_inst": inst,
                                     "result": res, "capacity": inst.capacity, "buffer_pct": 100, "notes": []}
        st.session_state["_select_plan"] = BENCH_LABEL
        st.rerun()

with right:
    with st.container(border=True, height=790):
        if plan is None or not len(plan["table"]):
            import plotly.graph_objects as go
            from src.cvrp.visuals import SURFACE, _pill
            fig = go.Figure(go.Scatter(x=[c[0] for c in inst.coords[1:]], y=[c[1] for c in inst.coords[1:]],
                                       mode="markers", marker=dict(size=5, color="#5A5A63"),
                                       customdata=list(zip(inst.node_ids[1:], inst.demands[1:])),
                                       hovertemplate="Customer %{customdata[0]}<br>Demand %{customdata[1]}<extra></extra>"))
            fig.add_trace(go.Scatter(x=[inst.coords[0][0]], y=[inst.coords[0][1]], mode="markers",
                                     marker=dict(size=15, color=DEPOT, line=dict(color="white", width=2.5)),
                                     hovertemplate=f"Depot · node {inst.depot_id}<extra></extra>"))
            fig.update_layout(height=700, plot_bgcolor=SURFACE, paper_bgcolor=SURFACE, showlegend=False,
                              margin=dict(l=0, r=0, t=0, b=0), dragmode="pan",
                              annotations=[_pill(inst.coords[0][0], inst.coords[0][1],
                                                 f"Depot · node {inst.depot_id}", "#1D1D22", "#E7E7EA",
                                                 border="#3A3A40")])
            fig.update_xaxes(showticklabels=False, gridcolor="#17171B", zeroline=False)
            fig.update_yaxes(showticklabels=False, gridcolor="#17171B", zeroline=False, scaleanchor="x")
            st.plotly_chart(fig, width="stretch", key="map_empty", config={"displaylogo": False})
            ui.legend([("Customer", "#5A5A63"), ("Depot", DEPOT)])
        else:
            nveh = len(plan["table"])
            o1, o2, o3, o4 = st.columns([1.2, 1, 1, 1.4])
            color_all = o1.toggle("Colour all routes", value=False, key="map_color_all")
            arrows = o2.toggle("Direction", value=True, key="map_arrows",
                               help="Arrows on the selected route (or on all routes when none is selected and ≤ 15 shown).")
            only_sel = o3.toggle("Selected only", value=False, key="map_only_sel")
            others = [p for p in plans if p["label"] != plan["label"]]
            ov = o4.selectbox("Overlay", ["No overlay"] + [p["label"] for p in others], key="map_overlay",
                              label_visibility="collapsed")
            overlay = None if ov == "No overlay" else [p for p in others if p["label"] == ov][0]
            shown = [focus] if (only_sel and focus) else list(range(1, nveh + 1))
            draw_arrows = arrows and (focus is not None or len(shown) <= 15)
            st.plotly_chart(route_map(plan, shown, focus, draw_arrows, overlay, color_all, height=680),
                            width="stretch", key="map_main",
                            config={"displaylogo": False, "scrollZoom": True,
                                    "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"]})
            items = [("Selected route", ACCENT), ("Other routes", ROUTE_MUTED if not color_all else "#338ced"),
                     ("Depot", DEPOT), ("Customer (size = demand)", "#5A5A63")]
            if overlay is not None:
                items.append((f"Overlay: {overlay['label']}", "#8A8A92"))
            ui.legend(items)

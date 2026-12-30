"""CryoRoute-IRP Interactive Human-in-the-Loop Decision-Support Dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `streamlit run src/ui/app.py` directly from the repository root.
_ROOT = str(Path(__file__).resolve().parents[2])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

from src.ui.api_client import APIError, CryoRouteClient, DEFAULT_API_URL
from src.ui.helpers import build_map_layers_data, build_operator_stats_df, get_trajectory

st.set_page_config(
    page_title="CryoRoute-IRP | Industrial Gas Decision-Support",
    page_icon="🚚",
    layout="wide",
)

CARTO_LIGHT_STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"


def _get_client() -> CryoRouteClient:
    api_url = st.session_state.get("api_url", DEFAULT_API_URL)
    return CryoRouteClient(base_url=api_url)


def _refresh_scenario(client: CryoRouteClient, scenario_id: str) -> None:
    st.session_state["scenario"] = client.get_scenario(scenario_id)


def main() -> None:
    st.title("CryoRoute-IRP — Industrial Gas Routing & Digital Twin Control Tower")
    st.caption(
        "Manchester Cryogenic Hub (Trafford Park) | Selection Hyper-Heuristic / ALNS + "
        "SimPy Discrete-Event Digital Twin + Human-in-the-Loop Planner Overrides"
    )

    # ------------------------------------------------------------------
    # Sidebar: Scenario Generation, Solver, & Digital Twin Controls
    # ------------------------------------------------------------------
    with st.sidebar:
        st.header("1. Network & Fleet Setup")
        api_url = st.text_input("FastAPI Backend URL", value=DEFAULT_API_URL)
        st.session_state["api_url"] = api_url
        client = _get_client()

        num_customers = st.slider("Customer Tanks", min_value=10, max_value=120, value=30, step=5)
        num_vehicles = st.slider("Cryogenic Tankers", min_value=3, max_value=20, value=6, step=1)
        horizon_days = st.slider("Planning Horizon (Days)", min_value=3, max_value=10, value=7, step=1)
        gen_seed = st.number_input("Instance Seed", min_value=1, max_value=9999, value=42, step=1)

        if st.button("Generate & Optimise Network", type="primary", use_container_width=True):
            try:
                with st.spinner("Generating North West England gas network & running HH/ALNS..."):
                    scn = client.generate_instance(
                        num_customers=num_customers,
                        num_vehicles=num_vehicles,
                        horizon_days=horizon_days,
                        seed=int(gen_seed),
                    )
                    client.solve(
                        scenario_id=scn["scenario_id"],
                        max_iterations=st.session_state.get("max_iter", 500),
                        time_limit_sec=st.session_state.get("time_limit", 15.0),
                        seed=int(gen_seed),
                        acceptance=st.session_state.get("acceptance", "simulated_annealing"),
                    )
                    st.session_state["what_if_result"] = None
                    _refresh_scenario(client, scn["scenario_id"])
                st.success("Network generated and optimised.")
            except APIError as exc:
                st.error(str(exc))

        st.divider()
        st.header("2. Hyper-Heuristic Solver")
        max_iter = st.slider("Max Iterations", 100, 2000, 500, step=100, key="max_iter")
        time_limit = st.slider("Time Limit (sec)", 2.0, 45.0, 15.0, step=1.0, key="time_limit")
        acceptance = st.selectbox(
            "Move Acceptance",
            options=["simulated_annealing", "great_deluge"],
            format_func=lambda x: "Simulated Annealing" if x == "simulated_annealing" else "Great Deluge",
            key="acceptance",
        )

        if "scenario" in st.session_state and st.button("Re-Run Optimiser", use_container_width=True):
            scn_id = st.session_state["scenario"]["scenario_id"]
            try:
                with st.spinner("Running Selection Hyper-Heuristic / ALNS..."):
                    client.solve(
                        scenario_id=scn_id,
                        max_iterations=max_iter,
                        time_limit_sec=time_limit,
                        seed=int(gen_seed),
                        acceptance=acceptance,
                    )
                    st.session_state["what_if_result"] = None
                    _refresh_scenario(client, scn_id)
                st.success("Schedule updated.")
            except APIError as exc:
                st.error(str(exc))

        st.divider()
        st.header("3. Digital Twin Stress Knobs")
        n_reps = st.slider("Monte Carlo Replications", 10, 200, 50, step=10)
        vol_scale = st.slider("Demand Volatility Multiplier", 0.2, 2.5, 1.0, step=0.1)
        spike_prob = st.slider("Daily Demand Surge Prob.", 0.0, 0.20, 0.03, step=0.01)
        traffic_bias = st.slider("Road Congestion Bias", 0.0, 0.35, 0.06, step=0.02)
        breakdown_prob = st.slider("Tanker Breakdown Prob./Trip", 0.0, 0.20, 0.04, step=0.01)
        sim_seed = st.number_input("Twin CRN Seed", min_value=1, max_value=9999, value=2026, step=1)

        sim_config = {
            "n_replications": int(n_reps),
            "seed": int(sim_seed),
            "demand_volatility_scale": float(vol_scale),
            "demand_spike_prob": float(spike_prob),
            "traffic_congestion_bias": float(traffic_bias),
            "breakdown_prob_per_trip": float(breakdown_prob),
        }
        st.session_state["sim_config"] = sim_config

        if "scenario" in st.session_state and st.button(
            "Run Digital Twin Stress Test", type="secondary", use_container_width=True
        ):
            scn_id = st.session_state["scenario"]["scenario_id"]
            try:
                with st.spinner(f"Simulating {n_reps} stochastic replications in SimPy..."):
                    client.simulate(scenario_id=scn_id, sim_config=sim_config)
                    _refresh_scenario(client, scn_id)
                st.success("Digital Twin stress test complete.")
            except APIError as exc:
                st.error(str(exc))

    # ------------------------------------------------------------------
    # Landing state when no scenario exists yet
    # ------------------------------------------------------------------
    if "scenario" not in st.session_state:
        st.info(
            "Click **Generate & Optimise Network** in the sidebar to create a Manchester-centered "
            "industrial gas distribution scenario and launch the optimiser."
        )
        try:
            health = client.health()
            st.success(f"Connected to FastAPI backend ({api_url}) — status: `{health['status']}`")
        except APIError as exc:
            st.warning(str(exc))
        return

    scenario = st.session_state["scenario"]
    scn_id = scenario["scenario_id"]
    instance = scenario["instance"]
    solver_res = scenario.get("solver_result")
    sim_comp = scenario.get("simulation_comparison")
    locks = scenario.get("locks", [])

    if solver_res is None:
        st.warning("Scenario created but not yet solved. Click **Re-Run Optimiser** in the sidebar.")
        return

    ev = solver_res["evaluation"]
    base_ev = solver_res["baseline_evaluation"]

    # ------------------------------------------------------------------
    # Executive KPI Ribbon
    # ------------------------------------------------------------------
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(
        "Optimised Op. Cost",
        f"£{ev['operational_cost']:,.0f}",
        delta=f"-{solver_res['cost_reduction_pct']:.2f}% vs Baseline",
        delta_color="inverse",
    )
    k2.metric(
        "Total Fleet Distance",
        f"{ev['total_distance_km']:,.0f} km",
        delta=f"-{solver_res['distance_reduction_pct']:.2f}% vs Baseline",
        delta_color="inverse",
    )
    k3.metric(
        "Fleet Dispatch & Locks",
        f"{ev['active_vehicle_days']} veh-days",
        delta=f"{len(locks)} planner locks | {'FEASIBLE' if ev['is_feasible'] else 'INFEASIBLE'}",
        delta_color="off",
    )
    if sim_comp:
        opt_sim = sim_comp["optimized"]
        k4.metric(
            "Twin Service Level",
            f"{opt_sim['mean_service_level_pct']:.2f}%",
            delta=f"{sim_comp['service_level_delta_pct']:+.2f}% vs Baseline",
        )
        k5.metric(
            "Hospital Stockout Risk",
            f"{opt_sim['hospital_stockout_prob_pct']:.1f}%",
            delta=f"P95 Risk: £{opt_sim['p95_risk_adjusted_cost']:,.0f}",
            delta_color="inverse",
        )
    else:
        k4.metric("Solve Time", f"{solver_res['solve_time_sec']:.2f} s", delta=f"{solver_res['iterations_completed']} iters", delta_color="off")
        k5.metric("Digital Twin", "Not Run Yet", delta="Run in sidebar", delta_color="off")

    st.divider()

    # ------------------------------------------------------------------
    # Main Control Tower Tabs
    # ------------------------------------------------------------------
    tab_map, tab_tanks, tab_hitl, tab_hh, tab_twin = st.tabs(
        [
            "🗺️ Route Map & Dispatch",
            "🛢️ Tank Trajectories & Risk",
            "🎛️ Planner Overrides & What-If",
            "⚙️ Hyper-Heuristic Telemetry",
            "🌪️ Digital Twin Stress Lab",
        ]
    )

    # === TAB 1: Route Map & Dispatch ===
    with tab_map:
        col_ctrl1, col_ctrl2 = st.columns([2, 1])
        with col_ctrl1:
            selected_day = st.slider(
                "Inspect Dispatch Day",
                min_value=0,
                max_value=instance["horizon_days"] - 1,
                value=0,
                format="Day %d",
            )
        with col_ctrl2:
            schedule_choice = st.radio(
                "Schedule Overlay",
                options=["Optimized (HH/ALNS)", "Reactive Baseline"],
                horizontal=True,
            )

        active_sched = (
            solver_res["schedule"]
            if schedule_choice.startswith("Optimized")
            else solver_res["baseline_schedule"]
        )
        active_risks = (
            sim_comp["optimized"]["customer_risks"]
            if sim_comp and schedule_choice.startswith("Optimized")
            else (sim_comp["baseline"]["customer_risks"] if sim_comp else None)
        )

        nodes_df, paths_df, manifest_df = build_map_layers_data(
            instance=instance,
            schedule=active_sched,
            selected_day=selected_day,
            customer_risks=active_risks,
        )

        layers = []
        if not paths_df.empty:
            layers.append(
                pdk.Layer(
                    "PathLayer",
                    data=paths_df,
                    get_path="path",
                    get_color="color",
                    width_scale=20,
                    width_min_pixels=3,
                    pickable=True,
                )
            )
        layers.append(
            pdk.Layer(
                "ScatterplotLayer",
                data=nodes_df,
                get_position="[lon, lat]",
                get_fill_color="color",
                get_radius="radius",
                pickable=True,
                stroked=True,
                get_line_color=[255, 255, 255],
                line_width_min_pixels=1,
            )
        )

        view_state = pdk.ViewState(
            latitude=instance["depot"]["lat"],
            longitude=instance["depot"]["lon"],
            zoom=8.4,
            pitch=0,
        )
        deck = pdk.Deck(
            map_style=CARTO_LIGHT_STYLE,
            initial_view_state=view_state,
            layers=layers,
            tooltip={"text": "{tooltip_info}"},
        )
        st.pydeck_chart(deck, use_container_width=True)

        st.caption(
            "Legend — Dark Navy: Trafford Park Depot | Crimson: Hospitals | Amber: Chemicals | "
            "Blue: Manufacturing | Emerald: Food Processing. Larger markers indicate stops visited on the selected day."
        )

        st.subheader(f"Day {selected_day} Tanker Dispatch Manifest")
        if manifest_df.empty:
            st.info(f"No tankers dispatched on Day {selected_day}.")
        else:
            st.dataframe(manifest_df, use_container_width=True, hide_index=True)

    # === TAB 2: Tank Trajectories & Risk Fan Charts ===
    with tab_tanks:
        customers = instance["customers"]
        cust_by_idx = {c["idx"]: c for c in customers}

        # Sort customer dropdown by highest Digital Twin stockout risk if available
        if sim_comp:
            risk_order = [r["customer_idx"] for r in sim_comp["optimized"]["customer_risks"]]
            risk_lookup = {r["customer_idx"]: r for r in sim_comp["optimized"]["customer_risks"]}
        else:
            risk_order = [c["idx"] for c in customers]
            risk_lookup = {}

        def _cust_label(c_idx: int) -> str:
            c = cust_by_idx[c_idx]
            r = risk_lookup.get(c_idx)
            risk_str = f" | Twin SO Risk: {r['stockout_probability_pct']:.1f}%" if r else ""
            return f"{c['code']} — {c['name']} ({c['sector']}){risk_str}"

        selected_cidx = st.selectbox(
            "Select Customer Tank (sorted by Digital Twin stockout risk)",
            options=risk_order,
            format_func=_cust_label,
        )
        cust = cust_by_idx[selected_cidx]
        days_axis = list(range(instance["horizon_days"] + 1))

        opt_traj = get_trajectory(ev, selected_cidx)
        base_traj = get_trajectory(base_ev, selected_cidx)

        fig_tank = go.Figure()

        # Fan chart (P5 - P95) from Digital Twin if available
        if selected_cidx in risk_lookup:
            cr = risk_lookup[selected_cidx]
            fig_tank.add_trace(
                go.Scatter(
                    x=days_axis + days_axis[::-1],
                    y=cr["p95_trajectory"] + cr["p5_trajectory"][::-1],
                    fill="toself",
                    fillcolor="rgba(37, 99, 235, 0.16)",
                    line=dict(color="rgba(255,255,255,0)"),
                    name="Digital Twin P5–P95 Band",
                )
            )
            fig_tank.add_trace(
                go.Scatter(
                    x=days_axis,
                    y=cr["mean_trajectory"],
                    mode="lines+markers",
                    line=dict(color="#1d4ed8", dash="dot", width=2),
                    name="Digital Twin Mean Level",
                )
            )

        fig_tank.add_trace(
            go.Scatter(
                x=days_axis,
                y=opt_traj,
                mode="lines+markers",
                line=dict(color="#0f766e", width=3),
                name="Optimised Deterministic Plan",
            )
        )
        fig_tank.add_trace(
            go.Scatter(
                x=days_axis,
                y=base_traj,
                mode="lines",
                line=dict(color="#64748b", dash="dash", width=2),
                name="Baseline Plan",
            )
        )
        fig_tank.add_hline(
            y=cust["tank_capacity"],
            line_dash="dot",
            line_color="#94a3b8",
            annotation_text=f"Tank Capacity ({cust['tank_capacity']:,.0f} L)",
        )
        fig_tank.add_hline(
            y=cust["safety_stock"],
            line_dash="dash",
            line_color="#dc2626",
            annotation_text=f"Safety Stock ({cust['safety_stock']:,.0f} L)",
        )

        fig_tank.update_layout(
            title=f"Cryogenic Tank Trajectory — {cust['code']} {cust['name']}",
            xaxis_title="Day (0 = Start of Horizon)",
            yaxis_title="Liquid Gas Inventory (Litres)",
            height=430,
            legend=dict(orientation="h", yanchor="bottom", y=1.02),
        )
        st.plotly_chart(fig_tank, use_container_width=True)

        if sim_comp:
            st.subheader("Prioritised Customer Risk Watchlist (Digital Twin)")
            risk_df = pd.DataFrame(sim_comp["optimized"]["customer_risks"])[
                [
                    "code",
                    "name",
                    "sector",
                    "stockout_probability_pct",
                    "safety_breach_probability_pct",
                    "mean_min_inventory_pct",
                ]
            ].rename(
                columns={
                    "code": "Code",
                    "name": "Site",
                    "sector": "Sector",
                    "stockout_probability_pct": "Stockout Prob (%)",
                    "safety_breach_probability_pct": "Safety Breach Prob (%)",
                    "mean_min_inventory_pct": "Avg Min Fill (%)",
                }
            )
            st.dataframe(risk_df.head(15), use_container_width=True, hide_index=True)

    # === TAB 3: Human-in-the-Loop Overrides & What-If Analysis ===
    with tab_hitl:
        st.subheader("Human-in-the-Loop Delivery Locks")
        st.markdown(
            "Force a mandatory tanker visit on a specific day (for example, protecting a high-risk "
            "hospital flagged by the Digital Twin) and test its exact cost vs. risk trade-off before committing."
        )

        col_l1, col_l2, col_l3 = st.columns([2, 1, 1])
        with col_l1:
            lock_cust_idx = st.selectbox(
                "Target Customer",
                options=risk_order,
                format_func=_cust_label,
                key="hitl_cust",
            )
        with col_l2:
            lock_day = st.number_input(
                "Mandatory Delivery Day",
                min_value=0,
                max_value=instance["horizon_days"] - 1,
                value=2,
                step=1,
            )
        with col_l3:
            lock_qty = st.number_input(
                "Minimum Qty (L, 0 = auto)",
                min_value=0.0,
                max_value=30000.0,
                value=0.0,
                step=500.0,
            )

        new_lock = {
            "day": int(lock_day),
            "customer_idx": int(lock_cust_idx),
            "min_qty": float(lock_qty),
        }
        solve_params = {
            "max_iterations": int(max_iter),
            "time_limit_sec": float(time_limit),
            "seed": int(gen_seed),
            "acceptance": acceptance,
        }

        b1, b2, b3 = st.columns(3)
        if b1.button("Preview What-If Impact (Cost + Twin Risk)", type="primary", use_container_width=True):
            try:
                with st.spinner("Running What-If optimisation & CRN Digital Twin comparison..."):
                    wi = client.what_if(
                        scenario_id=scn_id,
                        extra_locks=[new_lock],
                        solve_params=solve_params,
                        sim_config=st.session_state["sim_config"],
                    )
                    st.session_state["what_if_result"] = wi
            except APIError as exc:
                st.error(str(exc))

        if b2.button("Commit Lock & Re-Optimise", use_container_width=True):
            try:
                with st.spinner("Committing planner lock and re-optimising..."):
                    updated = list(locks) + [new_lock]
                    client.update_locks(
                        scenario_id=scn_id,
                        locks=updated,
                        reoptimize=True,
                        solve_params=solve_params,
                    )
                    st.session_state["what_if_result"] = None
                    _refresh_scenario(client, scn_id)
                st.success("Lock committed and schedule re-optimised.")
                st.rerun()
            except APIError as exc:
                st.error(str(exc))

        if b3.button("Clear All Locks & Re-Optimise", use_container_width=True, disabled=not locks):
            try:
                with st.spinner("Clearing planner locks and re-optimising..."):
                    client.update_locks(
                        scenario_id=scn_id,
                        locks=[],
                        reoptimize=True,
                        solve_params=solve_params,
                    )
                    st.session_state["what_if_result"] = None
                    _refresh_scenario(client, scn_id)
                st.success("All locks cleared.")
                st.rerun()
            except APIError as exc:
                st.error(str(exc))

        if locks:
            st.markdown("**Active Committed Locks**")
            lock_rows = [
                {
                    "Day": lk["day"],
                    "Customer": f"{cust_by_idx[lk['customer_idx']]['code']} — {cust_by_idx[lk['customer_idx']]['name']}",
                    "Min Qty (L)": lk["min_qty"],
                }
                for lk in locks
            ]
            st.dataframe(pd.DataFrame(lock_rows), use_container_width=True, hide_index=True)

        wi_res = st.session_state.get("what_if_result")
        if wi_res:
            st.divider()
            st.subheader("What-If Impact Summary (Non-Destructive Preview)")
            w1, w2, w3 = st.columns(3)
            w1.metric(
                "Deterministic Op. Cost Delta",
                f"£{wi_res['after_solver']['evaluation']['operational_cost']:,.2f}",
                delta=f"£{wi_res['delta_operational_cost']:+,.2f}",
                delta_color="inverse",
            )
            w2.metric(
                "Hospital Stockout Prob.",
                f"{wi_res['after_simulation']['optimized']['hospital_stockout_prob_pct']:.1f}%",
                delta=f"{wi_res['delta_hospital_stockout_prob_pct']:+.1f}%",
                delta_color="inverse",
            )
            w3.metric(
                "Digital Twin P95 Risk Cost",
                f"£{wi_res['after_simulation']['optimized']['p95_risk_adjusted_cost']:,.0f}",
                delta=f"£{wi_res['delta_p95_risk_cost']:+,.0f}",
                delta_color="inverse",
            )

    # === TAB 4: Hyper-Heuristic Telemetry ===
    with tab_hh:
        conv_df = pd.DataFrame(solver_res["convergence_history"])
        fig_conv = go.Figure()
        fig_conv.add_trace(
            go.Scatter(
                x=conv_df["iteration"],
                y=conv_df["current_objective"],
                mode="lines",
                line=dict(color="rgba(148, 163, 184, 0.55)", width=1.5),
                name="Accepted Candidate Objective",
            )
        )
        fig_conv.add_trace(
            go.Scatter(
                x=conv_df["iteration"],
                y=conv_df["best_objective"],
                mode="lines",
                line=dict(color="#0f766e", width=3),
                name="Global Best Objective",
            )
        )
        fig_conv.update_layout(
            title="Selection Hyper-Heuristic Convergence Curve",
            xaxis_title="Iteration",
            yaxis_title="Objective Value (GBP)",
            height=380,
        )
        st.plotly_chart(fig_conv, use_container_width=True)

        op_df = build_operator_stats_df(solver_res["operator_stats"])
        col_op1, col_op2 = st.columns([1.1, 1])
        with col_op1:
            fig_w = go.Figure(
                go.Bar(
                    x=op_df["Final Weight"],
                    y=op_df["Heuristic (LLH)"],
                    orientation="h",
                    marker_color="#2563eb",
                )
            )
            fig_w.update_layout(
                title="Adaptive Reinforcement Weights by Low-Level Heuristic",
                xaxis_title="Learned Selection Weight",
                yaxis=dict(autorange="reversed"),
                height=360,
            )
            st.plotly_chart(fig_w, use_container_width=True)
        with col_op2:
            st.subheader("Operator Performance Breakdown")
            st.dataframe(op_df, use_container_width=True, hide_index=True)

    # === TAB 5: Digital Twin Stress Lab ===
    with tab_twin:
        if not sim_comp:
            st.info(
                "Click **Run Digital Twin Stress Test** in the sidebar to replay Baseline vs. "
                "Optimised schedules under Common Random Numbers (stochastic demand, traffic, and breakdowns)."
            )
        else:
            b_sim = sim_comp["baseline"]
            o_sim = sim_comp["optimized"]

            c1, c2, c3, c4 = st.columns(4)
            c1.metric(
                "Mean Twin Op. Cost",
                f"£{o_sim['mean_operational_cost']:,.0f}",
                delta=f"-{sim_comp['mean_op_cost_savings_pct']:.2f}% vs Baseline",
            )
            c2.metric(
                "Mean Driver Overtime",
                f"{o_sim['mean_overtime_hours']:.2f} hrs",
                delta=f"Overtime Shift Prob: {o_sim['overtime_shift_prob_pct']:.1f}%",
                delta_color="off",
            )
            c3.metric(
                "Depot Refill Bay Queue",
                f"{o_sim['mean_depot_queue_wait_min']:.1f} min",
                delta=f"Avg Breakdowns: {o_sim['mean_breakdowns']:.2f}/wk",
                delta_color="off",
            )
            c4.metric(
                "Aborted Stops (Tachograph)",
                f"{o_sim['mean_aborted_stops']:.2f}/wk",
                delta=f"Any Stockout Prob: {o_sim['any_stockout_prob_pct']:.1f}%",
                delta_color="off",
            )

            fig_hist = go.Figure()
            fig_hist.add_trace(
                go.Histogram(
                    x=b_sim["replication_costs"],
                    name="Reactive Baseline",
                    opacity=0.6,
                    marker_color="#64748b",
                )
            )
            fig_hist.add_trace(
                go.Histogram(
                    x=o_sim["replication_costs"],
                    name="Optimised (HH/ALNS)",
                    opacity=0.65,
                    marker_color="#0f766e",
                )
            )
            fig_hist.update_layout(
                barmode="overlay",
                title=f"Monte Carlo Operational Cost Distribution ({o_sim['n_replications']} CRN Replications)",
                xaxis_title="Realised Weekly Operational Cost (GBP)",
                yaxis_title="Replication Count",
                height=380,
            )
            st.plotly_chart(fig_hist, use_container_width=True)

            comp_table = pd.DataFrame(
                [
                    {
                        "Metric": "Mean Operational Cost (GBP)",
                        "Baseline": f"£{b_sim['mean_operational_cost']:,.2f}",
                        "HH / ALNS": f"£{o_sim['mean_operational_cost']:,.2f}",
                    },
                    {
                        "Metric": "P95 Operational Cost (GBP)",
                        "Baseline": f"£{b_sim['p95_operational_cost']:,.2f}",
                        "HH / ALNS": f"£{o_sim['p95_operational_cost']:,.2f}",
                    },
                    {
                        "Metric": "P95 Risk-Adjusted Cost (GBP)",
                        "Baseline": f"£{b_sim['p95_risk_adjusted_cost']:,.2f}",
                        "HH / ALNS": f"£{o_sim['p95_risk_adjusted_cost']:,.2f}",
                    },
                    {
                        "Metric": "Mean Service Level (%)",
                        "Baseline": f"{b_sim['mean_service_level_pct']:.2f}%",
                        "HH / ALNS": f"{o_sim['mean_service_level_pct']:.2f}%",
                    },
                    {
                        "Metric": "Hospital Stockout Prob (%)",
                        "Baseline": f"{b_sim['hospital_stockout_prob_pct']:.1f}%",
                        "HH / ALNS": f"{o_sim['hospital_stockout_prob_pct']:.1f}%",
                    },
                    {
                        "Metric": "Mean Stockout Events / Horizon",
                        "Baseline": f"{b_sim['mean_stockout_events']:.2f}",
                        "HH / ALNS": f"{o_sim['mean_stockout_events']:.2f}",
                    },
                ]
            )
            st.dataframe(comp_table, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
"""Pure data transformation helpers for PyDeck map layers and planner tables."""

from __future__ import annotations

from typing import Any
import pandas as pd

# Distinct RGBA colors for tanker routes
VEHICLE_PALETTE: list[list[int]] = [
    [31, 119, 180, 220],   # Blue
    [255, 127, 14, 220],   # Orange
    [44, 160, 44, 220],    # Green
    [214, 39, 40, 220],    # Red
    [148, 103, 189, 220],  # Purple
    [23, 190, 207, 220],   # Cyan
    [227, 119, 194, 220],  # Pink
    [188, 189, 34, 220],   # Olive
]

SECTOR_COLORS: dict[str, list[int]] = {
    "hospital": [220, 38, 38, 235],         # High-visibility Crimson
    "chemicals": [217, 119, 6, 220],        # Amber
    "manufacturing": [37, 99, 235, 220],    # Royal Blue
    "food_processing": [16, 185, 129, 220], # Emerald
}


def build_map_layers_data(
    instance: dict[str, Any],
    schedule: dict[str, Any] | None,
    selected_day: int,
    customer_risks: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Build DataFrames for PyDeck rendering on `selected_day`.

    Returns
    -------
    nodes_df : Customer + Depot points for ScatterplotLayer
    paths_df : Route polylines for PathLayer
    manifest_df : Tabular dispatch manifest for selected_day
    """
    depot = instance["depot"]
    cust_by_idx = {c["idx"]: c for c in instance["customers"]}
    veh_by_id = {v["id"]: v for v in instance["vehicles"]}
    dist_mat = instance["distance_matrix"]

    risk_by_idx = {r["customer_idx"]: r for r in (customer_risks or [])}

    # Find customers scheduled on selected_day
    delivered_today: dict[int, float] = {}
    day_routes: list[dict[str, Any]] = []
    if schedule:
        for r in schedule.get("routes", []):
            if r["day"] == selected_day and r["stops"]:
                day_routes.append(r)
                for st in r["stops"]:
                    c_idx = st["customer_idx"]
                    delivered_today[c_idx] = delivered_today.get(c_idx, 0.0) + st["delivery_qty"]

    # 1. Nodes DataFrame (Depot + Customers)
    node_rows: list[dict[str, Any]] = [
        {
            "code": "DEPOT",
            "name": depot["name"],
            "sector": "depot",
            "lat": depot["lat"],
            "lon": depot["lon"],
            "color": [15, 23, 42, 255],
            "radius": 2200,
            "tooltip_info": f"Trafford Park Hub | Reload: {depot['reload_time_min']:.0f} min",
        }
    ]

    for c in instance["customers"]:
        c_idx = c["idx"]
        deliv = delivered_today.get(c_idx, 0.0)
        risk = risk_by_idx.get(c_idx)
        so_prob = risk["stockout_probability_pct"] if risk else 0.0

        base_color = list(SECTOR_COLORS.get(c["sector"], [100, 116, 139, 200]))
        # Highlight sites visited today with larger radius; dim unvisited slightly
        radius = 1550 if deliv > 0 else 950
        if deliv == 0:
            base_color[3] = 145

        info = (
            f"{c['code']} — {c['name']} ({c['sector']}) | "
            f"Cap: {c['tank_capacity']:,.0f} L | Demand: {c['daily_demand_mean']:,.0f} L/day"
        )
        if deliv > 0:
            info += f" | Today Delivery: {deliv:,.0f} L"
        if risk:
            info += f" | Twin Stockout Prob: {so_prob:.1f}%"

        node_rows.append(
            {
                "code": c["code"],
                "name": c["name"],
                "sector": c["sector"],
                "lat": c["lat"],
                "lon": c["lon"],
                "color": base_color,
                "radius": radius,
                "tooltip_info": info,
            }
        )

    nodes_df = pd.DataFrame(node_rows)

    # 2. Paths & Manifest DataFrames
    path_rows: list[dict[str, Any]] = []
    manifest_rows: list[dict[str, Any]] = []

    trip_counter: dict[int, int] = {}
    for route in day_routes:
        v_id = route["vehicle_id"]
        veh = veh_by_id[v_id]
        trip_counter[v_id] = trip_counter.get(v_id, 0) + 1
        trip_num = trip_counter[v_id]

        coords = [[depot["lon"], depot["lat"]]]
        total_load = 0.0
        total_dist = 0.0
        prev_node = 0
        stop_labels: list[str] = []

        for st in route["stops"]:
            c_idx = st["customer_idx"]
            cust = cust_by_idx[c_idx]
            coords.append([cust["lon"], cust["lat"]])
            total_load += st["delivery_qty"]
            total_dist += dist_mat[prev_node][c_idx]
            stop_labels.append(f"{cust['code']} ({st['delivery_qty']:,.0f}L)")
            prev_node = c_idx

        coords.append([depot["lon"], depot["lat"]])
        total_dist += dist_mat[prev_node][0]

        color = VEHICLE_PALETTE[(v_id - 1) % len(VEHICLE_PALETTE)]
        util_pct = round(100.0 * total_load / veh["capacity"], 1)

        path_rows.append(
            {
                "vehicle": veh["name"],
                "trip": trip_num,
                "path": coords,
                "color": color,
                "tooltip_info": (
                    f"{veh['name']} (Trip {trip_num}) | {len(route['stops'])} stops | "
                    f"{total_load:,.0f} / {veh['capacity']:,.0f} L ({util_pct}%) | {total_dist:.1f} km"
                ),
            }
        )

        manifest_rows.append(
            {
                "Vehicle": veh["name"],
                "Trip": trip_num,
                "Stops": len(route["stops"]),
                "Load (L)": round(total_load, 1),
                "Capacity (L)": veh["capacity"],
                "Utilization (%)": util_pct,
                "Distance (km)": round(total_dist, 1),
                "Stop Sequence": " -> ".join(stop_labels),
            }
        )

    paths_df = pd.DataFrame(path_rows)
    manifest_df = pd.DataFrame(manifest_rows)
    return nodes_df, paths_df, manifest_df


def get_trajectory(evaluation: dict[str, Any], customer_idx: int) -> list[float]:
    """Safely fetch inventory trajectory regardless of JSON string vs int dictionary keys."""
    trajs = evaluation.get("inventory_trajectories", {})
    if str(customer_idx) in trajs:
        return trajs[str(customer_idx)]
    return trajs.get(customer_idx, [])


def build_operator_stats_df(operator_stats: dict[str, dict[str, Any]]) -> pd.DataFrame:
    """Convert solver LLH telemetry dict into a sorted DataFrame for visualization."""
    rows = []
    for name, s in operator_stats.items():
        calls = s["calls"]
        rows.append(
            {
                "Heuristic (LLH)": name,
                "Calls": calls,
                "Accepted": s["accepted"],
                "Improvements": s["improvements"],
                "Global Bests": s["global_bests"],
                "Hit Rate (%)": round(100.0 * s["improvements"] / max(1, calls), 1),
                "Final Weight": s["weight"],
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(by="Final Weight", ascending=False).reset_index(drop=True)
    return df
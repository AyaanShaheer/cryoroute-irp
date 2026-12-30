"""Fast daily VRP router with multi-trip reload handling and 2-opt local search."""

from __future__ import annotations

from src.models.domain import ProblemInstance, Route, Stop
from src.models.evaluator import (
    PENALTY_SHIFT_OVERTIME_PER_HR,
    PENALTY_SHIFT_VIOLATION_BASE,
    PENALTY_VEHICLE_OVERLOAD_BASE,
    PENALTY_VEHICLE_OVERLOAD_PER_L,
)


def _overload_penalty(overload: float) -> float:
    if overload <= 1e-6:
        return 0.0
    return PENALTY_VEHICLE_OVERLOAD_BASE + overload * PENALTY_VEHICLE_OVERLOAD_PER_L


def _overtime_penalty(overtime: float) -> float:
    if overtime <= 1e-6:
        return 0.0
    return PENALTY_SHIFT_VIOLATION_BASE + overtime * PENALTY_SHIFT_OVERTIME_PER_HR


def route_distance(node_seq: list[int], dist_mat: list[list[float]]) -> float:
    """Total round-trip distance (depot -> nodes -> depot) in km."""
    if not node_seq:
        return 0.0
    total = dist_mat[0][node_seq[0]]
    for i in range(len(node_seq) - 1):
        total += dist_mat[node_seq[i]][node_seq[i + 1]]
    total += dist_mat[node_seq[-1]][0]
    return total


def two_opt_improve(node_seq: list[int], dist_mat: list[list[float]]) -> list[int]:
    """Improve a single route's stop sequence using 2-opt swaps."""
    n = len(node_seq)
    if n < 3:
        return list(node_seq)

    best = list(node_seq)
    improved = True
    while improved:
        improved = False
        for i in range(n - 1):
            a = 0 if i == 0 else best[i - 1]
            b = best[i]
            for j in range(i + 1, n):
                c = best[j]
                d = 0 if j == n - 1 else best[j + 1]
                before = dist_mat[a][b] + dist_mat[c][d]
                after = dist_mat[a][c] + dist_mat[b][d]
                if after + 1e-9 < before:
                    best[i : j + 1] = reversed(best[i : j + 1])
                    improved = True
                    break
            if improved:
                break
    return best


def route_day_stops(
    instance: ProblemInstance,
    day: int,
    stops: list[tuple[int, float]],
) -> list[Route]:
    """
    Build cost-efficient daily tanker routes for a list of (customer_idx, delivery_qty).

    Uses cheapest feasible insertion across:
      1. Existing trips on active vehicles
      2. Additional reload trips on active vehicles (avoids extra fixed dispatch cost)
      3. Idle vehicles
      4. Penalty-minimizing fallback if the fleet is over-subscribed on this day
    Followed by 2-opt optimization on each trip.
    """
    if not stops:
        return []

    dist_mat = instance.distance_matrix
    time_mat = instance.time_matrix
    reload_hrs = instance.depot.reload_time_min / 60.0

    # Sort largest loads / farthest customers first for tighter bin-packing
    ordered_stops = sorted(
        stops,
        key=lambda s: (s[1], dist_mat[0][s[0]]),
        reverse=True,
    )

    # Track trips per vehicle: vehicle_id -> list of dicts {nodes, qtys, load, time, dist}
    veh_trips: dict[int, list[dict]] = {v.id: [] for v in instance.vehicles}
    veh_duty_hrs: dict[int, float] = {v.id: 0.0 for v in instance.vehicles}

    for c_idx, qty in ordered_stops:
        cust = instance.get_customer(c_idx)
        svc_hrs = cust.service_time_min / 60.0

        best_choice: tuple[float, int, int, int] | None = None
        # tuple: (marginal_score, vehicle_id, trip_idx (-1 = new trip), insert_pos)

        for v in instance.vehicles:
            trips = veh_trips[v.id]
            cur_duty = veh_duty_hrs[v.id]

            # Option A: Insert into an existing trip of vehicle v
            for t_idx, trip in enumerate(trips):
                nodes: list[int] = trip["nodes"]
                new_load = trip["load"] + qty
                overload = max(0.0, new_load - v.capacity)

                for pos in range(len(nodes) + 1):
                    prev_n = 0 if pos == 0 else nodes[pos - 1]
                    next_n = 0 if pos == len(nodes) else nodes[pos]

                    delta_dist = (
                        dist_mat[prev_n][c_idx]
                        + dist_mat[c_idx][next_n]
                        - dist_mat[prev_n][next_n]
                    )
                    delta_time = (
                        time_mat[prev_n][c_idx]
                        + time_mat[c_idx][next_n]
                        - time_mat[prev_n][next_n]
                        + svc_hrs
                    )

                    new_duty = cur_duty + delta_time
                    overtime = max(0.0, new_duty - v.max_shift_hours)

                    score = (
                        delta_dist * v.cost_per_km
                        + _overload_penalty(overload)
                        + _overtime_penalty(overtime)
                    )
                    if best_choice is None or score < best_choice[0]:
                        best_choice = (score, v.id, t_idx, pos)

            # Option B: Open a new trip on vehicle v (either first trip or reload multi-trip)
            rt_dist = dist_mat[0][c_idx] + dist_mat[c_idx][0]
            rt_time = time_mat[0][c_idx] + time_mat[c_idx][0] + svc_hrs
            extra_reload = reload_hrs if len(trips) > 0 else 0.0
            fixed_delta = v.fixed_cost_per_day if len(trips) == 0 else 0.0

            new_duty = cur_duty + extra_reload + rt_time
            overload = max(0.0, qty - v.capacity)
            overtime = max(0.0, new_duty - v.max_shift_hours)

            score = (
                fixed_delta
                + rt_dist * v.cost_per_km
                + _overload_penalty(overload)
                + _overtime_penalty(overtime)
            )
            if best_choice is None or score < best_choice[0]:
                best_choice = (score, v.id, -1, 0)

        assert best_choice is not None
        _, chosen_vid, chosen_tidx, chosen_pos = best_choice

        if chosen_tidx == -1:
            extra_reload = reload_hrs if len(veh_trips[chosen_vid]) > 0 else 0.0
            rt_dist = dist_mat[0][c_idx] + dist_mat[c_idx][0]
            rt_time = time_mat[0][c_idx] + time_mat[c_idx][0] + svc_hrs
            veh_trips[chosen_vid].append(
                {
                    "nodes": [c_idx],
                    "qtys": {c_idx: qty},
                    "load": qty,
                    "dist": rt_dist,
                    "time": rt_time,
                }
            )
            veh_duty_hrs[chosen_vid] += extra_reload + rt_time
        else:
            trip = veh_trips[chosen_vid][chosen_tidx]
            nodes = trip["nodes"]
            prev_n = 0 if chosen_pos == 0 else nodes[chosen_pos - 1]
            next_n = 0 if chosen_pos == len(nodes) else nodes[chosen_pos]
            delta_dist = (
                dist_mat[prev_n][c_idx]
                + dist_mat[c_idx][next_n]
                - dist_mat[prev_n][next_n]
            )
            delta_time = (
                time_mat[prev_n][c_idx]
                + time_mat[c_idx][next_n]
                - time_mat[prev_n][next_n]
                + svc_hrs
            )

            nodes.insert(chosen_pos, c_idx)
            trip["qtys"][c_idx] = qty
            trip["load"] += qty
            trip["dist"] += delta_dist
            trip["time"] += delta_time
            veh_duty_hrs[chosen_vid] += delta_time

    # Apply 2-opt to every trip and convert to domain Route objects
    routes: list[Route] = []
    for v in instance.vehicles:
        for trip in veh_trips[v.id]:
            improved_nodes = two_opt_improve(trip["nodes"], dist_mat)
            qty_map: dict[int, float] = trip["qtys"]
            route_stops = [
                Stop(customer_idx=n, delivery_qty=round(qty_map[n], 2))
                for n in improved_nodes
                if qty_map[n] > 1e-6
            ]
            if route_stops:
                routes.append(Route(day=day, vehicle_id=v.id, stops=route_stops))

    return routes
"""Deterministic feasibility checker and objective evaluator for CryoRoute-IRP."""

from __future__ import annotations

from collections import defaultdict

from src.models.domain import EvaluationResult, ProblemInstance, Schedule

# Hard constraint penalty multipliers (applied to objective_value during search)
PENALTY_VEHICLE_OVERLOAD_BASE = 25000.0
PENALTY_VEHICLE_OVERLOAD_PER_L = 100.0
PENALTY_SHIFT_VIOLATION_BASE = 25000.0
PENALTY_SHIFT_OVERTIME_PER_HR = 2500.0
PENALTY_TANK_OVERFLOW_PER_L = 120.0
PENALTY_LOCK_VIOLATION = 25000.0
SAFETY_BREACH_RATIO = 0.20  # Fraction of stockout_penalty applied per litre below safety stock


def evaluate_schedule(
    instance: ProblemInstance,
    schedule: Schedule,
    demand_override: dict[int, list[float]] | None = None,
) -> EvaluationResult:
    """Evaluate a multi-period IRP schedule against all operational & physical constraints."""
    horizon = instance.horizon_days
    dist_mat = instance.distance_matrix
    time_mat = instance.time_matrix

    transport_cost = 0.0
    fixed_vehicle_cost = 0.0
    holding_cost = 0.0
    stockout_penalty = 0.0
    safety_stock_penalty = 0.0
    constraint_penalty = 0.0

    total_distance_km = 0.0
    total_deliveries = 0

    stockout_events = 0
    safety_breach_events = 0
    capacity_violations = 0
    shift_violations = 0
    tank_overflow_violations = 0
    lock_violations = 0

    deliveries_by_day_cust: dict[tuple[int, int], float] = defaultdict(float)
    vehicle_day_hours: dict[tuple[int, int], float] = defaultdict(float)
    vehicle_day_trips: dict[tuple[int, int], int] = defaultdict(int)

    # 1. Evaluate Routes (distance, transport cost, vehicle capacity, shift time)
    for route in schedule.routes:
        if not route.stops:
            continue
        if route.day < 0 or route.day >= horizon:
            raise ValueError(f"Route day {route.day} outside horizon [0, {horizon - 1}].")

        vehicle = instance.get_vehicle(route.vehicle_id)
        route_dist = 0.0
        route_time = 0.0
        route_load = 0.0

        prev_node = 0  # Start at depot
        for stop in route.stops:
            c_idx = stop.customer_idx
            customer = instance.get_customer(c_idx)
            route_dist += dist_mat[prev_node][c_idx]
            route_time += time_mat[prev_node][c_idx] + (customer.service_time_min / 60.0)
            route_load += stop.delivery_qty

            deliveries_by_day_cust[(route.day, c_idx)] += stop.delivery_qty
            total_deliveries += 1
            prev_node = c_idx

        route_dist += dist_mat[prev_node][0]
        route_time += time_mat[prev_node][0]

        total_distance_km += route_dist
        transport_cost += route_dist * vehicle.cost_per_km

        if route_load > vehicle.capacity + 1e-6:
            capacity_violations += 1
            constraint_penalty += (
                PENALTY_VEHICLE_OVERLOAD_BASE
                + (route_load - vehicle.capacity) * PENALTY_VEHICLE_OVERLOAD_PER_L
            )

        key = (route.day, route.vehicle_id)
        vehicle_day_hours[key] += route_time
        vehicle_day_trips[key] += 1

    # 2. Fixed vehicle dispatch costs & daily shift limits (including multi-trip reload time)
    active_vehicle_days = len(vehicle_day_trips)
    for (day, v_id), trips in vehicle_day_trips.items():
        vehicle = instance.get_vehicle(v_id)
        fixed_vehicle_cost += vehicle.fixed_cost_per_day

        reload_hours = (trips - 1) * (instance.depot.reload_time_min / 60.0)
        total_duty_hours = vehicle_day_hours[(day, v_id)] + reload_hours

        if total_duty_hours > vehicle.max_shift_hours + 1e-6:
            shift_violations += 1
            constraint_penalty += (
                PENALTY_SHIFT_VIOLATION_BASE
                + (total_duty_hours - vehicle.max_shift_hours) * PENALTY_SHIFT_OVERTIME_PER_HR
            )

    # 3. Inventory Dynamics across Horizon (Tank overflow, stockout, safety stock, holding cost)
    inventory_trajectories: dict[int, list[float]] = {}
    for customer in instance.customers:
        c_idx = customer.idx
        inv = customer.initial_inventory
        traj = [round(inv, 2)]

        for day in range(horizon):
            delivered = deliveries_by_day_cust.get((day, c_idx), 0.0)

            # Physical rule: tanker cannot pump more than available ullage at arrival
            available_inv = inv + delivered
            if available_inv > customer.tank_capacity + 1e-6:
                tank_overflow_violations += 1
                overflow = available_inv - customer.tank_capacity
                constraint_penalty += overflow * PENALTY_TANK_OVERFLOW_PER_L
                available_inv = customer.tank_capacity

            demand = (
                demand_override[c_idx][day]
                if demand_override is not None and c_idx in demand_override
                else customer.daily_demand_mean
            )

            raw_end_inv = available_inv - demand

            if raw_end_inv < -1e-6:
                stockout_events += 1
                shortfall = abs(raw_end_inv)
                stockout_penalty += shortfall * customer.stockout_penalty_per_unit
                safety_breach_events += 1
                safety_stock_penalty += (
                    customer.safety_stock
                    * customer.stockout_penalty_per_unit
                    * SAFETY_BREACH_RATIO
                )
                end_inv = 0.0
            else:
                end_inv = max(0.0, raw_end_inv)
                if end_inv < customer.safety_stock - 1e-6:
                    safety_breach_events += 1
                    breach = customer.safety_stock - end_inv
                    safety_stock_penalty += (
                        breach * customer.stockout_penalty_per_unit * SAFETY_BREACH_RATIO
                    )

            holding_cost += end_inv * customer.holding_cost_per_unit
            inv = end_inv
            traj.append(round(inv, 2))

        inventory_trajectories[c_idx] = traj

    # 4. Human-in-the-Loop Planner Locks
    for lock in schedule.locks:
        delivered = deliveries_by_day_cust.get((lock.day, lock.customer_idx), 0.0)
        required = max(lock.min_qty, 1e-6)
        if delivered < required:
            lock_violations += 1
            constraint_penalty += PENALTY_LOCK_VIOLATION

    operational_cost = transport_cost + fixed_vehicle_cost + holding_cost
    objective_value = operational_cost + stockout_penalty + safety_stock_penalty + constraint_penalty

    is_feasible = (
        capacity_violations == 0
        and shift_violations == 0
        and tank_overflow_violations == 0
        and stockout_events == 0
        and lock_violations == 0
    )

    return EvaluationResult(
        is_feasible=is_feasible,
        objective_value=round(objective_value, 2),
        operational_cost=round(operational_cost, 2),
        transport_cost=round(transport_cost, 2),
        fixed_vehicle_cost=round(fixed_vehicle_cost, 2),
        holding_cost=round(holding_cost, 2),
        stockout_penalty=round(stockout_penalty, 2),
        safety_stock_penalty=round(safety_stock_penalty, 2),
        constraint_penalty=round(constraint_penalty, 2),
        total_distance_km=round(total_distance_km, 2),
        total_deliveries=total_deliveries,
        active_vehicle_days=active_vehicle_days,
        stockout_events=stockout_events,
        safety_breach_events=safety_breach_events,
        capacity_violations=capacity_violations,
        shift_violations=shift_violations,
        tank_overflow_violations=tank_overflow_violations,
        lock_violations=lock_violations,
        inventory_trajectories=inventory_trajectories,
    )
"""Reactive urgent-first (s, S) baseline heuristic mimicking manual dispatch."""

from __future__ import annotations

from src.models.domain import PlannerLock, ProblemInstance, Route, Schedule
from src.solver.routing_utils import route_day_stops


def solve_baseline(
    instance: ProblemInstance,
    locks: list[PlannerLock] | None = None,
) -> Schedule:
    """
    Day-by-day reactive Order-Up-To baseline.

    A customer is scheduled on day t if:
      - A PlannerLock mandates a delivery on day t, OR
      - Projected end-of-day inventory would drop below safety_stock.

    Delivered quantity fills available ullage up to the smallest tanker's capacity
    (guaranteeing fleet-wide interchangeability without tank overflow).
    """
    active_locks = locks or []
    lock_map: dict[tuple[int, int], float] = {}
    for lk in active_locks:
        key = (lk.day, lk.customer_idx)
        lock_map[key] = max(lock_map.get(key, 0.0), lk.min_qty)

    min_veh_cap = min(v.capacity for v in instance.vehicles)
    max_veh_cap = max(v.capacity for v in instance.vehicles)

    inv = {c.idx: c.initial_inventory for c in instance.customers}
    all_routes: list[Route] = []

    for day in range(instance.horizon_days):
        day_stops: list[tuple[int, float]] = []

        for c in instance.customers:
            c_idx = c.idx
            locked_min = lock_map.get((day, c_idx))
            projected_end = inv[c_idx] - c.daily_demand_mean
            needs_replenish = projected_end < c.safety_stock - 1e-6

            if locked_min is not None or needs_replenish:
                ullage = max(0.0, c.tank_capacity - inv[c_idx])
                if locked_min is not None:
                    # Respect lock min_qty while respecting physical tank ullage
                    target = max(locked_min, min(ullage, min_veh_cap))
                    qty = min(ullage, min(target, max_veh_cap))
                    if qty < 1e-3 and locked_min > 0.0:
                        qty = min(locked_min, max_veh_cap)
                else:
                    qty = min(ullage, min_veh_cap)

                if qty > 1e-3:
                    day_stops.append((c_idx, qty))
                    inv[c_idx] = min(c.tank_capacity, inv[c_idx] + qty)

        if day_stops:
            all_routes.extend(route_day_stops(instance, day, day_stops))

        # Deduct daily consumption
        for c in instance.customers:
            inv[c.idx] = max(0.0, inv[c.idx] - c.daily_demand_mean)

    return Schedule(routes=all_routes, locks=list(active_locks))
"""Unit tests verifying Phase 1 domain, data generator, and constraint evaluator."""

from src.data.generator import generate_instance
from src.models.domain import PlannerLock, Route, Schedule, Stop
from src.models.evaluator import evaluate_schedule


def test_instance_generation_geometry_and_reproducibility() -> None:
    inst_a = generate_instance(num_customers=25, num_vehicles=4, horizon_days=7, seed=42)
    inst_b = generate_instance(num_customers=25, num_vehicles=4, horizon_days=7, seed=42)

    assert inst_a.num_customers == 25
    assert len(inst_a.distance_matrix) == 26
    assert inst_a.distance_matrix == inst_b.distance_matrix

    # Symmetry and zero diagonal
    for i in range(26):
        assert inst_a.distance_matrix[i][i] == 0.0
        for j in range(26):
            assert inst_a.distance_matrix[i][j] == inst_a.distance_matrix[j][i]


def test_empty_schedule_triggers_stockouts() -> None:
    inst = generate_instance(num_customers=10, num_vehicles=3, horizon_days=7, seed=7)
    result = evaluate_schedule(inst, Schedule())

    assert not result.is_feasible
    assert result.stockout_events > 0
    assert result.operational_cost == result.holding_cost


def test_tank_overflow_and_vehicle_overload_detected() -> None:
    inst = generate_instance(num_customers=5, num_vehicles=2, horizon_days=3, seed=1)
    cust = inst.get_customer(1)
    veh = inst.vehicles[0]

    # Deliver more than both tank ullage and vehicle capacity
    huge_qty = max(cust.tank_capacity, veh.capacity) + 5000.0
    schedule = Schedule(
        routes=[Route(day=0, vehicle_id=veh.id, stops=[Stop(customer_idx=1, delivery_qty=huge_qty)])]
    )
    result = evaluate_schedule(inst, schedule)

    assert not result.is_feasible
    assert result.capacity_violations == 1
    assert result.tank_overflow_violations == 1


def test_planner_lock_enforcement() -> None:
    inst = generate_instance(num_customers=5, num_vehicles=2, horizon_days=3, seed=1)
    lock = PlannerLock(day=1, customer_idx=2, min_qty=1000.0)

    # Lock violated when unfulfilled
    res_violated = evaluate_schedule(inst, Schedule(locks=[lock]))
    assert res_violated.lock_violations == 1

    # Lock satisfied when delivered
    sched_ok = Schedule(
        routes=[Route(day=1, vehicle_id=1, stops=[Stop(customer_idx=2, delivery_qty=1500.0)])],
        locks=[lock],
    )
    res_ok = evaluate_schedule(inst, sched_ok)
    assert res_ok.lock_violations == 0
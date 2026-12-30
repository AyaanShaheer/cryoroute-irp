"""Tests for Phase 2 baseline solver and Selection Hyper-Heuristic / ALNS engine."""

from src.data.generator import generate_instance
from src.models.domain import PlannerLock
from src.models.evaluator import evaluate_schedule
from src.solver.baseline import solve_baseline
from src.solver.hyper_heuristic import HyperHeuristicSolver, SolverConfig


def test_baseline_produces_feasible_schedule() -> None:
    inst = generate_instance(num_customers=25, num_vehicles=6, horizon_days=7, seed=42)
    sched = solve_baseline(inst)
    ev = evaluate_schedule(inst, sched)

    assert ev.is_feasible
    assert ev.stockout_events == 0
    assert ev.capacity_violations == 0
    assert ev.shift_violations == 0
    assert ev.tank_overflow_violations == 0


def test_hyper_heuristic_improves_over_baseline() -> None:
    inst = generate_instance(num_customers=25, num_vehicles=6, horizon_days=7, seed=42)
    config = SolverConfig(max_iterations=350, time_limit_sec=12.0, seed=42)
    solver = HyperHeuristicSolver(inst, config=config)
    result = solver.solve()

    assert result.evaluation.is_feasible
    assert result.evaluation.objective_value < result.baseline_evaluation.objective_value
    assert result.evaluation.operational_cost < result.baseline_evaluation.operational_cost
    assert result.cost_reduction_pct > 0.0


def test_hyper_heuristic_respects_planner_locks() -> None:
    inst = generate_instance(num_customers=20, num_vehicles=5, horizon_days=7, seed=11)
    locks = [
        PlannerLock(day=0, customer_idx=1, min_qty=2000.0),
        PlannerLock(day=3, customer_idx=5, min_qty=1500.0),
    ]
    config = SolverConfig(max_iterations=250, time_limit_sec=10.0, seed=11)
    solver = HyperHeuristicSolver(inst, locks=locks, config=config)
    result = solver.solve()

    assert result.evaluation.lock_violations == 0
    assert result.evaluation.is_feasible

    # Verify exact locked deliveries exist on their assigned days
    delivered = {}
    for route in result.schedule.routes:
        for stop in route.stops:
            key = (route.day, stop.customer_idx)
            delivered[key] = delivered.get(key, 0.0) + stop.delivery_qty

    assert delivered.get((0, 1), 0.0) >= 2000.0
    assert delivered.get((3, 5), 0.0) >= 1500.0


def test_great_deluge_acceptance_and_telemetry() -> None:
    inst = generate_instance(num_customers=20, num_vehicles=5, horizon_days=7, seed=99)
    config = SolverConfig(
        max_iterations=200,
        time_limit_sec=10.0,
        seed=99,
        acceptance="great_deluge",
    )
    result = HyperHeuristicSolver(inst, config=config).solve()

    assert result.evaluation.is_feasible
    assert len(result.convergence_history) >= 2
    # Global best objective must be monotonically non-increasing
    bests = [pt.best_objective for pt in result.convergence_history]
    assert all(bests[i] <= bests[i - 1] + 1e-6 for i in range(1, len(bests)))
    # Telemetry recorded across all LLHs
    assert set(result.operator_stats.keys()) == set(HyperHeuristicSolver.LLH_NAMES)
    assert sum(s.calls for s in result.operator_stats.values()) == result.iterations_completed
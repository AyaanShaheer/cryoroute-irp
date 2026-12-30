"""Tests for Phase 3 SimPy Discrete-Event Digital Twin & Monte Carlo Risk Engine."""

from src.data.generator import generate_instance
from src.simulation.digital_twin import (
    SimulationConfig,
    compare_schedules_in_twin,
    run_monte_carlo_simulation,
)
from src.solver.baseline import solve_baseline
from src.solver.hyper_heuristic import HyperHeuristicSolver, SolverConfig


def test_digital_twin_reproducibility() -> None:
    inst = generate_instance(num_customers=15, num_vehicles=4, horizon_days=7, seed=42)
    sched = solve_baseline(inst)
    cfg = SimulationConfig(n_replications=20, seed=123)

    sim_a = run_monte_carlo_simulation(inst, sched, cfg)
    sim_b = run_monte_carlo_simulation(inst, sched, cfg)

    assert sim_a.mean_operational_cost == sim_b.mean_operational_cost
    assert sim_a.p95_risk_adjusted_cost == sim_b.p95_risk_adjusted_cost
    assert sim_a.mean_service_level_pct == sim_b.mean_service_level_pct


def test_stress_increases_operational_risk() -> None:
    inst = generate_instance(num_customers=20, num_vehicles=5, horizon_days=7, seed=42)
    sched = solve_baseline(inst)

    calm_cfg = SimulationConfig(
        n_replications=25,
        seed=77,
        demand_volatility_scale=0.1,
        demand_spike_prob=0.0,
        traffic_congestion_bias=0.0,
        traffic_delay_sigma=0.0,
        breakdown_prob_per_trip=0.0,
    )
    storm_cfg = SimulationConfig(
        n_replications=25,
        seed=77,
        demand_volatility_scale=2.2,
        demand_spike_prob=0.15,
        traffic_congestion_bias=0.25,
        traffic_delay_sigma=0.30,
        breakdown_prob_per_trip=0.18,
    )

    calm = run_monte_carlo_simulation(inst, sched, calm_cfg)
    storm = run_monte_carlo_simulation(inst, sched, storm_cfg)

    assert storm.mean_risk_adjusted_cost > calm.mean_risk_adjusted_cost
    assert storm.mean_breakdowns > calm.mean_breakdowns
    assert storm.mean_overtime_hours >= calm.mean_overtime_hours


def test_extreme_breakdown_triggers_tachograph_aborts() -> None:
    inst = generate_instance(num_customers=15, num_vehicles=4, horizon_days=5, seed=9)
    sched = solve_baseline(inst)

    # Guaranteed long breakdown pushes drivers over the hard tachograph cutoff
    cfg = SimulationConfig(
        n_replications=10,
        seed=5,
        breakdown_prob_per_trip=1.0,
        breakdown_delay_min_hrs=8.0,
        breakdown_delay_max_hrs=9.0,
        max_overtime_hours=1.0,
    )
    summary = run_monte_carlo_simulation(inst, sched, cfg)

    assert summary.mean_breakdowns > 0.0
    assert summary.mean_aborted_stops > 0.0


def test_crn_comparison_and_fan_chart_percentiles() -> None:
    inst = generate_instance(num_customers=20, num_vehicles=5, horizon_days=7, seed=42)
    solve_res = HyperHeuristicSolver(
        inst, config=SolverConfig(max_iterations=250, seed=42)
    ).solve()

    sim_cfg = SimulationConfig(n_replications=30, seed=2026)
    comp = compare_schedules_in_twin(
        inst, solve_res.baseline_schedule, solve_res.schedule, sim_cfg
    )

    assert comp.optimized.n_replications == 30
    assert len(comp.optimized.customer_risks) == 20

    # Verify fan-chart percentile ordering for every customer across every day
    for cr in comp.optimized.customer_risks:
        assert len(cr.p5_trajectory) == inst.horizon_days + 1
        assert len(cr.mean_trajectory) == inst.horizon_days + 1
        assert len(cr.p95_trajectory) == inst.horizon_days + 1
        for d in range(inst.horizon_days + 1):
            assert cr.p5_trajectory[d] <= cr.p95_trajectory[d] + 1e-6
"""FastAPI Decision-Support REST API for CryoRoute-IRP."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src.api.schemas import (
    GenerateInstanceRequest,
    LockUpdateRequest,
    LockUpdateResponse,
    ScenarioState,
    ScenarioSummary,
    SimulateRequest,
    SolveRequest,
    WhatIfRequest,
    WhatIfResponse,
)
from src.api.store import ScenarioStore
from src.data.generator import generate_instance
from src.models.domain import PlannerLock, Schedule
from src.models.evaluator import evaluate_schedule
from src.simulation.digital_twin import (
    StressTestComparison,
    compare_schedules_in_twin,
)
from src.solver.hyper_heuristic import HyperHeuristicSolver, SolverConfig, SolverResult

app = FastAPI(
    title="CryoRoute-IRP Decision-Support API",
    description=(
        "Industrial Gas Inventory Routing, Selection Hyper-Heuristic / ALNS Optimisation, "
        "and SimPy Discrete-Event Digital Twin Platform."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = ScenarioStore()


def _get_or_404(scenario_id: str) -> ScenarioState:
    state = store.get(scenario_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    return state


def _validate_locks(state: ScenarioState, locks: list[PlannerLock]) -> None:
    max_day = state.instance.horizon_days - 1
    max_cust = state.instance.num_customers
    for lk in locks:
        if lk.day < 0 or lk.day > max_day:
            raise HTTPException(
                status_code=422,
                detail=f"Lock day {lk.day} outside horizon [0, {max_day}].",
            )
        if lk.customer_idx < 1 or lk.customer_idx > max_cust:
            raise HTTPException(
                status_code=422,
                detail=f"Lock customer_idx {lk.customer_idx} outside [1, {max_cust}].",
            )


def _to_solver_config(req: SolveRequest) -> SolverConfig:
    return SolverConfig(
        max_iterations=req.max_iterations,
        time_limit_sec=req.time_limit_sec,
        seed=req.seed,
        acceptance=req.acceptance,
        initial_temp=req.initial_temp,
        cooling_rate=req.cooling_rate,
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "cryoroute-irp-api"}


@app.post("/api/v1/instances/generate", response_model=ScenarioState, status_code=201)
def create_scenario(req: GenerateInstanceRequest) -> ScenarioState:
    """Generate a Manchester-centered North West England industrial gas network scenario."""
    instance = generate_instance(
        num_customers=req.num_customers,
        num_vehicles=req.num_vehicles,
        horizon_days=req.horizon_days,
        seed=req.seed,
        name=req.name,
    )
    return store.create(instance)


@app.get("/api/v1/scenarios", response_model=list[ScenarioSummary])
def list_scenarios() -> list[ScenarioSummary]:
    return store.list_summaries()


@app.get("/api/v1/scenarios/{scenario_id}", response_model=ScenarioState)
def get_scenario(scenario_id: str) -> ScenarioState:
    return _get_or_404(scenario_id)


@app.delete("/api/v1/scenarios/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: str) -> None:
    if not store.delete(scenario_id):
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")


@app.post("/api/v1/scenarios/{scenario_id}/solve", response_model=SolverResult)
def solve_scenario(scenario_id: str, req: SolveRequest | None = None) -> SolverResult:
    """Run Baseline + Selection Hyper-Heuristic / ALNS optimiser on the scenario."""
    state = _get_or_404(scenario_id)
    solve_req = req or SolveRequest()

    solver = HyperHeuristicSolver(
        instance=state.instance,
        locks=state.locks,
        config=_to_solver_config(solve_req),
    )
    result = solver.solve()
    state.solver_result = result
    # Invalidate stale simulation when schedule changes
    state.simulation_comparison = None
    store.save(state)
    return result


@app.put("/api/v1/scenarios/{scenario_id}/locks", response_model=LockUpdateResponse)
def update_planner_locks(scenario_id: str, req: LockUpdateRequest) -> LockUpdateResponse:
    """
    Human-in-the-Loop override: replace planner locks and either re-optimise immediately
    or re-evaluate the existing schedule against the new locks.
    """
    state = _get_or_404(scenario_id)
    _validate_locks(state, req.locks)

    state.locks = list(req.locks)
    state.simulation_comparison = None

    if req.reoptimize:
        solve_req = req.solve_params or SolveRequest()
        solver = HyperHeuristicSolver(
            instance=state.instance,
            locks=state.locks,
            config=_to_solver_config(solve_req),
        )
        result = solver.solve()
        state.solver_result = result
        store.save(state)
        return LockUpdateResponse(
            scenario_id=scenario_id,
            locks=state.locks,
            reoptimized=True,
            evaluation=result.evaluation,
            solver_result=result,
        )

    # Re-evaluate existing schedule without re-running solver (fast violation check)
    eval_result = None
    if state.solver_result is not None:
        updated_sched = Schedule(
            routes=state.solver_result.schedule.routes,
            locks=state.locks,
        )
        eval_result = evaluate_schedule(state.instance, updated_sched)
        state.solver_result.schedule = updated_sched
        state.solver_result.evaluation = eval_result

    store.save(state)
    return LockUpdateResponse(
        scenario_id=scenario_id,
        locks=state.locks,
        reoptimized=False,
        evaluation=eval_result,
        solver_result=state.solver_result,
    )


@app.post("/api/v1/scenarios/{scenario_id}/simulate", response_model=StressTestComparison)
def simulate_scenario(
    scenario_id: str, req: SimulateRequest | None = None
) -> StressTestComparison:
    """Run SimPy Monte Carlo Digital Twin CRN stress test on Baseline vs. Optimized schedules."""
    state = _get_or_404(scenario_id)
    if state.solver_result is None:
        raise HTTPException(
            status_code=400,
            detail="Scenario has no solved schedule yet. Call POST /solve first.",
        )

    sim_req = req or SimulateRequest()
    comparison = compare_schedules_in_twin(
        instance=state.instance,
        baseline_schedule=state.solver_result.baseline_schedule,
        optimized_schedule=state.solver_result.schedule,
        config=sim_req.config,
    )
    state.simulation_comparison = comparison
    store.save(state)
    return comparison


@app.post("/api/v1/scenarios/{scenario_id}/what-if", response_model=WhatIfResponse)
def run_what_if(scenario_id: str, req: WhatIfRequest) -> WhatIfResponse:
    """
    Non-destructive What-If analysis: test adding planner locks (e.g., proactive hospital
    replenishment) and compare both deterministic cost and Digital Twin risk before vs. after.
    """
    state = _get_or_404(scenario_id)
    _validate_locks(state, req.extra_locks)

    solver_cfg = _to_solver_config(req.solve_params)

    # Current state (solve if not already solved)
    before_solver = state.solver_result or HyperHeuristicSolver(
        instance=state.instance,
        locks=state.locks,
        config=solver_cfg,
    ).solve()

    before_sim = compare_schedules_in_twin(
        instance=state.instance,
        baseline_schedule=before_solver.baseline_schedule,
        optimized_schedule=before_solver.schedule,
        config=req.simulation_config,
    )

    # Hypothetical state with extra locks merged
    merged_locks = list(state.locks) + list(req.extra_locks)
    after_solver = HyperHeuristicSolver(
        instance=state.instance,
        locks=merged_locks,
        config=solver_cfg,
    ).solve()

    after_sim = compare_schedules_in_twin(
        instance=state.instance,
        baseline_schedule=after_solver.baseline_schedule,
        optimized_schedule=after_solver.schedule,
        config=req.simulation_config,
    )

    return WhatIfResponse(
        scenario_id=scenario_id,
        added_locks=req.extra_locks,
        before_solver=before_solver,
        after_solver=after_solver,
        before_simulation=before_sim,
        after_simulation=after_sim,
        delta_operational_cost=round(
            after_solver.evaluation.operational_cost - before_solver.evaluation.operational_cost,
            2,
        ),
        delta_hospital_stockout_prob_pct=round(
            after_sim.optimized.hospital_stockout_prob_pct
            - before_sim.optimized.hospital_stockout_prob_pct,
            2,
        ),
        delta_p95_risk_cost=round(
            after_sim.optimized.p95_risk_adjusted_cost
            - before_sim.optimized.p95_risk_adjusted_cost,
            2,
        ),
    )
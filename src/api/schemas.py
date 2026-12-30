"""Pydantic request/response schemas for the CryoRoute-IRP FastAPI backend."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field, NonNegativeFloat, PositiveInt

from src.models.domain import EvaluationResult, PlannerLock, ProblemInstance
from src.simulation.digital_twin import SimulationConfig, StressTestComparison
from src.solver.hyper_heuristic import AcceptanceMode, SolverResult


class GenerateInstanceRequest(BaseModel):
    name: str | None = None
    num_customers: PositiveInt = Field(default=30, le=300)
    num_vehicles: PositiveInt = Field(default=6, le=50)
    horizon_days: PositiveInt = Field(default=7, le=14)
    seed: int = 42


class SolveRequest(BaseModel):
    max_iterations: PositiveInt = Field(default=500, le=10000)
    time_limit_sec: float = Field(default=15.0, gt=0.1, le=120.0)
    seed: int = 42
    acceptance: AcceptanceMode = "simulated_annealing"
    initial_temp: float = Field(default=450.0, gt=0.0)
    cooling_rate: float = Field(default=0.992, gt=0.5, lt=1.0)


class LockUpdateRequest(BaseModel):
    locks: list[PlannerLock]
    reoptimize: bool = True
    solve_params: SolveRequest | None = None


class LockUpdateResponse(BaseModel):
    scenario_id: str
    locks: list[PlannerLock]
    reoptimized: bool
    evaluation: EvaluationResult | None = None
    solver_result: SolverResult | None = None


class SimulateRequest(BaseModel):
    config: SimulationConfig = Field(default_factory=SimulationConfig)


class WhatIfRequest(BaseModel):
    """Compare current scenario against a hypothetical lock & stress configuration."""
    extra_locks: list[PlannerLock] = Field(default_factory=list)
    solve_params: SolveRequest = Field(default_factory=SolveRequest)
    simulation_config: SimulationConfig = Field(default_factory=SimulationConfig)


class WhatIfResponse(BaseModel):
    scenario_id: str
    added_locks: list[PlannerLock]
    before_solver: SolverResult
    after_solver: SolverResult
    before_simulation: StressTestComparison
    after_simulation: StressTestComparison
    delta_operational_cost: float
    delta_hospital_stockout_prob_pct: float
    delta_p95_risk_cost: float


class ScenarioSummary(BaseModel):
    scenario_id: str
    name: str
    created_at: datetime
    num_customers: int
    num_vehicles: int
    horizon_days: int
    num_locks: int
    has_solution: bool
    has_simulation: bool
    optimized_cost: float | None = None
    cost_reduction_pct: float | None = None
    hospital_stockout_prob_pct: float | None = None


class ScenarioState(BaseModel):
    scenario_id: str
    created_at: datetime
    instance: ProblemInstance
    locks: list[PlannerLock] = Field(default_factory=list)
    solver_result: SolverResult | None = None
    simulation_comparison: StressTestComparison | None = None
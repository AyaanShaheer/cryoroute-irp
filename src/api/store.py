"""In-memory workspace store for active planning scenarios."""

from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
import uuid

from src.api.schemas import ScenarioState, ScenarioSummary
from src.models.domain import ProblemInstance


class ScenarioStore:
    """Thread-safe repository storing generated instances, solver runs, and twin results."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._scenarios: dict[str, ScenarioState] = {}

    def create(self, instance: ProblemInstance) -> ScenarioState:
        scenario_id = f"scn_{uuid.uuid4().hex[:10]}"
        state = ScenarioState(
            scenario_id=scenario_id,
            created_at=datetime.now(timezone.utc),
            instance=instance,
        )
        with self._lock:
            self._scenarios[scenario_id] = state
        return state

    def get(self, scenario_id: str) -> ScenarioState | None:
        with self._lock:
            return self._scenarios.get(scenario_id)

    def save(self, state: ScenarioState) -> ScenarioState:
        with self._lock:
            self._scenarios[state.scenario_id] = state
        return state

    def delete(self, scenario_id: str) -> bool:
        with self._lock:
            return self._scenarios.pop(scenario_id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._scenarios.clear()

    def list_summaries(self) -> list[ScenarioSummary]:
        with self._lock:
            items = list(self._scenarios.values())

        summaries: list[ScenarioSummary] = []
        for st in sorted(items, key=lambda s: s.created_at, reverse=True):
            summaries.append(
                ScenarioSummary(
                    scenario_id=st.scenario_id,
                    name=st.instance.name,
                    created_at=st.created_at,
                    num_customers=st.instance.num_customers,
                    num_vehicles=len(st.instance.vehicles),
                    horizon_days=st.instance.horizon_days,
                    num_locks=len(st.locks),
                    has_solution=st.solver_result is not None,
                    has_simulation=st.simulation_comparison is not None,
                    optimized_cost=(
                        st.solver_result.evaluation.operational_cost
                        if st.solver_result
                        else None
                    ),
                    cost_reduction_pct=(
                        st.solver_result.cost_reduction_pct
                        if st.solver_result
                        else None
                    ),
                    hospital_stockout_prob_pct=(
                        st.simulation_comparison.optimized.hospital_stockout_prob_pct
                        if st.simulation_comparison
                        else None
                    ),
                )
            )
        return summaries
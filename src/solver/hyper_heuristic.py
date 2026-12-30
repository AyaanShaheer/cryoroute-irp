"""Adaptive Selection Hyper-Heuristic / ALNS engine for CryoRoute-IRP."""

from __future__ import annotations

import math
import time
from typing import Literal

import numpy as np
from pydantic import BaseModel

from src.models.domain import (
    EvaluationResult,
    PlannerLock,
    ProblemInstance,
    Route,
    Schedule,
)
from src.models.evaluator import evaluate_schedule
from src.solver.baseline import solve_baseline
from src.solver.routing_utils import route_day_stops


AcceptanceMode = Literal["simulated_annealing", "great_deluge"]


class SolverConfig(BaseModel):
    max_iterations: int = 600
    time_limit_sec: float = 15.0
    seed: int = 42
    acceptance: AcceptanceMode = "simulated_annealing"
    initial_temp: float = 450.0
    cooling_rate: float = 0.992
    segment_size: int = 25
    reaction_factor: float = 0.25


class OperatorStats(BaseModel):
    calls: int = 0
    accepted: int = 0
    improvements: int = 0
    global_bests: int = 0
    weight: float = 1.0


class ConvergencePoint(BaseModel):
    iteration: int
    elapsed_sec: float
    best_objective: float
    current_objective: float
    best_operational_cost: float


class SolverResult(BaseModel):
    schedule: Schedule
    evaluation: EvaluationResult
    baseline_schedule: Schedule
    baseline_evaluation: EvaluationResult
    solve_time_sec: float
    iterations_completed: int
    cost_reduction_pct: float
    distance_reduction_pct: float
    convergence_history: list[ConvergencePoint]
    operator_stats: dict[str, OperatorStats]


class HyperHeuristicSolver:
    """
    Selection Hyper-Heuristic combining ALNS Destroy/Repair and Perturbative LLHs.

    - High-Level Selector: Adaptive reinforcement-weighted roulette wheel
    - Low-Level Heuristics (8):
        1. shift_visit_day         : Shift a single visit +/- 1 day
        2. geo_cluster_sync        : Pull nearby customers' visits onto a shared day
        3. day_consolidation       : Empty a lightly loaded day to save fixed dispatch cost
        4. shaw_cluster_retime     : ALNS Shaw destroy + greedy timing repair
        5. worst_visit_retime      : Remove high-detour visits and re-insert greedily
        6. insert_urgent_visit     : Insert a proactive visit before a stockout/safety breach
        7. prune_redundant_visit   : Drop an unnecessary visit that preserves feasibility
        8. swap_customer_days      : Swap visit days between two customers to balance shifts
    - Acceptance Criterion: Simulated Annealing or Great Deluge
    """

    LLH_NAMES: list[str] = [
        "shift_visit_day",
        "geo_cluster_sync",
        "day_consolidation",
        "shaw_cluster_retime",
        "worst_visit_retime",
        "insert_urgent_visit",
        "prune_redundant_visit",
        "swap_customer_days",
    ]

    def __init__(
        self,
        instance: ProblemInstance,
        locks: list[PlannerLock] | None = None,
        config: SolverConfig | None = None,
    ) -> None:
        self.instance = instance
        self.locks = list(locks or [])
        self.config = config or SolverConfig()
        self.rng = np.random.default_rng(self.config.seed)

        self.horizon = instance.horizon_days
        self.min_veh_cap = min(v.capacity for v in instance.vehicles)
        self.max_veh_cap = max(v.capacity for v in instance.vehicles)

        # Locked (day, customer_idx) -> min_qty
        self.lock_map: dict[tuple[int, int], float] = {}
        for lk in self.locks:
            key = (lk.day, lk.customer_idx)
            self.lock_map[key] = max(self.lock_map.get(key, 0.0), lk.min_qty)

        # Precompute nearest neighbors for every customer (speeds up cluster & Shaw LLHs)
        self.neighbors: dict[int, list[int]] = {}
        dist_mat = instance.distance_matrix
        cust_ids = [c.idx for c in instance.customers]
        for c_idx in cust_ids:
            others = [o for o in cust_ids if o != c_idx]
            others.sort(key=lambda o: dist_mat[c_idx][o])
            self.neighbors[c_idx] = others

        # Cache routed day results: (day, tuple(sorted((c_idx, round(qty, 2)), ...))) -> list[Route]
        self._day_route_cache: dict[tuple[int, tuple[tuple[int, float], ...]], list[Route]] = {}

    def _schedule_to_visit_plan(self, schedule: Schedule) -> dict[int, set[int]]:
        """Extract {customer_idx: set(visit_days)} from a Schedule."""
        plan: dict[int, set[int]] = {c.idx: set() for c in self.instance.customers}
        for route in schedule.routes:
            for stop in route.stops:
                plan[stop.customer_idx].add(route.day)
        # Ensure all planner locks are present in the visit plan
        for (day, c_idx) in self.lock_map:
            plan[c_idx].add(day)
        return plan

    def _copy_plan(self, plan: dict[int, set[int]]) -> dict[int, set[int]]:
        return {c_idx: set(days) for c_idx, days in plan.items()}

    def _compute_day_stops(
        self, plan: dict[int, set[int]]
    ) -> tuple[dict[int, list[tuple[int, float]]], dict[int, list[float]]]:
        """Forward-simulate Order-Up-To deliveries for every customer from a visit plan."""
        day_stops: dict[int, list[tuple[int, float]]] = {d: [] for d in range(self.horizon)}
        end_invs: dict[int, list[float]] = {}

        for c in self.instance.customers:
            c_idx = c.idx
            visit_days = plan[c_idx]
            inv = c.initial_inventory
            traj: list[float] = []

            for d in range(self.horizon):
                if d in visit_days:
                    ullage = max(0.0, c.tank_capacity - inv)
                    locked_min = self.lock_map.get((d, c_idx))
                    if locked_min is not None:
                        target = max(locked_min, min(ullage, self.min_veh_cap))
                        qty = min(ullage, min(target, self.max_veh_cap))
                        if qty < 1e-3 and locked_min > 0.0:
                            qty = min(locked_min, self.max_veh_cap)
                    else:
                        qty = min(ullage, self.min_veh_cap)

                    if qty > 1e-3:
                        qty_r = round(qty, 2)
                        day_stops[d].append((c_idx, qty_r))
                        inv = min(c.tank_capacity, inv + qty_r)

                inv = max(0.0, inv - c.daily_demand_mean)
                traj.append(inv)
            end_invs[c_idx] = traj

        return day_stops, end_invs

    def _build_and_evaluate(
        self, plan: dict[int, set[int]]
    ) -> tuple[Schedule, EvaluationResult, dict[int, list[float]]]:
        """Convert a visit plan into a routed Schedule (using day-level cache) and evaluate it."""
        day_stops, end_invs = self._compute_day_stops(plan)
        all_routes: list[Route] = []

        for d in range(self.horizon):
            stops = day_stops[d]
            if not stops:
                continue
            cache_key = (d, tuple(sorted(stops)))
            cached = self._day_route_cache.get(cache_key)
            if cached is None:
                cached = route_day_stops(self.instance, d, stops)
                # Keep cache bounded to avoid unbounded RAM growth on huge runs
                if len(self._day_route_cache) > 8000:
                    self._day_route_cache.clear()
                self._day_route_cache[cache_key] = cached
            all_routes.extend(cached)

        schedule = Schedule(routes=all_routes, locks=self.locks)
        evaluation = evaluate_schedule(self.instance, schedule)
        return schedule, evaluation, end_invs

    def _is_locked(self, day: int, c_idx: int) -> bool:
        return (day, c_idx) in self.lock_map

    def _repair_customer_timing(
        self,
        plan: dict[int, set[int]],
        c_idx: int,
        target_day_bias: dict[int, int] | None = None,
    ) -> None:
        """
        Greedy repair for one customer: insert visits just before stockout/safety breach,
        preferring days where nearby customers are already scheduled.
        """
        c = self.instance.get_customer(c_idx)
        visit_days = plan[c_idx]

        # Simulate forward; whenever end_inv < safety_stock, insert a visit on the best day
        for _ in range(self.horizon):
            inv = c.initial_inventory
            breach_day: int | None = None

            for d in range(self.horizon):
                if d in visit_days:
                    ullage = max(0.0, c.tank_capacity - inv)
                    qty = min(ullage, self.min_veh_cap)
                    inv = min(c.tank_capacity, inv + qty)
                inv -= c.daily_demand_mean
                if inv < c.safety_stock - 1e-6:
                    breach_day = d
                    break

            if breach_day is None:
                break

            # Candidate days: breach_day or 1-2 days earlier (only if ullage is meaningful)
            candidates: list[tuple[float, int]] = []
            start_d = max(0, breach_day - 2)
            for cand_d in range(start_d, breach_day + 1):
                if cand_d in visit_days:
                    continue
                # Score day by proximity to nearest already-scheduled neighbor on cand_d
                min_dist = self.instance.distance_matrix[0][c_idx]
                for nb in self.neighbors[c_idx][:8]:
                    if cand_d in plan[nb]:
                        min_dist = min(min_dist, self.instance.distance_matrix[c_idx][nb])
                # Slight preference for later feasible day (fewer total refills across horizon)
                delay_bonus = -4.0 * (cand_d - start_d)
                day_load_bonus = (
                    -2.0 if (target_day_bias and target_day_bias.get(cand_d, 0) > 0) else 0.0
                )
                candidates.append((min_dist + delay_bonus + day_load_bonus, cand_d))

            if not candidates:
                break
            candidates.sort(key=lambda x: x[0])
            visit_days.add(candidates[0][1])

    # ------------------------------------------------------------------
    # Low-Level Heuristics (LLHs)
    # ------------------------------------------------------------------

    def _apply_llh(
        self,
        llh_name: str,
        plan: dict[int, set[int]],
        end_invs: dict[int, list[float]],
    ) -> dict[int, set[int]]:
        new_plan = self._copy_plan(plan)
        cust_ids = [c.idx for c in self.instance.customers]

        if llh_name == "shift_visit_day":
            # Shift 1-2 non-locked visits by -1 or +1 day
            movable = [
                (c_idx, d)
                for c_idx, days in new_plan.items()
                for d in days
                if not self._is_locked(d, c_idx)
            ]
            if movable:
                k = min(len(movable), int(self.rng.integers(1, 3)))
                chosen_indices = self.rng.choice(len(movable), size=k, replace=False)
                for idx in chosen_indices:
                    c_idx, d = movable[int(idx)]
                    delta = int(self.rng.choice([-1, 1]))
                    nd = d + delta
                    if 0 <= nd < self.horizon and nd not in new_plan[c_idx]:
                        new_plan[c_idx].remove(d)
                        new_plan[c_idx].add(nd)

        elif llh_name == "geo_cluster_sync":
            # Pick a random visited customer/day and pull 1-3 close neighbors from adjacent days onto it
            active_pairs = [(c_idx, d) for c_idx, days in new_plan.items() for d in days]
            if active_pairs:
                seed_c, seed_d = active_pairs[int(self.rng.integers(0, len(active_pairs)))]
                pulled = 0
                for nb in self.neighbors[seed_c][:10]:
                    if pulled >= 3:
                        break
                    for adj_d in (seed_d - 1, seed_d + 1):
                        if (
                            0 <= adj_d < self.horizon
                            and adj_d in new_plan[nb]
                            and not self._is_locked(adj_d, nb)
                            and seed_d not in new_plan[nb]
                        ):
                            new_plan[nb].remove(adj_d)
                            new_plan[nb].add(seed_d)
                            pulled += 1
                            break

        elif llh_name == "day_consolidation":
            # Target a lightly loaded day, clear its non-locked visits, and shift them to adjacent days
            day_counts = {
                d: sum(1 for c_idx in cust_ids if d in new_plan[c_idx])
                for d in range(self.horizon)
            }
            non_empty_days = [d for d, cnt in day_counts.items() if cnt > 0]
            if non_empty_days:
                # Bias toward days with fewer stops (highest chance to eliminate a fixed vehicle cost)
                non_empty_days.sort(key=lambda d: day_counts[d])
                target_d = non_empty_days[int(self.rng.integers(0, min(3, len(non_empty_days))))]
                affected: list[int] = []
                for c_idx in cust_ids:
                    if target_d in new_plan[c_idx] and not self._is_locked(target_d, c_idx):
                        new_plan[c_idx].remove(target_d)
                        # Prefer shifting 1 day earlier (safer against stockouts)
                        earlier = target_d - 1
                        if earlier >= 0 and earlier not in new_plan[c_idx]:
                            new_plan[c_idx].add(earlier)
                        else:
                            affected.append(c_idx)
                for c_idx in affected:
                    self._repair_customer_timing(new_plan, c_idx)

        elif llh_name == "shaw_cluster_retime":
            # ALNS Shaw destroy: clear all non-locked visits for a geographic cluster & re-repair together
            seed_c = int(cust_ids[int(self.rng.integers(0, len(cust_ids)))])
            cluster_size = min(len(cust_ids), int(self.rng.integers(3, 7)))
            cluster = [seed_c] + self.neighbors[seed_c][: cluster_size - 1]
            for c_idx in cluster:
                new_plan[c_idx] = {d for d in new_plan[c_idx] if self._is_locked(d, c_idx)}
            # Repair in cluster order so later customers align with earlier ones
            for c_idx in cluster:
                self._repair_customer_timing(new_plan, c_idx)

        elif llh_name == "worst_visit_retime":
            # Destroy visits that are isolated (far from any other customer visited on the same day)
            scored_visits: list[tuple[float, int, int]] = []
            dist_mat = self.instance.distance_matrix
            for c_idx in cust_ids:
                for d in new_plan[c_idx]:
                    if self._is_locked(d, c_idx):
                        continue
                    same_day_others = [o for o in cust_ids if o != c_idx and d in new_plan[o]]
                    if same_day_others:
                        nearest_same_day = min(dist_mat[c_idx][o] for o in same_day_others)
                    else:
                        nearest_same_day = dist_mat[0][c_idx] * 2.0
                    scored_visits.append((nearest_same_day, c_idx, d))

            if scored_visits:
                scored_visits.sort(key=lambda x: x[0], reverse=True)
                remove_k = min(len(scored_visits), int(self.rng.integers(2, 5)))
                affected_customers: set[int] = set()
                for _, c_idx, d in scored_visits[:remove_k]:
                    new_plan[c_idx].discard(d)
                    affected_customers.add(c_idx)
                for c_idx in affected_customers:
                    self._repair_customer_timing(new_plan, c_idx)

        elif llh_name == "insert_urgent_visit":
            # Find customers with safety-stock breaches or lowest min inventory ratio and insert a visit
            candidates: list[tuple[float, int, int]] = []
            for c in self.instance.customers:
                traj = end_invs[c.idx]
                for d, level in enumerate(traj):
                    if level < c.safety_stock - 1e-6:
                        candidates.append((level / max(c.safety_stock, 1.0), c.idx, d))
                        break
            if candidates:
                candidates.sort(key=lambda x: x[0])
                _, c_idx, breach_d = candidates[0]
                insert_d = max(0, breach_d - int(self.rng.integers(0, 2)))
                new_plan[c_idx].add(insert_d)
            else:
                # Proactive exploration: add a visit on a random customer/day
                c_idx = int(cust_ids[int(self.rng.integers(0, len(cust_ids)))])
                d = int(self.rng.integers(0, self.horizon))
                new_plan[c_idx].add(d)

        elif llh_name == "prune_redundant_visit":
            # Remove a non-locked visit from a customer with >= 2 visits (reduces trip count)
            multi_visit = [
                (c_idx, d)
                for c_idx, days in new_plan.items()
                if len(days) >= 2
                for d in days
                if not self._is_locked(d, c_idx)
            ]
            if multi_visit:
                c_idx, d = multi_visit[int(self.rng.integers(0, len(multi_visit)))]
                new_plan[c_idx].remove(d)

        elif llh_name == "swap_customer_days":
            # Swap visit days between two customers (useful for balancing daily fleet shift loads)
            movable = [
                (c_idx, d)
                for c_idx, days in new_plan.items()
                for d in days
                if not self._is_locked(d, c_idx)
            ]
            if len(movable) >= 2:
                i1, i2 = self.rng.choice(len(movable), size=2, replace=False)
                c1, d1 = movable[int(i1)]
                c2, d2 = movable[int(i2)]
                if c1 != c2 and d1 != d2 and d2 not in new_plan[c1] and d1 not in new_plan[c2]:
                    new_plan[c1].remove(d1)
                    new_plan[c1].add(d2)
                    new_plan[c2].remove(d2)
                    new_plan[c2].add(d1)

        return new_plan

    # ------------------------------------------------------------------
    # Main Optimization Loop
    # ------------------------------------------------------------------

    def solve(self) -> SolverResult:
        t_start = time.perf_counter()

        # 1. Construct initial solution via urgent-first baseline
        baseline_schedule = solve_baseline(self.instance, locks=self.locks)
        baseline_eval = evaluate_schedule(self.instance, baseline_schedule)

        current_plan = self._schedule_to_visit_plan(baseline_schedule)
        current_sched, current_eval, current_invs = self._build_and_evaluate(current_plan)

        best_plan = self._copy_plan(current_plan)
        best_sched = current_sched
        best_eval = current_eval

        # Adaptive weights & telemetry per LLH
        weights = {name: 1.0 for name in self.LLH_NAMES}
        seg_scores = {name: 0.0 for name in self.LLH_NAMES}
        seg_calls = {name: 0 for name in self.LLH_NAMES}
        stats = {name: OperatorStats(weight=1.0) for name in self.LLH_NAMES}

        convergence: list[ConvergencePoint] = [
            ConvergencePoint(
                iteration=0,
                elapsed_sec=round(time.perf_counter() - t_start, 3),
                best_objective=best_eval.objective_value,
                current_objective=current_eval.objective_value,
                best_operational_cost=best_eval.operational_cost,
            )
        ]

        # Acceptance parameters
        temp = self.config.initial_temp
        # Great Deluge water level starts slightly above initial objective and decays smoothly
        gd_level = current_eval.objective_value * 1.05
        gd_target = current_eval.objective_value * 0.72
        gd_decay = (gd_level - gd_target) / max(1, self.config.max_iterations)

        iterations_completed = 0
        for it in range(1, self.config.max_iterations + 1):
            if time.perf_counter() - t_start >= self.config.time_limit_sec:
                break
            iterations_completed = it

            # Select LLH via adaptive roulette wheel
            w_arr = np.array([weights[name] for name in self.LLH_NAMES], dtype=float)
            probs = w_arr / w_arr.sum()
            llh_name = self.LLH_NAMES[int(self.rng.choice(len(self.LLH_NAMES), p=probs))]

            cand_plan = self._apply_llh(llh_name, current_plan, current_invs)
            stats[llh_name].calls += 1
            seg_calls[llh_name] += 1

            accepted = False
            is_new_best = False

            # Skip evaluation & rewards on neutral no-op moves
            if cand_plan != current_plan:
                cand_sched, cand_eval, cand_invs = self._build_and_evaluate(cand_plan)
                delta = cand_eval.objective_value - current_eval.objective_value

                if delta < -1e-6:
                    accepted = True
                elif self.config.acceptance == "simulated_annealing":
                    if temp > 1e-4:
                        prob = math.exp(-delta / temp)
                        if float(self.rng.random()) < prob:
                            accepted = True
                else:
                    # Great Deluge acceptance
                    if cand_eval.objective_value <= gd_level:
                        accepted = True

                if accepted:
                    current_plan = cand_plan
                    current_sched = cand_sched
                    current_eval = cand_eval
                    current_invs = cand_invs
                    stats[llh_name].accepted += 1

                    if delta < -1e-6:
                        stats[llh_name].improvements += 1
                        seg_scores[llh_name] += 4.0
                    elif abs(delta) > 1e-6:
                        # Small exploration credit only when objective genuinely changed
                        seg_scores[llh_name] += 0.5

                    # Update global best (strictly prefer feasible over infeasible if equal)
                    is_new_best = (
                        cand_eval.objective_value < best_eval.objective_value - 1e-6
                        or (
                            cand_eval.is_feasible
                            and not best_eval.is_feasible
                            and cand_eval.objective_value <= best_eval.objective_value
                        )
                    )
                    if is_new_best:
                        best_plan = self._copy_plan(cand_plan)
                        best_sched = cand_sched
                        best_eval = cand_eval
                        stats[llh_name].global_bests += 1
                        seg_scores[llh_name] += 12.0

            # Cool temperature / lower Great Deluge water level
            temp *= self.config.cooling_rate
            gd_level = max(best_eval.objective_value, gd_level - gd_decay)

            # Adaptive weight update at segment boundary
            if it % self.config.segment_size == 0:
                r = self.config.reaction_factor
                for name in self.LLH_NAMES:
                    if seg_calls[name] > 0:
                        avg_reward = seg_scores[name] / seg_calls[name]
                        weights[name] = max(0.15, (1.0 - r) * weights[name] + r * (1.0 + avg_reward))
                        stats[name].weight = round(weights[name], 3)
                    seg_scores[name] = 0.0
                    seg_calls[name] = 0

            # Record convergence trajectory periodically and on global bests
            if it % 10 == 0 or it == self.config.max_iterations or is_new_best:
                convergence.append(
                    ConvergencePoint(
                        iteration=it,
                        elapsed_sec=round(time.perf_counter() - t_start, 3),
                        best_objective=best_eval.objective_value,
                        current_objective=current_eval.objective_value,
                        best_operational_cost=best_eval.operational_cost,
                    )
                )

        # Finalize weights in telemetry
        for name in self.LLH_NAMES:
            stats[name].weight = round(weights[name], 3)

        # Final exact ground-truth verification
        final_eval = evaluate_schedule(self.instance, best_sched)
        elapsed = round(time.perf_counter() - t_start, 3)

        cost_red = (
            100.0
            * (baseline_eval.operational_cost - final_eval.operational_cost)
            / baseline_eval.operational_cost
            if baseline_eval.operational_cost > 0
            else 0.0
        )
        dist_red = (
            100.0
            * (baseline_eval.total_distance_km - final_eval.total_distance_km)
            / baseline_eval.total_distance_km
            if baseline_eval.total_distance_km > 0
            else 0.0
        )

        return SolverResult(
            schedule=best_sched,
            evaluation=final_eval,
            baseline_schedule=baseline_schedule,
            baseline_evaluation=baseline_eval,
            solve_time_sec=elapsed,
            iterations_completed=iterations_completed,
            cost_reduction_pct=round(cost_red, 2),
            distance_reduction_pct=round(dist_red, 2),
            convergence_history=convergence,
            operator_stats=stats,
        )
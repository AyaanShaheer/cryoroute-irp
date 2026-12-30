"""SimPy Discrete-Event Digital Twin & Monte Carlo Risk Engine for CryoRoute-IRP."""

from __future__ import annotations

from collections import defaultdict
import numpy as np
import simpy
from pydantic import BaseModel, Field, NonNegativeFloat, PositiveFloat, PositiveInt

from src.models.domain import ProblemInstance, Route, Schedule
from src.models.evaluator import SAFETY_BREACH_RATIO


class SimulationConfig(BaseModel):
    n_replications: PositiveInt = 50
    seed: int = 100
    shift_start_hour: NonNegativeFloat = 6.0          # 06:00 AM daily tanker dispatch
    depot_loading_bays: PositiveInt = 2               # Concurrent cryogenic refill bays
    demand_volatility_scale: NonNegativeFloat = 1.0   # Multiplier on customer daily_demand_std
    demand_spike_prob: float = Field(default=0.03, ge=0.0, le=1.0)
    demand_spike_multiplier: PositiveFloat = 1.45     # +45% surge on spike days
    traffic_congestion_bias: NonNegativeFloat = 0.06  # +6% average real-world road delay
    traffic_delay_sigma: NonNegativeFloat = 0.18      # Log-normal spread for road delays
    breakdown_prob_per_trip: float = Field(default=0.04, ge=0.0, le=1.0)
    breakdown_delay_min_hrs: NonNegativeFloat = 1.25
    breakdown_delay_max_hrs: NonNegativeFloat = 3.50
    overtime_cost_per_hr: NonNegativeFloat = 85.0     # GBP/hr driver overtime penalty
    max_overtime_hours: NonNegativeFloat = 2.0        # Hard UK tachograph cutoff beyond shift


class CustomerRiskProfile(BaseModel):
    customer_idx: int
    code: str
    name: str
    sector: str
    stockout_probability_pct: float
    safety_breach_probability_pct: float
    mean_min_inventory_pct: float
    # Percentile trajectories of length (horizon_days + 1) for dashboard fan charts
    p5_trajectory: list[float]
    mean_trajectory: list[float]
    p95_trajectory: list[float]


class ReplicationMetrics(BaseModel):
    replication: int
    operational_cost: float
    risk_adjusted_cost: float
    overtime_cost: float
    stockout_penalty: float
    stockout_events: int
    hospital_stockout_events: int
    safety_breach_events: int
    overtime_hours: float
    overtime_shifts: int
    breakdown_events: int
    aborted_stops: int
    depot_queue_wait_hours: float
    service_level_pct: float


class SimulationSummary(BaseModel):
    n_replications: int
    config: SimulationConfig
    # Operational & Risk-Adjusted Cost Distribution
    mean_operational_cost: float
    p95_operational_cost: float
    mean_risk_adjusted_cost: float
    p95_risk_adjusted_cost: float
    # Reliability & Safety KPIs
    mean_service_level_pct: float
    any_stockout_prob_pct: float
    hospital_stockout_prob_pct: float
    mean_stockout_events: float
    mean_safety_breach_events: float
    # Fleet & Depot Stress KPIs
    mean_overtime_hours: float
    overtime_shift_prob_pct: float
    mean_breakdowns: float
    mean_aborted_stops: float
    mean_depot_queue_wait_min: float
    # Per-customer breakdown for heatmaps & fan charts
    customer_risks: list[CustomerRiskProfile]
    replication_costs: list[float]


class StressTestComparison(BaseModel):
    baseline: SimulationSummary
    optimized: SimulationSummary
    mean_op_cost_savings_pct: float
    p95_risk_cost_savings_pct: float
    service_level_delta_pct: float
    stockout_prob_delta_pct: float


class _ContinuousTankState:
    """Tracks continuous-time cryogenic tank inventory across an H-day horizon."""

    def __init__(
        self,
        capacity: float,
        initial_inv: float,
        safety_stock: float,
        holding_cost: float,
        stockout_penalty: float,
        daily_demands: list[float],
    ) -> None:
        self.capacity = capacity
        self.level = initial_inv
        self.safety_stock = safety_stock
        self.holding_cost = holding_cost
        self.stockout_penalty = stockout_penalty
        self.daily_demands = daily_demands
        self.horizon = len(daily_demands)

        self.last_t: float = 0.0
        self.day_stockout: list[bool] = [False] * self.horizon
        self.day_safety_breach: list[bool] = [False] * self.horizon
        self.end_of_day_levels: list[float] = [initial_inv] + [0.0] * self.horizon
        self.min_level_seen: float = initial_inv

        self.total_stockout_litres: float = 0.0
        self.total_holding_cost: float = 0.0
        self.total_safety_penalty: float = 0.0

    def advance_to(self, target_t: float) -> None:
        """Advance continuous gas consumption from self.last_t to target_t (hours)."""
        horizon_end = self.horizon * 24.0
        t_end = min(target_t, horizon_end)
        if t_end <= self.last_t + 1e-9:
            return

        cur_t = self.last_t
        while cur_t < t_end - 1e-9:
            day = min(int(cur_t // 24.0), self.horizon - 1)
            next_boundary = float((day + 1) * 24.0)
            seg_end = min(t_end, next_boundary)
            dt = seg_end - cur_t

            hourly_rate = self.daily_demands[day] / 24.0
            burn = hourly_rate * dt

            if self.level - burn < -1e-6:
                shortfall = burn - self.level
                self.total_stockout_litres += shortfall
                self.day_stockout[day] = True
                self.day_safety_breach[day] = True
                self.level = 0.0
            else:
                self.level = max(0.0, self.level - burn)

            if self.level < self.min_level_seen:
                self.min_level_seen = self.level

            cur_t = seg_end

            # Close out end-of-day accounting at midnight
            if abs(cur_t - next_boundary) < 1e-6:
                self.end_of_day_levels[day + 1] = self.level
                self.total_holding_cost += self.level * self.holding_cost
                if self.level < self.safety_stock - 1e-6:
                    self.day_safety_breach[day] = True
                    breach = self.safety_stock - self.level
                    self.total_safety_penalty += (
                        breach * self.stockout_penalty * SAFETY_BREACH_RATIO
                    )

        self.last_t = t_end

    def receive_delivery(self, arrival_t: float, planned_qty: float) -> float:
        """Pump gas at arrival_t up to physical ullage (flow meter auto-shutoff)."""
        self.advance_to(arrival_t)
        ullage = max(0.0, self.capacity - self.level)
        actual_qty = min(planned_qty, ullage)
        self.level += actual_qty
        return actual_qty


def _sample_traffic_factor(rng: np.random.Generator, cfg: SimulationConfig) -> float:
    """Sample a positive road-delay multiplier centered around (1 + traffic_congestion_bias)."""
    base = 1.0 + cfg.traffic_congestion_bias
    if cfg.traffic_delay_sigma <= 1e-9:
        return base
    # Adjust log-normal mu so E[X] = base
    sigma = cfg.traffic_delay_sigma
    mu = float(np.log(base) - 0.5 * sigma * sigma)
    return float(max(0.82, rng.lognormal(mean=mu, sigma=sigma)))


def run_single_replication(
    instance: ProblemInstance,
    schedule: Schedule,
    cfg: SimulationConfig,
    rep_index: int,
    rep_seed: int,
) -> tuple[ReplicationMetrics, dict[int, _ContinuousTankState]]:
    """Execute one full H-day discrete-event simulation replication in SimPy."""
    rng = np.random.default_rng(rep_seed)
    horizon = instance.horizon_days

    # 1. Sample stochastic daily demands for every customer
    tanks: dict[int, _ContinuousTankState] = {}
    for c in instance.customers:
        demands: list[float] = []
        for _ in range(horizon):
            std = c.daily_demand_std * cfg.demand_volatility_scale
            d_val = float(rng.normal(c.daily_demand_mean, std)) if std > 0.0 else c.daily_demand_mean
            if float(rng.random()) < cfg.demand_spike_prob:
                d_val *= cfg.demand_spike_multiplier
            demands.append(max(0.0, d_val))
        tanks[c.idx] = _ContinuousTankState(
            capacity=c.tank_capacity,
            initial_inv=c.initial_inventory,
            safety_stock=c.safety_stock,
            holding_cost=c.holding_cost_per_unit,
            stockout_penalty=c.stockout_penalty_per_unit,
            daily_demands=demands,
        )

    # 2. Group planned routes by (day, vehicle_id)
    routes_by_day_veh: dict[tuple[int, int], list[Route]] = defaultdict(list)
    for r in schedule.routes:
        if r.stops:
            routes_by_day_veh[(r.day, r.vehicle_id)].append(r)

    env = simpy.Environment()
    loading_bays = simpy.Resource(env, capacity=cfg.depot_loading_bays)

    dist_mat = instance.distance_matrix
    time_mat = instance.time_matrix
    reload_hrs = instance.depot.reload_time_min / 60.0

    # Shared telemetry accumulators for this replication
    state = {
        "transport_cost": 0.0,
        "fixed_cost": 0.0,
        "overtime_hours": 0.0,
        "overtime_shifts": 0,
        "breakdowns": 0,
        "aborted_stops": 0,
        "depot_queue_wait_hours": 0.0,
    }

    def vehicle_day_process(day: int, vehicle_id: int, day_routes: list[Route]):
        vehicle = instance.get_vehicle(vehicle_id)
        start_time = day * 24.0 + cfg.shift_start_hour
        yield env.timeout(start_time)

        shift_start = env.now
        hard_cutoff = shift_start + vehicle.max_shift_hours + cfg.max_overtime_hours
        state["fixed_cost"] += vehicle.fixed_cost_per_day

        for trip_idx, route in enumerate(day_routes):
            # Multi-trip tankers must queue at Trafford Park cryogenic filling bays
            if trip_idx > 0:
                q_enter = env.now
                with loading_bays.request() as req:
                    yield req
                    state["depot_queue_wait_hours"] += env.now - q_enter
                    yield env.timeout(reload_hrs)

            # Determine if this trip suffers a mechanical/valve breakdown on a random leg
            n_legs = len(route.stops) + 1
            breakdown_leg = (
                int(rng.integers(0, n_legs))
                if float(rng.random()) < cfg.breakdown_prob_per_trip
                else -1
            )

            prev_node = 0
            aborted = False

            for stop_pos, stop in enumerate(route.stops):
                c_idx = stop.customer_idx
                cust = instance.get_customer(c_idx)

                # Travel from prev_node to customer
                travel_h = time_mat[prev_node][c_idx] * _sample_traffic_factor(rng, cfg)
                svc_h = cust.service_time_min / 60.0
                return_est_h = time_mat[c_idx][0]

                # Check if legal tachograph cap would be exceeded before starting leg
                if env.now + travel_h + svc_h + return_est_h > hard_cutoff:
                    state["aborted_stops"] += len(route.stops) - stop_pos
                    aborted = True
                    break

                yield env.timeout(travel_h)
                state["transport_cost"] += dist_mat[prev_node][c_idx] * vehicle.cost_per_km

                # Breakdown during transit leg
                if stop_pos == breakdown_leg:
                    state["breakdowns"] += 1
                    delay = float(
                        rng.uniform(cfg.breakdown_delay_min_hrs, cfg.breakdown_delay_max_hrs)
                    )
                    yield env.timeout(delay)
                    if env.now + svc_h > hard_cutoff:
                        state["aborted_stops"] += len(route.stops) - stop_pos
                        aborted = True
                        prev_node = c_idx
                        break

                # Pump gas into customer tank at real arrival time
                tanks[c_idx].receive_delivery(env.now, stop.delivery_qty)
                yield env.timeout(svc_h)
                prev_node = c_idx

            # Return to depot from last visited node
            if prev_node != 0:
                ret_travel_h = time_mat[prev_node][0] * _sample_traffic_factor(rng, cfg)
                yield env.timeout(ret_travel_h)
                state["transport_cost"] += dist_mat[prev_node][0] * vehicle.cost_per_km

                if not aborted and breakdown_leg == len(route.stops):
                    state["breakdowns"] += 1
                    delay = float(
                        rng.uniform(cfg.breakdown_delay_min_hrs, cfg.breakdown_delay_max_hrs)
                    )
                    yield env.timeout(delay)

            if aborted:
                # Abort any remaining trips for this vehicle today
                remaining_trips = day_routes[trip_idx + 1 :]
                state["aborted_stops"] += sum(len(r.stops) for r in remaining_trips)
                break

        # End-of-shift overtime accounting
        shift_duration = env.now - shift_start
        if shift_duration > vehicle.max_shift_hours + 1e-6:
            state["overtime_hours"] += shift_duration - vehicle.max_shift_hours
            state["overtime_shifts"] += 1

    # Spawn a SimPy process for every active (day, vehicle_id)
    for (day, v_id), day_routes in sorted(routes_by_day_veh.items()):
        env.process(vehicle_day_process(day, v_id, day_routes))

    # Run simulation past final shift return to complete all vehicle processes
    env.run(until=(horizon + 1) * 24.0)

    # Flush every tank continuously to exact horizon end
    horizon_end = horizon * 24.0
    holding_cost = 0.0
    stockout_penalty = 0.0
    safety_penalty = 0.0
    stockout_events = 0
    hospital_stockout_events = 0
    safety_breach_events = 0

    for c in instance.customers:
        tk = tanks[c.idx]
        tk.advance_to(horizon_end)
        holding_cost += tk.total_holding_cost
        stockout_penalty += tk.total_stockout_litres * c.stockout_penalty_per_unit
        safety_penalty += tk.total_safety_penalty

        c_so = sum(1 for flag in tk.day_stockout if flag)
        stockout_events += c_so
        if c.sector == "hospital":
            hospital_stockout_events += c_so
        safety_breach_events += sum(1 for flag in tk.day_safety_breach if flag)

    overtime_cost = state["overtime_hours"] * cfg.overtime_cost_per_hr
    operational_cost = state["transport_cost"] + state["fixed_cost"] + holding_cost + overtime_cost
    risk_adjusted_cost = operational_cost + stockout_penalty + safety_penalty

    total_cust_days = instance.num_customers * horizon
    service_level_pct = 100.0 * (1.0 - stockout_events / max(1, total_cust_days))

    metrics = ReplicationMetrics(
        replication=rep_index,
        operational_cost=round(operational_cost, 2),
        risk_adjusted_cost=round(risk_adjusted_cost, 2),
        overtime_cost=round(overtime_cost, 2),
        stockout_penalty=round(stockout_penalty, 2),
        stockout_events=stockout_events,
        hospital_stockout_events=hospital_stockout_events,
        safety_breach_events=safety_breach_events,
        overtime_hours=round(state["overtime_hours"], 3),
        overtime_shifts=int(state["overtime_shifts"]),
        breakdown_events=int(state["breakdowns"]),
        aborted_stops=int(state["aborted_stops"]),
        depot_queue_wait_hours=round(state["depot_queue_wait_hours"], 3),
        service_level_pct=round(service_level_pct, 2),
    )
    return metrics, tanks


def run_monte_carlo_simulation(
    instance: ProblemInstance,
    schedule: Schedule,
    config: SimulationConfig | None = None,
) -> SimulationSummary:
    """Run N stochastic replications in the SimPy Digital Twin and aggregate risk KPIs."""
    cfg = config or SimulationConfig()
    seed_seq = np.random.SeedSequence(cfg.seed)
    child_seeds = [int(s.generate_state(1)[0]) for s in seed_seq.spawn(cfg.n_replications)]

    rep_metrics: list[ReplicationMetrics] = []
    # customer_idx -> list of end_of_day_levels arrays (shape: [n_reps, horizon + 1])
    cust_trajs: dict[int, list[list[float]]] = {c.idx: [] for c in instance.customers}
    cust_so_reps: dict[int, int] = {c.idx: 0 for c in instance.customers}
    cust_sb_reps: dict[int, int] = {c.idx: 0 for c in instance.customers}
    cust_min_pcts: dict[int, list[float]] = {c.idx: [] for c in instance.customers}

    for rep_idx, r_seed in enumerate(child_seeds):
        m, tanks = run_single_replication(instance, schedule, cfg, rep_idx, r_seed)
        rep_metrics.append(m)

        for c in instance.customers:
            tk = tanks[c.idx]
            cust_trajs[c.idx].append(tk.end_of_day_levels)
            if any(tk.day_stockout):
                cust_so_reps[c.idx] += 1
            if any(tk.day_safety_breach):
                cust_sb_reps[c.idx] += 1
            cust_min_pcts[c.idx].append(100.0 * tk.min_level_seen / c.tank_capacity)

    n = cfg.n_replications
    op_costs = [m.operational_cost for m in rep_metrics]
    risk_costs = [m.risk_adjusted_cost for m in rep_metrics]

    customer_risks: list[CustomerRiskProfile] = []
    for c in instance.customers:
        arr = np.array(cust_trajs[c.idx], dtype=float)
        p5 = [round(float(x), 1) for x in np.percentile(arr, 5, axis=0)]
        mean_tr = [round(float(x), 1) for x in np.mean(arr, axis=0)]
        p95 = [round(float(x), 1) for x in np.percentile(arr, 95, axis=0)]
        customer_risks.append(
            CustomerRiskProfile(
                customer_idx=c.idx,
                code=c.code,
                name=c.name,
                sector=c.sector,
                stockout_probability_pct=round(100.0 * cust_so_reps[c.idx] / n, 2),
                safety_breach_probability_pct=round(100.0 * cust_sb_reps[c.idx] / n, 2),
                mean_min_inventory_pct=round(float(np.mean(cust_min_pcts[c.idx])), 2),
                p5_trajectory=p5,
                mean_trajectory=mean_tr,
                p95_trajectory=p95,
            )
        )

    # Sort highest stockout risk customers first for immediate planner visibility
    customer_risks.sort(
        key=lambda cr: (cr.stockout_probability_pct, cr.safety_breach_probability_pct),
        reverse=True,
    )

    return SimulationSummary(
        n_replications=n,
        config=cfg,
        mean_operational_cost=round(float(np.mean(op_costs)), 2),
        p95_operational_cost=round(float(np.percentile(op_costs, 95)), 2),
        mean_risk_adjusted_cost=round(float(np.mean(risk_costs)), 2),
        p95_risk_adjusted_cost=round(float(np.percentile(risk_costs, 95)), 2),
        mean_service_level_pct=round(float(np.mean([m.service_level_pct for m in rep_metrics])), 2),
        any_stockout_prob_pct=round(
            100.0 * sum(1 for m in rep_metrics if m.stockout_events > 0) / n, 2
        ),
        hospital_stockout_prob_pct=round(
            100.0 * sum(1 for m in rep_metrics if m.hospital_stockout_events > 0) / n, 2
        ),
        mean_stockout_events=round(float(np.mean([m.stockout_events for m in rep_metrics])), 3),
        mean_safety_breach_events=round(
            float(np.mean([m.safety_breach_events for m in rep_metrics])), 3
        ),
        mean_overtime_hours=round(float(np.mean([m.overtime_hours for m in rep_metrics])), 3),
        overtime_shift_prob_pct=round(
            100.0 * sum(1 for m in rep_metrics if m.overtime_shifts > 0) / n, 2
        ),
        mean_breakdowns=round(float(np.mean([m.breakdown_events for m in rep_metrics])), 3),
        mean_aborted_stops=round(float(np.mean([m.aborted_stops for m in rep_metrics])), 3),
        mean_depot_queue_wait_min=round(
            float(np.mean([m.depot_queue_wait_hours * 60.0 for m in rep_metrics])), 2
        ),
        customer_risks=customer_risks,
        replication_costs=op_costs,
    )


def compare_schedules_in_twin(
    instance: ProblemInstance,
    baseline_schedule: Schedule,
    optimized_schedule: Schedule,
    config: SimulationConfig | None = None,
) -> StressTestComparison:
    """Compare baseline vs optimized schedules under Common Random Numbers (CRN)."""
    cfg = config or SimulationConfig()
    base_sim = run_monte_carlo_simulation(instance, baseline_schedule, cfg)
    opt_sim = run_monte_carlo_simulation(instance, optimized_schedule, cfg)

    mean_op_sav = (
        100.0
        * (base_sim.mean_operational_cost - opt_sim.mean_operational_cost)
        / base_sim.mean_operational_cost
        if base_sim.mean_operational_cost > 0
        else 0.0
    )
    p95_risk_sav = (
        100.0
        * (base_sim.p95_risk_adjusted_cost - opt_sim.p95_risk_adjusted_cost)
        / base_sim.p95_risk_adjusted_cost
        if base_sim.p95_risk_adjusted_cost > 0
        else 0.0
    )

    return StressTestComparison(
        baseline=base_sim,
        optimized=opt_sim,
        mean_op_cost_savings_pct=round(mean_op_sav, 2),
        p95_risk_cost_savings_pct=round(p95_risk_sav, 2),
        service_level_delta_pct=round(
            opt_sim.mean_service_level_pct - base_sim.mean_service_level_pct, 2
        ),
        stockout_prob_delta_pct=round(
            opt_sim.any_stockout_prob_pct - base_sim.any_stockout_prob_pct, 2
        ),
    )
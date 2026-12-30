"""Large-scale (30 to 300 customers) scaling & acceptance-mode ablation benchmarks."""

from __future__ import annotations

import csv
from pathlib import Path

from src.data.generator import generate_instance
from src.simulation.digital_twin import SimulationConfig, run_monte_carlo_simulation
from src.solver.hyper_heuristic import AcceptanceMode, HyperHeuristicSolver, SolverConfig

BENCHMARK_SCALES: list[tuple[int, int, int, float]] = [
    # (num_customers, num_vehicles, max_iterations, time_limit_sec)
    (30, 6, 800, 10.0),
    (50, 10, 800, 15.0),
    (100, 18, 700, 20.0),
    (200, 35, 500, 25.0),
    (300, 52, 400, 30.0),
]

ACCEPTANCE_MODES: list[AcceptanceMode] = ["simulated_annealing", "great_deluge"]


def run_benchmarks() -> None:
    out_dir = Path("benchmarks")
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "results.csv"

    rows: list[dict[str, object]] = []

    print("=" * 98)
    print("CryoRoute-IRP Scaling & Hyper-Heuristic Acceptance Ablation Benchmark (7-Day Horizon)")
    print("=" * 98)

    for n_cust, n_veh, max_iter, time_lim in BENCHMARK_SCALES:
        instance = generate_instance(
            num_customers=n_cust,
            num_vehicles=n_veh,
            horizon_days=7,
            seed=42,
        )

        for mode in ACCEPTANCE_MODES:
            cfg = SolverConfig(
                max_iterations=max_iter,
                time_limit_sec=time_lim,
                seed=42,
                acceptance=mode,
            )
            res = HyperHeuristicSolver(instance, config=cfg).solve()

            # Fast 20-rep Digital Twin validation on the optimised plan
            twin = run_monte_carlo_simulation(
                instance,
                res.schedule,
                SimulationConfig(n_replications=20, seed=2026),
            )

            row = {
                "customers": n_cust,
                "vehicles": n_veh,
                "acceptance": mode,
                "feasible": res.evaluation.is_feasible,
                "baseline_cost_gbp": res.baseline_evaluation.operational_cost,
                "opt_cost_gbp": res.evaluation.operational_cost,
                "cost_savings_pct": res.cost_reduction_pct,
                "baseline_dist_km": res.baseline_evaluation.total_distance_km,
                "opt_dist_km": res.evaluation.total_distance_km,
                "dist_savings_pct": res.distance_reduction_pct,
                "iterations": res.iterations_completed,
                "solve_time_sec": res.solve_time_sec,
                "twin_service_level_pct": twin.mean_service_level_pct,
                "twin_hosp_so_prob_pct": twin.hospital_stockout_prob_pct,
            }
            rows.append(row)

            print(
                f"[{n_cust:3d}c/{n_veh:2d}v | {mode:19s}] "
                f"Base £{row['baseline_cost_gbp']:9,.0f} -> Opt £{row['opt_cost_gbp']:9,.0f} "
                f"({row['cost_savings_pct']:+5.2f}% cost, {row['dist_savings_pct']:+5.2f}% dist) | "
                f"{row['iterations']:3d} iters in {row['solve_time_sec']:5.2f}s | "
                f"Twin SL: {row['twin_service_level_pct']:5.2f}%"
            )

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nSaved raw results to {csv_path}")
    print("\n--- Markdown Table for README.md ---")
    print(
        "| Scale (Tanks / Fleet) | Acceptance | Baseline Cost | Optimised Cost | "
        "Cost Saved | Dist Saved | Solve Time | Twin Service Level |"
    )
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        label = "Simulated Annealing" if r["acceptance"] == "simulated_annealing" else "Great Deluge"
        print(
            f"| {r['customers']} / {r['vehicles']} | {label} | "
            f"£{r['baseline_cost_gbp']:,.0f} | £{r['opt_cost_gbp']:,.0f} | "
            f"{r['cost_savings_pct']:+.2f}% | {r['dist_savings_pct']:+.2f}% | "
            f"{r['solve_time_sec']:.2f}s | {r['twin_service_level_pct']:.2f}% |"
        )


if __name__ == "__main__":
    run_benchmarks()
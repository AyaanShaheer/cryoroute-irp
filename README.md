# 🚚 CryoRoute-IRP

### Industrial Gas Inventory Routing, Selection Hyper-Heuristic Optimisation & SimPy Digital Twin

**A full-stack decision-support platform for multi-period cryogenic tanker routing in North West England.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Control%20Tower-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![SimPy](https://img.shields.io/badge/SimPy-Digital%20Twin-2563EB)](https://simpy.readthedocs.io/)
[![Tests](https://img.shields.io/badge/tests-17%20passed-brightgreen)](tests/)
[![Docker](https://img.shields.io/badge/Docker%20Compose-ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)

> An applied-AI operations project built for **KTP AIOps · University of Manchester** — demonstrating the
> complete loop **generate → optimise → evaluate → stress-test → govern → observe** with reproducible
> experiments, an auditable decision-support API and human-in-the-loop control.

---

## 📈 Results at a Glance

| Metric | Result |
|---|---|
| **Best operational cost reduction** | **7.21%** (£13,556 → £12,578, 30 tanks / 6 tankers) |
| **Best fleet distance reduction** | **14.64%** on the same benchmark run |
| **Deterministic feasibility** | **10 / 10** benchmark runs 100% feasible |
| **Digital-twin reliability** | **97.1–98.9%** mean service level at 30–100 tank scale |
| **Digital-twin cost saving** | **−4.14%** mean operational cost (50 CRN replications) |
| **Scale tested** | **30 → 300 customers**, **6 → 52 tankers** |
| **Solve time** | **0.46 – 9.24 s** across benchmark scales |
| **Automated tests** | **17 passed** across 5 test modules |

---

## The Problem

Industrial gases such as liquid nitrogen, oxygen and argon are delivered in bulk by cryogenic tankers to
hospitals, manufacturing plants, food processors and chemical sites. Every customer tank has:

- a finite **tank capacity** and **safety stock** that must be protected,
- stochastic **daily demand** with sector-specific volatility,
- a severe **stockout penalty** — highest for hospitals where failure is a life-safety event.

The operator must decide **who to visit, on which day, with how much, and in what route order** across a
7-day horizon while respecting tanker capacity, a 9-hour UK/EU HGV shift limit, depot reload time,
multi-trip duty rules and tank ullage limits. Manual planning is reactive: it leaves cost on the table and
hides risk until a stockout happens.

**CryoRoute-IRP turns that problem into an AI operations platform:**

1. A deterministic **feasibility + objective evaluator** acts as the single source of truth.
2. A **Selection Hyper-Heuristic / ALNS** engine competes 8 low-level heuristics to improve on a reactive
   baseline under Simulated Annealing or Great Deluge acceptance.
3. A **SimPy discrete-event digital twin** runs Monte Carlo stress tests with Common Random Numbers to
   measure operational risk: stockouts, safety breaches, breakdowns, overtime, depot queues and tachograph aborts.
4. A **FastAPI backend** and **Streamlit control tower** expose what-if analysis, planner locks and
   geospatial dispatch views for human decision-makers.

---

## 📸 Control Tower Gallery

Real screenshots from the running FastAPI + Streamlit dashboard (30 tank scenario, seed 42).

| 🗺️ Route Map & Dispatch Manifest | 🛢️ Tank Trajectory & Risk Fan Chart |
|---|---|
| ![Route map and dispatch manifest](docs/assets/screenshot_route_map.png) | ![Tank inventory trajectory and digital twin risk band](docs/assets/screenshot_tank_risk.png) |
| Geospatial PyDeck routes coloured by tanker, day selector, sector-coloured customers and a live dispatch manifest. | Optimised vs baseline inventory, SimPy P5–P95 fan band, tank capacity and safety-stock limits. |

| ⚙️ Hyper-Heuristic Telemetry | 🌪️ Digital Twin Stress Lab |
|---|---|
| ![Hyper-heuristic convergence and operator telemetry](docs/assets/screenshot_telemetry.png) | ![Digital twin Monte Carlo cost distribution](docs/assets/screenshot_twin_lab.png) |
| Live convergence curve, learned adaptive weights and hit-rates for all 8 low-level heuristics. | 50-replication Common Random Number Monte Carlo comparison of baseline vs optimised plans. |

| 🎛️ Human-in-the-Loop What-If Analysis | |
|---|---|
| ![Planner overrides and what-if impact summary](docs/assets/screenshot_hitl_whatif.png) | Commit mandatory planner locks and preview the exact deterministic cost delta plus downstream digital-twin risk impact before accepting. |

---

## 🏗️ System Architecture

![CryoRoute-IRP system architecture](docs/assets/architecture.svg)

```mermaid
flowchart LR
    G[NW England Instance Generator] --> D[Pydantic Domain Models]
    D --> E[Deterministic Evaluator]
    E --> S[Selection Hyper-Heuristic / ALNS]
    S --> R[Daily VRP Router + 2-opt]
    L[Planner Locks HITL] --> S
    S --> T[SimPy Monte Carlo Digital Twin]
    S --> A[FastAPI Decision-Support API]
    T --> A
    A --> U[Streamlit Control Tower]
    A --> C[Docker Compose: API + Dashboard]
```

### Design Principles

| Principle | Implementation |
|---|---|
| **Single source of truth** | Every schedule is scored by `evaluate_schedule` for feasibility, cost, inventory dynamics and constraint penalties. |
| **Exact evaluator as ground truth** | The hyper-heuristic proposes candidates; the deterministic evaluator independently accepts or rejects them. |
| **Reproducible stochasticity** | Seeded instance generation, seeded solver RNG and Common Random Numbers (CRN) across baseline/optimised twin runs. |
| **Human-in-the-loop by design** | `PlannerLock` constraints force visits on specific days without invalidating feasibility; what-if previews are non-destructive. |
| **Observable by default** | Convergence history, adaptive LLH weights, operator hit-rates, per-customer risk profiles and percentile trajectories are returned over the API. |
| **Deployable** | Two-service Docker Compose stack with API healthcheck and dependency ordering. |

---

## ✨ Feature Highlights

- **Realistic North West England instances** — 20 regional hubs (Manchester, Liverpool, Preston, Leeds, Sheffield, …), a Trafford Park cryogenic depot, four customer sectors with distinct tank sizes, demand volatility, safety-stock ratios and stockout penalties, plus a heterogeneous fleet of 24,000 L / 30,000 L tankers.
- **Exact multi-period evaluator** — tank overflow clipping, safety-stock breaches, stockouts, vehicle capacity, shift overtime with multi-trip reload time, planner locks and full inventory trajectories.
- **Selection Hyper-Heuristic / ALNS** — adaptive reinforcement-weighted roulette wheel selecting among **8 low-level heuristics**, coupled with a fast daily VRP router using cheapest feasible insertion, multi-trip reload handling and 2-opt local search.
- **Two acceptance criteria** — Simulated Annealing and Great Deluge, selectable at runtime and benchmarked head-to-head.
- **SimPy discrete-event digital twin** — continuous-time tank drawdown, stochastic demand and spikes, log-normal road congestion, per-trip breakdowns, two-bay depot reload queueing, UK tachograph hard cut-offs, driver overtime, aborted stops and Monte Carlo risk percentiles.
- **Decision-support REST API** — scenario lifecycle, solve, planner locks, simulate and what-if analysis with Pydantic validation and OpenAPI docs.
- **Interactive control tower** — route map, dispatch manifest, tank fan charts, prioritised risk watchlist, HITL lock management, hyper-heuristic telemetry and Monte Carlo cost distributions.
- **Scale benchmarks** — 30 to 300 customer tanks in `benchmarks/results.csv`, reproducible with one command.

---

## 🚀 Quick Start

### Option A — Docker Compose (recommended)

```bash
docker compose up --build
```

| Service | URL |
|---|---|
| Streamlit Control Tower | http://localhost:8501 |
| FastAPI Backend | http://localhost:8000 |
| Interactive API Docs (Swagger) | http://localhost:8000/docs |
| Health Check | http://localhost:8000/health |

The dashboard container waits for the API healthcheck before starting.

### Option B — Local Python

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Terminal 1 — start the API:

```bash
uvicorn src.api.main:app --reload --port 8000
```

Terminal 2 — start the dashboard:

```bash
streamlit run src/ui/app.py
```

Open http://localhost:8501 and click **Generate & Optimise Network**.

### Run the Test Suite

```bash
pytest -q
# 17 passed
```

### Reproduce the Benchmarks

```bash
python -m benchmarks.run_benchmarks
```

Writes `benchmarks/results.csv` and prints a ready-to-paste Markdown table.

### Regenerate README Charts

```bash
python docs/generate_assets.py
```

Regenerates all SVG charts in `docs/assets/` from `benchmarks/results.csv` and a seeded 30-tank demo run.

---

## 🧠 How It Works

### 1. Data & Constraints

Instances are generated around a **Manchester Cryogenic Hub (Trafford Park)** (`53.4712°N, 2.3195°W`) using
real regional hub coordinates, perturbed customer locations, haversine distances and a 1.28 UK road
circuity factor.

| Sector | Tank range (L) | Daily demand ratio | Demand CV | Safety stock ratio | Stockout penalty (£/L) | Service time |
|---|---:|---:|---:|---:|---:|---:|
| Hospital | 12,000–22,000 | 0.14–0.24 | 0.12 | 0.25 | 150.00 | 45 min |
| Manufacturing | 10,000–28,000 | 0.12–0.28 | 0.20 | 0.15 | 45.00 | 35 min |
| Food processing | 8,000–18,000 | 0.15–0.26 | 0.18 | 0.15 | 40.00 | 30 min |
| Chemicals | 15,000–32,000 | 0.14–0.25 | 0.16 | 0.20 | 65.00 | 40 min |

The fleet alternates 30,000 L tankers (fixed £240/day, £1.75/km) and 24,000 L tankers (£210/day, £1.55/km),
each with a 9-hour shift limit, 55 km/h average road speed and a 45-minute depot reload between trips.

**Objective function:**

```text
J = transport + fixed_vehicle + holding
    + stockout_penalty + safety_stock_penalty
    + constraint_penalty
```

Hard-constraint penalties are intentionally severe (e.g. £25,000 base for vehicle overload, shift violation
or missed planner lock) so the search prioritises feasibility before cost. A schedule is **feasible** only when
capacity, shift, tank overflow, stockout and lock violations are all zero.

### 2. Selection Hyper-Heuristic / ALNS

The solver maintains a **visit plan** (`customer → set of delivery days`) and converts it into routed schedules
through forward-simulated Order-Up-To quantities and the daily VRP router. Eight low-level heuristics compete via
an adaptive roulette wheel that updates every 25 iterations using reaction factor `r = 0.25`:

| # | Low-Level Heuristic | Purpose |
|---:|---|---|
| 1 | `shift_visit_day` | Shift 1–2 non-locked visits by ±1 day |
| 2 | `geo_cluster_sync` | Pull nearby customers' visits onto a shared day |
| 3 | `day_consolidation` | Empty a lightly loaded day to reduce fixed dispatch cost |
| 4 | `shaw_cluster_retime` | ALNS Shaw destroy + greedy timing repair for a geographic cluster |
| 5 | `worst_visit_retime` | Remove high-detour isolated visits and repair timing |
| 6 | `insert_urgent_visit` | Proactively insert a visit before a stockout/safety breach |
| 7 | `prune_redundant_visit` | Drop a redundant visit to remove a trip |
| 8 | `swap_customer_days` | Swap visit days between two customers to balance shift loads |

**Acceptance:** Simulated Annealing (`exp(-Δ/T)`, geometric cooling) or Great Deluge (comparison against a
decaying water level). Every candidate is scored by the exact evaluator. Day-level routing results are cached
keyed by `(day, stops)` to keep iterations fast.

### 3. SimPy Digital Twin

The digital twin replays a fixed schedule under stochastic conditions using `simpy.Environment`:

- **Continuous inventory** — each tank drains at `daily_demand / 24` L/hour; deliveries auto-shut-off at physical ullage.
- **Demand risk** — normal daily demand (`daily_demand_std × volatility_scale`) with a 3% daily surge chance (+45%).
- **Road congestion** — log-normal travel-time multiplier with a +6% mean bias.
- **Breakdowns** — 4% chance per trip; 1.25–3.5 hour delay on a random leg.
- **Depot contention** — multi-trip tankers queue at 2 concurrent cryogenic loading bays.
- **Tachograph & overtime** — hard cut-off beyond shift + 2 hours aborts remaining stops; overtime costed at £85/hr.
- **Common Random Numbers** — the same child seed sequence is applied to baseline and optimised schedules for paired comparisons.

### 4. Human-in-the-Loop Decision Support

Planner locks let an operator mandate a delivery on a specific day (optionally with minimum litres). The API
can re-evaluate instantly without re-solving, re-optimise with the lock committed, or run a **non-destructive
what-if** that solves both before/after states and compares deterministic cost against twin risk:

```json
{
  "extra_locks": [{ "day": 2, "customer_idx": 23, "min_qty": 0 }],
  "solve_params": { "max_iterations": 500, "time_limit_sec": 15, "seed": 42 },
  "simulation_config": { "n_replications": 50, "seed": 2026 }
}
```

---

## 📊 Benchmark Results

Fixed 7-day horizon, seed 42, five scales from 30 to 300 tanks with time-gated iteration budgets
(800 / 800 / 700 / 500 / 400). Each optimised plan is also validated with a 20-replication digital-twin run.
Raw data: [`benchmarks/results.csv`](benchmarks/results.csv).

![Cost and distance savings across scales](docs/assets/benchmark_savings.svg)

| Scale (tanks / tankers) | Acceptance | Baseline cost | Optimised cost | Cost saved | Distance saved | Solve time | Twin service level | Hospital stockout prob. |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 30 / 6 | Simulated Annealing | £13,556 | £12,790 | **5.65%** | 12.53% | 0.54 s | 98.88% | 0.0% |
| 30 / 6 | Great Deluge | £13,556 | £12,578 | **7.21%** | 14.64% | 0.46 s | 98.93% | 5.0% |
| 50 / 10 | Simulated Annealing | £22,614 | £21,178 | **6.35%** | 9.02% | 1.16 s | 97.83% | 15.0% |
| 50 / 10 | Great Deluge | £22,614 | £21,341 | **5.63%** | 7.94% | 0.89 s | 98.37% | 15.0% |
| 100 / 18 | Simulated Annealing | £44,735 | £42,426 | **5.16%** | 9.76% | 2.76 s | 97.95% | 25.0% |
| 100 / 18 | Great Deluge | £44,735 | £43,550 | **2.65%** | 6.90% | 2.65 s | 97.14% | 95.0% |
| 200 / 35 | Simulated Annealing | £83,411 | £83,383 | 0.03% | 0.33% | 5.92 s | 86.64% | 100.0% |
| 200 / 35 | Great Deluge | £83,411 | £83,411 | 0.00% | 0.00% | 6.29 s | 86.93% | 100.0% |
| 300 / 52 | Simulated Annealing | £128,473 | £127,137 | 1.04% | 1.85% | 9.24 s | 79.37% | 100.0% |
| 300 / 52 | Great Deluge | £128,473 | £128,300 | 0.13% | 0.64% | 8.93 s | 78.89% | 100.0% |

![Scaling runtime and reliability profile](docs/assets/scaling_performance.svg)

**Reading the results honestly:**

- **All 10 deterministic benchmark schedules are 100% feasible** under the exact evaluator.
- At **30–100 tanks**, the hyper-heuristic delivers **2.65–7.21% operational cost savings** and **6.9–14.6% fleet distance savings**. Digital-twin service levels stay at **97.1–98.9%**.
- On the 30-tank instance, 800 iterations reaches £13,556 → £12,790 (5.65%); the default 500-iteration UI run reaches £13,556 → £12,951 (4.47%) in ~0.5 s — a clear speed/quality dial for live decision support.
- At **200–300 tanks**, the fixed iteration and time budgets (5–9 seconds) are no longer enough for the heuristics to meaningfully refine the constructive baseline: cost gains shrink and stochastic service level falls to ~79–87%. This is a **scale-out signal** — the next investment is parallel/distributed search and adaptive budgets, rather than overstating optimality.

### Hyper-Heuristic Behaviour & Reliability

On the 30-tank / 6-tanker demo run (seed 42, 500 iterations, Simulated Annealing, ~0.4 s), the solver
improves on the reactive baseline while the adaptive selector quickly reinforces `shift_visit_day`:

| Convergence & LLH weights | Busiest-day dispatch network |
|---|---|
| ![Convergence curve and learned heuristic weights](docs/assets/convergence_telemetry.svg) | ![North West England optimised dispatch network](docs/assets/network_map.svg) |

The digital twin shows a clear distribution shift from reactive to optimised plans under identical random
demand, congestion and failure streams:

| Tank risk fan chart | Monte Carlo cost distribution |
|---|---|
| ![Tank trajectory with P5-P95 digital twin band](docs/assets/tank_trajectory.svg) | ![Digital twin operational cost distribution](docs/assets/twin_cost_distribution.svg) |

> **Digital twin snapshot (30 tanks, 50 CRN replications, seed 2026):** mean operational cost falls
> **£13,550 → £12,989 (−4.14%)**, service level reaches **98.74%**, mean driver overtime is **2.19 h/week**,
> and hospital stockout probability is **8.0%**. The twin exposes the next real-world trade-off — protecting
> hospital service level further via planner locks — which the HITL what-if tab quantifies before committing.

---

## 🔌 Decision-Support API

FastAPI serves interactive OpenAPI documentation at `/docs`. Core endpoints:

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Liveness check (`{"status": "ok"}`) |
| `POST` | `/api/v1/instances/generate` | Generate a seeded NW England instance (10–300 customers, 3–50 vehicles, 3–14 days) |
| `GET` | `/api/v1/scenarios` | List scenario summaries (solution/simulation status, cost, risk) |
| `GET` | `/api/v1/scenarios/{id}` | Full scenario state: instance, locks, solver result, simulation comparison |
| `DELETE` | `/api/v1/scenarios/{id}` | Delete a scenario |
| `POST` | `/api/v1/scenarios/{id}/solve` | Run baseline + hyper-heuristic; returns schedule, evaluation, convergence and operator telemetry |
| `PUT` | `/api/v1/scenarios/{id}/locks` | Replace planner locks; optionally re-optimise or fast re-evaluate |
| `POST` | `/api/v1/scenarios/{id}/simulate` | Run the SimPy Monte Carlo CRN stress test on baseline vs optimised schedules |
| `POST` | `/api/v1/scenarios/{id}/what-if` | Non-destructive before/after solve + twin comparison for hypothetical extra locks |

**Example workflow:**

```bash
# 1. Generate a scenario
SCN=$(curl -s -X POST http://localhost:8000/api/v1/instances/generate \
  -H 'Content-Type: application/json' \
  -d '{"num_customers":30,"num_vehicles":6,"horizon_days":7,"seed":42}' \
  | python -c 'import sys,json; print(json.load(sys.stdin)["scenario_id"])')

# 2. Optimise
curl -s -X POST "http://localhost:8000/api/v1/scenarios/$SCN/solve" \
  -H 'Content-Type: application/json' \
  -d '{"max_iterations":500,"time_limit_sec":15,"seed":42,"acceptance":"simulated_annealing"}'

# 3. Stress-test in the digital twin
curl -s -X POST "http://localhost:8000/api/v1/scenarios/$SCN/simulate" \
  -H 'Content-Type: application/json' \
  -d '{"config":{"n_replications":50,"seed":2026}}'
```

---

## 🧪 Testing

```bash
pytest -q
# 17 passed
```

| Test module | Coverage |
|---|---|
| `tests/test_phase1.py` | Instance geometry/reproducibility, empty-schedule stockouts, tank overflow and vehicle overload detection, planner-lock enforcement |
| `tests/test_phase2.py` | Baseline feasibility, hyper-heuristic improvement over baseline, lock respect, Great Deluge acceptance and telemetry invariants |
| `tests/test_phase3.py` | Digital twin reproducibility, stress-test monotonicity, breakdown-driven tachograph aborts, CRN comparison and fan-chart percentile ordering |
| `tests/test_phase4.py` | FastAPI health/lifecycle, solve→simulate pipeline, HITL lock validation and re-optimisation, what-if comparison |
| `tests/test_phase5.py` | End-to-end UI client against ASGI app, PyDeck map layer/manifest assembly, trajectory lookup and operator telemetry dataframe |

---

## 📁 Project Structure

```text
cryoroute-irp/
├── src/
│   ├── data/
│   │   └── generator.py          # NW England hubs, sector specs, road distance/time matrices
│   ├── models/
│   │   ├── domain.py             # Pydantic problem, route, schedule, evaluation models
│   │   └── evaluator.py          # Deterministic feasibility checker & objective evaluator
│   ├── solver/
│   │   ├── baseline.py           # Reactive urgent-first (s, S) baseline
│   │   ├── routing_utils.py      # Cheapest insertion, multi-trip reloads, 2-opt router
│   │   └── hyper_heuristic.py    # Adaptive Selection Hyper-Heuristic / ALNS engine
│   ├── simulation/
│   │   └── digital_twin.py       # SimPy discrete-event Monte Carlo & CRN risk engine
│   ├── api/
│   │   ├── main.py               # FastAPI endpoints
│   │   ├── schemas.py            # Request/response Pydantic schemas
│   │   └── store.py              # Thread-safe in-memory scenario store
│   └── ui/
│       ├── app.py                # Streamlit control tower
│       ├── api_client.py         # Typed httpx client for the backend
│       └── helpers.py            # PyDeck map layers, manifest & telemetry helpers
├── benchmarks/
│   ├── run_benchmarks.py         # 30–300 customer scaling + acceptance ablation
│   └── results.csv               # Committed benchmark results
├── docs/
│   ├── generate_assets.py        # Reproducible SVG chart generator
│   └── assets/                   # README charts and UI screenshots
├── tests/                        # 17 unit/integration tests across five phases
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

---

## 🎯 Why This Fits an AIOps Role

| AIOps competency | Evidence in this project |
|---|---|
| **Evaluation-first AI engineering** | Exact objective/constraint oracle; every heuristic move is independently verified; no unvalidated model output enters a plan. |
| **Reproducible ML/OR pipelines** | Deterministic seeds end-to-end, CRN paired simulation, versioned CSV outputs, regenerable charts and tests. |
| **Observability & telemetry** | Convergence traces, adaptive operator weights, hit-rates, per-customer risk profiles, P5/P95 fan charts, overtime/queue/breakdown KPIs. |
| **Digital twin & what-if reasoning** | Stochastic SimPy twin vets optimisation gains against demand, traffic, breakdown and regulatory-shift uncertainty before deployment. |
| **Human-in-the-loop governance** | Explicit planner locks, non-destructive what-if previews, cost-vs-risk deltas, auditable schedule/evaluation snapshots. |
| **Production-shaped delivery** | Containerised API + dashboard, healthchecks, Pydantic validation, CORS, REST contracts, OpenAPI docs. |
| **Candid scalability analysis** | Benchmarks expose the 100→300 tank performance cliff instead of hiding it, with clear next steps for distributed search. |

**Known limitations & sensible next steps**

- Scenario state is in-memory (`ScenarioStore`); production would use Postgres/Redis with auth and audit logs.
- Solver scales to ~100 tanks within seconds; beyond that, parallelise LLH evaluations and add population/portfolio search with adaptive time budgets.
- Digital twin could ingest real telemetry (tank level sensors, GPS/ETA, depot bay status) and support online re-planning with drift monitoring.
- Add OpenTelemetry metrics/traces and CI (lint, tests, benchmark smoke run) for full MLOps/AIOps lifecycle coverage.

---

## 👤 Author

**Ayaan Shaheer**  
KTP AIOps — University of Manchester submission

*Built with Python 3.12, Pydantic, NumPy, SimPy, FastAPI, Streamlit, Plotly, PyDeck, pytest and Docker.*

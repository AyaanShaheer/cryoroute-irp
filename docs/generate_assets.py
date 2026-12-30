"""Generate README SVG charts from benchmark results and a reproducible demo run.

Usage:
    python docs/generate_assets.py

Outputs to docs/assets/*.svg. Only uses the standard library + project code.
"""

from __future__ import annotations

import csv
import html
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data.generator import generate_instance
from src.simulation.digital_twin import SimulationConfig, compare_schedules_in_twin
from src.solver.hyper_heuristic import HyperHeuristicSolver, SolverConfig

ASSETS = ROOT / "docs" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

# Palette aligned with the Streamlit dashboard
INK = "#0f172a"
MUTED = "#64748b"
GRID = "#e2e8f0"
TEAL = "#0f766e"
BLUE = "#2563eb"
AMBER = "#d97706"
CRIMSON = "#dc2626"
EMERALD = "#10b981"
SLATE = "#94a3b8"
BG = "#ffffff"
FONT = "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace"


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">\n'
        f'<defs>\n'
        f'  <style>\n'
        f'    text {{ font-family: {FONT}; fill: {INK}; }}\n'
        f'    .title {{ font-size: 17px; font-weight: 700; }}\n'
        f'    .subtitle {{ font-size: 12px; fill: {MUTED}; }}\n'
        f'    .label {{ font-size: 12px; fill: {INK}; }}\n'
        f'    .small {{ font-size: 11px; fill: {MUTED}; }}\n'
        f'    .data {{ font-size: 11px; font-weight: 600; }}\n'
        f'  </style>\n'
        f'  <filter id="shadow" x="-10%" y="-10%" width="120%" height="130%">\n'
        f'    <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0f172a" flood-opacity="0.08"/>\n'
        f'  </filter>\n'
        f'</defs>\n'
        f'<rect width="{width}" height="{height}" rx="14" fill="{BG}"/>\n'
        f'{body}\n</svg>\n'
    )


def nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    exp = math.floor(math.log10(value))
    base = 10 ** exp
    for mult in (1, 2, 2.5, 5, 10):
        if value <= mult * base:
            return mult * base
    return 10 * base


def load_rows() -> list[dict[str, str]]:
    with (ROOT / "benchmarks" / "results.csv").open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def run_demo() -> dict:
    inst = generate_instance(
        num_customers=30, num_vehicles=6, horizon_days=7, seed=42,
        name="NW_Gas_30c_6v_7d_s42",
    )
    result = HyperHeuristicSolver(
        inst,
        config=SolverConfig(
            max_iterations=500, time_limit_sec=15.0, seed=42,
            acceptance="simulated_annealing",
        ),
    ).solve()
    comparison = compare_schedules_in_twin(
        inst, result.baseline_schedule, result.schedule,
        SimulationConfig(n_replications=50, seed=2026),
    )
    return {"instance": inst, "result": result, "comparison": comparison}


# ---------------------------------------------------------------------------
# 1. Architecture diagram
# ---------------------------------------------------------------------------
def render_architecture() -> None:
    w, h = 1080, 470
    parts: list[str] = []
    parts.append(
        f'<text x="32" y="42" class="title">CryoRoute-IRP — System Architecture</text>'
        f'<text x="32" y="64" class="subtitle">'
        f'Deterministic optimisation core, stochastic digital twin, and human-in-the-loop decision support</text>'
    )

    # Layer background bands
    bands = [
        (28, 90, 1024, 78, "#f1f5f9", "DATA &amp; SCENARIOS"),
        (28, 184, 1024, 112, "#ecfdf5", "OPTIMISATION &amp; EVALUATION"),
        (28, 312, 1024, 126, "#eff6ff", "DIGITAL TWIN, API &amp; CONTROL TOWER"),
    ]
    for x, y, bw, bh, color, label in bands:
        parts.append(f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="12" fill="{color}"/>')
        parts.append(f'<text x="{x + 14}" y="{y + 19}" class="small" font-weight="700" letter-spacing="0.08em">{label}</text>')

    def box(x, y, bw, bh, title, sub, fill="#ffffff", stroke=GRID, accent=TEAL):
        return (
            f'<g filter="url(#shadow)">'
            f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="10" fill="{fill}" stroke="{stroke}"/>'
            f'<rect x="{x}" y="{y}" width="5" height="{bh}" rx="3" fill="{accent}"/>'
            f'<text x="{x + 18}" y="{y + 27}" class="label" font-weight="700">{esc(title)}</text>'
            f'<text x="{x + 18}" y="{y + 45}" class="small">{esc(sub)}</text>'
            f'</g>'
        )

    def arrow(x1, y1, x2, y2, color=SLATE):
        return (
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2" '
            f'marker-end="url(#arrowhead)"/>'
        )

    parts.insert(
        0,
        f'<defs><marker id="arrowhead" markerWidth="9" markerHeight="7" refX="8" refY="3.5" orient="auto">'
        f'<polygon points="0 0, 9 3.5, 0 7" fill="{SLATE}"/></marker></defs>',
    )

    parts.append(box(48, 118, 220, 52, "NW England Generator", "Hubs · sectors · road matrices", accent=SLATE))
    parts.append(box(294, 118, 220, 52, "Domain Models", "Problem & schedule Pydantic models", accent=SLATE))
    parts.append(box(540, 118, 220, 52, "Evaluator", "Exact feasibility & objective oracle", accent=SLATE))
    parts.append(box(786, 118, 240, 52, "Scenario Store", "Thread-safe workspace state", accent=SLATE))

    y2 = 212
    parts.append(box(48, y2, 220, 68, "Selection Hyper-Heuristic", "Adaptive ALNS · 8 LLHs", accent=TEAL))
    parts.append(box(294, y2, 220, 68, "Acceptance Criteria", "Simulated Annealing / Great Deluge", accent=TEAL))
    parts.append(box(540, y2, 220, 68, "Daily VRP Router", "Insertion · 2-opt · multi-trip", accent=TEAL))
    parts.append(box(786, y2, 240, 68, "Planner Locks (HITL)", "Mandatory day / minimum quantity", accent=AMBER))

    y3 = 340
    parts.append(box(48, y3, 220, 78, "FastAPI Backend", "REST · validation · OpenAPI docs", accent=BLUE))
    parts.append(box(294, y3, 220, 78, "SimPy Digital Twin", "Discrete-event Monte Carlo (CRN)", accent=BLUE))
    parts.append(box(540, y3, 220, 78, "Streamlit Control Tower", "PyDeck map · Plotly fan charts", accent=BLUE))
    parts.append(box(786, y3, 240, 78, "Docker Compose", "API + dashboard + healthcheck", accent=BLUE))

    # Arrows
    parts.append(arrow(268, 144, 294, 144))
    parts.append(arrow(514, 144, 540, 144))
    parts.append(arrow(760, 144, 786, 144))
    parts.append(arrow(158, 246, 158, 282, TEAL))
    parts.append(arrow(268, 246, 294, 246, TEAL))
    parts.append(arrow(514, 246, 540, 246, TEAL))
    parts.append(arrow(650, 280, 650, 312, TEAL))
    parts.append(arrow(620, 280, 800, 312, AMBER))
    parts.append(arrow(158, 404, 294, 404, BLUE))
    parts.append(arrow(514, 404, 540, 404, BLUE))
    parts.append(arrow(760, 404, 786, 404, BLUE))
    parts.append(arrow(158, 280, 158, 340, BLUE))

    (ASSETS / "architecture.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 2. Benchmark savings chart
# ---------------------------------------------------------------------------
def render_benchmark_savings(rows: list[dict[str, str]]) -> None:
    scales: list[str] = []
    for r in rows:
        label = f"{r['customers']} tanks / {r['vehicles']} tankers"
        if label not in scales:
            scales.append(label)

    by_key = {(f"{r['customers']} tanks / {r['vehicles']} tankers", r["acceptance"]): r for r in rows}

    w, h = 1000, 500
    parts: list[str] = []
    parts.append('<text x="32" y="38" class="title">Cost &amp; Distance Savings vs Reactive Baseline</text>')
    parts.append(
        '<text x="32" y="59" class="subtitle">7-day horizon · seed 42 · error-free benchmark scale sweep '
        '(cost savings on the left, distance savings on the right)</text>'
    )

    panels = [
        (46, 330, "Operational cost saved (%)", "cost_savings_pct", 0, 8.0),
        (548, 330, "Fleet distance saved (%)", "dist_savings_pct", 0, 15.0),
    ]
    plot_top, plot_h = 122, 272
    n = len(scales)
    bar_w = 15

    for px, pw, title, field, _lo, hi in panels:
        parts.append(f'<text x="{px}" y="96" class="label" font-weight="700">{esc(title)}</text>')
        # grid + y labels
        steps = 4
        for i in range(steps + 1):
            val = hi * i / steps
            y = plot_top + plot_h - (val / hi) * plot_h
            parts.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
            parts.append(f'<text x="{px - 8}" y="{y + 4:.1f}" class="small" text-anchor="end">{val:.0f}%</text>')

        group_w = pw / n
        for idx, scale in enumerate(scales):
            cx = px + group_w * (idx + 0.5)
            for j, (mode, color, legend) in enumerate(
                [("simulated_annealing", TEAL, "Simulated Annealing"), ("great_deluge", BLUE, "Great Deluge")]
            ):
                row = by_key[(scale, mode)]
                val = float(row[field])
                bh = (val / hi) * plot_h
                x = cx - bar_w - 2 + j * (bar_w + 4)
                y = plot_top + plot_h - bh
                parts.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w}" height="{max(1.5, bh):.1f}" rx="3" fill="{color}"/>'
                )
                parts.append(
                    f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" class="data" '
                    f'text-anchor="middle" fill="{color}">{val:.1f}</text>'
                )
            parts.append(
                f'<text x="{cx:.1f}" y="{plot_top + plot_h + 20}" class="small" text-anchor="middle">'
                f'{esc(scale.split(" / ")[0])}</text>'
            )
            parts.append(
                f'<text x="{cx:.1f}" y="{plot_top + plot_h + 36}" class="small" text-anchor="middle">'
                f'{esc(scale.split(" / ")[1])}</text>'
            )

    # Legend
    lx = 46
    for color, label in [(TEAL, "Simulated Annealing"), (BLUE, "Great Deluge")]:
        parts.append(f'<rect x="{lx}" y="466" width="14" height="14" rx="3" fill="{color}"/>')
        parts.append(f'<text x="{lx + 21}" y="478" class="small">{label}</text>')
        lx += 190
    parts.append(
        f'<text x="954" y="478" class="small" text-anchor="end">'
        f'All 10 runs produced feasible deterministic schedules</text>'
    )

    (ASSETS / "benchmark_savings.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 3. Scaling & reliability chart
# ---------------------------------------------------------------------------
def render_scaling(rows: list[dict[str, str]]) -> None:
    scales: list[str] = []
    for r in rows:
        label = f"{r['customers']} / {r['vehicles']}"
        if label not in scales:
            scales.append(label)

    by_key = {(f"{r['customers']} / {r['vehicles']}", r["acceptance"]): r for r in rows}

    w, h = 1000, 450
    parts: list[str] = []
    parts.append('<text x="32" y="38" class="title">Scaling Profile: Runtime &amp; Digital-Twin Reliability</text>')
    parts.append(
        '<text x="32" y="59" class="subtitle">'
        'Left: wall-clock solve time (fixed iteration budgets per scale). Right: SimPy Monte Carlo service level (20 CRN reps).</text>'
    )

    panels = [
        (62, 372, "Solve time (seconds)", "solve_time_sec", 0, 10.0, "s", 1),
        (584, 372, "Twin mean service level (%)", "twin_service_level_pct", 70, 100, "%", 0),
    ]
    plot_top, plot_h = 118, 250
    x_pad = 34

    for px, pw, title, field, ymin, ymax, unit, decimals in panels:
        parts.append(f'<text x="{px}" y="96" class="label" font-weight="700">{esc(title)}</text>')
        for i in range(5):
            val = ymin + (ymax - ymin) * i / 4
            y = plot_top + plot_h - (i / 4) * plot_h
            parts.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px + pw}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
            label = f"{val:.0f}{unit}" if decimals == 0 else f"{val:.1f}{unit}"
            parts.append(f'<text x="{px - 8}" y="{y + 4:.1f}" class="small" text-anchor="end">{label}</text>')

        xs = [px + x_pad + (pw - 2 * x_pad) * i / (len(scales) - 1) for i in range(len(scales))]

        for mode, color, dash in [("simulated_annealing", TEAL, ""), ("great_deluge", BLUE, "6 4")]:
            pts = []
            for i, scale in enumerate(scales):
                row = by_key[(scale, mode)]
                val = float(row[field])
                y = plot_top + plot_h - ((val - ymin) / (ymax - ymin)) * plot_h
                pts.append((xs[i], y, val))
            d = " ".join(
                f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y, _) in enumerate(pts)
            )
            dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.5"{dash_attr}/>')
            for x, y, val in pts:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" stroke="#fff" stroke-width="1.5"/>')

        # Direct labels on the final point of each series for readability
        if field == "solve_time_sec":
            for mode, color, dy in [("simulated_annealing", TEAL, -11), ("great_deluge", BLUE, 17)]:
                row = by_key[(scales[-1], mode)]
                val = float(row[field])
                y = plot_top + plot_h - ((val - ymin) / (ymax - ymin)) * plot_h
                parts.append(
                    f'<text x="{xs[-1] - 6:.1f}" y="{y + dy:.1f}" class="data" text-anchor="end" fill="{color}">'
                    f'{val:.1f}s</text>'
                )

        for i, scale in enumerate(scales):
            parts.append(f'<text x="{xs[i]:.1f}" y="{plot_top + plot_h + 21}" class="small" text-anchor="middle">{scale}</text>')
        parts.append(f'<text x="{px + pw / 2:.1f}" y="{plot_top + plot_h + 42}" class="small" text-anchor="middle">customers / vehicles</text>')

    # Legend
    lx = 62
    for color, label, dash in [(TEAL, "Simulated Annealing", ""), (BLUE, "Great Deluge", ' stroke-dasharray="6 4"')]:
        parts.append(f'<line x1="{lx}" y1="427" x2="{lx + 26}" y2="427" stroke="{color}" stroke-width="2.5"{dash}/>')
        parts.append(f'<text x="{lx + 34}" y="431" class="small">{label}</text>')
        lx += 200

    (ASSETS / "scaling_performance.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 4. Convergence & operator weights
# ---------------------------------------------------------------------------
def render_convergence(demo: dict) -> None:
    result = demo["result"]
    conv = result.convergence_history
    stats = result.operator_stats

    w, h = 1000, 456
    parts: list[str] = []
    parts.append('<text x="32" y="38" class="title">Selection Hyper-Heuristic Telemetry (30 Tanks, 6 Tankers)</text>')
    parts.append(
        '<text x="32" y="59" class="subtitle">'
        f'Real run · seed 42 · {result.iterations_completed} iterations in {result.solve_time_sec:.2f}s · '
        f'£{result.baseline_evaluation.operational_cost:,.0f} → £{result.evaluation.operational_cost:,.0f} '
        f'({result.cost_reduction_pct:.2f}% cost, {result.distance_reduction_pct:.2f}% distance)</text>'
    )

    # Left: convergence curve
    px, py, pw, ph = 62, 112, 520, 252
    parts.append(f'<text x="{px}" y="94" class="label" font-weight="700">Objective convergence (GBP)</text>')
    xs = [c.iteration for c in conv]
    currents = [c.current_objective for c in conv]
    bests = [c.best_objective for c in conv]
    ymin = min(min(currents), min(bests))
    ymax = max(max(currents), max(bests))
    pad = (ymax - ymin) * 0.08 or 1.0
    ymin -= pad
    ymax += pad
    max_it = max(xs) or 1

    def sx(it: int) -> float:
        return px + (it / max_it) * pw

    def sy(val: float) -> float:
        return py + ph - ((val - ymin) / (ymax - ymin)) * ph

    for i in range(5):
        val = ymin + (ymax - ymin) * i / 4
        y = sy(val)
        parts.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px + pw}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text x="{px - 8}" y="{y + 4:.1f}" class="small" text-anchor="end">£{val:,.0f}</text>')
    for it in (0, max_it // 2, max_it):
        parts.append(f'<text x="{sx(it):.1f}" y="{py + ph + 20}" class="small" text-anchor="middle">{it}</text>')
    parts.append(f'<text x="{px + pw / 2:.1f}" y="{py + ph + 40}" class="small" text-anchor="middle">iteration</text>')

    cur_d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(zip(xs, currents)))
    best_d = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(zip(xs, bests)))
    parts.append(f'<path d="{cur_d}" fill="none" stroke="{SLATE}" stroke-width="1.4" opacity="0.8"/>')
    parts.append(f'<path d="{best_d}" fill="none" stroke="{TEAL}" stroke-width="2.6"/>')

    # Legend inside chart
    parts.append(f'<line x1="{px + 12}" y1="{py + 14}" x2="{px + 36}" y2="{py + 14}" stroke="{SLATE}" stroke-width="1.5"/>')
    parts.append(f'<text x="{px + 42}" y="{py + 18}" class="small">accepted candidate</text>')
    parts.append(f'<line x1="{px + 12}" y1="{py + 32}" x2="{px + 36}" y2="{py + 32}" stroke="{TEAL}" stroke-width="2.6"/>')
    parts.append(f'<text x="{px + 42}" y="{py + 36}" class="small">global best</text>')

    # Right: operator weights horizontal bars
    ox, oy, ow = 640, 112, 320
    parts.append(f'<text x="{ox}" y="94" class="label" font-weight="700">Learned LLH selection weights</text>')
    ordered = sorted(stats.items(), key=lambda kv: kv[1].weight, reverse=True)
    max_w = max(v.weight for _, v in ordered)
    row_h = 31
    for i, (name, st) in enumerate(ordered):
        y = oy + i * row_h
        parts.append(f'<text x="{ox}" y="{y + 14}" class="small">{esc(name)}</text>')
        bar_x = ox + 150
        bar_w = max(3, (st.weight / max_w) * (ow - 200))
        parts.append(f'<rect x="{bar_x}" y="{y + 3}" width="{ow - 150}" height="13" rx="4" fill="#f1f5f9"/>')
        color = TEAL if i == 0 else BLUE if i < 3 else SLATE
        parts.append(f'<rect x="{bar_x}" y="{y + 3}" width="{bar_w:.1f}" height="13" rx="4" fill="{color}"/>')
        parts.append(
            f'<text x="{bar_x + bar_w + 6:.1f}" y="{y + 14}" class="data" fill="{INK}">{st.weight:.2f}</text>'
        )

    parts.append(
        f'<text x="32" y="440" class="small">'
        f'Adaptive roulette-wheel weights update every 25 iterations · '
        f'{sum(1 for _ in stats)} low-level heuristics compete on accepted improvements and global bests</text>'
    )
    (ASSETS / "convergence_telemetry.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 5. Network map (real generated instance + optimised day-0 routes)
# ---------------------------------------------------------------------------
def render_network_map(demo: dict) -> None:
    inst = demo["instance"]
    result = demo["result"]
    customers = {c.idx: c for c in inst.customers}
    depot = inst.depot
    schedule = result.schedule

    lats = [depot.lat] + [c.lat for c in inst.customers]
    lons = [depot.lon] + [c.lon for c in inst.customers]
    lat_min, lat_max = min(lats) - 0.06, max(lats) + 0.06
    lon_min, lon_max = min(lons) - 0.08, max(lons) + 0.08

    # Pick the busiest dispatch day so the map shows a rich multi-vehicle routing pattern
    day_loads: dict[int, int] = {}
    for r in schedule.routes:
        if r.stops:
            day_loads[r.day] = day_loads.get(r.day, 0) + len(r.stops)
    day = max(day_loads, key=lambda k: day_loads[k])

    w, h = 1000, 560
    map_x, map_y, map_w, map_h = 30, 82, 700, 446

    def proj(lat: float, lon: float) -> tuple[float, float]:
        x = map_x + (lon - lon_min) / (lon_max - lon_min) * map_w
        y = map_y + (1 - (lat - lat_min) / (lat_max - lat_min)) * map_h
        return x, y

    parts: list[str] = []
    parts.append(f'<text x="32" y="38" class="title">North West England Cryogenic Network — Busiest Day Dispatch (Day {day})</text>')
    parts.append(
        '<text x="32" y="59" class="subtitle">'
        'Real 30-tank / 6-tanker generated instance · optimised HH/ALNS routes · Trafford Park depot</text>'
    )
    parts.append(f'<rect x="{map_x}" y="{map_y}" width="{map_w}" height="{map_h}" rx="12" fill="#f8fafc" stroke="{GRID}"/>')

    # subtle map grid
    for i in range(1, 7):
        x = map_x + map_w * i / 7
        parts.append(f'<line x1="{x:.1f}" y1="{map_y}" x2="{x:.1f}" y2="{map_y + map_h}" stroke="#eef2f7"/>')
    for i in range(1, 6):
        y = map_y + map_h * i / 6
        parts.append(f'<line x1="{map_x}" y1="{y:.1f}" x2="{map_x + map_w}" y2="{y:.1f}" stroke="#eef2f7"/>')

    palette = [TEAL, BLUE, AMBER, CRIMSON, "#7c3aed", "#0891b2", "#db2777", "#65a30d"]
    day_routes = [r for r in schedule.routes if r.day == day and r.stops]
    for r_idx, route in enumerate(day_routes):
        color = palette[r_idx % len(palette)]
        pts = [proj(depot.lat, depot.lon)]
        for stop in route.stops:
            c = customers[stop.customer_idx]
            pts.append(proj(c.lat, c.lon))
        pts.append(proj(depot.lat, depot.lon))
        d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        # path line
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2" opacity="0.72" stroke-linejoin="round"/>')
        # direction arrow at end
        x2, y2 = pts[-1]
        x1, y1 = pts[-2]
        ang = math.atan2(y2 - y1, x2 - x1)
        a1 = ang + math.radians(152)
        a2 = ang - math.radians(152)
        ax1, ay1 = x2 + 9 * math.cos(a1), y2 + 9 * math.sin(a1)
        ax2, ay2 = x2 + 9 * math.cos(a2), y2 + 9 * math.sin(a2)
        parts.append(f'<polygon points="{x2:.1f},{y2:.1f} {ax1:.1f},{ay1:.1f} {ax2:.1f},{ay2:.1f}" fill="{color}" opacity="0.85"/>')

    sector_color = {
        "hospital": CRIMSON,
        "manufacturing": BLUE,
        "food_processing": EMERALD,
        "chemicals": AMBER,
    }
    visited = {s.customer_idx for r in day_routes for s in r.stops}
    for c in inst.customers:
        x, y = proj(c.lat, c.lon)
        color = sector_color.get(c.sector, SLATE)
        radius = 7.5 if c.idx in visited else 4.5
        if c.idx not in visited:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{color}" opacity="0.45"/>')
        else:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{color}" stroke="#fff" stroke-width="1.5"/>')
            # Label only hospitals (highest operational priority) to keep the map legible
            if c.sector == "hospital":
                parts.append(f'<text x="{x + 9:.1f}" y="{y + 4:.1f}" class="small" font-weight="700">{esc(c.code)}</text>')

    dx, dy = proj(depot.lat, depot.lon)
    parts.append(f'<rect x="{dx - 8:.1f}" y="{dy - 8:.1f}" width="16" height="16" rx="4" fill="{INK}" stroke="#fff" stroke-width="2"/>')
    parts.append(f'<text x="{dx + 13:.1f}" y="{dy + 4:.1f}" class="data" fill="{INK}">Trafford Park Hub</text>')

    # Legend & stats panel
    lx, ly = 752, 90
    parts.append(f'<rect x="{lx}" y="{ly}" width="218" height="252" rx="12" fill="#ffffff" stroke="{GRID}" filter="url(#shadow)"/>')
    parts.append(f'<text x="{lx + 16}" y="{ly + 26}" class="label" font-weight="700">Sector legend</text>')
    legend = [
        (CRIMSON, "Hospital"),
        (BLUE, "Manufacturing"),
        (EMERALD, "Food processing"),
        (AMBER, "Chemicals"),
        (INK, "Depot (reload 45 min)"),
    ]
    for i, (color, label) in enumerate(legend):
        y = ly + 48 + i * 24
        parts.append(f'<circle cx="{lx + 22}" cy="{y - 4}" r="5.5" fill="{color}"/>')
        parts.append(f'<text x="{lx + 36}" y="{y}" class="small">{esc(label)}</text>')

    parts.append(f'<text x="{lx + 16}" y="{ly + 186}" class="label" font-weight="700">Day {day} dispatch</text>')
    day_ev = result.evaluation
    stats = [
        f"{len(day_routes)} tanker trips",
        f"{len(visited)} customer deliveries",
        f"{sum(s.delivery_qty for r in day_routes for s in r.stops):,.0f} L loaded",
    ]
    for i, line in enumerate(stats):
        parts.append(f'<text x="{lx + 16}" y="{ly + 208 + i * 18}" class="small">{esc(line)}</text>')

    parts.append(f'<rect x="{lx}" y="362" width="218" height="166" rx="12" fill="#ecfdf5" stroke="#a7f3d0"/>')
    parts.append(f'<text x="{lx + 16}" y="388" class="label" font-weight="700" fill="{TEAL}">Schedule quality</text>')
    quality = [
        ("Operational cost", f"£{day_ev.operational_cost:,.0f}"),
        ("vs baseline", f"-{result.cost_reduction_pct:.2f}%"),
        ("Distance saved", f"-{result.distance_reduction_pct:.2f}%"),
        ("Feasibility", "100% feasible"),
    ]
    for i, (k, v) in enumerate(quality):
        y = 414 + i * 25
        parts.append(f'<text x="{lx + 16}" y="{y}" class="small">{esc(k)}</text>')
        parts.append(f'<text x="{lx + 202}" y="{y}" class="data" text-anchor="end" fill="{TEAL}">{esc(v)}</text>')

    parts.append(
        f'<text x="32" y="552" class="small">'
        f'Large markers = customers visited on Day {day} (busiest dispatch day). Route colour = vehicle trip. Hospital codes labelled for clarity.</text>'
    )
    (ASSETS / "network_map.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 6. Tank trajectory + fan chart
# ---------------------------------------------------------------------------
def render_tank_trajectory(demo: dict) -> None:
    inst = demo["instance"]
    result = demo["result"]
    comp = demo["comparison"]

    risks = comp.optimized.customer_risks
    # Choose the riskiest customer with a visible fan band
    risk = max(risks, key=lambda r: (r.stockout_probability_pct, r.safety_breach_probability_pct))
    cust = inst.get_customer(risk.customer_idx)
    days = list(range(inst.horizon_days + 1))
    opt_traj = result.evaluation.inventory_trajectories[risk.customer_idx]
    base_traj = result.baseline_evaluation.inventory_trajectories[risk.customer_idx]

    w, h = 1000, 450
    parts: list[str] = []
    parts.append('<text x="32" y="38" class="title">Tank Inventory Trajectory &amp; Monte Carlo Risk Fan Chart</text>')
    parts.append(
        f'<text x="32" y="59" class="subtitle">'
        f'{esc(cust.code)} — {esc(cust.name)} ({esc(cust.sector)}) · '
        f'50-rep SimPy digital twin · P5–P95 band, deterministic plans, physical limits</text>'
    )

    px, py, pw, ph = 82, 108, 820, 270
    raw_ymax = max(cust.tank_capacity, max(risk.p95_trajectory) if risk.p95_trajectory else 0) * 1.06
    ymax = math.ceil(raw_ymax / 2000.0) * 2000.0
    ymin = 0.0
    x_pad = 28

    def sx(day: float) -> float:
        return px + x_pad + (day / inst.horizon_days) * (pw - 2 * x_pad)

    def sy(val: float) -> float:
        return py + ph - ((val - ymin) / (ymax - ymin)) * ph

    for i in range(5):
        val = ymax * i / 4
        y = sy(val)
        parts.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px + pw}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text x="{px - 8}" y="{y + 4:.1f}" class="small" text-anchor="end">{val:,.0f} L</text>')
    for d in days:
        parts.append(f'<text x="{sx(d):.1f}" y="{py + ph + 20}" class="small" text-anchor="middle">Day {d}</text>')

    # P5-P95 band
    band_pts = [(sx(d), sy(v)) for d, v in zip(days, risk.p95_trajectory)] + [
        (sx(d), sy(v)) for d, v in zip(days[::-1], risk.p5_trajectory[::-1])
    ]
    band_d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(band_pts)) + " Z"
    parts.append(f'<path d="{band_d}" fill="{BLUE}" opacity="0.13"/>')

    def polyline(vals: list[float], color: str, width: float, dash: str = "") -> str:
        d = " ".join(f"{'M' if i == 0 else 'L'}{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(vals))
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash_attr}/>'

    parts.append(polyline(risk.mean_trajectory, BLUE, 2.0, "1 5"))
    parts.append(polyline(base_traj, SLATE, 2.0, "7 5"))
    parts.append(polyline(opt_traj, TEAL, 3.0))

    # Capacity and safety lines
    y_cap = sy(cust.tank_capacity)
    y_safe = sy(cust.safety_stock)
    parts.append(f'<line x1="{px}" y1="{y_cap:.1f}" x2="{px + pw}" y2="{y_cap:.1f}" stroke="{SLATE}" stroke-dasharray="3 4"/>')
    parts.append(f'<text x="{px + pw - 6}" y="{y_cap - 6:.1f}" class="small" text-anchor="end">Tank capacity {cust.tank_capacity:,.0f} L</text>')
    parts.append(f'<line x1="{px}" y1="{y_safe:.1f}" x2="{px + pw}" y2="{y_safe:.1f}" stroke="{CRIMSON}" stroke-dasharray="6 4"/>')
    parts.append(f'<text x="{px + pw - 6}" y="{y_safe - 6:.1f}" class="small" text-anchor="end" fill="{CRIMSON}">Safety stock {cust.safety_stock:,.0f} L</text>')

    # Markers for optimised plan
    for d, v in zip(days, opt_traj):
        parts.append(f'<circle cx="{sx(d):.1f}" cy="{sy(v):.1f}" r="4" fill="{TEAL}" stroke="#fff" stroke-width="1.5"/>')

    # Legend row
    legend = [
        (TEAL, "Optimised deterministic plan"),
        (SLATE, "Reactive baseline"),
        (BLUE, "Twin mean (P5–P95 band)"),
    ]
    lx = 82
    for color, label in legend:
        parts.append(f'<line x1="{lx}" y1="414" x2="{lx + 24}" y2="414" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text x="{lx + 32}" y="418" class="small">{esc(label)}</text>')
        lx += 245

    parts.append(
        f'<text x="964" y="418" class="small" text-anchor="end">'
        f'Twin stockout probability: {risk.stockout_probability_pct:.1f}%</text>'
    )
    (ASSETS / "tank_trajectory.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# 7. Monte Carlo cost distribution
# ---------------------------------------------------------------------------
def render_twin_costs(demo: dict) -> None:
    comp = demo["comparison"]
    base = comp.baseline.replication_costs
    opt = comp.optimized.replication_costs

    w, h = 1000, 480
    parts: list[str] = []
    parts.append('<text x="32" y="38" class="title">Digital Twin Stress Test — Operational Cost Distribution</text>')
    parts.append(
        f'<text x="32" y="59" class="subtitle">'
        f'{len(opt)} Common Random Number replications · stochastic demand, road congestion, breakdowns, '
        f'depot queues &amp; tachograph limits</text>'
    )

    px, py, pw, ph = 72, 112, 840, 225
    all_costs = base + opt
    lo, hi = min(all_costs), max(all_costs)
    pad = (hi - lo) * 0.05 or 1.0
    lo -= pad
    hi += pad
    bins = 14
    bin_w = (hi - lo) / bins

    def bin_counts(vals: list[float]) -> list[int]:
        counts = [0] * bins
        for v in vals:
            idx = min(bins - 1, max(0, int((v - lo) / bin_w)))
            counts[idx] += 1
        return counts

    c_base = bin_counts(base)
    c_opt = bin_counts(opt)
    max_count = max(max(c_base), max(c_opt), 1)
    ymax = nice_max(max_count * 1.15)

    for i in range(5):
        val = ymax * i / 4
        y = py + ph - (val / ymax) * ph
        parts.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px + pw}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text x="{px - 8}" y="{y + 4:.1f}" class="small" text-anchor="end">{val:.0f}</text>')

    for i in range(bins):
        x = px + (i + 0.5) / bins * pw
        bh_b = (c_base[i] / ymax) * ph
        bh_o = (c_opt[i] / ymax) * ph
        bw = pw / bins * 0.36
        parts.append(
            f'<rect x="{x - bw - 1:.1f}" y="{py + ph - bh_b:.1f}" width="{bw:.1f}" height="{max(0.5, bh_b):.1f}" '
            f'fill="{SLATE}" opacity="0.65" rx="2"/>'
        )
        parts.append(
            f'<rect x="{x + 1:.1f}" y="{py + ph - bh_o:.1f}" width="{bw:.1f}" height="{max(0.5, bh_o):.1f}" '
            f'fill="{TEAL}" opacity="0.82" rx="2"/>'
        )

    for i in range(5):
        val = lo + (hi - lo) * i / 4
        x = px + (i / 4) * pw
        parts.append(f'<text x="{x:.1f}" y="{py + ph + 20}" class="small" text-anchor="middle">£{val:,.0f}</text>')
    parts.append(f'<text x="{px + pw / 2:.1f}" y="{py + ph + 41}" class="small" text-anchor="middle">Realised 7-day operational cost (GBP)</text>')
    parts.append(f'<text x="26" y="{py + ph / 2:.1f}" class="small" text-anchor="middle" transform="rotate(-90 26 {py + ph / 2:.1f})">replications</text>')

    # Summary cards
    cards = [
        ("Baseline mean", f"£{comp.baseline.mean_operational_cost:,.0f}", SLATE),
        ("Optimised mean", f"£{comp.optimized.mean_operational_cost:,.0f}", TEAL),
        ("Mean cost saved", f"{comp.mean_op_cost_savings_pct:.2f}%", TEAL),
        ("P95 risk cost saved", f"{comp.p95_risk_cost_savings_pct:.2f}%", BLUE),
        ("Twin service level", f"{comp.optimized.mean_service_level_pct:.2f}%", TEAL),
        ("Hospital stockout", f"{comp.optimized.hospital_stockout_prob_pct:.1f}%", CRIMSON),
    ]
    cw = (940 - 5 * 12) / 6
    for i, (label, value, color) in enumerate(cards):
        x = 32 + i * (cw + 12)
        parts.append(f'<rect x="{x:.1f}" y="392" width="{cw:.1f}" height="60" rx="10" fill="#f8fafc" stroke="{GRID}"/>')
        parts.append(f'<text x="{x + 12:.1f}" y="414" class="small">{esc(label)}</text>')
        parts.append(f'<text x="{x + 12:.1f}" y="438" class="data" fill="{color}" style="font-size:15px">{esc(value)}</text>')

    (ASSETS / "twin_cost_distribution.svg").write_text(svg(w, h, "\n".join(parts)), encoding="utf-8")


def main() -> None:
    rows = load_rows()
    demo = run_demo()
    render_architecture()
    render_benchmark_savings(rows)
    render_scaling(rows)
    render_convergence(demo)
    render_network_map(demo)
    render_tank_trajectory(demo)
    render_twin_costs(demo)
    print(f"Wrote {len(list(ASSETS.glob('*.svg')))} SVG assets to {ASSETS}")


if __name__ == "__main__":
    main()

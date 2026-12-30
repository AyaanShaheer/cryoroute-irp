"""Synthetic North West England industrial gas distribution instance generator."""

from __future__ import annotations

import math
import numpy as np

from src.models.domain import Customer, CustomerSector, Depot, ProblemInstance, Vehicle

# Real North West England regional hubs (name, lat, lon)
NW_ENGLAND_HUBS: list[tuple[str, float, float]] = [
    ("Salford", 53.4875, -2.2901),
    ("Stockport", 53.4106, -2.1575),
    ("Oldham", 53.5409, -2.1114),
    ("Bolton", 53.5769, -2.4282),
    ("Wigan", 53.5448, -2.6318),
    ("Warrington", 53.3900, -2.5970),
    ("Bury", 53.5933, -2.2966),
    ("Rochdale", 53.6097, -2.1561),
    ("St Helens", 53.4541, -2.7361),
    ("Liverpool", 53.4084, -2.9916),
    ("Runcorn", 53.3418, -2.7336),
    ("Chester", 53.1934, -2.8931),
    ("Crewe", 53.0998, -2.4404),
    ("Macclesfield", 53.2587, -2.1257),
    ("Preston", 53.7632, -2.7031),
    ("Blackburn", 53.7488, -2.4820),
    ("Burnley", 53.7893, -2.2405),
    ("Huddersfield", 53.6458, -1.7850),
    ("Leeds", 53.8008, -1.5491),
    ("Sheffield", 53.3811, -1.4701),
]

SECTOR_SPECS: dict[CustomerSector, dict[str, tuple[float, float] | float]] = {
    "hospital": {
        "prob": 0.22,
        "capacity_range": (12000.0, 22000.0),
        "demand_ratio_range": (0.14, 0.24),   # Fraction of tank used per day
        "cv": 0.12,                            # Demand coefficient of variation
        "safety_ratio": 0.25,                  # Hospitals hold higher mandatory safety buffer
        "stockout_penalty": 150.0,             # Critical life-safety penalty
        "service_time_min": 45.0,
    },
    "manufacturing": {
        "prob": 0.38,
        "capacity_range": (10000.0, 28000.0),
        "demand_ratio_range": (0.12, 0.28),
        "cv": 0.20,
        "safety_ratio": 0.15,
        "stockout_penalty": 45.0,
        "service_time_min": 35.0,
    },
    "food_processing": {
        "prob": 0.22,
        "capacity_range": (8000.0, 18000.0),
        "demand_ratio_range": (0.15, 0.26),
        "cv": 0.18,
        "safety_ratio": 0.15,
        "stockout_penalty": 40.0,
        "service_time_min": 30.0,
    },
    "chemicals": {
        "prob": 0.18,
        "capacity_range": (15000.0, 32000.0),
        "demand_ratio_range": (0.14, 0.25),
        "cv": 0.16,
        "safety_ratio": 0.20,
        "stockout_penalty": 65.0,
        "service_time_min": 40.0,
    },
}

ROAD_CIRCUITY_FACTOR = 1.28  # Empirical UK road-to-straight-line multiplier


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in km between two WGS84 coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def generate_instance(
    num_customers: int = 30,
    num_vehicles: int = 5,
    horizon_days: int = 7,
    seed: int = 42,
    name: str | None = None,
) -> ProblemInstance:
    """Generate a realistic Manchester-centered bulk industrial gas IRP instance."""
    rng = np.random.default_rng(seed)

    depot = Depot(
        id=0,
        name="Manchester Cryogenic Hub (Trafford Park)",
        lat=53.4712,
        lon=-2.3195,
        reload_time_min=45.0,
    )

    sectors: list[CustomerSector] = list(SECTOR_SPECS.keys())
    sector_probs = [float(SECTOR_SPECS[s]["prob"]) for s in sectors]

    customers: list[Customer] = []
    for i in range(1, num_customers + 1):
        hub_name, base_lat, base_lon = NW_ENGLAND_HUBS[int(rng.integers(0, len(NW_ENGLAND_HUBS)))]
        lat = float(base_lat + rng.normal(0.0, 0.025))
        lon = float(base_lon + rng.normal(0.0, 0.035))

        sector: CustomerSector = sectors[int(rng.choice(len(sectors), p=sector_probs))]
        spec = SECTOR_SPECS[sector]

        cap_low, cap_high = spec["capacity_range"]  # type: ignore[misc]
        capacity = float(round(rng.uniform(cap_low, cap_high) / 500.0) * 500.0)

        dr_low, dr_high = spec["demand_ratio_range"]  # type: ignore[misc]
        daily_mean = float(round(capacity * rng.uniform(dr_low, dr_high) / 50.0) * 50.0)
        daily_std = float(round(daily_mean * float(spec["cv"]), 1))

        safety_stock = float(round(capacity * float(spec["safety_ratio"]), 1))

        # Initial stock between 35% and 85% of tank capacity (creates staggered urgency)
        init_inv = float(round(capacity * rng.uniform(0.35, 0.85), 1))

        site_label = {
            "hospital": "Medical Centre",
            "manufacturing": "Metalworks",
            "food_processing": "CryoFoods",
            "chemicals": "ChemPlant",
        }[sector]

        customers.append(
            Customer(
                idx=i,
                code=f"NW-{i:03d}",
                name=f"{hub_name} {site_label} #{i}",
                sector=sector,
                lat=round(lat, 5),
                lon=round(lon, 5),
                tank_capacity=capacity,
                initial_inventory=init_inv,
                safety_stock=safety_stock,
                daily_demand_mean=daily_mean,
                daily_demand_std=daily_std,
                holding_cost_per_unit=0.002,
                stockout_penalty_per_unit=float(spec["stockout_penalty"]),
                service_time_min=float(spec["service_time_min"]),
            )
        )

    # Heterogeneous cryogenic tanker fleet (mix of 24,000L and 30,000L tankers)
    vehicles: list[Vehicle] = []
    for v_id in range(1, num_vehicles + 1):
        is_large = v_id % 2 == 1
        vehicles.append(
            Vehicle(
                id=v_id,
                name=f"Tanker-{'L' if is_large else 'M'}{v_id:02d}",
                capacity=30000.0 if is_large else 24000.0,
                max_shift_hours=9.0,
                fixed_cost_per_day=240.0 if is_large else 210.0,
                cost_per_km=1.75 if is_large else 1.55,
                avg_speed_kmh=55.0,
            )
        )

    # Build (N+1) x (N+1) road distance and travel time matrices
    coords = [(depot.lat, depot.lon)] + [(c.lat, c.lon) for c in customers]
    n_nodes = len(coords)
    dist_mat = [[0.0] * n_nodes for _ in range(n_nodes)]
    time_mat = [[0.0] * n_nodes for _ in range(n_nodes)]

    base_speed = 55.0
    for r in range(n_nodes):
        for c in range(r + 1, n_nodes):
            road_km = round(haversine_km(*coords[r], *coords[c]) * ROAD_CIRCUITY_FACTOR, 2)
            travel_h = round(road_km / base_speed, 4)
            dist_mat[r][c] = road_km
            dist_mat[c][r] = road_km
            time_mat[r][c] = travel_h
            time_mat[c][r] = travel_h

    return ProblemInstance(
        name=name or f"NW_Gas_{num_customers}c_{num_vehicles}v_{horizon_days}d_s{seed}",
        horizon_days=horizon_days,
        depot=depot,
        customers=customers,
        vehicles=vehicles,
        distance_matrix=dist_mat,
        time_matrix=time_mat,
    )
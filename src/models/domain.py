"""Core domain models for CryoRoute-IRP."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, NonNegativeFloat, PositiveFloat, PositiveInt


CustomerSector = Literal["hospital", "manufacturing", "food_processing", "chemicals"]


class Depot(BaseModel):
    id: int = 0
    name: str
    lat: float
    lon: float
    reload_time_min: NonNegativeFloat = 45.0  # Time to refill cryogenic tanker at depot


class Customer(BaseModel):
    idx: PositiveInt  # 1-based index matching distance/time matrices
    code: str
    name: str
    sector: CustomerSector
    lat: float
    lon: float
    tank_capacity: PositiveFloat          # Litres of liquid gas
    initial_inventory: NonNegativeFloat   # Litres at start of Day 0
    safety_stock: NonNegativeFloat        # Minimum target buffer (Litres)
    daily_demand_mean: PositiveFloat      # Expected daily consumption (Litres/day)
    daily_demand_std: NonNegativeFloat    # Volatility for Digital Twin simulation
    holding_cost_per_unit: NonNegativeFloat = 0.002   # GBP per litre per day
    stockout_penalty_per_unit: PositiveFloat = 50.0   # Severe penalty (higher for hospitals)
    service_time_min: PositiveFloat = 35.0            # Hookup, safety check, and pumping time


class Vehicle(BaseModel):
    id: PositiveInt
    name: str
    capacity: PositiveFloat               # Tanker capacity (Litres)
    max_shift_hours: PositiveFloat = 9.0  # UK/EU HGV daily driving/duty limit
    fixed_cost_per_day: NonNegativeFloat = 220.0  # GBP fixed dispatch/driver cost
    cost_per_km: PositiveFloat = 1.65             # GBP per km (fuel, maintenance, cryogenic boil-off)
    avg_speed_kmh: PositiveFloat = 55.0           # Average HGV road speed


class ProblemInstance(BaseModel):
    name: str
    horizon_days: PositiveInt = 7
    depot: Depot
    customers: list[Customer]
    vehicles: list[Vehicle]
    distance_matrix: list[list[float]]  # (N+1) x (N+1) in km; index 0 is depot
    time_matrix: list[list[float]]      # (N+1) x (N+1) in hours; index 0 is depot

    @property
    def num_customers(self) -> int:
        return len(self.customers)

    def get_customer(self, idx: int) -> Customer:
        return self.customers[idx - 1]

    def get_vehicle(self, vehicle_id: int) -> Vehicle:
        for v in self.vehicles:
            if v.id == vehicle_id:
                return v
        raise KeyError(f"Vehicle ID {vehicle_id} not found.")


class Stop(BaseModel):
    customer_idx: PositiveInt
    delivery_qty: PositiveFloat


class Route(BaseModel):
    day: int = Field(ge=0)
    vehicle_id: PositiveInt
    stops: list[Stop] = Field(default_factory=list)


class PlannerLock(BaseModel):
    """Human-in-the-loop constraint forcing a delivery on a specific day."""
    day: int = Field(ge=0)
    customer_idx: PositiveInt
    min_qty: NonNegativeFloat = 0.0  # 0.0 means any positive delivery satisfies the lock


class Schedule(BaseModel):
    routes: list[Route] = Field(default_factory=list)
    locks: list[PlannerLock] = Field(default_factory=list)


class EvaluationResult(BaseModel):
    is_feasible: bool
    objective_value: float          # Operational cost + infeasibility penalties
    operational_cost: float         # Pure business cost (transport + fixed + holding)
    transport_cost: float
    fixed_vehicle_cost: float
    holding_cost: float
    stockout_penalty: float
    safety_stock_penalty: float
    constraint_penalty: float
    total_distance_km: float
    total_deliveries: int
    active_vehicle_days: int
    stockout_events: int
    safety_breach_events: int
    capacity_violations: int
    shift_violations: int
    tank_overflow_violations: int
    lock_violations: int
    # customer_idx -> list of length (horizon_days + 1): [day0_start, day0_end, ..., dayH-1_end]
    inventory_trajectories: dict[int, list[float]]
"""HTTP client for communicating with the CryoRoute-IRP FastAPI backend."""

from __future__ import annotations

import os
from typing import Any

import httpx


DEFAULT_API_URL = os.getenv("CRYOROUTE_API_URL", "http://127.0.0.1:8000")


class APIError(RuntimeError):
    """Raised when the FastAPI backend returns an error or is unreachable."""


class CryoRouteClient:
    """Thin synchronous client wrapping CryoRoute-IRP REST endpoints."""

    def __init__(
        self,
        base_url: str = DEFAULT_API_URL,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = self._client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise APIError(
                f"Cannot reach FastAPI backend at {self.base_url}. "
                f"Start it with: uvicorn src.api.main:app --port 8000 ({exc})"
            ) from exc

        if resp.status_code >= 400:
            detail = resp.text
            try:
                body = resp.json()
                detail = body.get("detail", detail)
            except ValueError:
                pass
            raise APIError(f"API {resp.status_code}: {detail}")

        if resp.status_code == 204:
            return None
        return resp.json()

    def health(self) -> dict[str, str]:
        return self._request("GET", "/health")

    def generate_instance(
        self,
        num_customers: int = 30,
        num_vehicles: int = 6,
        horizon_days: int = 7,
        seed: int = 42,
        name: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "num_customers": num_customers,
            "num_vehicles": num_vehicles,
            "horizon_days": horizon_days,
            "seed": seed,
        }
        if name:
            payload["name"] = name
        return self._request("POST", "/api/v1/instances/generate", json=payload)

    def get_scenario(self, scenario_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/scenarios/{scenario_id}")

    def solve(
        self,
        scenario_id: str,
        max_iterations: int = 500,
        time_limit_sec: float = 15.0,
        seed: int = 42,
        acceptance: str = "simulated_annealing",
    ) -> dict[str, Any]:
        payload = {
            "max_iterations": max_iterations,
            "time_limit_sec": time_limit_sec,
            "seed": seed,
            "acceptance": acceptance,
        }
        return self._request("POST", f"/api/v1/scenarios/{scenario_id}/solve", json=payload)

    def update_locks(
        self,
        scenario_id: str,
        locks: list[dict[str, Any]],
        reoptimize: bool = True,
        solve_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "locks": locks,
            "reoptimize": reoptimize,
        }
        if solve_params is not None:
            payload["solve_params"] = solve_params
        return self._request("PUT", f"/api/v1/scenarios/{scenario_id}/locks", json=payload)

    def simulate(
        self,
        scenario_id: str,
        sim_config: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/scenarios/{scenario_id}/simulate",
            json={"config": sim_config},
        )

    def what_if(
        self,
        scenario_id: str,
        extra_locks: list[dict[str, Any]],
        solve_params: dict[str, Any],
        sim_config: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {
            "extra_locks": extra_locks,
            "solve_params": solve_params,
            "simulation_config": sim_config,
        }
        return self._request("POST", f"/api/v1/scenarios/{scenario_id}/what-if", json=payload)
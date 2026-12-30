"""Integration tests for Phase 4 FastAPI Decision-Support Backend."""

from fastapi.testclient import TestClient

from src.api.main import app, store

client = TestClient(app)


def setup_function() -> None:
    store.clear()


def test_health_and_scenario_lifecycle() -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    gen = client.post(
        "/api/v1/instances/generate",
        json={"num_customers": 15, "num_vehicles": 4, "horizon_days": 5, "seed": 42},
    )
    assert gen.status_code == 201
    scn = gen.json()
    scn_id = scn["scenario_id"]
    assert scn["instance"]["horizon_days"] == 5
    assert len(scn["instance"]["customers"]) == 15

    # List & fetch
    listed = client.get("/api/v1/scenarios")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["scenario_id"] == scn_id

    fetched = client.get(f"/api/v1/scenarios/{scn_id}")
    assert fetched.status_code == 200
    assert fetched.json()["scenario_id"] == scn_id


def test_solve_and_simulate_pipeline() -> None:
    scn_id = client.post(
        "/api/v1/instances/generate",
        json={"num_customers": 18, "num_vehicles": 5, "horizon_days": 7, "seed": 42},
    ).json()["scenario_id"]

    # Simulate before solving should return 400
    premature = client.post(f"/api/v1/scenarios/{scn_id}/simulate", json={})
    assert premature.status_code == 400

    # Solve
    solved = client.post(
        f"/api/v1/scenarios/{scn_id}/solve",
        json={"max_iterations": 200, "time_limit_sec": 10.0, "seed": 42},
    )
    assert solved.status_code == 200
    s_data = solved.json()
    assert s_data["evaluation"]["is_feasible"] is True
    assert s_data["evaluation"]["operational_cost"] <= s_data["baseline_evaluation"]["operational_cost"]

    # Simulate in Digital Twin
    sim = client.post(
        f"/api/v1/scenarios/{scn_id}/simulate",
        json={"config": {"n_replications": 20, "seed": 2026}},
    )
    assert sim.status_code == 200
    sim_data = sim.json()
    assert sim_data["optimized"]["n_replications"] == 20
    assert len(sim_data["optimized"]["customer_risks"]) == 18


def test_human_in_the_loop_locks_and_validation() -> None:
    scn_id = client.post(
        "/api/v1/instances/generate",
        json={"num_customers": 12, "num_vehicles": 4, "horizon_days": 5, "seed": 7},
    ).json()["scenario_id"]

    # Invalid lock outside horizon -> 422
    bad_lock = client.put(
        f"/api/v1/scenarios/{scn_id}/locks",
        json={"locks": [{"day": 9, "customer_idx": 1, "min_qty": 1000.0}]},
    )
    assert bad_lock.status_code == 422

    # Valid lock with immediate re-optimisation
    ok_lock = client.put(
        f"/api/v1/scenarios/{scn_id}/locks",
        json={
            "locks": [{"day": 1, "customer_idx": 2, "min_qty": 1500.0}],
            "reoptimize": True,
            "solve_params": {"max_iterations": 150, "seed": 7},
        },
    )
    assert ok_lock.status_code == 200
    payload = ok_lock.json()
    assert payload["reoptimized"] is True
    assert payload["evaluation"]["lock_violations"] == 0
    assert payload["evaluation"]["is_feasible"] is True


def test_what_if_scenario_comparison() -> None:
    scn_id = client.post(
        "/api/v1/instances/generate",
        json={"num_customers": 15, "num_vehicles": 4, "horizon_days": 5, "seed": 42},
    ).json()["scenario_id"]

    client.post(
        f"/api/v1/scenarios/{scn_id}/solve",
        json={"max_iterations": 150, "seed": 42},
    )

    what_if = client.post(
        f"/api/v1/scenarios/{scn_id}/what-if",
        json={
            "extra_locks": [{"day": 2, "customer_idx": 1, "min_qty": 1000.0}],
            "solve_params": {"max_iterations": 150, "seed": 42},
            "simulation_config": {"n_replications": 15, "seed": 99},
        },
    )
    assert what_if.status_code == 200
    data = what_if.json()
    assert data["after_solver"]["evaluation"]["lock_violations"] == 0
    assert "delta_operational_cost" in data
    assert "delta_p95_risk_cost" in data
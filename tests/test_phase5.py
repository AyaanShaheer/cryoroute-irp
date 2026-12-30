"""Tests for Phase 5 UI API client and geospatial/telemetry helpers."""

import httpx

from src.api.main import app, store
from src.ui.api_client import CryoRouteClient
from src.ui.helpers import build_map_layers_data, build_operator_stats_df, get_trajectory


class _SyncASGITransport(httpx.BaseTransport):
    """Bridge httpx.Client directly to the FastAPI ASGI app via starlette TestClient."""

    def __init__(self, asgi_app) -> None:
        from fastapi.testclient import TestClient

        self._tc = TestClient(asgi_app)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        resp = self._tc.request(
            method=request.method,
            url=str(request.url.raw_path.decode("utf-8")),
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(
            status_code=resp.status_code,
            headers=resp.headers,
            content=resp.content,
            request=request,
        )


def test_ui_client_and_dashboard_helpers_end_to_end() -> None:
    store.clear()
    client = CryoRouteClient(
        base_url="http://testserver",
        transport=_SyncASGITransport(app),
    )

    assert client.health()["status"] == "ok"

    scn = client.generate_instance(num_customers=15, num_vehicles=4, horizon_days=5, seed=42)
    scn_id = scn["scenario_id"]

    solve_res = client.solve(scn_id, max_iterations=150, time_limit_sec=10.0, seed=42)
    sim_comp = client.simulate(scn_id, {"n_replications": 15, "seed": 2026})

    # Verify map layers & dispatch manifest assembly
    nodes_df, paths_df, manifest_df = build_map_layers_data(
        instance=scn["instance"],
        schedule=solve_res["schedule"],
        selected_day=0,
        customer_risks=sim_comp["optimized"]["customer_risks"],
    )
    assert len(nodes_df) == 16  # 1 depot + 15 customers
    assert list(nodes_df.iloc[0][["code", "sector"]]) == ["DEPOT", "depot"]
    if not paths_df.empty:
        assert len(paths_df) == len(manifest_df)
        assert (manifest_df["Utilization (%)"] <= 100.1).all()

    # Verify trajectory lookup handles JSON string keys
    traj = get_trajectory(solve_res["evaluation"], 1)
    assert len(traj) == 6  # horizon_days + 1

    # Verify operator telemetry DataFrame
    op_df = build_operator_stats_df(solve_res["operator_stats"])
    assert len(op_df) == 8
    assert op_df["Calls"].sum() == solve_res["iterations_completed"]
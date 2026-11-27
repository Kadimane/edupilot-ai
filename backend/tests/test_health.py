"""Tests for process liveness."""

from fastapi.testclient import TestClient


def test_liveness_reports_live(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "live"}

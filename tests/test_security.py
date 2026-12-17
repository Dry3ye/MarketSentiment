"""Offline tests for M6 security hardening (brief §15 / README "Security").

The local private screen ships with an OPEN CORS policy by accident-risk; we
locked CORS to localhost origins and added an opt-in API token. These tests
assert the lock-down and that the token gates /api/* (health stays public).
"""
from __future__ import annotations

import os

# Configure before importing the app so ALLOWED_ORIGINS is read at build time.
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"

from fastapi.testclient import TestClient  # noqa: E402

import services.api.main as main_mod  # noqa: E402


def test_cors_is_not_wildcard():
    # The default must never be "*" — only the explicit local origins.
    assert main_mod.ALLOWED_ORIGINS == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_no_token_allows_public_api():
    with TestClient(main_mod.app) as client:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        acc = client.get("/api/v1/accuracy")
        assert acc.status_code == 200
        # baseline hardening headers present
        assert h.headers.get("X-Content-Type-Options") == "nosniff"
        assert h.headers.get("X-Frame-Options") == "DENY"


def test_cors_echoes_only_allowed_origin():
    with TestClient(main_mod.app) as client:
        r = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
        assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_api_token_gates_non_health_endpoints(monkeypatch):
    monkeypatch.setattr(main_mod, "API_TOKEN", "topsecret")
    with TestClient(main_mod.app) as client:
        # health stays open even with a token set
        assert client.get("/api/v1/health").status_code == 200
        # accuracy now requires the bearer token
        assert client.get("/api/v1/accuracy").status_code == 401
        ok = client.get(
            "/api/v1/accuracy", headers={"Authorization": "Bearer topsecret"}
        )
        assert ok.status_code == 200
        # wrong token is rejected
        assert (
            client.get(
                "/api/v1/accuracy", headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 401
        )

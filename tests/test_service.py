"""Tests for /health, /ready, status UI, and service configuration."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest
from pydantic import ValidationError

from fde_04_2.service import ServiceConfig, create_server


def _get_json(url: str) -> tuple[int, dict[str, object]]:
    try:
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _get_html(url: str) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=2.0) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_health_ready_and_ui_endpoints() -> None:
    config = ServiceConfig(service_name="northwind-triage", host="127.0.0.1", port=0)
    server = create_server(config, readiness_fn=lambda: (True, "all checks green"))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"

        health_code, health_body = _get_json(f"{base_url}/health")
        assert health_code == 200
        assert health_body["status"] == "ok"

        ready_code, ready_body = _get_json(f"{base_url}/ready")
        assert ready_code == 200
        assert ready_body["ready"] is True

        html_code, html_text = _get_html(f"{base_url}/")
        assert html_code == 200
        assert "northwind-triage" in html_text
        assert "READY" in html_text
    finally:
        server.shutdown()
        server.server_close()


def test_ready_returns_503_when_not_ready_while_health_stays_200() -> None:
    config = ServiceConfig(service_name="northwind-triage", host="127.0.0.1", port=0)
    server = create_server(config, readiness_fn=lambda: (False, "warming index"))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"

        health_code, _ = _get_json(f"{base_url}/health")
        assert health_code == 200

        ready_code, ready_body = _get_json(f"{base_url}/ready")
        assert ready_code == 503
        assert ready_body["ready"] is False
        assert "warming index" in str(ready_body["detail"])
    finally:
        server.shutdown()
        server.server_close()


def test_rejects_boolean_or_out_of_range_port() -> None:
    with pytest.raises(ValidationError):
        ServiceConfig(port=True)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ServiceConfig(port=-1)
    with pytest.raises(ValidationError):
        ServiceConfig(port=70000)

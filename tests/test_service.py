"""Tests for /health, /ready, status UI, and service configuration."""

from __future__ import annotations

from contextlib import contextmanager
import json
import threading
import urllib.error
import urllib.request

import pytest
from pydantic import ValidationError

from fde_04_2.service import ServiceConfig, config_from_env, create_server


def _get_json(url: str) -> tuple[int, dict[str, object]]:
    try:
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _get_html(url: str) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=2.0) as resp:
        return resp.status, resp.read().decode("utf-8")


@contextmanager
def _running_service(config: ServiceConfig, readiness_fn):
    server = create_server(config, readiness_fn=readiness_fn)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=2.0)
        server.server_close()


def test_health_ready_and_ui_endpoints() -> None:
    config = ServiceConfig(service_name="northwind-triage", host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=lambda: (True, "all checks green")) as base_url:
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


def test_ready_returns_503_when_not_ready_while_health_stays_200() -> None:
    config = ServiceConfig(service_name="northwind-triage", host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=lambda: (False, "warming index")) as base_url:
        health_code, _ = _get_json(f"{base_url}/health")
        assert health_code == 200

        ready_code, ready_body = _get_json(f"{base_url}/ready")
        assert ready_code == 503
        assert ready_body["ready"] is False
        assert "warming index" in str(ready_body["detail"])


def test_rejects_boolean_or_out_of_range_port() -> None:
    with pytest.raises(ValidationError):
        ServiceConfig(port=True)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ServiceConfig(port=-1)
    with pytest.raises(ValidationError):
        ServiceConfig(port=70000)


def test_status_ui_escapes_untrusted_dynamic_values() -> None:
    config = ServiceConfig(
        service_name='<script>alert("x")</script>',
        environment="<img src=x onerror=alert(1)>",
        host="127.0.0.1",
        port=0,
    )
    with _running_service(
        config,
        readiness_fn=lambda: (False, '<svg onload="alert(1)">unsafe</svg>'),
    ) as base_url:
        status, page = _get_html(f"{base_url}/")
    assert status == 200
    assert "<script>" not in page
    assert "<img" not in page
    assert "<svg" not in page
    assert "&lt;script&gt;" in page
    assert "&lt;img" in page
    assert "&lt;svg" in page


def test_readiness_exception_returns_503_and_health_stays_live() -> None:
    def broken_readiness():
        raise RuntimeError("database password must not leak")

    config = ServiceConfig(host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=broken_readiness) as base_url:
        health_code, health_body = _get_json(f"{base_url}/health")
        ready_code, ready_body = _get_json(f"{base_url}/ready")

    assert health_code == 200
    assert health_body["status"] == "ok"
    assert ready_code == 503
    assert ready_body["ready"] is False
    assert ready_body["detail"] == "readiness check failed"
    assert "password" not in str(ready_body)


def test_status_ui_handles_readiness_exception_safely() -> None:
    def broken_readiness():
        raise RuntimeError("internal database details")

    config = ServiceConfig(host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=broken_readiness) as base_url:
        status, page = _get_html(f"{base_url}/")

    assert status == 200
    assert "NOT READY" in page
    assert "readiness check failed" in page
    assert "internal database details" not in page


def test_unknown_route_returns_json_404() -> None:
    config = ServiceConfig(host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=lambda: (True, "ready")) as base_url:
        status, body = _get_json(f"{base_url}/missing")

    assert status == 404
    assert body["error"] == "not_found"


def test_config_from_env_rejects_invalid_port(monkeypatch) -> None:
    monkeypatch.setenv("PORT", "not-a-port")
    with pytest.raises(ValueError, match="Invalid PORT"):
        config_from_env()


def test_health_and_status_ui_content_types() -> None:
    config = ServiceConfig(host="127.0.0.1", port=0)
    with _running_service(config, readiness_fn=lambda: (True, "ready")) as base_url:
        with urllib.request.urlopen(f"{base_url}/health", timeout=2.0) as response:
            json_type = response.headers.get_content_type()
        with urllib.request.urlopen(f"{base_url}/", timeout=2.0) as response:
            html_type = response.headers.get_content_type()

    assert json_type == "application/json"
    assert html_type == "text/html"

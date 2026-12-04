"""HTTP service with /health and /ready probes and a lightweight operator UI."""

from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReadinessCheckFn = Callable[[], tuple[bool, str]]


def _require_non_blank(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank")
    return cleaned


class ServiceConfig(BaseModel):
    """Runtime configuration for the containerized service."""

    model_config = ConfigDict(extra="forbid", strict=True)

    service_name: str = Field(default="northwind-triage", min_length=1)
    environment: str = Field(default="development", min_length=1)
    host: str = Field(default="0.0.0.0", min_length=1)
    port: int = Field(default=8080)

    @field_validator("service_name", "environment", "host")
    @classmethod
    def _validate_strings(cls, value: str, info) -> str:
        return _require_non_blank(value, info.field_name)

    @field_validator("port")
    @classmethod
    def _validate_port(cls, value: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("port must be an integer, not bool")
        if value < 0 or value > 65535:
            raise ValueError("port must be between 0 and 65535")
        return value


def config_from_env() -> ServiceConfig:
    """Load ServiceConfig from environment variables."""
    raw_port = os.getenv("PORT", "8080").strip()
    try:
        parsed_port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"Invalid PORT value: {raw_port!r}") from exc

    return ServiceConfig(
        service_name=os.getenv("SERVICE_NAME", "northwind-triage"),
        environment=os.getenv("APP_ENV", "development"),
        host=os.getenv("HOST", "0.0.0.0"),
        port=parsed_port,
    )


def default_readiness_check() -> tuple[bool, str]:
    """Check readiness based on READY_FLAG environment setting."""
    raw_flag = os.getenv("READY_FLAG", "true").strip().lower()
    if raw_flag in {"1", "true", "yes", "on"}:
        return True, "ready"
    return False, "dependency or startup check not ready"


def render_status_html(config: ServiceConfig, ready: bool, detail: str) -> str:
    """Render a minimal HTML page with all dynamic values HTML-escaped."""
    badge = "READY" if ready else "NOT READY"
    service_name = html.escape(config.service_name)
    environment = html.escape(config.environment)
    safe_detail = html.escape(str(detail))
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{service_name} Status</title></head><body>"
        f"<h1>{service_name}</h1>"
        f"<p>Environment: {environment}</p>"
        f"<p>Readiness: <strong>{badge}</strong> ({safe_detail})</p>"
        "</body></html>"
    )


def _safe_readiness_check(readiness_fn: ReadinessCheckFn) -> tuple[bool, str]:
    """Convert readiness-check exceptions into a controlled not-ready result."""
    try:
        ready, detail = readiness_fn()
        return bool(ready), str(detail)
    except Exception:
        # Avoid exposing exception details that may contain secrets or internals.
        return False, "readiness check failed"


def create_handler_class(
    config: ServiceConfig,
    readiness_fn: ReadinessCheckFn = default_readiness_check,
) -> type[BaseHTTPRequestHandler]:
    """Create an HTTP handler bound to config and a readiness check function."""

    class ServiceHandler(BaseHTTPRequestHandler):
        def _send_json(self, status_code: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status_code: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/health":
                self._send_json(
                    200,
                    {"status": "ok", "service": config.service_name},
                )
                return

            if path == "/ready":
                ready, detail = _safe_readiness_check(readiness_fn)
                code = 200 if ready else 503
                self._send_json(
                    code,
                    {
                        "ready": bool(ready),
                        "service": config.service_name,
                        "detail": detail,
                    },
                )
                return

            if path == "/":
                ready, detail = _safe_readiness_check(readiness_fn)
                page = render_status_html(config, ready, detail)
                self._send_html(200, page)
                return

            self._send_json(404, {"error": "not_found", "path": path})

        def log_message(self, format: str, *args: object) -> None:
            return

    return ServiceHandler


def create_server(
    config: ServiceConfig,
    readiness_fn: ReadinessCheckFn = default_readiness_check,
) -> ThreadingHTTPServer:
    """Instantiate a ThreadingHTTPServer for the service."""
    handler_cls = create_handler_class(config, readiness_fn=readiness_fn)
    return ThreadingHTTPServer((config.host, config.port), handler_cls)


def main() -> None:
    """Run the HTTP server using environment configuration."""
    config = config_from_env()
    server = create_server(config, readiness_fn=default_readiness_check)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

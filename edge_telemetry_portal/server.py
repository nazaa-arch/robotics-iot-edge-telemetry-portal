"""Zero-dependency HTTP REST API server for the Edge Telemetry & AI Agent Portal."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any
from urllib.parse import parse_qs, urlparse

from .models import DeviceProfile, TelemetrySample
from .simulator import default_surabaya_fleet, generate_sample_stream
from .store import DeviceNotFoundError, QuotaExceededError, TelemetryStore


def seed_demo_store(store: TelemetryStore | None = None, tenant_id: str = "surabaya-logistics") -> TelemetryStore:
    """Populate a store with starter devices and sample telemetry for immediate exploration."""
    target = store or TelemetryStore()
    for device in default_surabaya_fleet(tenant_id=tenant_id):
        target.register_device(device)

    for sample in generate_sample_stream(tenant_id=tenant_id, device_id="amr-sby-01", steps=15, fault="motor_overheat", fault_start_step=12, seed=42):
        target.ingest_sample(sample)
    for sample in generate_sample_stream(tenant_id=tenant_id, device_id="cobot-sby-02", steps=12, fault="none", seed=99):
        target.ingest_sample(sample)
    return target


def create_http_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store: TelemetryStore | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to the provided TelemetryStore."""
    active_store = store if store is not None else seed_demo_store()

    class TelemetryRequestHandler(BaseHTTPRequestHandler):
        server_version = "EdgeTelemetryPortal/0.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Keep server output clean during automated tests and CLI runs.
            return

        def _send_json(self, status: HTTPStatus, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status.value)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length_hdr = self.headers.get("Content-Length")
            if not length_hdr:
                return {}
            length = int(length_hdr)
            raw = self.rfile.read(length).decode("utf-8")
            if not raw.strip():
                return {}
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("JSON request body must be an object")
            return parsed

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._send_json(HTTPStatus.NO_CONTENT, {})

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)
            tenant_id = qs.get("tenant_id", ["surabaya-logistics"])[0]

            try:
                if path == "/health":
                    self._send_json(HTTPStatus.OK, {"status": "ok", "service": "edge-telemetry-portal"})
                elif path == "/api/v1/devices":
                    devices = [d.to_dict() for d in active_store.list_devices(tenant_id=tenant_id)]
                    self._send_json(HTTPStatus.OK, {"tenant_id": tenant_id, "devices": devices})
                elif path == "/api/v1/anomalies":
                    severity = qs.get("severity", [None])[0]
                    device_id = qs.get("device_id", [None])[0]
                    limit = int(qs.get("limit", ["100"])[0])
                    findings = [
                        f.to_dict()
                        for f in active_store.list_anomalies(
                            tenant_id=tenant_id,
                            severity=severity,
                            device_id=device_id,
                            limit=limit,
                        )
                    ]
                    self._send_json(HTTPStatus.OK, {"tenant_id": tenant_id, "findings": findings})
                elif path == "/api/v1/actions":
                    device_id = qs.get("device_id", [None])[0]
                    limit = int(qs.get("limit", ["100"])[0])
                    actions = [
                        a.to_dict()
                        for a in active_store.list_actions(
                            tenant_id=tenant_id,
                            device_id=device_id,
                            limit=limit,
                        )
                    ]
                    self._send_json(HTTPStatus.OK, {"tenant_id": tenant_id, "actions": actions})
                elif path == "/api/v1/summary":
                    summary = active_store.summarize_fleet(tenant_id=tenant_id)
                    self._send_json(HTTPStatus.OK, summary.to_dict())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                body = self._read_json_body()
                if path == "/api/v1/devices":
                    device = DeviceProfile(
                        device_id=str(body["device_id"]),
                        tenant_id=str(body.get("tenant_id", "surabaya-logistics")),
                        name=str(body.get("name", body["device_id"])),
                        device_type=str(body.get("device_type", "amr_robot")),
                        site=str(body.get("site", "surabaya-plant-1")),
                        firmware_version=str(body.get("firmware_version", "1.0.0")),
                        metadata=dict(body.get("metadata", {})),
                    )
                    registered = active_store.register_device(device)
                    self._send_json(HTTPStatus.CREATED, {"device": registered.to_dict()})
                elif path == "/api/v1/telemetry":
                    sample = TelemetrySample(
                        tenant_id=str(body.get("tenant_id", "surabaya-logistics")),
                        device_id=str(body["device_id"]),
                        metrics={k: float(v) for k, v in dict(body["metrics"]).items()},
                        sequence_no=int(body.get("sequence_no", 0)),
                        edge_latency_ms=float(body.get("edge_latency_ms", 0.0)),
                    )
                    auto_register = bool(body.get("auto_register", True))
                    result = active_store.ingest_sample(sample, auto_register=auto_register)
                    self._send_json(HTTPStatus.ACCEPTED, result)
                elif path == "/api/v1/simulate":
                    tenant_id = str(body.get("tenant_id", "surabaya-logistics"))
                    device_id = str(body.get("device_id", "amr-sby-01"))
                    steps = int(body.get("steps", 15))
                    fault = str(body.get("fault", "motor_overheat"))
                    samples = generate_sample_stream(
                        tenant_id=tenant_id,
                        device_id=device_id,
                        steps=steps,
                        fault=fault,  # type: ignore[arg-type]
                    )
                    reports = [active_store.ingest_sample(s) for s in samples]
                    total_findings = sum(len(r["findings"]) for r in reports)  # type: ignore[arg-type]
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "tenant_id": tenant_id,
                            "device_id": device_id,
                            "ingested": len(reports),
                            "findings_triggered": total_findings,
                            "summary": active_store.summarize_fleet(tenant_id).to_dict(),
                        },
                    )
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {path}"})
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except QuotaExceededError as exc:
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": str(exc)})
            except DeviceNotFoundError as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), TelemetryRequestHandler)

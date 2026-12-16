"""Optional FastAPI ASGI application adapter for production Uvicorn deployments.

The core package and built-in HTTP server run with Python stdlib only.
If `fastapi` and `pydantic` are installed, run:
    uvicorn edge_telemetry_portal.fastapi_adapter:app --reload --port 8000
"""

from __future__ import annotations

from typing import Any

from .models import DeviceProfile, TelemetrySample
from .server import seed_demo_store
from .store import DeviceNotFoundError, QuotaExceededError, TelemetryStore


def create_fastapi_app(store: TelemetryStore | None = None) -> Any:
    """Create a FastAPI app wrapping TelemetryStore (requires fastapi & pydantic)."""
    try:
        from fastapi import FastAPI, HTTPException
        from fastapi.middleware.cors import CORSMiddleware
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI is not installed. Run `pip install -r requirements.txt` or use "
            "`python -m edge_telemetry_portal serve` for the stdlib HTTP server."
        ) from exc

    active_store = store if store is not None else seed_demo_store()
    api = FastAPI(
        title="Robotics & IoT Edge Telemetry Portal API",
        version="0.1.0",
        description="Multi-tenant edge telemetry ingestion and automated anomaly-detection agent API.",
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    class DevicePayload(BaseModel):
        device_id: str
        tenant_id: str = "surabaya-logistics"
        name: str
        device_type: str = "amr_robot"
        site: str = "surabaya-plant-1"
        firmware_version: str = "1.0.0"
        metadata: dict[str, Any] = Field(default_factory=dict)

    class TelemetryPayload(BaseModel):
        tenant_id: str = "surabaya-logistics"
        device_id: str
        metrics: dict[str, float]
        sequence_no: int = 0
        edge_latency_ms: float = 0.0
        auto_register: bool = True

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "edge-telemetry-portal"}

    @api.get("/api/v1/devices")
    def list_devices(tenant_id: str = "surabaya-logistics") -> dict[str, Any]:
        return {
            "tenant_id": tenant_id,
            "devices": [d.to_dict() for d in active_store.list_devices(tenant_id=tenant_id)],
        }

    @api.post("/api/v1/devices", status_code=201)
    def register_device(payload: DevicePayload) -> dict[str, Any]:
        try:
            device = active_store.register_device(
                DeviceProfile(
                    device_id=payload.device_id,
                    tenant_id=payload.tenant_id,
                    name=payload.name,
                    device_type=payload.device_type,
                    site=payload.site,
                    firmware_version=payload.firmware_version,
                    metadata=payload.metadata,
                )
            )
            return {"device": device.to_dict()}
        except QuotaExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/api/v1/telemetry", status_code=202)
    def ingest_telemetry(payload: TelemetryPayload) -> dict[str, Any]:
        try:
            sample = TelemetrySample(
                tenant_id=payload.tenant_id,
                device_id=payload.device_id,
                metrics=payload.metrics,
                sequence_no=payload.sequence_no,
                edge_latency_ms=payload.edge_latency_ms,
            )
            return active_store.ingest_sample(sample, auto_register=payload.auto_register)
        except DeviceNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.get("/api/v1/anomalies")
    def list_anomalies(
        tenant_id: str = "surabaya-logistics",
        severity: str | None = None,
        device_id: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        findings = active_store.list_anomalies(
            tenant_id=tenant_id,
            severity=severity,
            device_id=device_id,
            limit=limit,
        )
        return {"tenant_id": tenant_id, "findings": [f.to_dict() for f in findings]}

    @api.get("/api/v1/actions")
    def list_actions(
        tenant_id: str = "surabaya-logistics",
        device_id: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        actions = active_store.list_actions(tenant_id=tenant_id, device_id=device_id, limit=limit)
        return {"tenant_id": tenant_id, "actions": [a.to_dict() for a in actions]}

    @api.get("/api/v1/summary")
    def summary(tenant_id: str = "surabaya-logistics") -> dict[str, Any]:
        return active_store.summarize_fleet(tenant_id=tenant_id).to_dict()

    return api


try:
    app = create_fastapi_app()
except RuntimeError:
    app = None

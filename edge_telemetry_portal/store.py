"""Multi-tenant telemetry store, SaaS quota enforcement, and fleet aggregation."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import threading
import uuid

from .detector import AnomalyDetectionAgent
from .models import (
    AgentAction,
    AnomalyFinding,
    DeviceProfile,
    DeviceStatus,
    FleetSummary,
    Severity,
    TelemetrySample,
    TenantQuota,
    utc_now_iso,
)


class QuotaExceededError(ValueError):
    """Raised when a tenant exceeds its SaaS device or sample quota."""


class DeviceNotFoundError(KeyError):
    """Raised when telemetry targets an unregistered device (when strict mode is enabled)."""


class TelemetryStore:
    """Thread-safe multi-tenant store coordinating devices, samples, findings, and actions."""

    def __init__(
        self,
        agent: AnomalyDetectionAgent | None = None,
        max_history_per_device: int = 200,
        audit_log_path: str | Path | None = None,
    ) -> None:
        self.agent = agent or AnomalyDetectionAgent()
        self.max_history_per_device = max_history_per_device
        self.audit_log_path = Path(audit_log_path) if audit_log_path else None
        self._lock = threading.RLock()

        self._quotas: dict[str, TenantQuota] = {}
        self._devices: dict[tuple[str, str], DeviceProfile] = {}
        self._samples: dict[tuple[str, str], deque[TelemetrySample]] = defaultdict(
            lambda: deque(maxlen=self.max_history_per_device)
        )
        self._findings: dict[str, list[AnomalyFinding]] = defaultdict(list)
        self._actions: dict[str, list[AgentAction]] = defaultdict(list)

    def set_tenant_quota(self, quota: TenantQuota) -> TenantQuota:
        with self._lock:
            self._quotas[quota.tenant_id] = quota
            return quota

    def get_tenant_quota(self, tenant_id: str) -> TenantQuota:
        with self._lock:
            if tenant_id not in self._quotas:
                self._quotas[tenant_id] = TenantQuota(tenant_id=tenant_id)
            return self._quotas[tenant_id]

    def register_device(self, device: DeviceProfile) -> DeviceProfile:
        with self._lock:
            quota = self.get_tenant_quota(device.tenant_id)
            key = (device.tenant_id, device.device_id)
            if key not in self._devices:
                tenant_device_count = sum(1 for t_id, _ in self._devices if t_id == device.tenant_id)
                if tenant_device_count >= quota.max_devices:
                    raise QuotaExceededError(
                        f"Tenant '{device.tenant_id}' reached max_devices={quota.max_devices}"
                    )
            self._devices[key] = device
            return device

    def list_devices(self, tenant_id: str | None = None) -> list[DeviceProfile]:
        with self._lock:
            devices = [
                d for (t_id, _), d in self._devices.items() if tenant_id is None or t_id == tenant_id
            ]
            return sorted(devices, key=lambda d: (d.tenant_id, d.device_id))

    def get_device(self, tenant_id: str, device_id: str) -> DeviceProfile | None:
        with self._lock:
            return self._devices.get((tenant_id, device_id))

    def ingest_sample(
        self,
        sample: TelemetrySample,
        auto_register: bool = True,
    ) -> dict[str, object]:
        """Ingest one telemetry sample, run anomaly detection, update device state, and return report."""
        if not sample.metrics:
            raise ValueError("TelemetrySample.metrics must contain at least one metric")

        with self._lock:
            key = (sample.tenant_id, sample.device_id)
            device = self._devices.get(key)
            if device is None:
                if not auto_register:
                    raise DeviceNotFoundError(
                        f"Device '{sample.device_id}' is not registered under tenant '{sample.tenant_id}'"
                    )
                device = self.register_device(
                    DeviceProfile(
                        device_id=sample.device_id,
                        tenant_id=sample.tenant_id,
                        name=sample.device_id,
                        device_type="amr_robot",
                    )
                )

            if not sample.sample_id:
                sample.sample_id = f"smp-{uuid.uuid4().hex[:12]}"
            if not sample.timestamp:
                sample.timestamp = utc_now_iso()

            findings, actions = self.agent.evaluate_sample(sample, device=device)

            device.last_seen = sample.timestamp
            device.status = self.agent.derive_device_status(findings)
            if not findings:
                device.status = DeviceStatus.ONLINE

            self._samples[key].append(sample)
            self._findings[sample.tenant_id].extend(findings)
            self._actions[sample.tenant_id].extend(actions)

            if self.audit_log_path is not None:
                self._append_audit_record(sample, findings, actions)

            return {
                "sample": sample.to_dict(),
                "device": device.to_dict(),
                "findings": [f.to_dict() for f in findings],
                "actions": [a.to_dict() for a in actions],
            }

    def list_samples(
        self,
        tenant_id: str,
        device_id: str | None = None,
        limit: int = 50,
    ) -> list[TelemetrySample]:
        with self._lock:
            if device_id is not None:
                items = list(self._samples.get((tenant_id, device_id), []))
            else:
                items = [
                    s
                    for (t_id, _), dq in self._samples.items()
                    if t_id == tenant_id
                    for s in dq
                ]
                items.sort(key=lambda s: s.timestamp)
            return items[-limit:] if limit > 0 else items

    def list_anomalies(
        self,
        tenant_id: str,
        severity: Severity | str | None = None,
        device_id: str | None = None,
        limit: int = 100,
    ) -> list[AnomalyFinding]:
        target_sev = Severity(severity) if isinstance(severity, str) else severity
        with self._lock:
            items = [
                f
                for f in self._findings.get(tenant_id, [])
                if (target_sev is None or f.severity == target_sev)
                and (device_id is None or f.device_id == device_id)
            ]
            return items[-limit:] if limit > 0 else items

    def list_actions(
        self,
        tenant_id: str,
        device_id: str | None = None,
        limit: int = 100,
    ) -> list[AgentAction]:
        with self._lock:
            items = [
                a
                for a in self._actions.get(tenant_id, [])
                if device_id is None or a.device_id == device_id
            ]
            return items[-limit:] if limit > 0 else items

    def summarize_fleet(self, tenant_id: str) -> FleetSummary:
        with self._lock:
            quota = self.get_tenant_quota(tenant_id)
            devices = self.list_devices(tenant_id=tenant_id)
            status_counts = Counter(d.status.value for d in devices)
            tenant_samples = [
                s for (t_id, _), dq in self._samples.items() if t_id == tenant_id for s in dq
            ]
            findings = self._findings.get(tenant_id, [])
            sev_counts = Counter(f.severity.value for f in findings)
            actions = self._actions.get(tenant_id, [])
            avg_latency = (
                round(sum(s.edge_latency_ms for s in tenant_samples) / len(tenant_samples), 2)
                if tenant_samples
                else 0.0
            )
            return FleetSummary(
                tenant_id=tenant_id,
                plan=quota.plan,
                total_devices=len(devices),
                devices_by_status=dict(status_counts),
                total_samples=len(tenant_samples),
                total_anomalies=len(findings),
                anomalies_by_severity=dict(sev_counts),
                actions_executed=sum(1 for a in actions if a.auto_executed),
                average_edge_latency_ms=avg_latency,
            )

    def _append_audit_record(
        self,
        sample: TelemetrySample,
        findings: list[AnomalyFinding],
        actions: list[AgentAction],
    ) -> None:
        assert self.audit_log_path is not None
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "sample": sample.to_dict(),
            "findings": [f.to_dict() for f in findings],
            "actions": [a.to_dict() for a in actions],
        }
        with self.audit_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")

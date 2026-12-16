"""Domain models for robotics & IoT edge telemetry and anomaly-detection agents."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Severity(str, Enum):
    """Severity classification for detected telemetry anomalies."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class DeviceType(str, Enum):
    """Supported edge robotics and industrial IoT hardware classes."""

    AMR_ROBOT = "amr_robot"
    COBOT_ARM = "cobot_arm"
    PLC_GATEWAY = "plc_gateway"
    ENV_SENSOR = "env_sensor"


class DeviceStatus(str, Enum):
    """Operational state derived from telemetry and agent actions."""

    ONLINE = "online"
    DEGRADED = "degraded"
    SAFE_STOP = "safe_stop"
    OFFLINE = "offline"


@dataclass(frozen=True)
class MetricRule:
    """Operating envelope and rate-of-change threshold for a single sensor metric."""

    name: str
    unit: str
    warn_low: float | None = None
    warn_high: float | None = None
    crit_low: float | None = None
    crit_high: float | None = None
    max_delta_per_sample: float | None = None


@dataclass
class DeviceProfile:
    """Registered edge device owned by a SaaS tenant."""

    device_id: str
    tenant_id: str
    name: str
    device_type: DeviceType | str
    site: str = "surabaya-plant-1"
    firmware_version: str = "1.0.0"
    status: DeviceStatus | str = DeviceStatus.ONLINE
    last_seen: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.device_type, str):
            self.device_type = DeviceType(self.device_type)
        if isinstance(self.status, str):
            self.status = DeviceStatus(self.status)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["device_type"] = self.device_type.value
        data["status"] = self.status.value
        return data


@dataclass
class TelemetrySample:
    """Single telemetry packet emitted by an edge robotics/IoT node."""

    tenant_id: str
    device_id: str
    metrics: dict[str, float]
    timestamp: str = field(default_factory=utc_now_iso)
    sample_id: str = ""
    sequence_no: int = 0
    edge_latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AnomalyFinding:
    """Statistical or rule-based anomaly detected on a device metric stream."""

    finding_id: str
    tenant_id: str
    device_id: str
    metric: str
    value: float
    baseline_mean: float
    baseline_std: float
    z_score: float
    rate_of_change: float
    severity: Severity
    reason: str
    confidence: float
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class AgentAction:
    """Automated remediation or alert decision produced by the triage agent."""

    action_id: str
    finding_id: str
    tenant_id: str
    device_id: str
    playbook: str
    recommended_command: str
    hypothesis: str
    priority: int
    auto_executed: bool
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TenantQuota:
    """SaaS subscription limits for a tenant workspace."""

    tenant_id: str
    plan: str = "starter"
    max_devices: int = 25
    max_samples_per_minute: int = 3000

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FleetSummary:
    """Aggregated telemetry and health snapshot for a tenant fleet."""

    tenant_id: str
    plan: str
    total_devices: int
    devices_by_status: dict[str, int]
    total_samples: int
    total_anomalies: int
    anomalies_by_severity: dict[str, int]
    actions_executed: int
    average_edge_latency_ms: float
    generated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

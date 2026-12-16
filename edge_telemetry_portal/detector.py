"""Automated anomaly-detection engine and AI triage agent playbooks."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import math
import statistics
import uuid

from .models import (
    AgentAction,
    AnomalyFinding,
    DeviceProfile,
    DeviceStatus,
    MetricRule,
    Severity,
    TelemetrySample,
)

DEFAULT_METRIC_RULES: dict[str, MetricRule] = {
    "motor_temp_c": MetricRule(
        name="motor_temp_c",
        unit="C",
        warn_high=72.0,
        crit_high=85.0,
        max_delta_per_sample=12.0,
    ),
    "vibration_rms": MetricRule(
        name="vibration_rms",
        unit="mm/s",
        warn_high=4.5,
        crit_high=7.5,
        max_delta_per_sample=2.5,
    ),
    "battery_pct": MetricRule(
        name="battery_pct",
        unit="%",
        warn_low=20.0,
        crit_low=10.0,
        max_delta_per_sample=15.0,
    ),
    "lidar_latency_ms": MetricRule(
        name="lidar_latency_ms",
        unit="ms",
        warn_high=45.0,
        crit_high=90.0,
        max_delta_per_sample=30.0,
    ),
    "torque_nm": MetricRule(
        name="torque_nm",
        unit="Nm",
        warn_high=55.0,
        crit_high=75.0,
        max_delta_per_sample=18.0,
    ),
    "packet_loss_pct": MetricRule(
        name="packet_loss_pct",
        unit="%",
        warn_high=3.0,
        crit_high=10.0,
        max_delta_per_sample=5.0,
    ),
}


@dataclass(frozen=True)
class PlaybookSpec:
    """Remediation playbook mapping for a metric and severity pair."""

    playbook: str
    command: str
    hypothesis: str
    priority: int
    auto_execute: bool


_PLAYBOOK_BY_METRIC: dict[tuple[str, Severity], PlaybookSpec] = {
    ("motor_temp_c", Severity.CRITICAL): PlaybookSpec(
        playbook="thermal_safe_stop",
        command="SET_ACTUATOR_STATE SAFE_STOP && ENGAGE_COOLING_MAX",
        hypothesis="Sustained motor winding thermal runaway or cooling fan stall.",
        priority=1,
        auto_execute=True,
    ),
    ("motor_temp_c", Severity.WARNING): PlaybookSpec(
        playbook="thermal_throttle",
        command="THROTTLE_DUTY_CYCLE 0.70",
        hypothesis="Elevated motor temperature trend from sustained high-torque load.",
        priority=2,
        auto_execute=True,
    ),
    ("vibration_rms", Severity.CRITICAL): PlaybookSpec(
        playbook="mechanical_halt",
        command="TRIGGER_CONTROLLED_HALT && FLAG_BEARING_INSPECTION",
        hypothesis="Severe mechanical imbalance, loose coupler, or bearing failure.",
        priority=1,
        auto_execute=True,
    ),
    ("vibration_rms", Severity.WARNING): PlaybookSpec(
        playbook="predictive_maintenance_ticket",
        command="REDUCE_MAX_VELOCITY 0.80 && SCHEDULE_INSPECTION",
        hypothesis="Early-stage mechanical vibration drift on drive axis.",
        priority=3,
        auto_execute=False,
    ),
    ("battery_pct", Severity.CRITICAL): PlaybookSpec(
        playbook="emergency_dock_reroute",
        command="ABORT_ACTIVE_MISSION && ROUTE_TO_NEAREST_CHARGER",
        hypothesis="Imminent battery brownout risking uncontrolled mid-aisle shutdown.",
        priority=1,
        auto_execute=True,
    ),
    ("battery_pct", Severity.WARNING): PlaybookSpec(
        playbook="dock_after_task",
        command="QUEUE_CHARGING_SLOT_AFTER_CURRENT_WAYPOINT",
        hypothesis="Battery state of charge approaching minimum operational reserve.",
        priority=3,
        auto_execute=True,
    ),
    ("lidar_latency_ms", Severity.CRITICAL): PlaybookSpec(
        playbook="navigation_fallback_stop",
        command="ENGAGE_COLLISION_HOLD && RESTART_PERCEPTION_PIPELINE",
        hypothesis="Perception pipeline congestion or LiDAR link saturation.",
        priority=1,
        auto_execute=True,
    ),
    ("lidar_latency_ms", Severity.WARNING): PlaybookSpec(
        playbook="reduce_cruise_speed",
        command="CAP_LINEAR_SPEED 0.50 && LOG_BUS_DIAGNOSTICS",
        hypothesis="Intermittent sensor bus latency spike degrading SLAM loop rate.",
        priority=2,
        auto_execute=True,
    ),
    ("torque_nm", Severity.CRITICAL): PlaybookSpec(
        playbook="torque_overload_release",
        command="RELEASE_GRIPPER_LOAD && ENTER_COMPLIANT_HOLD",
        hypothesis="Payload jam or obstacle collision causing actuator over-torque.",
        priority=1,
        auto_execute=True,
    ),
    ("packet_loss_pct", Severity.CRITICAL): PlaybookSpec(
        playbook="edge_failover_buffer",
        command="SWITCH_UPLINK_SIM_BACKUP && BUFFER_TELEMETRY_LOCAL",
        hypothesis="Primary industrial Wi-Fi / 5G uplink degradation.",
        priority=2,
        auto_execute=True,
    ),
}


def _default_playbook(metric: str, severity: Severity) -> PlaybookSpec:
    if severity == Severity.CRITICAL:
        return PlaybookSpec(
            playbook="generic_safe_hold",
            command=f"HOLD_OPERATIONS && ESCALATE_ONCALL metric={metric}",
            hypothesis=f"Critical threshold or statistical excursion on {metric}.",
            priority=1,
            auto_execute=False,
        )
    return PlaybookSpec(
        playbook="telemetry_watch",
        command=f"INCREASE_SAMPLING_RATE metric={metric}",
        hypothesis=f"Anomalous drift detected on {metric}; monitoring closely.",
        priority=3,
        auto_execute=False,
    )


class AnomalyDetectionAgent:
    """Stateful streaming detector paired with automated triage playbooks."""

    def __init__(
        self,
        rules: dict[str, MetricRule] | None = None,
        window_size: int = 30,
        min_samples_for_zscore: int = 5,
        warning_z_threshold: float = 2.8,
        critical_z_threshold: float = 4.0,
    ) -> None:
        if window_size < 3:
            raise ValueError("window_size must be at least 3")
        if min_samples_for_zscore < 2:
            raise ValueError("min_samples_for_zscore must be at least 2")
        self.rules: dict[str, MetricRule] = dict(DEFAULT_METRIC_RULES)
        if rules:
            self.rules.update(rules)
        self.window_size = window_size
        self.min_samples_for_zscore = min_samples_for_zscore
        self.warning_z_threshold = warning_z_threshold
        self.critical_z_threshold = critical_z_threshold

        self._baselines: dict[tuple[str, str, str], deque[float]] = defaultdict(
            lambda: deque(maxlen=self.window_size)
        )
        self._last_values: dict[tuple[str, str, str], float] = {}

    def evaluate_sample(
        self,
        sample: TelemetrySample,
        device: DeviceProfile | None = None,
    ) -> tuple[list[AnomalyFinding], list[AgentAction]]:
        """Evaluate all metrics in a sample and return findings + triage actions."""
        findings: list[AnomalyFinding] = []
        actions: list[AgentAction] = []

        for metric, raw_value in sample.metrics.items():
            value = float(raw_value)
            if not math.isfinite(value):
                raise ValueError(f"Metric '{metric}' has non-finite value: {raw_value!r}")

            key = (sample.tenant_id, sample.device_id, metric)
            history = self._baselines[key]
            prev_value = self._last_values.get(key)

            baseline_mean = statistics.fmean(history) if history else value
            baseline_std = statistics.stdev(history) if len(history) >= 2 else 0.0
            z_score = (
                (value - baseline_mean) / baseline_std
                if len(history) >= self.min_samples_for_zscore and baseline_std > 1e-9
                else 0.0
            )
            rate_of_change = abs(value - prev_value) if prev_value is not None else 0.0

            severity, reasons = self._classify_metric(
                metric=metric,
                value=value,
                z_score=z_score,
                rate_of_change=rate_of_change,
                history_len=len(history),
            )

            self._last_values[key] = value
            # Keep critical outliers out of the clean baseline so sustained faults stay visible.
            if severity != Severity.CRITICAL:
                history.append(value)

            if severity is None:
                continue

            confidence = self._compute_confidence(severity, z_score, len(reasons))
            finding = AnomalyFinding(
                finding_id=f"anm-{uuid.uuid4().hex[:12]}",
                tenant_id=sample.tenant_id,
                device_id=sample.device_id,
                metric=metric,
                value=round(value, 4),
                baseline_mean=round(baseline_mean, 4),
                baseline_std=round(baseline_std, 4),
                z_score=round(z_score, 3),
                rate_of_change=round(rate_of_change, 4),
                severity=severity,
                reason="; ".join(reasons),
                confidence=confidence,
                timestamp=sample.timestamp,
            )
            findings.append(finding)
            actions.append(self._plan_action(finding, device))

        return findings, actions

    def _classify_metric(
        self,
        metric: str,
        value: float,
        z_score: float,
        rate_of_change: float,
        history_len: int,
    ) -> tuple[Severity | None, list[str]]:
        rule = self.rules.get(metric)
        reasons: list[str] = []
        severity: Severity | None = None

        def escalate(candidate: Severity, reason: str) -> None:
            nonlocal severity
            reasons.append(reason)
            if severity is None:
                severity = candidate
            elif candidate == Severity.CRITICAL:
                severity = Severity.CRITICAL

        if rule is not None:
            if rule.crit_high is not None and value >= rule.crit_high:
                escalate(Severity.CRITICAL, f"{metric}={value:.2f}{rule.unit} >= crit_high ({rule.crit_high})")
            elif rule.warn_high is not None and value >= rule.warn_high:
                escalate(Severity.WARNING, f"{metric}={value:.2f}{rule.unit} >= warn_high ({rule.warn_high})")

            if rule.crit_low is not None and value <= rule.crit_low:
                escalate(Severity.CRITICAL, f"{metric}={value:.2f}{rule.unit} <= crit_low ({rule.crit_low})")
            elif rule.warn_low is not None and value <= rule.warn_low:
                escalate(Severity.WARNING, f"{metric}={value:.2f}{rule.unit} <= warn_low ({rule.warn_low})")

            if rule.max_delta_per_sample is not None and rate_of_change >= rule.max_delta_per_sample:
                escalate(
                    Severity.WARNING,
                    f"rapid step change delta={rate_of_change:.2f} >= {rule.max_delta_per_sample}",
                )

        if history_len >= self.min_samples_for_zscore:
            abs_z = abs(z_score)
            if abs_z >= self.critical_z_threshold:
                escalate(Severity.CRITICAL, f"statistical spike |z|={abs_z:.2f} >= {self.critical_z_threshold}")
            elif abs_z >= self.warning_z_threshold:
                escalate(Severity.WARNING, f"statistical drift |z|={abs_z:.2f} >= {self.warning_z_threshold}")

        return severity, reasons

    @staticmethod
    def _compute_confidence(severity: Severity, z_score: float, reason_count: int) -> float:
        base = 0.72 if severity == Severity.WARNING else 0.88
        z_bonus = min(0.12, abs(z_score) * 0.02)
        multi_signal_bonus = 0.05 if reason_count > 1 else 0.0
        return round(min(0.99, base + z_bonus + multi_signal_bonus), 3)

    @staticmethod
    def _plan_action(finding: AnomalyFinding, device: DeviceProfile | None) -> AgentAction:
        spec = _PLAYBOOK_BY_METRIC.get((finding.metric, finding.severity))
        if spec is None:
            spec = _default_playbook(finding.metric, finding.severity)

        site_tag = f"@{device.site}" if device is not None else ""
        return AgentAction(
            action_id=f"act-{uuid.uuid4().hex[:12]}",
            finding_id=finding.finding_id,
            tenant_id=finding.tenant_id,
            device_id=finding.device_id,
            playbook=spec.playbook,
            recommended_command=f"{spec.command}{(' ' + site_tag) if site_tag else ''}",
            hypothesis=spec.hypothesis,
            priority=spec.priority,
            auto_executed=spec.auto_execute,
        )

    @staticmethod
    def derive_device_status(findings: list[AnomalyFinding]) -> DeviceStatus:
        """Determine updated device operational status from findings of a sample."""
        if any(f.severity == Severity.CRITICAL for f in findings):
            return DeviceStatus.SAFE_STOP
        if any(f.severity == Severity.WARNING for f in findings):
            return DeviceStatus.DEGRADED
        return DeviceStatus.ONLINE

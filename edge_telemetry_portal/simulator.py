"""Deterministic robotics & industrial IoT telemetry stream generator."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random
from typing import Literal

from .models import DeviceProfile, DeviceType, TelemetrySample

FaultScenario = Literal[
    "none",
    "motor_overheat",
    "lidar_latency_spike",
    "battery_brownout",
    "vibration_drift",
]


def default_surabaya_fleet(tenant_id: str = "surabaya-logistics") -> list[DeviceProfile]:
    """Return a starter fleet of industrial robotics and IoT edge nodes."""
    return [
        DeviceProfile(
            device_id="amr-sby-01",
            tenant_id=tenant_id,
            name="AMR Carrier Alpha",
            device_type=DeviceType.AMR_ROBOT,
            site="tanjung-perak-wh1",
            firmware_version="2.4.1",
            metadata={"payload_kg": 180, "zone": "inbound-bay"},
        ),
        DeviceProfile(
            device_id="cobot-sby-02",
            tenant_id=tenant_id,
            name="Palletizing Cobot B2",
            device_type=DeviceType.COBOT_ARM,
            site="rungkut-line-a",
            firmware_version="3.1.0",
            metadata={"axes": 6, "cell": "packaging"},
        ),
        DeviceProfile(
            device_id="plc-sby-03",
            tenant_id=tenant_id,
            name="Conveyor Edge Gateway",
            device_type=DeviceType.PLC_GATEWAY,
            site="rungkut-line-a",
            firmware_version="1.9.4",
            metadata={"protocol": "opcua-mqtt"},
        ),
    ]


def generate_sample_stream(
    tenant_id: str = "surabaya-logistics",
    device_id: str = "amr-sby-01",
    steps: int = 20,
    fault: FaultScenario = "none",
    fault_start_step: int = 12,
    seed: int = 42,
) -> list[TelemetrySample]:
    """Generate a reproducible sequence of telemetry samples with optional fault injection."""
    if steps < 1:
        raise ValueError("steps must be >= 1")

    rng = random.Random(seed)
    base_time = datetime(2026, 12, 17, 2, 0, 0, tzinfo=timezone.utc)
    samples: list[TelemetrySample] = []

    for idx in range(steps):
        motor_temp = 54.0 + rng.uniform(-1.5, 1.8)
        vibration = 1.9 + rng.uniform(-0.25, 0.25)
        battery = max(12.0, 88.0 - idx * 0.6 + rng.uniform(-0.4, 0.4))
        lidar_latency = 18.0 + rng.uniform(-2.5, 3.0)
        torque = 32.0 + rng.uniform(-2.0, 2.5)
        packet_loss = max(0.0, 0.4 + rng.uniform(-0.2, 0.3))

        if fault != "none" and idx >= fault_start_step:
            offset = idx - fault_start_step
            if fault == "motor_overheat":
                motor_temp = 74.0 + offset * 4.5
            elif fault == "lidar_latency_spike":
                lidar_latency = 52.0 + offset * 18.0
            elif fault == "battery_brownout":
                battery = max(4.5, 18.0 - offset * 4.0)
            elif fault == "vibration_drift":
                vibration = 4.9 + offset * 1.1

        ts = (base_time + timedelta(seconds=idx * 5)).isoformat().replace("+00:00", "Z")
        samples.append(
            TelemetrySample(
                tenant_id=tenant_id,
                device_id=device_id,
                timestamp=ts,
                sample_id=f"sim-{device_id}-{idx:04d}",
                sequence_no=idx + 1,
                edge_latency_ms=round(11.0 + rng.uniform(0.5, 6.0), 2),
                metrics={
                    "motor_temp_c": round(motor_temp, 2),
                    "vibration_rms": round(vibration, 2),
                    "battery_pct": round(battery, 2),
                    "lidar_latency_ms": round(lidar_latency, 2),
                    "torque_nm": round(torque, 2),
                    "packet_loss_pct": round(packet_loss, 2),
                },
            )
        )

    return samples

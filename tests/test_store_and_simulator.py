import json
from pathlib import Path
import tempfile
import unittest

from edge_telemetry_portal.models import DeviceProfile, DeviceStatus, DeviceType, Severity, TelemetrySample, TenantQuota
from edge_telemetry_portal.simulator import default_surabaya_fleet, generate_sample_stream
from edge_telemetry_portal.store import DeviceNotFoundError, QuotaExceededError, TelemetryStore


class StoreAndSimulatorTests(unittest.TestCase):
    def test_multi_tenant_isolation_and_quota_enforcement(self) -> None:
        store = TelemetryStore()
        store.set_tenant_quota(TenantQuota(tenant_id="alpha", plan="starter", max_devices=1))
        store.register_device(
            DeviceProfile(device_id="d1", tenant_id="alpha", name="Dev 1", device_type=DeviceType.AMR_ROBOT)
        )
        with self.assertRaises(QuotaExceededError):
            store.register_device(
                DeviceProfile(device_id="d2", tenant_id="alpha", name="Dev 2", device_type=DeviceType.AMR_ROBOT)
            )

        # Updating existing device ID within quota succeeds.
        store.register_device(
            DeviceProfile(device_id="d1", tenant_id="alpha", name="Dev 1 Updated", device_type=DeviceType.AMR_ROBOT)
        )

        # Separate tenant has its own independent device quota.
        store.register_device(
            DeviceProfile(device_id="d1", tenant_id="beta", name="Beta Dev 1", device_type=DeviceType.COBOT_ARM)
        )
        self.assertEqual(len(store.list_devices("alpha")), 1)
        self.assertEqual(len(store.list_devices("beta")), 1)

    def test_strict_registration_and_empty_metrics_validation(self) -> None:
        store = TelemetryStore()
        with self.assertRaises(DeviceNotFoundError):
            store.ingest_sample(
                TelemetrySample(tenant_id="t1", device_id="missing", metrics={"motor_temp_c": 45.0}),
                auto_register=False,
            )
        with self.assertRaises(ValueError):
            store.ingest_sample(TelemetrySample(tenant_id="t1", device_id="d1", metrics={}))

    def test_simulator_fault_scenarios_and_audit_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_path = Path(tmpdir) / "audit.jsonl"
            store = TelemetryStore(audit_log_path=audit_path)
            for dev in default_surabaya_fleet("sby"):
                store.register_device(dev)

            for fault, expected_metric in [
                ("motor_overheat", "motor_temp_c"),
                ("lidar_latency_spike", "lidar_latency_ms"),
                ("battery_brownout", "battery_pct"),
                ("vibration_drift", "vibration_rms"),
            ]:
                device_id = f"test-{fault}"
                stream = generate_sample_stream(
                    tenant_id="sby",
                    device_id=device_id,
                    steps=16,
                    fault=fault,  # type: ignore[arg-type]
                    fault_start_step=10,
                    seed=7,
                )
                for sample in stream:
                    store.ingest_sample(sample)

                findings = store.list_anomalies(tenant_id="sby", device_id=device_id)
                self.assertTrue(
                    any(f.metric == expected_metric for f in findings),
                    f"Expected anomaly on {expected_metric} for fault={fault}",
                )

            summary = store.summarize_fleet("sby")
            self.assertGreater(summary.total_anomalies, 0)
            self.assertGreater(summary.actions_executed, 0)
            self.assertEqual(store.get_device("sby", "test-motor_overheat").status, DeviceStatus.SAFE_STOP)  # type: ignore[union-attr]

            lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 16 * 4)
            parsed_last = json.loads(lines[-1])
            self.assertIn("sample", parsed_last)
            self.assertIn("findings", parsed_last)
            self.assertIn("actions", parsed_last)

    def test_severity_filter_on_anomalies(self) -> None:
        store = TelemetryStore()
        for sample in generate_sample_stream(
            tenant_id="sby",
            device_id="amr-sby-01",
            steps=15,
            fault="motor_overheat",
            fault_start_step=12,
        ):
            store.ingest_sample(sample)
        critical_only = store.list_anomalies("sby", severity=Severity.CRITICAL)
        self.assertTrue(all(f.severity == Severity.CRITICAL for f in critical_only))
        self.assertGreaterEqual(len(critical_only), 1)


if __name__ == "__main__":
    unittest.main()

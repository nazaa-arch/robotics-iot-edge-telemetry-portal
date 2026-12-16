import unittest

from edge_telemetry_portal.detector import AnomalyDetectionAgent
from edge_telemetry_portal.models import (
    DeviceProfile,
    DeviceStatus,
    DeviceType,
    MetricRule,
    Severity,
    TelemetrySample,
)


class AnomalyDetectionAgentTests(unittest.TestCase):
    def test_nominal_baseline_produces_no_anomalies(self) -> None:
        agent = AnomalyDetectionAgent()
        device = DeviceProfile(
            device_id="amr-01",
            tenant_id="t1",
            name="AMR 01",
            device_type=DeviceType.AMR_ROBOT,
        )
        for i in range(10):
            sample = TelemetrySample(
                tenant_id="t1",
                device_id="amr-01",
                metrics={"motor_temp_c": 52.0 + (i % 3) * 0.4, "battery_pct": 85.0 - i * 0.5},
            )
            findings, actions = agent.evaluate_sample(sample, device=device)
            self.assertEqual(findings, [])
            self.assertEqual(actions, [])
            self.assertEqual(agent.derive_device_status(findings), DeviceStatus.ONLINE)

    def test_critical_threshold_triggers_safe_stop_playbook(self) -> None:
        agent = AnomalyDetectionAgent()
        device = DeviceProfile(
            device_id="amr-01",
            tenant_id="t1",
            name="AMR 01",
            device_type=DeviceType.AMR_ROBOT,
            site="tanjung-perak-wh1",
        )
        sample = TelemetrySample(
            tenant_id="t1",
            device_id="amr-01",
            metrics={"motor_temp_c": 88.5},
        )
        findings, actions = agent.evaluate_sample(sample, device=device)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].severity, Severity.CRITICAL)
        self.assertEqual(agent.derive_device_status(findings), DeviceStatus.SAFE_STOP)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].playbook, "thermal_safe_stop")
        self.assertTrue(actions[0].auto_executed)
        self.assertIn("@tanjung-perak-wh1", actions[0].recommended_command)

    def test_statistical_spike_on_custom_metric_excludes_critical_from_baseline(self) -> None:
        agent = AnomalyDetectionAgent(
            rules={"custom_current_a": MetricRule(name="custom_current_a", unit="A")},
            min_samples_for_zscore=5,
            warning_z_threshold=2.5,
            critical_z_threshold=4.0,
        )
        for val in [10.0, 10.2, 9.8, 10.1, 9.9, 10.0]:
            f, _ = agent.evaluate_sample(
                TelemetrySample(tenant_id="t1", device_id="cobot-1", metrics={"custom_current_a": val})
            )
            self.assertEqual(f, [])

        # Inject first massive spike -> must trigger critical.
        f1, a1 = agent.evaluate_sample(
            TelemetrySample(tenant_id="t1", device_id="cobot-1", metrics={"custom_current_a": 25.0})
        )
        self.assertEqual(len(f1), 1)
        self.assertEqual(f1[0].severity, Severity.CRITICAL)
        self.assertEqual(a1[0].playbook, "generic_safe_hold")

        # Repeated critical spike must STILL trigger critical because critical readings do not pollute baseline.
        f2, _ = agent.evaluate_sample(
            TelemetrySample(tenant_id="t1", device_id="cobot-1", metrics={"custom_current_a": 25.0})
        )
        self.assertEqual(len(f2), 1)
        self.assertEqual(f2[0].severity, Severity.CRITICAL)

    def test_rate_of_change_and_zero_variance_edge_cases(self) -> None:
        agent = AnomalyDetectionAgent(min_samples_for_zscore=3)
        for _ in range(4):
            findings, _ = agent.evaluate_sample(
                TelemetrySample(tenant_id="t1", device_id="plc-1", metrics={"motor_temp_c": 50.0})
            )
            self.assertEqual(findings, [])

        # Sudden 15C jump stays below warn_high (72C) but breaches max_delta_per_sample (12C).
        findings, actions = agent.evaluate_sample(
            TelemetrySample(tenant_id="t1", device_id="plc-1", metrics={"motor_temp_c": 65.0})
        )
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].severity, Severity.WARNING)
        self.assertEqual(findings[0].z_score, 0.0)
        self.assertIn("rapid step change", findings[0].reason)
        self.assertEqual(actions[0].playbook, "thermal_throttle")

    def test_rejects_non_finite_metric_and_invalid_config(self) -> None:
        with self.assertRaises(ValueError):
            AnomalyDetectionAgent(window_size=2)
        with self.assertRaises(ValueError):
            AnomalyDetectionAgent(min_samples_for_zscore=1)

        agent = AnomalyDetectionAgent()
        with self.assertRaises(ValueError):
            agent.evaluate_sample(
                TelemetrySample(tenant_id="t1", device_id="amr-1", metrics={"motor_temp_c": float("nan")})
            )


if __name__ == "__main__":
    unittest.main()

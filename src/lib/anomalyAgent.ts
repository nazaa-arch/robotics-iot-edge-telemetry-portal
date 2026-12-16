import type { AgentAction, AnomalyFinding, DeviceProfile, FleetSummary, Severity } from "./telemetry";

export interface MetricThreshold {
  warnLow?: number;
  warnHigh?: number;
  critLow?: number;
  critHigh?: number;
  unit: string;
}

export const METRIC_THRESHOLDS: Record<string, MetricThreshold> = {
  motor_temp_c: { warnHigh: 72, critHigh: 85, unit: "C" },
  vibration_rms: { warnHigh: 4.5, critHigh: 7.5, unit: "mm/s" },
  battery_pct: { warnLow: 20, critLow: 10, unit: "%" },
  lidar_latency_ms: { warnHigh: 45, critHigh: 90, unit: "ms" },
  torque_nm: { warnHigh: 55, critHigh: 75, unit: "Nm" },
  packet_loss_pct: { warnHigh: 3, critHigh: 10, unit: "%" },
};

export function evaluateMetricReading(
  metric: string,
  value: number,
  baseline: number[],
): { severity: Severity | null; zScore: number; reason: string } {
  const rule = METRIC_THRESHOLDS[metric];
  const mean = baseline.length > 0 ? baseline.reduce((a, b) => a + b, 0) / baseline.length : value;
  const variance =
    baseline.length >= 2
      ? baseline.reduce((acc, item) => acc + (item - mean) ** 2, 0) / (baseline.length - 1)
      : 0;
  const std = Math.sqrt(variance);
  const zScore = baseline.length >= 5 && std > 1e-6 ? (value - mean) / std : 0;

  let severity: Severity | null = null;
  const reasons: string[] = [];

  if (rule) {
    if (rule.critHigh !== undefined && value >= rule.critHigh) {
      severity = "critical";
      reasons.push(`${metric}=${value}${rule.unit} >= crit_high (${rule.critHigh})`);
    } else if (rule.warnHigh !== undefined && value >= rule.warnHigh) {
      severity = "warning";
      reasons.push(`${metric}=${value}${rule.unit} >= warn_high (${rule.warnHigh})`);
    }
    if (rule.critLow !== undefined && value <= rule.critLow) {
      severity = "critical";
      reasons.push(`${metric}=${value}${rule.unit} <= crit_low (${rule.critLow})`);
    } else if (rule.warnLow !== undefined && value <= rule.warnLow) {
      severity = severity ?? "warning";
      reasons.push(`${metric}=${value}${rule.unit} <= warn_low (${rule.warnLow})`);
    }
  }

  if (Math.abs(zScore) >= 4.0) {
    severity = "critical";
    reasons.push(`statistical spike |z|=${Math.abs(zScore).toFixed(2)}`);
  } else if (Math.abs(zScore) >= 2.8) {
    severity = severity ?? "warning";
    reasons.push(`statistical drift |z|=${Math.abs(zScore).toFixed(2)}`);
  }

  return {
    severity,
    zScore: Number(zScore.toFixed(3)),
    reason: reasons.join("; "),
  };
}

export function buildDemoSnapshot(): {
  summary: FleetSummary;
  devices: DeviceProfile[];
  findings: AnomalyFinding[];
  actions: AgentAction[];
} {
  const now = "2026-12-17T02:01:10Z";
  return {
    summary: {
      tenant_id: "surabaya-logistics",
      plan: "enterprise-edge",
      total_devices: 3,
      devices_by_status: { safe_stop: 1, online: 2 },
      total_samples: 27,
      total_anomalies: 3,
      anomalies_by_severity: { warning: 1, critical: 2 },
      actions_executed: 3,
      average_edge_latency_ms: 13.8,
      generated_at: now,
    },
    devices: [
      {
        device_id: "amr-sby-01",
        tenant_id: "surabaya-logistics",
        name: "AMR Carrier Alpha",
        device_type: "amr_robot",
        site: "tanjung-perak-wh1",
        firmware_version: "2.4.1",
        status: "safe_stop",
        last_seen: now,
        metadata: { payload_kg: 180, zone: "inbound-bay" },
      },
      {
        device_id: "cobot-sby-02",
        tenant_id: "surabaya-logistics",
        name: "Palletizing Cobot B2",
        device_type: "cobot_arm",
        site: "rungkut-line-a",
        firmware_version: "3.1.0",
        status: "online",
        last_seen: now,
        metadata: { axes: 6, cell: "packaging" },
      },
      {
        device_id: "plc-sby-03",
        tenant_id: "surabaya-logistics",
        name: "Conveyor Edge Gateway",
        device_type: "plc_gateway",
        site: "rungkut-line-a",
        firmware_version: "1.9.4",
        status: "online",
        last_seen: now,
        metadata: { protocol: "opcua-mqtt" },
      },
    ],
    findings: [
      {
        finding_id: "anm-demo-001",
        tenant_id: "surabaya-logistics",
        device_id: "amr-sby-01",
        metric: "motor_temp_c",
        value: 87.5,
        baseline_mean: 54.4,
        baseline_std: 1.05,
        z_score: 31.52,
        rate_of_change: 9.0,
        severity: "critical",
        reason: "motor_temp_c=87.50C >= crit_high (85.0); statistical spike |z|=31.52 >= 4.0",
        confidence: 0.99,
        timestamp: now,
      },
    ],
    actions: [
      {
        action_id: "act-demo-001",
        finding_id: "anm-demo-001",
        tenant_id: "surabaya-logistics",
        device_id: "amr-sby-01",
        playbook: "thermal_safe_stop",
        recommended_command: "SET_ACTUATOR_STATE SAFE_STOP && ENGAGE_COOLING_MAX @tanjung-perak-wh1",
        hypothesis: "Sustained motor winding thermal runaway or cooling fan stall.",
        priority: 1,
        auto_executed: true,
        created_at: now,
      },
    ],
  };
}

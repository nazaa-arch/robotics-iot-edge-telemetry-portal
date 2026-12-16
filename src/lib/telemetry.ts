export type Severity = "info" | "warning" | "critical";
export type DeviceType = "amr_robot" | "cobot_arm" | "plc_gateway" | "env_sensor";
export type DeviceStatus = "online" | "degraded" | "safe_stop" | "offline";

export interface DeviceProfile {
  device_id: string;
  tenant_id: string;
  name: string;
  device_type: DeviceType;
  site: string;
  firmware_version: string;
  status: DeviceStatus;
  last_seen: string | null;
  metadata: Record<string, unknown>;
}

export interface AnomalyFinding {
  finding_id: string;
  tenant_id: string;
  device_id: string;
  metric: string;
  value: number;
  baseline_mean: number;
  baseline_std: number;
  z_score: number;
  rate_of_change: number;
  severity: Severity;
  reason: string;
  confidence: number;
  timestamp: string;
}

export interface AgentAction {
  action_id: string;
  finding_id: string;
  tenant_id: string;
  device_id: string;
  playbook: string;
  recommended_command: string;
  hypothesis: string;
  priority: number;
  auto_executed: boolean;
  created_at: string;
}

export interface FleetSummary {
  tenant_id: string;
  plan: string;
  total_devices: number;
  devices_by_status: Record<string, number>;
  total_samples: number;
  total_anomalies: number;
  anomalies_by_severity: Record<string, number>;
  actions_executed: number;
  average_edge_latency_ms: number;
  generated_at: string;
}

const DEFAULT_API_BASE = process.env.NEXT_PUBLIC_TELEMETRY_API_URL ?? "http://127.0.0.1:8000";

export async function fetchPortalSnapshot(
  tenantId = "surabaya-logistics",
  apiBase = DEFAULT_API_BASE,
): Promise<{
  summary: FleetSummary;
  devices: DeviceProfile[];
  findings: AnomalyFinding[];
  actions: AgentAction[];
}> {
  const query = `tenant_id=${encodeURIComponent(tenantId)}`;
  const [summaryRes, devicesRes, anomaliesRes, actionsRes] = await Promise.all([
    fetch(`${apiBase}/api/v1/summary?${query}`, { cache: "no-store" }),
    fetch(`${apiBase}/api/v1/devices?${query}`, { cache: "no-store" }),
    fetch(`${apiBase}/api/v1/anomalies?${query}&limit=25`, { cache: "no-store" }),
    fetch(`${apiBase}/api/v1/actions?${query}&limit=25`, { cache: "no-store" }),
  ]);

  if (!summaryRes.ok || !devicesRes.ok || !anomaliesRes.ok || !actionsRes.ok) {
    throw new Error("Failed to fetch telemetry portal snapshot from backend API");
  }

  const summary = (await summaryRes.json()) as FleetSummary;
  const { devices } = (await devicesRes.json()) as { devices: DeviceProfile[] };
  const { findings } = (await anomaliesRes.json()) as { findings: AnomalyFinding[] };
  const { actions } = (await actionsRes.json()) as { actions: AgentAction[] };

  return { summary, devices, findings, actions };
}

export async function triggerFaultSimulation(
  payload: {
    tenant_id: string;
    device_id: string;
    fault: "none" | "motor_overheat" | "lidar_latency_spike" | "battery_brownout" | "vibration_drift";
    steps?: number;
  },
  apiBase = DEFAULT_API_BASE,
): Promise<void> {
  const res = await fetch(`${apiBase}/api/v1/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`Simulation request failed with HTTP ${res.status}`);
  }
}

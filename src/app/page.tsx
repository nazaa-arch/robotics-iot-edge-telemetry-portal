"use client";

import { useCallback, useEffect, useState } from "react";
import { buildDemoSnapshot } from "@/lib/anomalyAgent";
import {
  fetchPortalSnapshot,
  triggerFaultSimulation,
  type AgentAction,
  type AnomalyFinding,
  type DeviceProfile,
  type FleetSummary,
} from "@/lib/telemetry";

type FaultType =
  | "none"
  | "motor_overheat"
  | "lidar_latency_spike"
  | "battery_brownout"
  | "vibration_drift";

export default function EdgeTelemetryPortalPage() {
  const [tenantId] = useState("surabaya-logistics");
  const [summary, setSummary] = useState<FleetSummary>(() => buildDemoSnapshot().summary);
  const [devices, setDevices] = useState<DeviceProfile[]>(() => buildDemoSnapshot().devices);
  const [findings, setFindings] = useState<AnomalyFinding[]>(() => buildDemoSnapshot().findings);
  const [actions, setActions] = useState<AgentAction[]>(() => buildDemoSnapshot().actions);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">("demo");
  const [selectedFault, setSelectedFault] = useState<FaultType>("motor_overheat");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const snapshot = await fetchPortalSnapshot(tenantId);
      setSummary(snapshot.summary);
      setDevices(snapshot.devices);
      setFindings(snapshot.findings);
      setActions(snapshot.actions);
      setSourceMode("live");
    } catch {
      const fallback = buildDemoSnapshot();
      setSummary(fallback.summary);
      setDevices(fallback.devices);
      setFindings(fallback.findings);
      setActions(fallback.actions);
      setSourceMode("demo");
    }
  }, [tenantId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function handleInjectFault() {
    setBusy(true);
    try {
      await triggerFaultSimulation({
        tenant_id: tenantId,
        device_id: "amr-sby-01",
        fault: selectedFault,
        steps: 15,
      });
      await refresh();
    } catch {
      // Keep demo snapshot active when backend server is offline.
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="portal-shell">
      <header className="topbar">
        <div>
          <span className="badge">
            Tenant: <strong>{summary.tenant_id}</strong> · Plan: {summary.plan}
          </span>
          <h1 style={{ fontSize: "1.65rem", marginTop: "0.5rem" }}>
            Robotics &amp; IoT Edge Telemetry Portal
          </h1>
          <p style={{ color: "var(--muted)", fontSize: "0.92rem" }}>
            Live sensor stream ingestion paired with automated statistical &amp; rule-based AI triage agents.
          </p>
        </div>

        <div className="controls">
          <span className="badge">
            Feed: {sourceMode === "live" ? "Live Python API" : "Offline Demo Snapshot"}
          </span>
          <select
            aria-label="Fault scenario"
            value={selectedFault}
            onChange={(e) => setSelectedFault(e.target.value as FaultType)}
          >
            <option value="motor_overheat">Inject: Motor Overheat</option>
            <option value="lidar_latency_spike">Inject: LiDAR Latency Spike</option>
            <option value="battery_brownout">Inject: Battery Brownout</option>
            <option value="vibration_drift">Inject: Vibration Drift</option>
            <option value="none">Nominal Stream</option>
          </select>
          <button className="primary" type="button" onClick={handleInjectFault} disabled={busy}>
            {busy ? "Streaming..." : "Run Edge Simulation"}
          </button>
        </div>
      </header>

      <section className="kpi-grid">
        <article className="card">
          <div className="kpi-label">Registered Edge Nodes</div>
          <div className="kpi-value">{summary.total_devices}</div>
        </article>
        <article className="card">
          <div className="kpi-label">Telemetry Packets</div>
          <div className="kpi-value">{summary.total_samples}</div>
        </article>
        <article className="card">
          <div className="kpi-label">Detected Anomalies</div>
          <div className="kpi-value">{summary.total_anomalies}</div>
        </article>
        <article className="card">
          <div className="kpi-label">Avg Edge Latency</div>
          <div className="kpi-value">{summary.average_edge_latency_ms} ms</div>
        </article>
      </section>

      <section className="grid-2">
        <article className="card">
          <h2 style={{ fontSize: "1.1rem" }}>Edge Fleet Status</h2>
          <div className="row-list">
            {devices.map((device) => (
              <div key={device.device_id} className="row-item">
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                  <strong>{device.name}</strong>
                  <span className={`pill-${device.status}`} style={{ fontWeight: 700, fontSize: "0.8rem" }}>
                    {device.status.toUpperCase()}
                  </span>
                </div>
                <div style={{ color: "var(--muted)", fontSize: "0.84rem", marginTop: "0.25rem" }}>
                  <code>{device.device_id}</code> · {device.device_type} · site: {device.site} · fw{" "}
                  {device.firmware_version}
                </div>
              </div>
            ))}
          </div>
        </article>

        <article className="card">
          <h2 style={{ fontSize: "1.1rem" }}>Automated AI Agent Triage Log</h2>
          <div className="row-list">
            {actions.slice(-5).reverse().map((action) => (
              <div key={action.action_id} className="row-item">
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                  <strong>{action.playbook}</strong>
                  <span style={{ color: "var(--muted)", fontSize: "0.78rem" }}>
                    P{action.priority} · {action.auto_executed ? "AUTO-EXECUTED" : "QUEUED"}
                  </span>
                </div>
                <p style={{ color: "var(--muted)", fontSize: "0.84rem", marginTop: "0.25rem" }}>
                  {action.hypothesis}
                </p>
                <div style={{ marginTop: "0.35rem" }}>
                  <code>{action.recommended_command}</code>
                </div>
              </div>
            ))}
          </div>
        </article>
      </section>

      <section className="card">
        <h2 style={{ fontSize: "1.1rem" }}>Recent Anomaly Findings</h2>
        <div className="row-list">
          {findings.slice(-6).reverse().map((finding) => (
            <div key={finding.finding_id} className="row-item">
              <div style={{ display: "flex", justifyContent: "space-between", gap: "0.75rem" }}>
                <span>
                  <strong className={`pill-${finding.severity}`}>[{finding.severity.toUpperCase()}]</strong>{" "}
                  <code>{finding.device_id}</code> · {finding.metric} = <strong>{finding.value}</strong>
                </span>
                <span style={{ color: "var(--muted)", fontSize: "0.82rem" }}>
                  z={finding.z_score} · conf={Math.round(finding.confidence * 100)}%
                </span>
              </div>
              <p style={{ color: "var(--muted)", fontSize: "0.85rem", marginTop: "0.25rem" }}>
                {finding.reason}
              </p>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}

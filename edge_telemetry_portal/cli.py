"""CLI entrypoint for simulating, analyzing, and serving edge telemetry."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from .models import TelemetrySample
from .server import create_http_server, seed_demo_store
from .simulator import default_surabaya_fleet, generate_sample_stream
from .store import TelemetryStore


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="edge-telemetry",
        description="Robotics & IoT Edge Telemetry & AI Agent Portal CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sim_cmd = sub.add_parser("simulate", help="Simulate a robotics/IoT sensor stream with optional fault injection.")
    sim_cmd.add_argument("--tenant", default="surabaya-logistics", help="Tenant identifier.")
    sim_cmd.add_argument("--device", default="amr-sby-01", help="Target device ID.")
    sim_cmd.add_argument("--steps", type=int, default=18, help="Number of telemetry steps to generate.")
    sim_cmd.add_argument(
        "--fault",
        default="motor_overheat",
        choices=["none", "motor_overheat", "lidar_latency_spike", "battery_brownout", "vibration_drift"],
        help="Fault scenario to inject.",
    )
    sim_cmd.add_argument("--fault-start", type=int, default=12, help="Step index where fault begins.")
    sim_cmd.add_argument("--seed", type=int, default=42, help="PRNG seed for reproducibility.")
    sim_cmd.add_argument("--format", choices=["summary", "json"], default="summary", help="Output format.")

    analyze_cmd = sub.add_parser("analyze", help="Analyze a JSON or JSONL telemetry file.")
    analyze_cmd.add_argument("--input", required=True, help="Path to JSON array or JSONL file of telemetry samples.")
    analyze_cmd.add_argument("--tenant", default="surabaya-logistics", help="Fallback tenant_id if omitted in records.")
    analyze_cmd.add_argument("--format", choices=["summary", "json"], default="summary", help="Output format.")

    serve_cmd = sub.add_parser("serve", help="Run the built-in REST API server (stdlib HTTP).")
    serve_cmd.add_argument("--host", default="127.0.0.1", help="Bind host.")
    serve_cmd.add_argument("--port", type=int, default=8000, help="Bind port.")

    return parser


def _load_samples_from_file(path: Path, default_tenant: str) -> list[TelemetrySample]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    records: list[dict[str, object]]
    if text.startswith("["):
        loaded = json.loads(text)
        if not isinstance(loaded, list):
            raise ValueError("JSON root must be an array of telemetry sample objects")
        records = loaded
    else:
        records = [json.loads(line) for line in text.splitlines() if line.strip()]

    samples: list[TelemetrySample] = []
    for item in records:
        metrics_raw = item.get("metrics")
        if not isinstance(metrics_raw, dict):
            raise ValueError("Each telemetry record must include a 'metrics' object")
        samples.append(
            TelemetrySample(
                tenant_id=str(item.get("tenant_id", default_tenant)),
                device_id=str(item["device_id"]),
                metrics={str(k): float(v) for k, v in metrics_raw.items()},
                timestamp=str(item["timestamp"]) if item.get("timestamp") else "",
                sequence_no=int(item.get("sequence_no", 0)),
                edge_latency_ms=float(item.get("edge_latency_ms", 0.0)),
            )
        )
    return samples


def _render_report(store: TelemetryStore, tenant_id: str, output_format: str) -> str:
    summary = store.summarize_fleet(tenant_id)
    findings = [f.to_dict() for f in store.list_anomalies(tenant_id)]
    actions = [a.to_dict() for a in store.list_actions(tenant_id)]

    if output_format == "json":
        return json.dumps(
            {
                "summary": summary.to_dict(),
                "findings": findings,
                "actions": actions,
            },
            indent=2,
        )

    lines = [
        f"Tenant: {summary.tenant_id} (plan={summary.plan})",
        f"Devices: {summary.total_devices} | Statuses: {summary.devices_by_status}",
        f"Samples: {summary.total_samples} | Avg Edge Latency: {summary.average_edge_latency_ms} ms",
        f"Anomalies: {summary.total_anomalies} ({summary.anomalies_by_severity}) | Auto-Actions: {summary.actions_executed}",
    ]
    if findings:
        lines.append("")
        lines.append("Detected Anomalies & Agent Playbooks:")
        action_by_finding = {a["finding_id"]: a for a in actions}
        for f in findings:
            act = action_by_finding.get(f["finding_id"], {})
            lines.append(
                f"  - [{f['severity'].upper()}] {f['device_id']} {f['metric']}={f['value']} "
                f"(z={f['z_score']}) -> {act.get('playbook', 'none')}: {act.get('recommended_command', '')}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "simulate":
        store = TelemetryStore()
        for dev in default_surabaya_fleet(tenant_id=args.tenant):
            store.register_device(dev)
        samples = generate_sample_stream(
            tenant_id=args.tenant,
            device_id=args.device,
            steps=args.steps,
            fault=args.fault,
            fault_start_step=args.fault_start,
            seed=args.seed,
        )
        for sample in samples:
            store.ingest_sample(sample)
        print(_render_report(store, args.tenant, args.format))
        return 0

    if args.command == "analyze":
        store = TelemetryStore()
        samples = _load_samples_from_file(Path(args.input), default_tenant=args.tenant)
        for sample in samples:
            store.ingest_sample(sample)
        print(_render_report(store, args.tenant, args.format))
        return 0

    if args.command == "serve":
        store = seed_demo_store()
        server = create_http_server(host=args.host, port=args.port, store=store)
        print(f"Edge Telemetry Portal API listening on http://{args.host}:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    parser.print_help(sys.stderr)
    return 2

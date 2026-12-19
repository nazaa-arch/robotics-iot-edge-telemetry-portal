# Robotics & IoT Edge Telemetry & AI Agent Portal

[![CI](https://github.com/nazaa-arch/robotics-iot-edge-telemetry-portal/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/robotics-iot-edge-telemetry-portal/actions/workflows/ci.yml) ![Update](https://img.shields.io/badge/label-update%20%7C%202026--12--19-2ea44f) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

Multi-tenant SaaS portal connecting autonomous mobile robots (AMRs), cobots, and industrial IoT edge gateways to automated statistical and rule-based anomaly-detection triage agents.

## Overview & Purpose

Industrial facilities running mixed fleets of AMRs, palletizing cobots, and PLC gateways generate continuous high-frequency sensor streams (`motor_temp_c`, `vibration_rms`, `battery_pct`, `lidar_latency_ms`, `torque_nm`, `packet_loss_pct`). This repository provides:

- **Zero-dependency Python Core (`edge_telemetry_portal`)**: Streaming anomaly detector, rolling baseline tracker, automated playbook triage agent, multi-tenant quota store, JSONL audit logger, deterministic fault simulator, CLI, and built-in REST API server using only the Python standard library.
- **Optional FastAPI ASGI Adapter (`edge_telemetry_portal/fastapi_adapter.py`)**: Drop-in FastAPI + Pydantic wrapper for production `uvicorn` deployments.
- **Next.js / TypeScript Portal (`src/`)**: Fleet observability dashboard with live API polling, offline demo fallback, and interactive fault-injection controls.

## Architecture

```text
Edge Nodes (AMR / Cobot / PLC)
   │  JSON telemetry packets
   ▼
REST Ingestion API (stdlib ThreadingHTTPServer or FastAPI adapter)
   │
   ▼
TelemetryStore (multi-tenant isolation, SaaS quotas, JSONL audit log)
   │
   ▼
AnomalyDetectionAgent
   ├─ Rule Engine (warn/crit bounds + step-change delta checks)
   ├─ Rolling Z-Score Baseline (critical outliers isolated from clean window)
   └─ Automated Triage Playbooks (thermal_safe_stop, emergency_dock_reroute, ...)
   │
   ▼
Next.js Dashboard (src/app/page.tsx + src/lib/telemetry.ts)
```

## Key Features

- **Hybrid Anomaly Detection**: Combines deterministic safety limits (`warn_low/high`, `crit_low/high`, `max_delta_per_sample`) with rolling window Z-score drift/spike detection.
- **Baseline Contamination Protection**: Critical anomalies are excluded from the clean rolling baseline window so sustained faults remain flagged instead of normalizing over time.
- **Automated AI Agent Playbooks**: Maps `(metric, severity)` findings into prioritized remediation commands (e.g., `SET_ACTUATOR_STATE SAFE_STOP`, `ABORT_ACTIVE_MISSION && ROUTE_TO_NEAREST_CHARGER`) with root-cause hypotheses.
- **Multi-Tenant SaaS Guardrails**: Enforces per-tenant `max_devices` quotas and isolates device registries, telemetry history, findings, and actions per tenant.
- **Reproducible Fault Simulator**: Inject `motor_overheat`, `lidar_latency_spike`, `battery_brownout`, or `vibration_drift` scenarios for testing and demos.

## Installation & Quick Start

### 1. Run Python Core & Tests (Zero Pip Installs Required)

Requires Python 3.10+.

```bash
# Run the test suite
python -m unittest discover -s tests -v

# Simulate a motor overheat fault on an AMR robot
python -m edge_telemetry_portal simulate --fault motor_overheat --steps 18

# Output full JSON findings and agent actions
python -m edge_telemetry_portal simulate --fault lidar_latency_spike --format json

# Start the built-in REST API server on port 8000
python -m edge_telemetry_portal serve --host 127.0.0.1 --port 8000
```

### 2. Analyze an Existing Telemetry File

Create a JSONL file (or JSON array) of telemetry packets and run:

```bash
python -m edge_telemetry_portal analyze --input telemetry.jsonl --tenant surabaya-logistics
```

### 3. Optional FastAPI + Uvicorn Mode

```bash
pip install -r requirements.txt
uvicorn edge_telemetry_portal.fastapi_adapter:app --reload --port 8000
```

### 4. Next.js Frontend Dashboard

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. When the Python API server is running on `http://127.0.0.1:8000` (configurable via `NEXT_PUBLIC_TELEMETRY_API_URL`), the UI streams live fleet state and supports one-click fault simulation; otherwise it renders a realistic offline snapshot.

## Project Structure

```text
robotics-iot-edge-telemetry-portal/
├── edge_telemetry_portal/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py               # CLI: simulate, analyze, serve
│   ├── detector.py          # Streaming statistical + rule anomaly detector & playbooks
│   ├── fastapi_adapter.py   # Optional FastAPI + Pydantic ASGI app
│   ├── models.py            # Domain dataclasses & enums
│   ├── server.py            # Zero-dependency ThreadingHTTPServer REST API
│   ├── simulator.py         # Deterministic robotics/IoT stream & fault generator
│   └── store.py             # Multi-tenant store, quotas, JSONL audit logging
├── src/
│   ├── app/
│   │   ├── globals.css
│   │   ├── layout.tsx
│   │   └── page.tsx         # Fleet telemetry & AI triage dashboard
│   └── lib/
│       ├── anomalyAgent.ts  # TypeScript anomaly evaluator & demo snapshot
│       └── telemetry.ts     # Typed API client for Python backend
├── tests/
│   ├── test_cli_and_server.py
│   ├── test_detector.py
│   └── test_store_and_simulator.py
├── LICENSE
├── next.config.mjs
├── package.json
├── pyproject.toml
├── requirements.txt
└── tsconfig.json
```

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).

import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from edge_telemetry_portal.cli import main as cli_main
from edge_telemetry_portal.server import create_http_server, seed_demo_store


class CliAndHttpServerTests(unittest.TestCase):
    def test_cli_simulate_json_and_analyze_jsonl(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["simulate", "--fault", "lidar_latency_spike", "--steps", "16", "--format", "json"])
        self.assertEqual(rc, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual(report["summary"]["tenant_id"], "surabaya-logistics")
        self.assertGreater(report["summary"]["total_anomalies"], 0)

        with tempfile.TemporaryDirectory() as tmpdir:
            sample_file = Path(tmpdir) / "samples.jsonl"
            sample_file.write_text(
                "\n".join(
                    [
                        json.dumps({"device_id": "plc-01", "metrics": {"motor_temp_c": 51.0}}),
                        json.dumps({"device_id": "plc-01", "metrics": {"motor_temp_c": 91.0}}),
                    ]
                ),
                encoding="utf-8",
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc2 = cli_main(["analyze", "--input", str(sample_file), "--tenant", "factory-east"])
            self.assertEqual(rc2, 0)
            self.assertIn("thermal_safe_stop", out.getvalue())

    def test_http_server_endpoints_end_to_end(self) -> None:
        store = seed_demo_store()
        server = create_http_server(host="127.0.0.1", port=0, store=store)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"

        try:
            with urllib.request.urlopen(f"{base}/health") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode("utf-8"))["status"], "ok")

            with urllib.request.urlopen(f"{base}/api/v1/summary?tenant_id=surabaya-logistics") as resp:
                summary = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(summary["total_devices"], 3)
                self.assertGreater(summary["total_anomalies"], 0)

            req = urllib.request.Request(
                f"{base}/api/v1/telemetry",
                data=json.dumps(
                    {
                        "tenant_id": "surabaya-logistics",
                        "device_id": "cobot-sby-02",
                        "metrics": {"torque_nm": 80.0},
                        "edge_latency_ms": 9.5,
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 202)
                ingested = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(ingested["findings"][0]["severity"], "critical")
                self.assertEqual(ingested["actions"][0]["playbook"], "torque_overload_release")

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base}/api/v1/nonexistent")
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

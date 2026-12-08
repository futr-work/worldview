"""Zero-config --demo projection, CLI, schema validation, and live bridge tests."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import Request, urlopen

from worldview.__main__ import main as cli_main
from worldview.bridge import WorldviewBridge
from worldview.collector import WorldviewCollector
from worldview.layout import SECTORS
from worldview.model import validate_snapshot_dict
from worldview.query import HttpWorldviewClient

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "worldview-v0.1.schema.json"


class DemoTests(unittest.TestCase):
    def test_demo_snapshot_schema_and_six_reference_pods(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "demo-state"
            collector = WorldviewCollector(state_dir=state_dir, demo=True)
            snapshot = collector.collect_once()

            validate_snapshot_dict(snapshot)
            try:
                import jsonschema  # type: ignore[import-untyped]
            except ImportError:
                jsonschema = None
            if jsonschema is not None:
                schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
                jsonschema.validate(instance=snapshot, schema=schema)

            pods = {e["id"]: e for e in snapshot["entities"] if e["kind"] == "factory_pod"}
            expected = {
                "factory-mesh:pod:starter": ("worker-pod-template", "worker", 5),
                "factory-mesh:pod:model-governor": ("model-governor-pod", "governor", 0),
                "factory-mesh:pod:sentinel-radar": ("sentinel-radar-pod", "sentinel", 0),
                "factory-mesh:pod:authority-seo": ("authority-seo-pod", "seo-governance", 7),
                "factory-mesh:pod:measurement": ("measurement-pod", "measurement", 13),
                "factory-mesh:pod:accounts": ("accounts-pod", "accounts", 15),
            }
            self.assertIn("factory-mesh:pod:factory-hub", pods)
            for pod_id, (pod_name, role, tool_count) in expected.items():
                self.assertIn(pod_id, pods)
                attrs = pods[pod_id]["attrs"]
                self.assertEqual(attrs["pod_name"], pod_name)
                self.assertEqual(attrs["role"], role)
                self.assertEqual(attrs["mcp_tool_count"], tool_count)
                self.assertEqual(len(attrs["mcp_tools"]), tool_count)

            self.assertTrue(pods["factory-mesh:pod:measurement"]["attrs"]["code_mode"])
            self.assertTrue(pods["factory-mesh:pod:accounts"]["attrs"]["code_mode"])

            # Verify all 8 sectors, all 5 lenses, both pulse bands, failed runs, and unresolved conduit
            sectors_used = {
                (item.get("datum") or {}).get("sector")
                for item in [*snapshot["spaces"], *snapshot["entities"]]
            }
            self.assertEqual(sectors_used, set(SECTORS.keys()))

            lenses_used = {c["lens"] for c in snapshot["conduits"]}
            self.assertEqual(lenses_used, {"containment", "dependency", "execution", "governance", "memory"})
            self.assertTrue(any(c["resolution"] == "unresolved" for c in snapshot["conduits"]))

            bands_used = {p["band"] for p in snapshot["pulses"]}
            self.assertEqual(bands_used, {"receipt", "sample"})

    def test_demo_cli_subcommands_and_scan_prompt_hygiene(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "cli-demo"
            commands = [
                ["query", "--demo", "--state-dir", str(state_dir), "summary"],
                ["query", "--demo", "--state-dir", str(state_dir), "failed-runs"],
                ["query", "--demo", "--state-dir", str(state_dir), "coverage"],
                ["query", "--demo", "--state-dir", str(state_dir), "timeline"],
                ["query", "--demo", "--state-dir", str(state_dir), "search", "--q", "measurement"],
                ["query", "--demo", "--state-dir", str(state_dir), "inspect", "factory-mesh:pod:measurement"],
                [
                    "query",
                    "--demo",
                    "--state-dir",
                    str(state_dir),
                    "neighborhood",
                    "factory-mesh:pod:measurement",
                    "--depth",
                    "2",
                ],
            ]
            outputs: list[dict] = []
            for cmd in commands:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main(cmd)
                self.assertEqual(rc, 0, msg=f"Command failed: {cmd}")
                outputs.append(json.loads(buf.getvalue()))

            self.assertEqual(outputs[0]["counts"]["factory_pods_total"], 7)
            self.assertGreaterEqual(outputs[1]["count"], 2)
            self.assertGreaterEqual(len(outputs[2]["coverage"]), 8)
            self.assertGreaterEqual(len(outputs[3]["receipts"]), 6)
            self.assertGreaterEqual(len(outputs[3]["samples"]), 2)
            self.assertGreaterEqual(outputs[4]["total_matches"], 1)
            self.assertEqual(outputs[5]["item"]["id"], "factory-mesh:pod:measurement")
            self.assertEqual(outputs[6]["center_id"], "factory-mesh:pod:measurement")

            prompt_buf = io.StringIO()
            with contextlib.redirect_stdout(prompt_buf):
                rc = cli_main(["scan-prompt", "--demo", "--state-dir", str(state_dir)])
            self.assertEqual(rc, 0)
            prompt_text = prompt_buf.getvalue()
            self.assertIn("Full System Scan", prompt_text)
            self.assertIn("~/factory-pods", prompt_text)
            self.assertIn("~/.local/state/worldview-demo", prompt_text)
            self.assertNotIn(str(Path.home()), prompt_text)

    def test_demo_live_bridge_parity_and_refresh_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "live-demo"
            collector = WorldviewCollector(state_dir=state_dir, demo=True)
            bridge = WorldviewBridge(collector, host="127.0.0.1", port=0, poll_interval_s=30.0)
            bridge.start_background()
            try:
                client = HttpWorldviewClient(bridge.base_url, bridge.token)
                summary = client.summary()
                self.assertEqual(summary["counts"]["factory_pods_total"], 7)
                detail = client.inspect("factory-mesh:pod:accounts")
                self.assertEqual(len(detail["item"]["attrs"]["mcp_tools"]), 15)

                # ?refresh=1 in demo mode must NEVER invoke run_full_system_scan()
                with mock.patch("worldview.bridge.run_full_system_scan") as scan_mock:
                    req = Request(
                        f"{bridge.base_url}/api/v1/snapshot?refresh=1",
                        headers={"Authorization": f"Bearer {bridge.token}"},
                    )
                    with urlopen(req, timeout=3) as resp:
                        self.assertEqual(resp.status, 200)
                        refreshed = json.loads(resp.read().decode("utf-8"))
                    scan_mock.assert_not_called()
                    self.assertEqual(refreshed["snapshot"]["revision"], 2)
            finally:
                bridge.stop()


if __name__ == "__main__":
    unittest.main()

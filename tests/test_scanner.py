"""Full System Scan overlay merge behavior."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from worldview.scanner import run_full_system_scan

AGENT_OVERLAY = {
    "schema_version": "worldview/v0.1",
    "scanned_at": "2026-12-01T00:00:00Z",
    "scanner": "agent",
    "legend": [{"key": "nas", "label": "NAS", "color": "#22c55e", "shape": "server_host"}],
    "spaces": [{"id": "system-scan:space:homelab", "label": "Homelab", "sector": "fleet"}],
    "entities": [
        {"id": "system-scan:host:nas", "kind": "server_host", "label": "NAS box", "status": "active"},
        {
            "id": "system-scan:ops_resource:factory-pod-dev",
            "kind": "ops_resource",
            "label": "stale scanner entry",
            "attrs": {"layer": "live-loopback-service"},
        },
    ],
    "conduits": [
        {"id": "system-scan:backs_up:nas->laptop", "relation": "backs_up", "source_id": "system-scan:host:nas"},
        {"id": "system-scan:runs_on:factory-pod-dev->local-host", "relation": "listens_on"},
    ],
    "gaps": ["agent could not reach the router", "workspaces git scan skipped: OSError"],
}


class RescanMergeTests(unittest.TestCase):
    def _rescan(self, state_dir: Path) -> dict:
        with mock.patch("worldview.scanner._detect_listening_ports", return_value={8787}):
            return run_full_system_scan(operator_root=state_dir / "none", state_dir=state_dir, write_overlay=True)

    def test_rescan_keeps_agent_authored_map_and_refreshes_scanner_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            (state_dir / "system-scan.json").write_text(json.dumps(AGENT_OVERLAY), encoding="utf-8")

            self._rescan(state_dir)
            written = json.loads((state_dir / "system-scan.json").read_text(encoding="utf-8"))

            self.assertEqual(written["spaces"], AGENT_OVERLAY["spaces"])
            entity_ids = [e["id"] for e in written["entities"]]
            self.assertIn("system-scan:host:nas", entity_ids)
            self.assertNotIn("system-scan:ops_resource:factory-pod-dev", entity_ids)
            self.assertIn("system-scan:ops_resource:wrangler-dev", entity_ids)
            conduit_ids = [c["id"] for c in written["conduits"]]
            self.assertIn("system-scan:backs_up:nas->laptop", conduit_ids)
            self.assertNotIn("system-scan:runs_on:factory-pod-dev->local-host", conduit_ids)
            self.assertEqual(written["gaps"], ["agent could not reach the router"])
            self.assertEqual(written["scanner"], "worldview-local-full-scan")

    def test_repeated_rescans_do_not_duplicate_scanner_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            (state_dir / "system-scan.json").write_text(json.dumps(AGENT_OVERLAY), encoding="utf-8")
            first = self._rescan(state_dir)
            second = self._rescan(state_dir)
            self.assertEqual([e["id"] for e in first["entities"]], [e["id"] for e in second["entities"]])
            self.assertEqual([c["id"] for c in first["conduits"]], [c["id"] for c in second["conduits"]])

    def test_corrupt_previous_overlay_is_replaced_by_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            (state_dir / "system-scan.json").write_text("{not json", encoding="utf-8")
            payload = self._rescan(state_dir)
            self.assertEqual(payload["spaces"], [])
            self.assertTrue(all(e["attrs"]["layer"] == "live-loopback-service" for e in payload["entities"]))


if __name__ == "__main__":
    unittest.main()

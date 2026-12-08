"""Tests for Worldview Key/Legend taxonomy, sanitization, demo legend, and onboarding prompt."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from worldview.legend import ALLOWED_SHAPES, build_legend_payload, sanitize_custom_legend_entries
from worldview.scan_prompt import build_full_system_scan_prompt


class LegendTests(unittest.TestCase):
    def test_canonical_and_demo_legend_contain_all_semantic_shapes(self) -> None:
        canonical = build_legend_payload()
        self.assertEqual(canonical["source"], "canonical")
        self.assertEqual({row["shape"] for row in canonical["canonical_nodes"]}, ALLOWED_SHAPES)
        self.assertGreaterEqual(len(canonical["conduits"]), 6)
        self.assertEqual(canonical["custom_environment"], [])

        demo = build_legend_payload(demo=True)
        self.assertEqual(demo["source"], "demo-environment")
        self.assertGreaterEqual(len(demo["custom_environment"]), 2)

    def test_sanitize_custom_legend_rejects_secrets_paths_and_bad_values(self) -> None:
        synthetic_mac_path = "/" + "Users/example/private"
        synthetic_linux_path = "/" + "home/example/private/repo"
        synthetic_secret = "sk_" + "live_1234567890abcdef123456"
        cleaned = sanitize_custom_legend_entries([
            {
                "id": "valid-group",
                "label": "Local AI Daemons",
                "shape": "pylon",
                "color": "#34d399",
                "description": "Local background services and memory gateways",
                "kinds": ["daemon", "ops_resource"],
                "examples": ["Memory Sidecar", synthetic_mac_path, "Worldview Atlas"],
            },
            {
                "id": "leaked-path",
                "label": "Bad Path",
                "shape": "hex_deck",
                "color": "#4ade80",
                "description": f"Lives at {synthetic_linux_path}",
                "kinds": ["workspace"],
            },
            {
                "id": "leaked-secret",
                "label": synthetic_secret,
                "shape": "diamond",
                "color": "#ef5350",
                "description": "Should be rejected",
            },
            {
                "id": "fallback-shape-color",
                "label": "Custom Mesh",
                "shape": "not-a-shape",
                "color": "javascript:alert(1)",
                "description": "Safe description with fallback shape and color",
                "kinds": ["factory_pod"],
            },
        ])
        self.assertEqual([c["id"] for c in cleaned], ["valid-group", "fallback-shape-color"])
        self.assertEqual(cleaned[0]["examples"], ["Memory Sidecar", "Worldview Atlas"])
        self.assertEqual(cleaned[1]["shape"], "pylon")
        self.assertEqual(cleaned[1]["color"], "#5fa8d3")

    def test_build_legend_payload_reads_system_scan_overlay_legend(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td)
            (state_dir / "system-scan.json").write_text(
                json.dumps({
                    "schema_version": "worldview/v0.1",
                    "legend": [
                        {
                            "id": "edge-workers",
                            "label": "Edge Workers",
                            "shape": "reactor_core",
                            "color": "#22d3ee",
                            "description": "Cloudflare Worker domain pods",
                            "kinds": ["factory_pod"],
                            "examples": ["measurement"],
                        }
                    ],
                }),
                encoding="utf-8",
            )
            payload = build_legend_payload(state_dir=state_dir)
            self.assertEqual(payload["source"], "system-scan-overlay")
            self.assertEqual(len(payload["custom_environment"]), 1)
            self.assertEqual(payload["custom_environment"][0]["id"], "edge-workers")

    def test_onboarding_prompt_includes_visual_key_and_legend_schema(self) -> None:
        prompt = build_full_system_scan_prompt(
            operator_root=Path("/tmp/op"),
            state_dir=Path("/tmp/state"),
            demo=True,
        )
        for token in (
            "Canonical Visual Key & Classification Taxonomy",
            "reactor_core",
            "server_rack",
            "gyroscope",
            "hex_deck",
            "diamond",
            "pylon",
            '"legend": [',
            "python3 -m worldview query legend",
        ):
            self.assertIn(token, prompt)


if __name__ == "__main__":
    unittest.main()

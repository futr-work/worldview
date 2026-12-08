"""U1 tests: projection contract, distinct identities, export sanitization, and schema checks."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from worldview import SCHEMA_VERSION
from worldview.collector import WorldviewCollector
from worldview.model import (
    Conduit,
    Entity,
    EvidenceHandle,
    Space,
    ValidationError,
    assert_safe_text,
    qualify_id,
    validate_snapshot_dict,
)
from worldview.query import inspect_item

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schemas" / "worldview-v0.1.schema.json"


class ContractTests(unittest.TestCase):
    def test_schema_file_valid_json(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], SCHEMA_VERSION)
        self.assertFalse(schema["additionalProperties"])

    def test_same_native_id_distinct_across_kinds_and_adapters(self) -> None:
        run_id = qualify_id("runs", "run", "shared-123")
        sess_id = qualify_id("runs", "session", "shared-123")
        ws_id = qualify_id("workspaces", "workspace", "shared-123")
        phys_id = qualify_id("warehouse", "shelf", "shared-123")
        self.assertEqual(len({run_id, sess_id, ws_id, phys_id}), 4)

    def test_rejects_secrets_paths_and_oversized_values(self) -> None:
        ev = [EvidenceHandle(source="test", locator="fixture#1", observed_at="2026-12-06T00:00:00Z")]
        secret_canary = "sk-" + "proj-1234567890abcdef"
        path_canary = "/" + "Users/sample/secret/file.txt"

        with self.assertRaises(ValidationError):
            Entity(
                id="runs:run:r1",
                adapter="runs",
                kind="run",
                native_id="r1",
                label="ok",
                provenance="observed",
                attrs={"note": secret_canary},
                evidence=ev,
            )

        with self.assertRaises(ValidationError):
            Entity(
                id="runs:run:r2",
                adapter="runs",
                kind="run",
                native_id="r2",
                label="ok",
                provenance="observed",
                attrs={"loc": path_canary},
                evidence=ev,
            )

        with self.assertRaises(ValidationError):
            Entity(
                id="runs:run:r3",
                adapter="runs",
                kind="run",
                native_id="r3",
                label="x" * 200,
                provenance="observed",
                evidence=ev,
            )

    def test_rejects_expanded_secret_ip_and_path_classes(self) -> None:
        join = "".join
        blocked_values = [
            join(["xox", "b-", "123456789012-", "123456789012-", "abcdefABCDEF123456"]),
            join(["rk_", "live_", "51AbCdEfGhIjKlMnOpQrStUv"]),
            join(["pk_", "live_", "51AbCdEfGhIjKlMnOpQrStUv"]),
            join(["whsec_", "1234567890", "abcdef1234567890"]),
            join(["AIza", "SyDaGmWKa4JsXZ-", "HjGw7ISLn_3namBGewQe"]),
            join(["github_", "pat_", "11ABCDEFG0123456789_", "abcdefghijklmnop"]),
            join(["ASIA", "IOSFODNN7", "EXAMPLE"]),
            join(["Bearer ", "eyJhbGciOiJIUzI1NiJ9", "_session_token"]),
            join(["postgres", "://appuser:", "s3cr3tPass@", "db.internal:5432/prod"]),
            join(["redis", "://:", "cachepass99@", "redis.internal:6379/0"]),
            join(["https", "://svc:", "tok12345@", "api.example.com/v1"]),
            "203.0.113.42",
            "host at 10.24.0.9:5432",
            join(["~/.s", "sh/id_ed25519"]),
            join(["~/.a", "ws/credentials"]),
            join(["C:", "\\Users\\alice\\repos\\app"]),
            join(["C:/", "Users/alice/.env"]),
            join(["/", "root/.bash_history"]),
        ]
        for candidate in blocked_values:
            with self.subTest(candidate=candidate), self.assertRaises(ValidationError):
                assert_safe_text(candidate, field_name="test_field")

        # Loopback and benign version numbers remain allowed.
        self.assertEqual(assert_safe_text("http://127.0.0.1:8840", field_name="ok_loopback"), "http://127.0.0.1:8840")
        self.assertEqual(assert_safe_text("worldview/v0.1.0", field_name="ok_semver"), "worldview/v0.1.0")

    def test_rejects_registry_and_platform_tokens_and_ipv6(self) -> None:
        join = "".join
        blocked_values = [
            join(["npm", "_", "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"]),
            join(["hf", "_", "AbCdEfGhIjKlMnOpQrStUvWxYzAbCdEfGh"]),
            join(["glpat", "-", "AbCdEfGhIjKlMnOpQrSt"]),
            join(["pypi", "-", "AgEIcHlwaS5vcmcCJDAwMDAwMDAw"]),
            join(["xapp", "-1-", "A0123456789-0123456789-abcdef"]),
            join(["dop", "_v1_", "0123456789abcdef0123456789abcdef"]),
            join(["shpat", "_", "0123456789abcdef0123456789abcdef"]),
            join(["lin", "_api_", "AbCdEfGhIjKlMnOpQrStUvWx"]),
            join(["SG", ".", "AbCdEfGhIjKlMnOpQrStUv", ".", "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEfG"]),
            "2001:db8::1",
            "fd7a:115c:a1e0::53",
            "host at fe80::1ff:fe23:4567:890a",
            "2001:0db8:85a3:0000:0000:8a2e:0370:7334",
        ]
        for candidate in blocked_values:
            with self.subTest(candidate=candidate), self.assertRaises(ValidationError):
                assert_safe_text(candidate, field_name="test_field")

    def test_rejects_webhooks_bot_tokens_hostnames_file_uris_and_padded_ipv4(self) -> None:
        join = "".join
        blocked_values = [
            join(["https://hooks.", "slack.com/services/", "T0000000/B0000000/AbCdEfGhIjKl"]),
            join(["https://discord.com/api/", "webhooks/", "123456789012345678/AbCdEfGhIjKlMn"]),
            join(["S", "K", "0123456789abcdef0123456789abcdef"]),
            join(["123456789", ":AA", "AbCdEfGhIjKlMnOpQrStUvWxYz012345"]),
            join(["-----begin ", "rsa private key-----"]),
            join(["nas.tail1234", ".ts", ".net"]),
            join(["see box-01.tail1234", ".ts", ".net:8080"]),
            join(["file://", "/Us", "ers/alice/notes"]),
            join(["file://", "/ho", "me/alice/notes"]),
            join(["x/Us", "ers/alice/code"]),
            join(["mounted at backup/Vol", "umes/Archive"]),
            "host 010.000.000.001",
            "10.0.0.05",
        ]
        for candidate in blocked_values:
            with self.subTest(candidate=candidate), self.assertRaises(ValidationError):
                assert_safe_text(candidate, field_name="test_field")

    def test_allows_benign_versions_ids_times_and_loopback_ipv6(self) -> None:
        allowed_values = [
            "v1.2.3.4",
            "build 2026.12.08.1",
            "system-scan:database:prod-db",
            "factory-mesh:pod:measurement",
            "observed 05:06:19Z",
            "std::fs::read",
            "::1",
            "http://[::1]:8840",
            "npm_modules cache",
            "hf_transfer enabled",
            "127.000.000.001",
            "routes/" + "home/index",
            "~/code/worldview",
            "epoch 1733616000",
            "SKU-1234 restock",
            "tailnet docs at tailscale.com",
            "999.1.1.1 is not an address",
        ]
        for candidate in allowed_values:
            with self.subTest(candidate=candidate):
                self.assertEqual(assert_safe_text(candidate, field_name="ok_field"), candidate)

    def test_system_scan_overlay_blocks_secrets_ips_and_paths_end_to_end(self) -> None:
        join = "".join
        tainted_cases = [
            ("slack", join(["xox", "b-", "999999999999-", "888888888888-", "SampleTokenValue1234"])),
            ("stripe", join(["rk_", "live_", "51SampleRestrictedKey9999"])),
            ("google", join(["AIza", "SySampleGoogleKeyValue", "123456789012345"])),
            ("bearer", join(["Bearer ", "opaque-session-secret-", "987654321"])),
            ("dburl", join(["postgres", "://dbadmin:", "hunter2@", "db.example:5432/main"])),
            ("rawip", "198.51.100.77"),
            ("sshkey", join(["~/.s", "sh/id_rsa"])),
            ("winpath", join(["C:", "\\Users\\operator\\secrets.json"])),
        ]
        overlay = {
            "entities": [
                {
                    "id": "system-scan:ops_resource:clean-service",
                    "native_id": "clean-service",
                    "label": "Clean Service",
                    "kind": "ops_resource",
                    "attrs": {"role": "api"},
                },
                *[
                    {
                        "id": f"system-scan:ops_resource:tainted-{name}",
                        "native_id": f"tainted-{name}",
                        "label": f"Tainted {name}",
                        "kind": "ops_resource",
                        "attrs": {"detail": secret_val},
                    }
                    for name, secret_val in tainted_cases
                ],
            ],
            "gaps": [
                "clean gap message",
                "leaked " + "postgres" + "://u:p@db.internal/x",
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state_dir = root / "state"
            state_dir.mkdir(parents=True)
            (state_dir / "system-scan.json").write_text(json.dumps(overlay), encoding="utf-8")

            collector = WorldviewCollector(
                operator_root=root / "op",
                runtime_root=root / "rt",
                state_dir=state_dir,
                factory_pods_root=root / "pods",
                factory_hub_root=root / "hub",
                poll_sidecar=False,
                include_factory_pods=False,
                include_hub_sessions=False,
                include_system_scan=True,
                launch_agents_dir=root / "no-la",
            )
            snapshot = collector.collect_once()

            self.assertIsNotNone(inspect_item(snapshot, "system-scan:ops_resource:clean-service"))
            for name, secret_val in tainted_cases:
                with self.subTest(tainted=name):
                    self.assertIsNone(inspect_item(snapshot, f"system-scan:ops_resource:tainted-{name}"))
                    self.assertNotIn(secret_val, json.dumps(snapshot))

            scan_cov = next(c for c in snapshot["coverage"] if c["source"] == "system-scan")
            self.assertEqual(scan_cov["status"], "degraded")
            self.assertEqual(scan_cov["error_count"], len(tainted_cases))
            self.assertIn("clean gap message", scan_cov["gaps"])
            self.assertNotIn("db.internal", json.dumps(snapshot))

    def test_rejects_unknown_snapshot_fields(self) -> None:
        good = {
            "schema_version": SCHEMA_VERSION,
            "epoch": "ep-1",
            "revision": 1,
            "layout_version": "v0.1-grid-2d",
            "observed_at": "2026-12-06T00:00:00Z",
            "spaces": [],
            "entities": [],
            "conduits": [],
            "pulses": [],
            "coverage": [],
            "conflicts": [],
            "tombstones": [],
            "truncated": False,
        }
        validate_snapshot_dict(good)
        bad = {**good, "unexpected_raw_prompt": "hello"}
        with self.assertRaises(ValidationError):
            validate_snapshot_dict(bad)

    def test_physical_environment_domain_reuses_same_envelope(self) -> None:
        ev = [EvidenceHandle(source="iot-floor", locator="bay:north-3", observed_at="2026-12-06T00:00:00Z")]
        bay = Space(
            id=qualify_id("iot-floor", "bay", "north-3"),
            adapter="iot-floor",
            kind="bay",
            native_id="north-3",
            label="North Bay 3",
            provenance="observed",
            evidence=ev,
        )
        sensor = Entity(
            id=qualify_id("iot-floor", "sensor", "temp-09"),
            adapter="iot-floor",
            kind="sensor",
            native_id="temp-09",
            label="Temp Sensor 09",
            provenance="observed",
            space_id=bay.id,
            evidence=ev,
        )
        edge = Conduit(
            id="iot-floor:in:temp-09->north-3",
            adapter="iot-floor",
            relation="located_in",
            lens="containment",
            source_id=sensor.id,
            target_id=bay.id,
            provenance="observed",
            resolution="resolved",
            evidence=ev,
        )
        self.assertEqual(edge.target_id, bay.id)


if __name__ == "__main__":
    unittest.main()

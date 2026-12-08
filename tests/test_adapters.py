"""U2 & U3 tests: workspaces, servers, runs rotation/conflicts, sidecar health, and governance gates."""

from __future__ import annotations

import json
import plistlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from worldview.adapters.factory_pods import collect_factory_pods
from worldview.adapters.gates import collect_governance_gates
from worldview.adapters.hub_sessions import collect_hub_sessions
from worldview.adapters.runs import RunsAdapter
from worldview.adapters.servers import collect_servers
from worldview.adapters.sidecar import collect_sidecar_health, parse_sidecar_health_payload
from worldview.adapters.system_scan import collect_system_scan
from worldview.adapters.workspaces import collect_workspaces


class AdaptersTests(unittest.TestCase):
    def test_workspaces_and_servers_join(self) -> None:
        local_alpha_path = "/" + "Users/sample/secret-local-path/alpha"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ws_file = root / "workspaces.json"
            ws_file.write_text(
                json.dumps(
                    {
                        "workspaces": {
                            "alpha": {
                                "path": local_alpha_path,
                                "project": "alpha",
                                "role": "Core service",
                                "status": "active",
                                "team": "RED",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            srv_file = root / "servers.json"
            srv_file.write_text(
                json.dumps(
                    {
                        "servers": {
                            "orch-1": {
                                "status": "active",
                                "environment": "production",
                                "provider": "cloud-host",
                                "host": "orch-1",
                                "workspaces": ["alpha", "missing-ws"],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            ws_batch, names = collect_workspaces(ws_file)
            self.assertEqual(names, {"alpha"})
            self.assertEqual(len(ws_batch.spaces), 1)
            # Local host path must never leak into serialized workspace output
            serialized = json.dumps(ws_batch.spaces[0].to_dict())
            self.assertNotIn("secret-local-path", serialized)

            srv_batch = collect_servers(srv_file, registered_workspaces=names)
            self.assertEqual(len(srv_batch.spaces), 1)
            by_target = {c.target_id: c.resolution for c in srv_batch.conduits}
            self.assertEqual(by_target["workspaces:workspace:alpha"], "resolved")
            self.assertEqual(by_target["workspaces:workspace:missing-ws"], "unresolved")

    def test_runs_adapter_handles_malformed_conflicts_unregistered_and_rotation(self) -> None:
        secret_canary = "sk-" + "canary-should-never-appear-123456"
        path_canary = "/" + "Users/sample/alpha"
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.jsonl"
            lines = [
                json.dumps(
                    {
                        "id": "run-1",
                        "kind": "model-invocation",
                        "created_at": "2026-12-06T10:00:00Z",
                        "workspace": "alpha",
                        "workspace_path": path_canary,
                        "role": "verifier",
                        "provider": "openai-codex",
                        "family": "codex",
                        "status": "failed",
                        "exit_code": 1,
                        "observed_failure_category": "transport",
                        "parent_run_id": "missing-parent-99",
                        "root_session_id": "sess-1",
                        "input_memory_refs": ["mem-101", "bad ref with spaces " + path_canary],
                        "raw_secret_canary": secret_canary,
                    }
                ),
                "{not valid json",
                # Duplicate ID with conflicting status and exit_code
                json.dumps(
                    {
                        "id": "run-1",
                        "kind": "model-invocation",
                        "created_at": "2026-12-06T10:01:00Z",
                        "workspace": "alpha",
                        "provider": "openai-codex",
                        "family": "codex",
                        "status": "ok",
                        "exit_code": 0,
                    }
                ),
                # Unregistered workspace run
                json.dumps(
                    {
                        "id": "run-2",
                        "kind": "model-invocation",
                        "created_at": "2026-12-06T10:02:00Z",
                        "workspace": "orphan-ws",
                        "status": "ok",
                        "exit_code": 0,
                    }
                ),
            ]
            # Append a partial unterminated trailing line (no \n)
            idx.write_text("\n".join(lines) + '\n{"id":"partial"', encoding="utf-8")

            adapter = RunsAdapter(idx)
            batch = adapter.collect(registered_workspaces={"alpha"})
            self.assertEqual(batch.coverage.error_count, 1)
            self.assertEqual(len(batch.conflicts), 2)  # status + exit_code conflict on run-1

            dump = json.dumps([e.to_dict() for e in batch.entities] + [c.to_dict() for c in batch.conduits])
            self.assertNotIn("canary-should-never-appear", dump)
            self.assertNotIn(path_canary, dump)

            # Check unregistered workspace emitted as inspectable Space + unresolved conduit
            unreg_spaces = [s for s in batch.spaces if s.native_id == "orphan-ws"]
            self.assertEqual(len(unreg_spaces), 1)
            self.assertEqual(unreg_spaces[0].status, "unregistered")

            # Check unresolved parent conduit + declared memory ref filtering
            parent_edges = [c for c in batch.conduits if c.relation == "child_of_run"]
            self.assertEqual(len(parent_edges), 1)
            self.assertEqual(parent_edges[0].resolution, "unresolved")

            mem_edges = [c for c in batch.conduits if c.relation == "declares_memory_input"]
            self.assertEqual(len(mem_edges), 1)
            self.assertEqual(mem_edges[0].target_id, "memory-plane:memory_ref:mem-101")

            # Truncation resets cleanly and records a gap
            idx.write_text(
                json.dumps({"id": "run-new", "kind": "model-invocation", "workspace": "alpha", "status": "ok"}) + "\n",
                encoding="utf-8",
            )
            batch2 = adapter.collect(registered_workspaces={"alpha"})
            self.assertEqual(batch2.coverage.record_count, 1)
            self.assertTrue(any("truncated" in g for g in batch2.coverage.gaps))

    def test_sidecar_distinguishes_zero_from_unavailable(self) -> None:
        secret_hdr = "Bearer " + "sk-" + "1234567890abcdef"
        batch = parse_sidecar_health_payload(
            {
                "status": "ok",
                "upstream_ok": False,
                "pending_outbox": 0,
                "replaying_outbox": 0,
                "cached_recalls": 4,
                "upstream": {"secret_header": secret_hdr},
            }
        )
        ent = batch.entities[0]
        self.assertEqual(ent.status, "degraded")
        self.assertEqual(ent.attrs["pending_outbox"], 0)
        self.assertIn("quarantined_outbox", ent.attrs["unavailable_metrics"])
        self.assertNotIn("1234567890abcdef", json.dumps(ent.to_dict()))

        # Non-loopback URL rejected
        refused = collect_sidecar_health("http://192.0.2.1:17890/health")
        self.assertEqual(refused.coverage.status, "unavailable")

    def test_governance_gates_extracts_hooks_without_claiming_traversals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ext = Path(td) / "governance-gates.ts"
            ext.write_text(
                'pi.on("tool_call", () => {});\npi.on("before_provider_request", () => {});\n',
                encoding="utf-8",
            )
            batch = collect_governance_gates(ext)
            self.assertEqual(len(batch.entities), 2)
            for ent in batch.entities:
                self.assertEqual(ent.provenance, "configured")
                self.assertEqual(ent.attrs["witnessed_encounters"], "unavailable")
            self.assertIn("witnessed_gate_encounters", batch.coverage.unavailable_metrics)

    def test_factory_pods_and_hub_sessions_adapters(self) -> None:
        wt_canary = "/" + "Users/sample/secret/wt"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pod_dir = root / "factory-pods" / "pods" / "accounts"
            pod_dir.mkdir(parents=True)
            tools_15 = [f"tool_{i}" for i in range(15)]
            (pod_dir / "pod.toml").write_text(
                '[pod]\nname = "accounts-pod"\nrole = "accounts"\nversion = "1.0.0"\n'
                '[harness]\nruntime = "cloudflare-worker"\nengine = "edge-v8"\n'
                f'[tools]\nmcp = {json.dumps(tools_15)}\n',
                encoding="utf-8",
            )
            (pod_dir / "wrangler.jsonc").write_text(
                '{\n  // comment\n  "name": "accounts-pod",\n'
                '  "d1_databases": [{"database_name": "accounts-pod-db"}],\n'
                '  "worker_loaders": [{"binding": "CODE_LOADER"}],\n'
                '  "services": [{"binding": "FACTORY_HUB", "service": "factory-hub"}, {"binding": "MEAS", "service": "measurement-pod"}],\n'
                '}\n',
                encoding="utf-8",
            )
            hub_dir = root / "factory-hub"
            hub_dir.mkdir()
            (hub_dir / "factory-policy.json").write_text(
                json.dumps({"admittedRepositories": ["futr-work/alpha", "futr-work/missing"]}),
                encoding="utf-8",
            )

            fp_batch = collect_factory_pods(
                root / "factory-pods",
                factory_hub_root=hub_dir,
                registered_workspaces={"alpha", "accounts-pod"},
            )
            self.assertEqual(fp_batch.coverage.status, "ok")
            self.assertEqual(fp_batch.coverage.record_count, 2)
            acc_ent = next(e for e in fp_batch.entities if e.native_id == "accounts-pod")
            self.assertEqual(acc_ent.attrs["template"], "accounts")
            self.assertEqual(len(acc_ent.attrs["mcp_tools"]), 15)
            self.assertTrue(acc_ent.attrs["code_mode"])
            self.assertEqual(acc_ent.attrs["worker_loaders"], ["CODE_LOADER"])

            res_by_id = {c.id: c.resolution for c in fp_batch.conduits}
            self.assertEqual(res_by_id["factory-mesh:binds:accounts-pod->factory-hub"], "resolved")
            self.assertEqual(res_by_id["factory-mesh:binds:accounts-pod->measurement-pod"], "unresolved")
            self.assertEqual(res_by_id["factory-mesh:admits:alpha"], "resolved")
            self.assertEqual(res_by_id["factory-mesh:admits:missing"], "unresolved")

            # Project Hub SQLite read-only adapter (must never leak worktreePath)
            hub_db = root / "projects.sqlite"
            con = sqlite3.connect(hub_db)
            con.execute(
                "CREATE TABLE projects (projectKey TEXT PRIMARY KEY, displayName TEXT NOT NULL, repoId TEXT, "
                "worktreePath TEXT NOT NULL, environment TEXT NOT NULL, runId TEXT NOT NULL, "
                "preferredAgent TEXT, updatedAt TEXT NOT NULL)"
            )
            con.execute(
                "INSERT INTO projects VALUES ('alpha', 'Alpha', 'futr-work/alpha', ?, "
                "'edge-eu-1', 'run_123', 'codex', '2026-12-06T20:00:00Z')",
                (wt_canary,),
            )
            con.commit()
            con.close()

            hub_batch = collect_hub_sessions(
                hub_db,
                registered_workspaces={"alpha"},
                registered_servers={"edge-eu-1"},
            )
            self.assertEqual(hub_batch.coverage.status, "ok")
            self.assertEqual(len(hub_batch.entities), 1)
            self.assertEqual(hub_batch.entities[0].kind, "hub_session")
            dump = json.dumps(hub_batch.entities[0].to_dict())
            self.assertNotIn("secret/wt", dump)
            hub_conduits = {c.relation: c.resolution for c in hub_batch.conduits}
            self.assertEqual(hub_conduits["runs_on_host"], "resolved")
            self.assertEqual(hub_conduits["tracks_workspace"], "resolved")

    def test_system_scan_adapter_and_overlay(self) -> None:
        secret_ops = "sk-" + "never-leak-1234567890"
        secret_plist = "sk-" + "plist-secret-9999999999"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            op = root / "op"
            state = root / "state"
            la = root / "LaunchAgents"
            (op / "config" / "agent-graph").mkdir(parents=True)
            state.mkdir()
            la.mkdir()

            (op / "config" / "ops-catalog.json").write_text(
                json.dumps(
                    {
                        "resources": {
                            "memory-plane": {
                                "category": "memory",
                                "provider": "cloud-host",
                                "workspace": "alpha",
                                "access_status": "ready",
                                "secret_ref": secret_ops,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            (op / "config" / "memory-surfaces.json").write_text(
                json.dumps({"surfaces": [{"id": "memory-main", "role": "canonical", "lifecycle": "active"}]}),
                encoding="utf-8",
            )
            (op / "config" / "agent-graph" / "contract.json").write_text(
                json.dumps({"pools": {"cloud": {}, "sandbox": {}}}),
                encoding="utf-8",
            )
            with (la / "com.worldview.memory-sidecar.plist").open("wb") as fh:
                plistlib.dump(
                    {
                        "Label": "com.worldview.memory-sidecar",
                        "KeepAlive": True,
                        "EnvironmentVariables": {"API_KEY": secret_plist},
                    },
                    fh,
                )
            (state / "system-scan.json").write_text(
                json.dumps(
                    {
                        "schema_version": "worldview/v0.1",
                        "entities": [
                            {
                                "id": "system-scan:channel:webhook-gw",
                                "native_id": "webhook-gw",
                                "label": "Webhook Gateway",
                                "kind": "channel",
                                "status": "active",
                                "provenance": "observed",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            batch = collect_system_scan(
                operator_root=op,
                state_dir=state,
                registered_workspaces={"alpha"},
                registered_servers={"local-host"},
                launch_agents_dir=la,
            )
            self.assertEqual(batch.coverage.status, "ok")
            self.assertEqual(batch.coverage.record_count, 6)
            dump = json.dumps([e.to_dict() for e in batch.entities])
            self.assertNotIn("never-leak-1234567890", dump)
            self.assertNotIn("plist-secret-9999999999", dump)
            self.assertIn("system-scan:channel:webhook-gw", dump)


if __name__ == "__main__":
    unittest.main()

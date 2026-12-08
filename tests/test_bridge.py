"""U5 & U6 tests: loopback bridge auth, read-only guards, SSE resync, and human/agent parity."""

from __future__ import annotations

import http.cookiejar
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from worldview.bridge import WorldviewBridge
from worldview.collector import WorldviewCollector
from worldview.launchd import build_atlas_plist, build_daily_scan_plist
from worldview.query import HttpWorldviewClient


def _seed_fixture_env(root: Path) -> tuple[Path, Path, Path, str]:
    op_root = root / "op"
    rt_root = root / "rt"
    state_dir = root / "state"
    (op_root / "config").mkdir(parents=True)
    (rt_root / "runs").mkdir(parents=True)

    sample_path = "/" + "Users/sample/alpha"
    secret_canary = "sk-" + "bridge-canary-0000000000"

    (op_root / "config" / "workspaces.json").write_text(
        json.dumps(
            {
                "workspaces": {
                    "alpha": {
                        "path": sample_path,
                        "project": "alpha",
                        "role": "Primary service",
                        "status": "active",
                        "team": "RED",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (op_root / "config" / "servers.json").write_text(
        json.dumps(
            {
                "servers": {
                    "local-mac": {
                        "status": "active",
                        "environment": "local",
                        "provider": "macos",
                        "workspaces": ["alpha"],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (op_root / "config" / "governance-gates.ts").write_text(
        'pi.on("tool_call", () => {});\n',
        encoding="utf-8",
    )
    (rt_root / "runs" / "index.jsonl").write_text(
        json.dumps(
            {
                "id": "run-fail-1",
                "kind": "model-invocation",
                "created_at": "2026-12-06T12:00:00Z",
                "workspace": "alpha",
                "role": "verifier",
                "provider": "openai-codex",
                "family": "codex",
                "status": "failed",
                "exit_code": 1,
                "observed_failure_category": "transport",
                "secret_canary": secret_canary,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    return op_root, rt_root, state_dir, secret_canary


class BridgeTests(unittest.TestCase):
    def test_auth_security_guards_and_browser_vs_agent_parity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            op_root, rt_root, state_dir, secret_canary = _seed_fixture_env(Path(td))
            collector = WorldviewCollector(
                operator_root=op_root,
                runtime_root=rt_root,
                state_dir=state_dir,
                poll_sidecar=False,
                include_factory_pods=False,
                include_hub_sessions=False,
                include_system_scan=False,
            )
            bridge = WorldviewBridge(collector, host="127.0.0.1", port=0, poll_interval_s=30.0)
            bridge.start_background()
            try:
                base = bridge.base_url
                self.assertTrue((state_dir / "bridge-session.json").exists())

                # 1. Unauthenticated API request rejected with 401
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(f"{base}/api/v1/summary", timeout=3)
                self.assertEqual(ctx.exception.code, 401)
                ctx.exception.close()

                # 2. Foreign Origin rejected with 403
                with self.assertRaises(HTTPError) as ctx:
                    req = Request(
                        f"{base}/api/v1/summary",
                        headers={"Origin": "https://evil.example", "Authorization": f"Bearer {bridge.token}"},
                    )
                    urlopen(req, timeout=3)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # 3. Mutations rejected with 405
                with self.assertRaises(HTTPError) as ctx:
                    req = Request(
                        f"{base}/api/v1/summary",
                        method="DELETE",
                        headers={"Authorization": f"Bearer {bridge.token}"},
                    )
                    urlopen(req, timeout=3)
                self.assertEqual(ctx.exception.code, 405)
                ctx.exception.close()

                # 4. Headless agent client via Bearer token
                agent = HttpWorldviewClient(base, bridge.token)
                agent_fail = agent.failed_runs()
                self.assertEqual(agent_fail["count"], 1)
                run_id = agent_fail["failed_runs"][0]["id"]
                agent_detail = agent.inspect(run_id)

                # 5. Browser cookie auth via POST /auth/session yields identical evidence
                jar = http.cookiejar.CookieJar()
                opener = build_opener(HTTPCookieProcessor(jar))
                login_req = Request(
                    f"{base}/auth/session",
                    data=json.dumps({"token": bridge.token}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(login_req, timeout=3) as resp:
                    self.assertEqual(resp.status, 200)

                with opener.open(f"{base}/api/v1/entity/{run_id}", timeout=3) as resp:
                    browser_detail = json.loads(resp.read().decode("utf-8"))

                self.assertEqual(browser_detail, agent_detail)
                self.assertNotIn(secret_canary, json.dumps(browser_detail))

                # 5b. Full System Scan prompt endpoint works with auth and emits no raw home path
                with opener.open(f"{base}/api/v1/scan-prompt", timeout=3) as resp:
                    scan_payload = json.loads(resp.read().decode("utf-8"))
                self.assertIn("Full System Scan", scan_payload["prompt"])
                self.assertNotIn(str(Path.home()), scan_payload["prompt"])

                # 5c. Search supports exact coordinates, multi-word, and deep metadata
                alpha_detail = agent.inspect("workspaces:workspace:alpha")
                ax = alpha_detail["item"]["datum"]["x"]
                ay = alpha_detail["item"]["datum"]["y"]
                coord_hits = agent.search(q=f"({ax}, {ay})")
                self.assertGreaterEqual(coord_hits["total_matches"], 1)
                self.assertEqual(coord_hits["items"][0]["id"], "workspaces:workspace:alpha")

                multi_hits = agent.search(q="failed verifier")
                self.assertEqual(multi_hits["total_matches"], 1)
                self.assertEqual(multi_hits["items"][0]["id"], run_id)

                # 5d. Launchd plist generators produce valid daily cron & atlas specs
                atlas_pl = build_atlas_plist(state_dir=state_dir, port=8840)
                scan_pl = build_daily_scan_plist(state_dir=state_dir, hour=6, minute=0)
                self.assertEqual(atlas_pl["Label"], "com.worldview.atlas")
                self.assertEqual(scan_pl["StartCalendarInterval"], {"Hour": 6, "Minute": 0})

                # 6. SSE resync on epoch mismatch
                sse_req = Request(
                    f"{base}/api/v1/events?epoch=ep-wrong&since=0",
                    headers={"Authorization": f"Bearer {bridge.token}"},
                )
                with urlopen(sse_req, timeout=3) as resp:
                    body = resp.read().decode("utf-8")
                self.assertIn("event: resync", body)
                self.assertIn("epoch_mismatch", body)
            finally:
                bridge.stop()

            # Clean shutdown removes bridge-session.json
            self.assertFalse((state_dir / "bridge-session.json").exists())


if __name__ == "__main__":
    unittest.main()

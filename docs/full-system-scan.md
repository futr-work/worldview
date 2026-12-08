# Full System Scan & Daemon Guide

Worldview combines automatic read-only adapters with a **Full System Scan** mechanism that lets either a local scanner or an external AI agent enrich the spatial atlas via a validated overlay file (`system-scan.json`).

---

## Two Ways to Run Full System Scan

### 1. Deterministic Local Scanner (`worldview scan`)

Run a fast, strictly read-only scan of allowlisted loopback services and active non-`main` git branches across registered workspaces:

```bash
python3 -m worldview scan --write-overlay
```

What `worldview/scanner.py` inspects:
- **Loopback TCP listeners** (`lsof -nP -iTCP -sTCP:LISTEN`) filtered strictly to three known local ports:
  - `8787` → `system-scan:ops_resource:wrangler-dev` (Wrangler or any local dev server on its default port)
  - `8840` → `system-scan:ops_resource:worldview-atlas`
  - `17890` → `system-scan:memory_surface:memory-sidecar-port`
- **Active git branches** in workspaces marked `status: "active"` in `$WORLDVIEW_OPERATOR_ROOT/config/workspaces.json`: reads `.git/HEAD` directly (never runs `git` mutations) and surfaces non-`main`/`master` branches as `system-scan:workflow:branch-<slug>` with `active_branch_of` conduits.

With `--write-overlay`, it writes atomically (mode `0600`) to:
- `$WORLDVIEW_STATE_DIR/system-scan.json`
- `$WORLDVIEW_STATE_DIR/daily/YYYY-MM-DD.json` (retaining the latest 30 daily snapshots)

A rescan only replaces the entries the scanner itself owns (loopback services, active-branch workflows and their conduits). Your custom Key, and every space, entity, conduit and gap an agent wrote into `system-scan.json`, are carried forward unchanged, so the viewer's Rescan button and the daily `daemon install` job never erase an agent-authored map.

In the browser UI, clicking **Full System Scan → Run Live Local Rescan** calls `GET /api/v1/snapshot?refresh=1`, which triggers `run_full_system_scan(..., write_overlay=True)` and refreshes the snapshot when not in `--demo` mode.

### 2. Agent-Driven Full System Scan (`worldview scan-prompt`)

For deeper cross-host, database, channel, and workflow mapping, print the governed prompt:

```bash
python3 -m worldview scan-prompt          # live coverage + sanitized ~ paths
python3 -m worldview scan-prompt --demo   # demo coverage + ~/factory-pods
```

Or open the **Full System Scan** modal in the web viewer (`GET /api/v1/scan-prompt`) and click **Copy Full System Scan Prompt**.

`build_full_system_scan_prompt()` (`worldview/scan_prompt.py`) collapses `Path.home()` and any `/Users/<user>` or `/home/<user>` prefix to `~` so raw host paths are never emitted in the prompt.

---

## `system-scan` Adapter & Overlay Contract

`worldview/adapters/system_scan.py` reads the following local sources (all optional, strictly read-only):

1. `$WORLDVIEW_OPERATOR_ROOT/config/ops-catalog.json` (`resources` → `ops_resource` entities and `supports_workspace` / `catalogs_server` conduits).
2. `$WORLDVIEW_OPERATOR_ROOT/config/memory-surfaces.json` (`surfaces` → `memory_surface` entities linked via `part_of_memory_plane` to `memory-sidecar:service:local-sidecar`).
3. `$WORLDVIEW_OPERATOR_ROOT/config/agent-graph/contract.json` (`pools` → `ops_resource` entities).
4. `~/Library/LaunchAgents/*.plist` matching allowlisted prefixes (`com.worldview.`, `work.futr.`, `com.factory-pods.`) → `daemon` entities reading **only** `Label`, `RunAtLoad`, `KeepAlive`, and `StartInterval` (never `EnvironmentVariables` or `ProgramArguments`).
5. `$WORLDVIEW_STATE_DIR/system-scan.json` overlay (if present).

### Overlay JSON Structure

Agent-authored overlays must match `schemas/worldview-v0.1.schema.json` constraints and pass `worldview/model.py` safety validation:

```json
{
  "schema_version": "worldview/v0.1",
  "scanned_at": "2026-12-07T00:00:00Z",
  "scanner": "agent-full-system-scan",
  "spaces": [
    {
      "id": "system-scan:domain:edge-infra",
      "adapter": "system-scan",
      "kind": "domain",
      "native_id": "edge-infra",
      "label": "Edge & Local Runtime",
      "status": "active",
      "provenance": "configured",
      "attrs": { "layer": "infra" },
      "evidence": [
        {
          "source": "system-scan",
          "locator": "config/ops-catalog.json#resources/edge-infra",
          "observed_at": "2026-12-07T00:00:00Z"
        }
      ]
    }
  ],
  "entities": [
    {
      "id": "system-scan:database:measurement-pod-db",
      "adapter": "system-scan",
      "kind": "database",
      "native_id": "measurement-pod-db",
      "label": "measurement-pod-db",
      "status": "active",
      "provenance": "configured",
      "attrs": { "engine": "cloudflare-d1" },
      "evidence": [
        {
          "source": "system-scan",
          "locator": "pods/measurement/wrangler.jsonc#d1_databases",
          "observed_at": "2026-12-07T00:00:00Z"
        }
      ]
    }
  ],
  "conduits": [
    {
      "id": "system-scan:persists_to:measurement->measurement-pod-db",
      "adapter": "system-scan",
      "relation": "persists_to",
      "lens": "memory",
      "source_id": "factory-mesh:pod:measurement",
      "target_id": "system-scan:database:measurement-pod-db",
      "provenance": "configured",
      "resolution": "resolved",
      "evidence": [
        {
          "source": "system-scan",
          "locator": "pods/measurement/wrangler.jsonc#d1_databases",
          "observed_at": "2026-12-07T00:00:00Z"
        }
      ]
    }
  ],
  "gaps": ["Explicitly list unreachable or omitted targets"]
}
```

### Mandatory Overlay Hygiene Rules

- **No raw host paths**: Use symbolic locators (`config/ops-catalog.json#resources/...`) rather than `/Users/...` or `/home/...`. Records containing raw host paths are rejected by `ValidationError`.
- **No secrets**: Never include API keys, tokens, passwords, IP addresses, or `EnvironmentVariables`.
- **Honest gaps**: List unreachable hosts or missing sources in `"gaps"` rather than guessing or coercing missing metrics to `0`.

After writing the overlay, verify it with:

```bash
python3 -m worldview query coverage
python3 -m worldview query summary
```

---

## Always-On macOS Daemon Management (`worldview daemon`)

On macOS, `worldview/launchd.py` manages two user `LaunchAgents`:
- `com.worldview.atlas`: runs `python3 -m worldview serve --port 8840 --poll-interval 5.0`
- `com.worldview.daily-scan`: runs `python3 -m worldview scan --write-overlay` daily (default `06:00`)

```bash
# Preview generated plists without modifying ~/Library/LaunchAgents
python3 -m worldview daemon install --dry-run

# Check current plist & launchctl status
python3 -m worldview daemon status

# Install / uninstall
python3 -m worldview daemon install --port 8840 --hour 6 --minute 0
python3 -m worldview daemon uninstall
```

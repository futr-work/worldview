"""Canonical Full System Scan & Onboarding Classification prompt for Worldview."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_HOME_PREFIX_RE = re.compile(r"^/(?:Users|home)/[^/]+")


def _sanitize_display_path(path: Path) -> str:
    raw = str(path)
    home = str(Path.home())
    if home and raw == home:
        return "~"
    if home and raw.startswith(home + "/"):
        return "~/" + raw[len(home) + 1 :]
    return _HOME_PREFIX_RE.sub("~", raw, count=1)


def build_full_system_scan_prompt(
    *,
    operator_root: Path,
    state_dir: Path,
    coverage: list[dict[str, Any]] | None = None,
    demo: bool = False,
) -> str:
    if demo:
        op_display = "~/factory-pods"
        state_display = "~/.local/state/worldview-demo"
    else:
        op_display = _sanitize_display_path(operator_root)
        state_display = _sanitize_display_path(state_dir)

    overlay_path = f"{state_display.rstrip('/')}/system-scan.json"
    cov_lines = []
    for c in coverage or []:
        cnt = "unavailable" if c.get("record_count") is None else str(c.get("record_count"))
        cov_lines.append(f"- {c.get('source')}: status={c.get('status')}, records={cnt}")
    cov_block = "\n".join(cov_lines) if cov_lines else "- (run `python3 -m worldview query coverage` to inspect current coverage)"

    return f"""# Worldview Onboarding & Full System Scan — Environment Classification & Keying

Perform a **strictly read-only** discovery and classification scan of **this user's operating environment** (any dev machine, homelab, cloud fleet, SaaS stack, or AI agent ecosystem), build a human-readable **Key / Legend** tailored to their stack, and write the validated Worldview overlay to:

`{overlay_path}`

## Hard Rules (Non-Negotiable)
1. **Read-only toward all source systems.** Never mutate repos, configs, databases, LaunchAgents, Cloudflare Workers, or credentials.
2. **Zero secrets or raw host paths.** Never include API keys, tokens, SSH keys, IP addresses, passwords, prompts, `EnvironmentVariables`, or raw home paths anywhere in labels, locators, legend entries, or attributes. Use symbolic locators (e.g. `config/ops-catalog.json#resources/memory-plane`).
3. **Preserve epistemic truth.** Mark every item `provenance`: `"observed"` | `"configured"` | `"derived"` | `"unknown"`. Distinguish `0` from `unavailable`. Never invent causal links from timestamp proximity.
4. **Preserve distinct identities.** Always use qualified IDs `<adapter>:<kind>:<native_id>` (e.g. `system-scan:ops_resource:memory-gateway`, `system-scan:database:measurement-pod-db`, `system-scan:workflow:factory-release`).

## Current Automatic Coverage
{cov_block}

## Canonical Visual Key & Classification Taxonomy
Classify every discovered component into the matching `kind` so Worldview renders it with the right 3D silhouette and color:

| 3D Shape (`shape`) | Default Color | Canonical `kind` values | What Belongs Here |
|---|---|---|---|
| `reactor_core` (hex crystal + orbital ring) | `#38bdf8` | `factory_pod` | Autonomous domain pods, Worker hubs, MCP pod services |
| `server_rack` (blade chassis / ringed beacon) | `#60a5fa` | `server` | Physical machines, VMs, cloud runners, VPS / fleet hosts |
| `gyroscope` (dual-ring gimbal + core) | `#f59e0b` | `governance_gate`, `memory_sidecar`, `memory_surface`, `hub_session` | Policy gates, memory sidecars/planes, control-plane hubs |
| `hex_deck` (beveled hex tile) | `#4ade80` | `workspace`, `domain` | Code repositories, project workspaces, logical domains |
| `diamond` (faceted alert crystal) | `#ef5350` | `run` | Execution receipts, verification runs, CI/batch jobs |
| `pylon` (cylindrical sensor pylon) | `#34d399` | `daemon`, `ops_resource`, `database`, `channel`, `workflow`, `session` | Local daemons, LaunchAgents, databases, messaging bots/gateways, cron workflows |

## Inventory Layers to Scan & Classify (Works for Any Stack)
Scan whatever exists in this user's environment (skip any optional Futr Work / Factory Pods paths if not present):
1. **Workspaces & Repos**: Local git repositories, monorepos, active branches/remotes, cross-repo dependencies, and optional `config/workspaces.json` if present (near `{op_display}` or the user's main code directory).
2. **Hosts, Containers & Cloud Infrastructure**: Local machine, Docker/Compose/OrbStack/Kubernetes workloads, SSH/Tailscale/VPS/cloud hosts, CI runners, and optional `config/servers.json` / `config/ops-catalog.json`.
3. **Workers, Microservices & Factory Pods**: Cloudflare Workers (`wrangler.toml`/`wrangler.jsonc`), serverless functions, background queues, cron jobs, and optional `~/factory-pods/pods/*/pod.toml` or `futr-work/factory-pods` manifests.
4. **Databases, Storage & Memory Planes**: Postgres/SQLite/Redis/D1/KV/R2/S3 stores, vector indexes, and AI memory sidecars/planes (schema/metadata only — never raw data or credentials).
5. **Daemons, Governance & Orchestration**: `~/Library/LaunchAgents/*.plist`, `systemd` units, local dev servers, MCP server configs, git/agent hooks, and orchestration hubs (labels & schedules only — skip env vars/secrets).
6. **External Channels & Entrypoints**: Public web domains, API gateways, Discord/Telegram/Slack/webhook bots, and scheduled workflows (names & transport kinds only — never tokens).

## Environment Keying Step (Populate `legend`)
In addition to `spaces`, `entities`, and `conduits`, author a concise `legend` array (3–8 entries) that classifies the user's actual environment in plain language so anyone opening Worldview's **Key (`K`)** immediately understands what every part of their system does:
- Group related components by domain purpose (e.g., `"Futr Work Factory Pods"`, `"Edge & Local Runtimes"`, `"Local AI & Memory Services"`).
- Bind each legend entry to one of the 6 allowed `shape` values (`reactor_core`, `server_rack`, `gyroscope`, `hex_deck`, `diamond`, `pylon`), a `#RRGGBB` `color`, matching `kinds`, and 2–5 symbolic `examples` (never secrets or host paths).

## Output Schema (`{overlay_path}`, mode `0600`)
Write a single JSON object matching `schemas/worldview-v0.1.schema.json` overlay format:
```json
{{
  "schema_version": "worldview/v0.1",
  "scanned_at": "YYYY-MM-DDTHH:MM:SSZ",
  "scanner": "agent-full-system-scan",
  "legend": [
    {{
      "id": "local-ai-services",
      "label": "Local AI & Memory Services",
      "shape": "pylon",
      "color": "#34d399",
      "description": "Background memory sidecars, webhook gateways, and local operator daemons",
      "kinds": ["daemon", "ops_resource"],
      "examples": ["Memory Sidecar", "Worldview Atlas"]
    }}
  ],
  "spaces": [
    {{
      "id": "system-scan:domain:<native_id>",
      "adapter": "system-scan",
      "kind": "domain",
      "native_id": "<native_id>",
      "label": "<Short human label>",
      "status": "active",
      "provenance": "observed",
      "attrs": {{"layer": "infra|memory|pods|channel|workflow"}},
      "evidence": [{{"source": "system-scan", "locator": "<symbolic-locator>", "observed_at": "YYYY-MM-DDTHH:MM:SSZ"}}]
    }}
  ],
  "entities": [
    {{
      "id": "system-scan:<kind>:<native_id>",
      "adapter": "system-scan",
      "kind": "ops_resource|memory_surface|daemon|database|channel|workflow",
      "native_id": "<native_id>",
      "label": "<Short label>",
      "status": "active|configured|degraded|unavailable|unknown",
      "provenance": "observed|configured|derived|unknown",
      "attrs": {{}},
      "evidence": [{{"source": "system-scan", "locator": "<symbolic-locator>", "observed_at": "YYYY-MM-DDTHH:MM:SSZ"}}]
    }}
  ],
  "conduits": [
    {{
      "id": "system-scan:<rel>:<src>-><dst>",
      "adapter": "system-scan",
      "relation": "depends_on|persists_to|routes_to|monitors|governed_by|belongs_to",
      "lens": "containment|dependency|execution|governance|memory",
      "source_id": "<qualified_id>",
      "target_id": "<qualified_id>",
      "provenance": "observed|configured|derived",
      "resolution": "resolved|unresolved|unknown",
      "evidence": [{{"source": "system-scan", "locator": "<symbolic-locator>", "observed_at": "YYYY-MM-DDTHH:MM:SSZ"}}]
    }}
  ],
  "gaps": ["Explicitly list any systems or hosts that were unreachable or omitted"]
}}
```

## Verification & Live Refresh Step
After writing `{overlay_path}`, verify zero validation errors, inspect the generated Key/Legend, and refresh the live atlas (or click **Run Live Local Rescan** in the UI):
```bash
python3 -m worldview query coverage
python3 -m worldview query summary
python3 -m worldview query legend
```
"""

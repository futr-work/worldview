<div align="center">

<img src="docs/assets/worldview-hero-banner.svg" alt="Worldview — Spatial Operational Atlas for AI Agent Fleets and Factory Pods" width="100%">

<br/>

**Read-only 3D & 2D spatial operational atlas for _any_ developer environment, homelab, server fleet, or AI agent ecosystem**—with first-class support for [Futr Work Factory Pods](https://github.com/futr-work/factory-pods).

<sub>Map your repos, local daemons, Docker/VPS/cloud hosts, databases, MCP servers, bots, and agent runs into one living 3D blueprint—with zero external Python dependencies.</sub>

<p>
  <a href="https://github.com/futr-work/worldview/releases/tag/v0.1.0"><img src="https://img.shields.io/badge/release-v0.1.0-38bdf8?style=flat-square&logo=github" alt="Release v0.1.0"></a>
  <a href="https://github.com/futr-work/worldview/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/futr-work/worldview/ci.yml?style=flat-square&label=CI" alt="CI Status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-4ade80?style=flat-square" alt="MIT License"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-60a5fa?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/dependencies-0-f59e0b?style=flat-square" alt="Zero Dependencies"></a>
  <a href="https://futr.work"><img src="https://img.shields.io/badge/by-futr.work-111827?style=flat-square" alt="Built by futr.work"></a>
</p>

<p>
  <a href="#60-second-quickstart">Quickstart</a> ·
  <a href="#map-your-own-system-any-stack">Map Your System</a> ·
  <a href="#three-spatial-views">Views</a> ·
  <a href="#visual-key--3d-shape-taxonomy">Visual Key</a> ·
  <a href="#factory-pods-integration--demo">Factory Pods</a> ·
  <a href="#headless-cli--http-api-parity">CLI &amp; API</a> ·
  <a href="#architecture">Architecture</a>
</p>

<br/>

<img src="docs/assets/worldview-demo-floor.png" alt="Worldview 3D Data Center Floor showing architectural sector bays, Factory Pod reactor cores, server racks, governance gyroscopes, and curved overhead conduits" width="100%">

<sub><strong>3D Data Center Floor</strong> (<code>python3 -m worldview serve --demo</code>) — grounded architectural bays, semantic 3D geometry per entity class, curved overhead conduits, and real-time Failed Runs inspector.</sub>

</div>

---

## Why Worldview

Whether you run a **local dev setup, homelab, multi-VPS fleet, SaaS architecture, or multi-agent AI stack**, modern systems scatter across git repos, background daemons, containers, cloud workers, databases, MCP servers, and CI runs. Worldview projects **your entire operating environment** into one **read-only, evidence-backed spatial atlas**—with zero external Python dependencies and full parity across browser 3D/2D, HTTP API, and headless CLI.

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Map Any Stack (via Scan Overlay + Native Adapters)</h3>
      Start offline in 0.1s with <code>--demo</code>, point native adapters at <a href="https://github.com/futr-work/factory-pods">Factory Pods</a> or local workspace/server JSON manifests, or feed <code>worldview scan-prompt</code> to your coding agent (Claude Code, Codex, Cursor, Gemini) to author a validated <code>system-scan.json</code> overlay for any Docker, VPS, homelab, or repo setup.
    </td>
    <td width="50%" valign="top">
      <h3>Three Seamless Views (<code>V</code>)</h3>
      Switch instantly between <strong>3D Data Center Floor</strong> (grounded bays + arched overhead conduits), <strong>3D Cosmos</strong> (6-DOF free-fly constellation), and <strong>2D Schematic</strong>. Toggle <code>Links: All | Focus | Off</code> (<code>L</code>) for zero visual clutter.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Semantic 3D Geometry + Key (<code>K</code>)</h3>
      No uniform boxes. Services/pods render as orbiting reactor cores, hosts as blade racks/beacons, control &amp; memory planes as spinning gyroscopes, repos as beveled hex decks, and failed runs as crimson alert diamonds. Click any row in the <strong>Key</strong> to isolate it.
    </td>
    <td width="50%" valign="top">
      <h3>Zero Dependencies &amp; Read-Only Source Boundary</h3>
      Pure Python 3.11+ stdlib + native HiDPI Canvas 2D—boots in &lt;1 second offline. Never mutates source repos, configs, or SQLite DBs (<code>?mode=ro</code>), distinguishes <code>0</code> from <code>unavailable</code>, and rejects secrets, credentialed URLs, raw IPs, and host paths at the contract boundary.
    </td>
  </tr>
</table>

---

## 60-Second Quickstart

Requires **Python 3.11+** (stock macOS `/usr/bin/python3` is 3.9; on macOS run `brew install python@3.12` and invoke `python3.12 -m worldview ...`).

```bash
git clone https://github.com/futr-work/worldview.git
cd worldview
python3 -m worldview serve --demo
```

1. Open `http://127.0.0.1:8840` in your browser (supports `?mode=floor`, `?mode=cosmos`, `?mode=2d`, and `?links=all|focus|off`).
2. Paste the per-launch session token printed in your terminal into the unlock prompt. (When `serve` runs without a terminal, for example under `worldview daemon install`, the token is not printed; read it from `~/.local/state/worldview/bridge-session.json`, mode `0600`.)
3. Press **`V`** to switch views, **`K`** to open the interactive Key & Legend, **`L`** to toggle connection lines, and **`Esc`** (or click empty space) to deselect.

Or query the exact same projection headlessly from any terminal or AI agent:

```bash
python3 -m worldview query --demo summary
python3 -m worldview query --demo failed-runs
python3 -m worldview query --demo legend
python3 -m worldview query --demo inspect factory-mesh:pod:measurement
python3 -m worldview query --demo neighborhood factory-mesh:pod:measurement --depth 2
```

Optional editable CLI install (`worldview` command):

```bash
python3 -m pip install -e .
worldview --help
```

---

## Three Spatial Views

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/worldview-demo-3d.png" alt="Worldview 3D Cosmos volumetric free-fly view" width="100%">
      <br/>
      <strong>3D Cosmos Universe</strong> (<code>?mode=cosmos</code> / <code>?mode=3d</code>)<br/>
      <sub>6-DOF free-fly space with starfield parallax, tilted orbital Factory Pods ring, and curved Bézier conduits.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <img src="docs/assets/worldview-demo-key.png" alt="Worldview interactive Key and Legend overlay with custom environment key and SVG shape icons" width="100%">
      <br/>
      <strong>Interactive Key &amp; Legend</strong> (press <code>K</code>)<br/>
      <sub>Custom LLM-authored Environment Key + canonical 3D shape icons, live counts, and click-to-isolate filtering.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>Preview 2D Blueprint Schematic View (<code>?mode=2d</code>)</strong></summary>
<br/>
<p align="center">
  <img src="docs/assets/worldview-demo-2d.png" alt="Worldview 2D blueprint schematic showing all 8 sector panels, conduits, and dual-band timeline" width="100%">
</p>
</details>

---

## Visual Key & 3D Shape Taxonomy

Every entity class maps deterministically to a distinct 3D silhouette and color—and you can press **`K`** inside the viewer to open the interactive Key and click any row to isolate those nodes:

| Silhouette (`shape`) | Color | Canonical `kind` | Represents |
|---|---|---|---|
| **Reactor Core** (`reactor_core`) | `#38bdf8` | `factory_pod` | Autonomous Worker / MCP domain pods (double counter-rotating ring = `factory-hub`) |
| **Blade Rack / Beacon** (`server_rack`) | `#60a5fa` | `server` | Multi-blade server chassis (`Floor`) or ringed octahedral anchor beacon (`Cosmos`) |
| **Dual-Ring Gyroscope** (`gyroscope`) | `#f59e0b` | `governance_gate`, `memory_sidecar`, `memory_surface`, `hub_session` | Governance hooks, memory sidecars/planes, and hub control sessions |
| **Beveled Hex Deck** (`hex_deck`) | `#4ade80` | `workspace`, `domain` | Codebases & repos (green = active · slate = legacy · dashed coral = orphan) |
| **Alert Diamond** (`diamond`) | `#ef5350` | `run` | Execution & verification receipts (green = ok · pulsing crimson + warning spire = failed/blocked) |
| **Sensor Pylon** (`pylon`) | `#34d399` | `daemon`, `ops_resource`, `database`, `channel`, `workflow`, `session` | Local daemons, LaunchAgents, databases, webhook gateways, and cron workflows |

---

## Map Your Own System (Any Stack)

You don't need Factory Pods to map your environment. On a clean machine without local Factory Pods or operator manifests, Worldview starts empty until you either run `--demo` or populate `~/.local/state/worldview/system-scan.json`. To map **any** stack (repos, Docker containers, systemd/LaunchAgents, VPS/cloud hosts, databases, queues, bots, MCP servers, CI workflows), Worldview ships with a **stack-agnostic Onboarding & Full System Scan Prompt** for your coding agent:

```bash
# 1. Start Worldview locally
python3 -m worldview serve

# 2. Generate the governed onboarding & classification prompt (home paths collapsed to ~)
python3 -m worldview scan-prompt
```

Paste that prompt into **Claude Code, Codex, Cursor, Windsurf, Gemini, or any local agent** (or click **Full System Scan** inside the viewer to copy it). Your agent writes a validated, zero-secret JSON overlay to `~/.local/state/worldview/system-scan.json` (containing `legend`, `spaces`, `entities`, and `conduits`), and every field is checked at the `worldview/model.py` contract boundary before rendering. Worldview immediately displays your custom architecture and **Environment Key (`K`)**—and preserves your custom key across future `worldview scan --write-overlay` rescans.

See [Full System Scan Guide](docs/full-system-scan.md) for the overlay schema and optional background scheduling (`worldview daemon` installs user-level macOS `launchd` plists; on Linux, run `python3 -m worldview serve` as a `systemd` user unit).

---

## Factory Pods Integration & `--demo`

Worldview also serves as the native visual frontend for [futr-work/factory-pods](https://github.com/futr-work/factory-pods). Running `python3 -m worldview serve --demo` projects an offline, schema-valid showcase of all **6 open-source reference pods** bound to `factory-hub`:

| Pod | `pod_name` | Role | MCP Tools | Storage & Automation |
|---|---|---|---|---|
| [`starter`](https://github.com/futr-work/factory-pods/tree/main/pods/starter) | `worker-pod-template` | `worker` | `submit_task`, `task_status`, `approve`, `cancel`, `get_receipt` (5) | `worker-pod-db`, cron `*/5 * * * *` |
| [`model-governor`](https://github.com/futr-work/factory-pods/tree/main/pods/model-governor) | `model-governor-pod` | `governor` | HTTP API | `model-governor-pod-db`, model radar, 429 failover, usage telemetry |
| [`sentinel-radar`](https://github.com/futr-work/factory-pods/tree/main/pods/sentinel-radar) | `sentinel-radar-pod` | `sentinel` | HTTP API | `sentinel-radar-pod-db`, anomaly, AI-crawler & security probes |
| [`authority-seo`](https://github.com/futr-work/factory-pods/tree/main/pods/authority-seo) | `authority-seo-pod` | `seo-governance` | `audit_site`, `generate_ai_robots_txt`, `generate_schema_jsonld`, `optimize_metadata`, `generate_sample_fixpack`, `submit_indexnow`, `search_google_serp` (7) | `authority-seo-pod-db`, crons `*/5 * * * *`, `0 */4 * * *` |
| [`measurement`](https://github.com/futr-work/factory-pods/tree/main/pods/measurement) | `measurement-pod` | `measurement` | `ms_register_resource`, `ms_define_metric`, `ms_record_observations`, `ms_query_series`, `ms_check_coverage`, `ms_annotate_work`, `search`, `execute` + 5 core (13) | `measurement-pod-db`, Code Mode (`CODE_LOADER`), Worldview projection cursor |
| [`accounts`](https://github.com/futr-work/factory-pods/tree/main/pods/accounts) | `accounts-pod` | `accounts` | `acc_who_owns`, `acc_query_matrix`, `acc_overlaps_and_gaps`, `acc_upsert_binding`, `acc_switch_vault`, `acc_ingest_discovery`, `acc_oauth_start`, `acc_oauth_status`, `search`, `execute` + 5 core (15) | `accounts-pod-db`, Code Mode (`CODE_LOADER`), zero-secret ownership graph |

See [Factory Pods Integration](docs/factory-pods-integration.md) for pointing Worldview at your local `factory-pods` checkout. A `factory-hub` checkout is optional and not yet published; without it the hub node simply stays out of live mode.

---

## Architecture

```mermaid
flowchart LR
  S["Local Sources<br/>Workspaces · Servers · Factory Pods<br/>Runs · Sidecar · Gates · Scan Overlay"]
  A["Read-Only Adapters<br/>Zero mutations · Zero secrets<br/>Explicit provenance & unknowns"]
  P["ProjectionStore<br/>worldview/v0.1 · Persistent Datum<br/>Revision Ring · Legend Validator"]
  B["Loopback HTTP + SSE Bridge<br/>127.0.0.1 · Per-Launch Token<br/>HttpOnly Cookie · 405 on writes"]
  V["Browser Spatial Atlas<br/>3D Floor · 3D Cosmos · 2D<br/>Interactive Key (K) · Timeline"]
  C["Headless Agent CLI & HTTP API<br/>worldview query · /api/v1/*"]

  S --> A --> P --> B
  B --> V
  B --> C
  P --> C
```

---

## Headless CLI & HTTP API Parity

Every view in the browser uses the exact same projection available over the CLI and authenticated loopback HTTP API (`http://127.0.0.1:8840`):

| Operation | One-Shot / `--demo` CLI | Live Bridge CLI (`--live`) | Loopback HTTP API (`Bearer <token>`) |
|---|---|---|---|
| Summary & counts | `worldview query [--demo] summary` | `worldview query --live summary` | `GET /api/v1/summary` |
| Source coverage | `worldview query [--demo] coverage` | `worldview query --live coverage` | `GET /api/v1/coverage` |
| Key & Legend | `worldview query [--demo] legend` | `worldview query --live legend` | `GET /api/v1/legend` |
| Failed & blocked runs | `worldview query [--demo] failed-runs` | `worldview query --live failed-runs` | `GET /api/v1/failed-runs` |
| Dual-band timeline | `worldview query [--demo] timeline` | `worldview query --live timeline` | `GET /api/v1/timeline` |
| Search landmarks | `worldview query [--demo] search --q ...` | `worldview query --live search --q ...` | `GET /api/v1/search?q=...` |
| Inspect item | `worldview query [--demo] inspect <id>` | `worldview query --live inspect <id>` | `GET /api/v1/entity/<id>` |
| Graph neighborhood | `worldview query [--demo] neighborhood <id> --depth 2` | `worldview query --live neighborhood <id> --depth 2` | `GET /api/v1/neighborhood/<id>?depth=2&lens=all` |
| Onboarding prompt | `worldview scan-prompt [--demo]` | — | `GET /api/v1/scan-prompt` |
| Snapshot & SSE stream | — | `HttpWorldviewClient.snapshot()` | `GET /api/v1/snapshot`, `GET /api/v1/events` |

<details>
<summary><strong>Keyboard &amp; Mouse Controls Reference</strong></summary>
<br/>

| Context | Input | Action |
|---|---|---|
| **3D Floor / Cosmos** | `Left-drag` | Look around freely (yaw / pitch) |
| **3D Floor / Cosmos** | `Right-drag` / `Middle-drag` / `Shift+drag` | Strafe laterally and vertically |
| **3D Floor / Cosmos** | `W` `A` `S` `D` (or Arrow keys) | Fly forward / strafe left / back / strafe right along gaze |
| **3D Floor / Cosmos** | `Space` / `C` · `Shift` | Ascend / descend · Boost flight speed |
| **3D Floor / Cosmos** | `Q` / `E` · `R` / `T` · `Scroll` | Yaw · Pitch · Forward/backward thrust |
| **2D Schematic** | `Drag` · `Scroll` / `+` / `-` | Pan · Zoom across the 8 sector bays |
| **Views &amp; Links** | `V` · `L` · `K` | Cycle `2D / Floor / Cosmos` · Cycle `Links: All / Focus / Off` · Toggle `Key & Legend` |
| **Navigation** | `/` · `Tab` · `F` / `0` · `Esc` | Search (text or `(x, y)` coords) · Cycle failed runs · Reset camera · Deselect / close overlays |

</details>

---

## Read-Only & Security Guarantees

- **Read-only source boundary**: Never modifies source repositories, configs, SQLite databases (opened `?mode=ro`), or Factory Pods. `PUT`, `PATCH`, `DELETE`, and non-auth `POST` return `405 read_only_api`. Worldview only writes its own `0600` state files under `~/.local/state/worldview/` (and user-level macOS `launchd` plists only if you explicitly run `worldview daemon install`).
- **Contract-boundary sanitization**: `worldview/model.py` rejects secret tokens (OpenAI/Anthropic, Stripe, Slack, Google, GitHub, AWS, JWT, PEM, `Bearer`/`Basic`, inline `password=`/`token=`), Slack/Discord webhook URLs, Twilio and Telegram bot tokens, credentialed database/HTTP URIs, non-loopback raw IPv4 (dotted-quad, including zero-padded octets) and IPv6 addresses, Tailscale `*.ts.net` hostnames, `file://` URIs, Unix/Windows host paths, and sensitive dotpaths (`~/.ssh/`, `~/.aws/`) across all adapters and LLM-written `system-scan.json` overlays.
- **Loopback + session auth**: Binds strictly to `127.0.0.1` / `localhost`, validates `Host` and `Origin`, exchanges the per-launch token for an `HttpOnly; SameSite=Strict` cookie via `POST /auth/session`, and never puts tokens in URLs, access logs, or daemon log files (the token is printed only to an interactive terminal; otherwise it lives in the `0600` `bridge-session.json`).
- **Explicit epistemic truth**: Every item carries `provenance` (`observed`, `derived`, `configured`, `unknown`) and `evidence` handles with locators and SHA-256 digests. Missing metrics stay `unavailable` (`null`), never coerced to `0`.
- **Automated public-hygiene gate**: CI runs `gitleaks` and `scripts/check_public_hygiene.py --check-git` (with optional private terms injected via CI secrets) on every push and PR.

---

## Documentation & Ecosystem

- [Architecture & Projection Model](docs/architecture.md) — `worldview/v0.1` schema, adapters, deterministic layout, `ProjectionStore`, and bridge security
- [Factory Pods Integration](docs/factory-pods-integration.md) — connecting local `factory-pods` and `factory-hub` checkouts
- [Full System Scan & Onboarding](docs/full-system-scan.md) — `system-scan.json` overlay schema, custom `legend`, and `launchd` cron automation
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security Policy](SECURITY.md) · [Code of Conduct](CODE_OF_CONDUCT.md)
- [futr-work/factory-pods](https://github.com/futr-work/factory-pods) — open-source Cloudflare Workers edge pods and `@futr-work/pod-kernel`

---

<div align="center">
  <sub>MIT Licensed · Built by <a href="https://futr.work">Futr Work</a></sub>
</div>

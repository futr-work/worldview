# Worldview Architecture

Worldview is a read-only spatial operational atlas built on Python 3.11+ (zero external runtime dependencies) and a plain Canvas 2D/3D web viewer (`viewer/`). It projects heterogeneous local operational sources into a single immutable, schema-validated envelope (`worldview/v0.1`).

---

## System Overview

```text
  Read-Only Adapters                         Projection Engine                    Consumers
  ──────────────────                         ─────────────────                    ─────────
  workspaces-registry ──┐
  servers-registry    ──┤
  runs-index          ──┼─► WorldviewCollector ─► LayoutAllocator ─► ProjectionStore
  governance-gates    ──┤     (or demo.py)        (8 sectors,        (immutable revs,
  memory-sidecar      ──┤                         0600 manifest)     bounded deltas)
  factory-pods        ──┤                                                  │
  hub-sessions        ──┤                                  ┌───────────────┴───────────────┐
  system-scan         ──┘                                  ▼                               ▼
                                                   WorldviewBridge                 worldview query
                                                 (127.0.0.1 HTTP/SSE             (headless CLI &
                                                  + Bearer/Cookie auth)           HttpWorldviewClient)
                                                           │
                                                           ▼
                                                  viewer/ (2D + 6-DOF 3D)
```

---

## Projection Data Model (`schemas/worldview-v0.1.schema.json`)

Every snapshot adheres to `schema_version = "worldview/v0.1"` and is validated by `worldview/model.py` (`validate_snapshot_dict`) before storage or emission.

### Core Primitives

- **Qualified IDs (`<adapter>:<kind>:<native_id>`)**: Preserves source identity across adapters without collision (e.g., `factory-mesh:pod:measurement`, `workspaces:workspace:factory-pods`, `runs:run:demo-run-ok-1`).
- **Space**: Bounded environment or container (`workspace`, `server`, `domain`) with `status`, `provenance`, `datum`, `attrs`, and `evidence`.
- **Entity**: Operational unit inside or across spaces (`factory_pod`, `run`, `session`, `hub_session`, `governance_gate`, `memory_sidecar`, `ops_resource`, `memory_surface`, `daemon`, `database`, `channel`, `workflow`).
- **Conduit**: Directed relationship between two qualified IDs across 5 lenses:
  - `containment` (e.g., `defined_in_workspace`, `tracks_workspace`, `scheduled_on`)
  - `dependency` (e.g., `binds_service`, `built_on_kernel`, `serves_workspace`, `listens_on`)
  - `execution` (e.g., `executed_in`, `child_of`, `triggers`, `active_branch_of`)
  - `governance` (e.g., `admits_repository`, `governed_by`)
  - `memory` (e.g., `persists_to`, `part_of_memory_plane`, `references_memory`)
- **Pulse**: Timeline event separated strictly into two bands:
  - `receipt`: Historical execution events from append-only logs (`runs/index.jsonl`).
  - `sample`: Periodic observations (memory sidecar `/health`, hub sessions).
- **SourceCoverage**: Per-source health, `record_count` (`int | null`, distinguishing `0` from `unavailable`), `error_count`, `oldest_retained_at`, `watermark`, `unavailable_metrics`, and `gaps`.
- **Conflict & Tombstone**: Explicit reporting when sources disagree or when previously observed entities are withdrawn from a source snapshot.

### Export Safety Enforcement (`worldview/model.py`)

`assert_safe_text` and `sanitize_attrs` enforce strict boundaries at dataclass construction time:
- Rejects control characters (`\x00`, `\n`, `\r`) and oversized strings (`MAX_STR_LEN = 256`, `MAX_ID_LEN = 200`, `MAX_LABEL_LEN = 128`).
- Rejects raw host paths (`/Users/`, `/home/`, `/etc/`, `/var/`, `/private/`, `/Volumes/`, `/opt/`, `/root/`).
- Rejects credential patterns (`sk-`, `sk_`, `gh[pousr]_`, `AKIA`, JWT `eyJ...`, PEM private keys, Slack/Discord webhooks, Twilio and Telegram bot tokens, and `bearer|token|password|secret_key|api_key = ...`), non-loopback dotted-quad IPv4 and IPv6 addresses, Tailscale `*.ts.net` hostnames, and `file://` URIs or host paths. Pattern matching is a backstop, not a guarantee: integer or hex IP encodings and free-form secrets without a known prefix are not detected.

---

## Canonical Adapters

All live adapters reside in `worldview/adapters/` and are coordinated by `WorldviewCollector` (`worldview/collector.py`):

| Adapter (`adapter`) | Source (`coverage.source`) | Primary Input | Sector |
|---|---|---|---|
| `workspaces` | `workspaces-registry` | `$WORLDVIEW_OPERATOR_ROOT/config/workspaces.json` | `workspaces_active`, `workspaces_other` |
| `servers` | `servers-registry` | `$WORLDVIEW_OPERATOR_ROOT/config/servers.json` | `fleet` |
| `runs` | `runs-index` | `$WORLDVIEW_RUNTIME_ROOT/runs/index.jsonl` (incremental offset/generation reader) | `runs`, `control`, `unregistered` |
| `governance` | `governance-gates` | `$WORLDVIEW_GATES_PATH` or `config/governance-gates.ts` | `control` |
| `memory-sidecar` | `memory-sidecar` | Loopback `$WORLDVIEW_SIDECAR_URL` (`http://127.0.0.1:17890/health`) | `control` |
| `factory-mesh` | `factory-pods` | `$WORLDVIEW_FACTORY_PODS_ROOT/pods/*/pod.toml` + `wrangler.jsonc` + optional `factory-hub/factory-policy.json` | `factory_pods` |
| `hub-sessions` | `hub-sessions` | `$WORLDVIEW_RUNTIME_ROOT/hub/projects.sqlite` (`?mode=ro` SQLite URI) | `control` |
| `system-scan` | `system-scan` | `config/ops-catalog.json`, `config/memory-surfaces.json`, `config/agent-graph/contract.json`, allowlisted `LaunchAgents/*.plist`, and `$WORLDVIEW_STATE_DIR/system-scan.json` | `ops_memory` |

When `--demo` is passed (`WorldviewCollector(..., demo=True)`), `worldview/demo.py` (`collect_demo_batches`) replaces live host/network/file polling with a deterministic offline dataset covering all 8 sources, all 8 sectors, all 5 conduit lenses, and the 6 reference Factory Pods.

---

## Deterministic Spatial Layout (`worldview/layout.py`)

`LayoutAllocator` assigns every Space and Entity a deterministic 2D coordinate (`Datum`) inside 8 fixed sector boxes (`SECTORS`, `layout_version = "v0.1-grid-2d"`):

1. `control` — Governance & Memory Control (`(60, 70)`, `700x340`)
2. `fleet` — Fleet & Server Hosts (`(820, 70)`, `1520x340`)
3. `workspaces_active` — Active Workspaces (`(60, 470)`, `1620x680`)
4. `workspaces_other` — Planned / Legacy / Deprecated (`(1740, 470)`, `600x680`)
5. `unregistered` — Unregistered / Orphan Workspaces (`(60, 1210)`, `700x360`)
6. `runs` — Execution Receipts (Runs) (`(820, 1210)`, `1520x360`)
7. `factory_pods` — Factory Floor & Pods Mesh (`(2400, 70)`, `620x1500`)
8. `ops_memory` — Ops Catalog, Memory Planes & Local Daemons (`(60, 1630)`, `2960x420`)

Slot assignment hashes `f"{layout_version}:{sector_name}:{qid}"` with SHA-256 and resolves collisions deterministically. Allocations persist atomically to `$WORLDVIEW_STATE_DIR/layout-manifest.json` (`0600`) so landmarks keep stable coordinates across restarts and revisions.

In `viewer/scene.js`, 3D coordinates are derived deterministically from each node's qualified ID around 8 volumetric cluster centers (`CLUSTER_3D`) in open `(X, Y, Z)` space with a true 6-DOF drone camera (yaw/pitch look, gaze-aligned `WASD` flight, `Space`/`C` vertical thrust, and scroll thrust).

---

## Immutable Revision Store & Bridge (`worldview/history.py`, `worldview/bridge.py`)

- **`ProjectionStore`**: Thread-safe single-reducer store holding a bounded ring of up to `max_revisions` (default `64`) immutable snapshots and ordered deltas, plus a bounded ring of `max_pulses` (default `400` receipt pulses, `120` sample pulses). Each server process creates a fresh `epoch` (`ep-<hex>`).
- **`WorldviewBridge`**:
  - Binds exclusively to `127.0.0.1` or `localhost` (default port `8840`).
  - Writes `$WORLDVIEW_STATE_DIR/bridge-session.json` (`0600`) on startup and removes it on clean shutdown.
  - Enforces `Host` and `Origin` checks, strict CSP headers, and Bearer token or `HttpOnly; SameSite=Strict` cookie auth (`POST /auth/session`) for all `/api/v1/*` routes.
  - Serves `GET /api/v1/events` (SSE delta stream with `resync` event if the client's `epoch` or `since` revision falls outside the retained ring) and REST endpoints (`/api/v1/snapshot`, `/api/v1/summary`, `/api/v1/coverage`, `/api/v1/failed-runs`, `/api/v1/timeline`, `/api/v1/search`, `/api/v1/entity/<id>`, `/api/v1/neighborhood/<id>`, `/api/v1/scan-prompt`).
  - Note: `?refresh=1` on `GET /api/v1/snapshot` triggers a local rescan only when `collector.demo` is `False` and `collector.include_system_scan` is `True`; in `--demo` mode it only re-collects the deterministic demo dataset.

---

## Default Directories & Environment Overrides

| Purpose | Environment Variable | Default Path |
|---|---|---|
| Operator config root | `WORLDVIEW_OPERATOR_ROOT` | `~/.config/worldview` |
| Runtime receipts & hub DB | `WORLDVIEW_RUNTIME_ROOT` | `~/.local/share/worldview` |
| Worldview-owned state | `WORLDVIEW_STATE_DIR` | `~/.local/state/worldview` (`worldview-demo` in `--demo`) |
| Factory Pods checkout | `WORLDVIEW_FACTORY_PODS_ROOT` | `~/factory-pods` |
| Factory Hub checkout (optional, not yet public) | `WORLDVIEW_FACTORY_HUB_ROOT` | `~/factory-hub` |
| Governance hooks file | `WORLDVIEW_GATES_PATH` | `$WORLDVIEW_OPERATOR_ROOT/config/governance-gates.ts` |
| Memory sidecar health URL | `WORLDVIEW_SIDECAR_URL` | `http://127.0.0.1:17890/health` |

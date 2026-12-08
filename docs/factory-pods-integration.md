# Factory Pods Integration

Worldview serves as a spatial operational atlas for [futr-work/factory-pods](https://github.com/futr-work/factory-pods), projecting each pod's manifest, Wrangler bindings, Cloudflare D1 databases, cron triggers, Code Mode loaders, and Factory Hub admissions into the `factory_pods` sector.

---

## Zero-Config `--demo` vs. Live Checkout Scanning

### 1. Zero-Config `--demo` Mode

Running `python3 -m worldview serve --demo` or `python3 -m worldview query --demo ...` uses `worldview/demo.py` to project all **6 open-source Factory Pods reference templates** plus the central `factory-hub` node without requiring any local clone or Wrangler config.

In `--demo` mode, each pod's qualified ID uses its template directory slug (`factory-mesh:pod:<slug>`) and stores `[pod].name` in `attrs.pod_name`:

| Qualified ID | `attrs.pod_name` | `role` | MCP Tools (`attrs.mcp_tools`) | D1 / Crons / Code Mode |
|---|---|---|---|---|
| `factory-mesh:pod:starter` | `worker-pod-template` | `worker` | 5 core tools (`submit_task`, `task_status`, `approve`, `cancel`, `get_receipt`) | `worker-pod-db`, `*/5 * * * *` |
| `factory-mesh:pod:model-governor` | `model-governor-pod` | `governor` | `[]` (HTTP API) | `model-governor-pod-db`, `*/5 * * * *` |
| `factory-mesh:pod:sentinel-radar` | `sentinel-radar-pod` | `sentinel` | `[]` (HTTP API) | `sentinel-radar-pod-db`, `*/5 * * * *` |
| `factory-mesh:pod:authority-seo` | `authority-seo-pod` | `seo-governance` | 7 SEO governance tools (`audit_site`, `generate_ai_robots_txt`, `generate_schema_jsonld`, `optimize_metadata`, `generate_sample_fixpack`, `submit_indexnow`, `search_google_serp`) | `authority-seo-pod-db`, `*/5 * * * *`, `0 */4 * * *` |
| `factory-mesh:pod:measurement` | `measurement-pod` | `measurement` | 13 tools (5 core + 6 `ms_*` + `search`, `execute`) | `measurement-pod-db`, `*/5 * * * *`, `code_mode: true`, `worker_loaders: ["CODE_LOADER"]` |
| `factory-mesh:pod:accounts` | `accounts-pod` | `accounts` | 15 tools (5 core + 8 `acc_*` + `search`, `execute`) | `accounts-pod-db`, `code_mode: true`, `worker_loaders: ["CODE_LOADER"]` |

### 2. Live Local Checkout Mode (`worldview/adapters/factory_pods.py`)

When running without `--demo`, `collect_factory_pods()` reads local files strictly read-only from:
- `--factory-pods-root` (or `WORLDVIEW_FACTORY_PODS_ROOT`, default `~/factory-pods`)
- `--factory-hub-root` (or `WORLDVIEW_FACTORY_HUB_ROOT`, default `~/factory-hub`). Optional: `factory-hub` is not yet a public repository. If the directory is missing, Worldview skips the hub node and its `admits_repository` conduits.

```bash
python3 -m worldview serve \
  --factory-pods-root ~/path/to/factory-pods \
  --factory-hub-root ~/path/to/factory-hub
```

When scanning real checkouts, `factory_pods.py` uses `[pod].name` from `pod.toml` as `native_id` so Wrangler service bindings (`services[].service`) resolve directly against discovered pod names, while recording `pod_dir.name` in `attrs.template`.

---

## What `factory_pods.py` Extracts (and Never Copies)

For each directory matching `pods/*/pod.toml`:

1. **`pod.toml`** (parsed via `tomllib`, hashed with SHA-256 for the `EvidenceHandle`):
   - `[pod].name`, `[pod].role`, `[pod].version`
   - `[harness].runtime`, `[harness].engine`
   - `[tools].mcp` (up to 24 tool names preserved in `attrs.mcp_tools`)
2. **`wrangler.jsonc`** (comments & trailing commas stripped read-only, hashed with SHA-256):
   - `d1_databases[].database_name` (safe DB names only—**`database_id` UUIDs are never copied**)
   - `triggers.crons`
   - `services[]` → emits `binds_service` conduits (`lens: "dependency"`). If the target service is not present among discovered pods, the conduit is preserved with `resolution: "unresolved"` instead of being dropped or guessed.
   - `worker_loaders[]` → sets `attrs.code_mode = true` and records loader binding names (e.g. `CODE_LOADER`).
3. **`factory-hub/factory-policy.json`** (optional):
   - Projects `factory-mesh:pod:factory-hub` (`role: "central-hub-mesh"`) and `admits_repository` conduits (`lens: "governance"`) linking admitted repositories to matching workspaces (`resolution: "resolved"` or `"unresolved"`).
4. **Explicit unavailability**:
   - Every pod sets `attrs.live_heartbeat = "unavailable"` and coverage reports `unavailable_metrics: ["live_pod_heartbeats", "hub_queue_depth"]` because static manifest inspection does not fabricate live worker telemetry.

---

## Quick Inspection Commands

Inspect any pod and its 2-hop service/database/workspace neighborhood from the CLI:

```bash
# Inspect measurement pod metadata, tools, conduits, and explicit unknowns
python3 -m worldview query --demo inspect factory-mesh:pod:measurement

# Inspect 2-hop neighborhood around measurement
python3 -m worldview query --demo neighborhood factory-mesh:pod:measurement --depth 2

# Filter neighborhood to dependency lens only
python3 -m worldview query --demo neighborhood factory-mesh:pod:authority-seo --depth 1 --lens dependency
```

"""Deterministic zero-config offline demo dataset centered on Futr Work & Factory Pods."""

from __future__ import annotations

from worldview.model import (
    AdapterBatch,
    Conduit,
    Entity,
    EvidenceHandle,
    Pulse,
    SourceCoverage,
    Space,
    qualify_id,
    utc_now_iso,
)

DEMO_EPOCH_TIMESTAMP = "2026-12-07T00:00:00Z"

# Canonical 6 open-source reference pods from futr-work/factory-pods
REFERENCE_PODS: tuple[dict[str, object], ...] = (
    {
        "slug": "starter",
        "pod_name": "worker-pod-template",
        "role": "worker",
        "version": "1.0.0",
        "mcp_tools": ["submit_task", "task_status", "approve", "cancel", "get_receipt"],
        "d1_databases": ["worker-pod-db"],
        "crons": ["*/5 * * * *"],
        "code_mode": False,
        "notes": "Canonical starter Worker Pod template",
    },
    {
        "slug": "model-governor",
        "pod_name": "model-governor-pod",
        "role": "governor",
        "version": "1.0.0",
        "mcp_tools": [],
        "d1_databases": ["model-governor-pod-db"],
        "crons": ["*/5 * * * *"],
        "code_mode": False,
        "notes": "HTTP API: model radar, 429 failover, usage telemetry",
    },
    {
        "slug": "sentinel-radar",
        "pod_name": "sentinel-radar-pod",
        "role": "sentinel",
        "version": "1.0.0",
        "mcp_tools": [],
        "d1_databases": ["sentinel-radar-pod-db"],
        "crons": ["*/5 * * * *"],
        "code_mode": False,
        "notes": "HTTP API: anomaly, AI-crawler & security probes",
    },
    {
        "slug": "authority-seo",
        "pod_name": "authority-seo-pod",
        "role": "seo-governance",
        "version": "1.0.0",
        "mcp_tools": [
            "audit_site",
            "generate_ai_robots_txt",
            "generate_schema_jsonld",
            "optimize_metadata",
            "generate_sample_fixpack",
            "submit_indexnow",
            "search_google_serp",
        ],
        "d1_databases": ["authority-seo-pod-db"],
        "crons": ["*/5 * * * *", "0 */4 * * *"],
        "code_mode": False,
        "notes": "Authority SEO auditing, schema JSON-LD, and IndexNow",
    },
    {
        "slug": "measurement",
        "pod_name": "measurement-pod",
        "role": "measurement",
        "version": "1.0.0",
        "mcp_tools": [
            "submit_task",
            "task_status",
            "approve",
            "cancel",
            "get_receipt",
            "ms_register_resource",
            "ms_define_metric",
            "ms_record_observations",
            "ms_query_series",
            "ms_check_coverage",
            "ms_annotate_work",
            "search",
            "execute",
        ],
        "d1_databases": ["measurement-pod-db"],
        "crons": ["*/5 * * * *"],
        "code_mode": True,
        "notes": "Code Mode (CODE_LOADER) & Worldview projection cursor",
    },
    {
        "slug": "accounts",
        "pod_name": "accounts-pod",
        "role": "accounts",
        "version": "1.0.0",
        "mcp_tools": [
            "submit_task",
            "task_status",
            "approve",
            "cancel",
            "get_receipt",
            "acc_who_owns",
            "acc_query_matrix",
            "acc_overlaps_and_gaps",
            "acc_upsert_binding",
            "acc_switch_vault",
            "acc_ingest_discovery",
            "acc_oauth_start",
            "acc_oauth_status",
            "search",
            "execute",
        ],
        "d1_databases": ["accounts-pod-db"],
        "crons": [],
        "code_mode": True,
        "notes": "Code Mode (CODE_LOADER) & vault-agnostic zero-secret ownership graph",
    },
)


def collect_demo_batches(*, observed_at: str | None = None) -> list[AdapterBatch]:
    """Build deterministic, offline, schema-valid demo batches across all canonical sources."""
    now = observed_at or utc_now_iso()

    def ev(source: str, locator: str, source_time: str | None = None) -> list[EvidenceHandle]:
        return [EvidenceHandle(source=source, locator=locator, observed_at=now, source_time=source_time)]

    # 1. Workspaces (workspaces-registry)
    ws_specs = [
        ("factory-pods", "active", "Open-source Factory Pods reference catalog"),
        ("worldview", "active", "Read-only 3D & 2D spatial operational atlas"),
        ("pod-kernel", "active", "Shared Worker Pod kernel & MCP auth primitives"),
        ("create-factory-pod", "active", "CLI scaffolder for new Factory Pods"),
        ("futr-docs", "planned", "Futr Work architecture & pod operator documentation"),
        ("legacy-adapter", "legacy", "Retired v0 ingestion shim pending archive"),
    ]
    ws_spaces: list[Space] = []
    for ws_id, ws_status, role_desc in ws_specs:
        ws_spaces.append(
            Space(
                id=qualify_id("workspaces", "workspace", ws_id),
                adapter="workspaces",
                kind="workspace",
                native_id=ws_id,
                label=ws_id,
                status=ws_status,
                provenance="configured",
                attrs={"project": ws_id, "role": role_desc, "has_local_path": True, "demo": True},
                evidence=ev("workspaces-registry", f"demo://config/workspaces.json#workspaces/{ws_id}"),
            )
        )
    ws_batch = AdapterBatch(
        source="workspaces-registry",
        coverage=SourceCoverage(
            source="workspaces-registry",
            status="ok",
            observed_at=now,
            record_count=len(ws_spaces),
            error_count=0,
            note="Deterministic demo workspace catalog",
        ),
        spaces=ws_spaces,
    )

    # 2. Servers (servers-registry)
    srv_specs = [
        ("cloudflare-edge", "Cloudflare Workers Global Edge", "production", "cloudflare", ["factory-pods", "pod-kernel"]),
        ("local-dev", "Local Wrangler Dev (:8787)", "development", "local", ["worldview", "factory-pods", "create-factory-pod"]),
        ("ci-runner", "GitHub Actions Runner", "ci", "github-actions", ["worldview", "factory-pods", "pod-kernel"]),
    ]
    srv_spaces: list[Space] = []
    srv_conduits: list[Conduit] = []
    for alias, label, env_name, provider, ws_targets in srv_specs:
        sid = qualify_id("servers", "server", alias)
        sev = ev("servers-registry", f"demo://config/servers.json#servers/{alias}")
        srv_spaces.append(
            Space(
                id=sid,
                adapter="servers",
                kind="server",
                native_id=alias,
                label=label,
                status="active",
                provenance="configured",
                attrs={"environment": env_name, "provider": provider, "demo": True},
                evidence=sev,
            )
        )
        for ws_name in ws_targets:
            srv_conduits.append(
                Conduit(
                    id=f"servers:serves:{alias}->{ws_name}",
                    adapter="servers",
                    relation="serves_workspace",
                    lens="dependency",
                    source_id=sid,
                    target_id=qualify_id("workspaces", "workspace", ws_name),
                    provenance="configured",
                    resolution="resolved",
                    attrs={"environment": env_name},
                    evidence=sev,
                )
            )
    srv_batch = AdapterBatch(
        source="servers-registry",
        coverage=SourceCoverage(
            source="servers-registry",
            status="ok",
            observed_at=now,
            record_count=len(srv_spaces),
            error_count=0,
            unavailable_metrics=["live_edge_heartbeats"],
            note="Deterministic demo fleet targets",
        ),
        spaces=srv_spaces,
        conduits=srv_conduits,
    )

    # 3. Factory Pods Mesh (factory-pods)
    fp_entities: list[Entity] = []
    fp_conduits: list[Conduit] = []
    hub_id = qualify_id("factory-mesh", "pod", "factory-hub")
    hub_ev = ev("factory-pods", "demo://factory-hub/factory-policy.json")
    fp_entities.append(
        Entity(
            id=hub_id,
            adapter="factory-mesh",
            kind="factory_pod",
            native_id="factory-hub",
            label="factory-hub",
            version="1.0.0",
            status="configured",
            provenance="configured",
            attrs={
                "pod_name": "factory-hub",
                "role": "central-hub-mesh",
                "kernel": "@futr-work/pod-kernel",
                "runtime": "cloudflare-worker",
                "admitted_repos": [
                    "futr-work/factory-pods",
                    "futr-work/worldview",
                    "futr-work/pod-kernel",
                    "futr-work/create-factory-pod",
                ],
                "admitted_repo_count": 4,
            },
            evidence=hub_ev,
        )
    )
    for ws_name in ("factory-pods", "worldview", "pod-kernel", "create-factory-pod"):
        fp_conduits.append(
            Conduit(
                id=f"factory-mesh:admits:{ws_name}",
                adapter="factory-mesh",
                relation="admits_repository",
                lens="governance",
                source_id=hub_id,
                target_id=qualify_id("workspaces", "workspace", ws_name),
                provenance="configured",
                resolution="resolved",
                attrs={"repo": f"futr-work/{ws_name}"},
                evidence=hub_ev,
            )
        )

    ws_fp_id = qualify_id("workspaces", "workspace", "factory-pods")
    for spec in REFERENCE_PODS:
        slug = str(spec["slug"])
        pod_name = str(spec["pod_name"])
        tools = list(spec["mcp_tools"])  # type: ignore[arg-type]
        d1_dbs = list(spec["d1_databases"])  # type: ignore[arg-type]
        crons = list(spec["crons"])  # type: ignore[arg-type]
        code_mode = bool(spec["code_mode"])

        pod_id = qualify_id("factory-mesh", "pod", slug)
        pod_ev = ev("factory-pods", f"demo://factory-pods/pods/{slug}/pod.toml")
        attrs: dict[str, object] = {
            "pod_name": pod_name,
            "template": slug,
            "role": str(spec["role"]),
            "runtime": "cloudflare-worker",
            "engine": "edge-v8",
            "mcp_tool_count": len(tools),
            "mcp_tools": tools[:24],
            "d1_databases": d1_dbs,
            "live_heartbeat": "unavailable",
            "notes": str(spec["notes"]),
        }
        if crons:
            attrs["crons"] = crons
        if code_mode:
            attrs["code_mode"] = True
            attrs["worker_loaders"] = ["CODE_LOADER"]

        fp_entities.append(
            Entity(
                id=pod_id,
                adapter="factory-mesh",
                kind="factory_pod",
                native_id=slug,
                label=slug,
                version=str(spec["version"]),
                status="configured",
                provenance="configured",
                attrs=attrs,
                evidence=pod_ev,
            )
        )
        fp_conduits.append(
            Conduit(
                id=f"factory-mesh:workspace:{slug}",
                adapter="factory-mesh",
                relation="defined_in_workspace",
                lens="containment",
                source_id=pod_id,
                target_id=ws_fp_id,
                provenance="configured",
                resolution="resolved",
                evidence=pod_ev,
            )
        )
        fp_conduits.append(
            Conduit(
                id=f"factory-mesh:binds:{slug}->factory-hub",
                adapter="factory-mesh",
                relation="binds_service",
                lens="dependency",
                source_id=pod_id,
                target_id=hub_id,
                provenance="configured",
                resolution="resolved",
                attrs={"binding": "FACTORY_HUB"},
                evidence=pod_ev,
            )
        )
        fp_conduits.append(
            Conduit(
                id=f"factory-mesh:kernel:{slug}->factory-hub",
                adapter="factory-mesh",
                relation="built_on_kernel",
                lens="dependency",
                source_id=pod_id,
                target_id=hub_id,
                provenance="configured",
                resolution="resolved",
                attrs={"package": "@futr-work/pod-kernel"},
                evidence=pod_ev,
            )
        )

    # Inter-pod bindings across measurement, accounts, and authority-seo
    meas_id = qualify_id("factory-mesh", "pod", "measurement")
    acc_id = qualify_id("factory-mesh", "pod", "accounts")
    seo_id = qualify_id("factory-mesh", "pod", "authority-seo")
    fp_conduits.extend(
        [
            Conduit(
                id="factory-mesh:binds:authority-seo->measurement",
                adapter="factory-mesh",
                relation="records_observations",
                lens="dependency",
                source_id=seo_id,
                target_id=meas_id,
                provenance="configured",
                resolution="resolved",
                attrs={"binding": "MEASUREMENT"},
                evidence=ev("factory-pods", "demo://factory-pods/pods/authority-seo/wrangler.jsonc"),
            ),
            Conduit(
                id="factory-mesh:binds:accounts->measurement",
                adapter="factory-mesh",
                relation="reports_metrics",
                lens="dependency",
                source_id=acc_id,
                target_id=meas_id,
                provenance="configured",
                resolution="resolved",
                attrs={"binding": "MEASUREMENT"},
                evidence=ev("factory-pods", "demo://factory-pods/pods/accounts/wrangler.jsonc"),
            ),
            Conduit(
                id="factory-mesh:binds:measurement->accounts",
                adapter="factory-mesh",
                relation="queries_ownership",
                lens="dependency",
                source_id=meas_id,
                target_id=acc_id,
                provenance="configured",
                resolution="resolved",
                attrs={"binding": "ACCOUNTS"},
                evidence=ev("factory-pods", "demo://factory-pods/pods/measurement/wrangler.jsonc"),
            ),
            Conduit(
                id="factory-mesh:binds:authority-seo->external-webhook",
                adapter="factory-mesh",
                relation="binds_service",
                lens="dependency",
                source_id=seo_id,
                target_id=qualify_id("factory-mesh", "pod", "external-indexnow-relay"),
                provenance="configured",
                resolution="unresolved",
                attrs={"binding": "INDEXNOW_RELAY"},
                evidence=ev("factory-pods", "demo://factory-pods/pods/authority-seo/wrangler.jsonc"),
            ),
        ]
    )
    fp_batch = AdapterBatch(
        source="factory-pods",
        coverage=SourceCoverage(
            source="factory-pods",
            status="ok",
            observed_at=now,
            record_count=len(fp_entities),
            error_count=0,
            unavailable_metrics=["live_edge_heartbeats", "hub_queue_depth"],
            note="Demo projection of the 6 Futr Work Factory Pods reference templates + hub",
        ),
        entities=fp_entities,
        conduits=fp_conduits,
    )

    # 4. Governance Gates (governance-gates)
    gate_specs = [
        ("auth-gate", "Bearer / HttpOnly session auth boundary"),
        ("scoped-caller-grants", "Per-caller MCP tool grant enforcement"),
        ("policy-gate", "Read-only mutation and path-denylist guard"),
        ("cross-family-audit", "Independent model family verification gate"),
        ("blocked-paths-guard", "Prevents writes to unregistered or protected roots"),
    ]
    gate_entities = [
        Entity(
            id=qualify_id("governance", "gate", g_id),
            adapter="governance",
            kind="governance_gate",
            native_id=g_id,
            label=f"gate:{g_id}",
            version="v0.1-demo",
            status="configured",
            provenance="configured",
            attrs={
                "hook_id": g_id,
                "description": desc,
                "witnessed_encounters": "unavailable",
                "traversal_evidence": "configured_only_no_per_run_gate_log",
            },
            evidence=ev("governance-gates", f"demo://config/governance-gates.ts#{g_id}"),
        )
        for g_id, desc in gate_specs
    ]
    gate_batch = AdapterBatch(
        source="governance-gates",
        coverage=SourceCoverage(
            source="governance-gates",
            status="ok",
            observed_at=now,
            record_count=len(gate_entities),
            error_count=0,
            unavailable_metrics=["witnessed_gate_encounters"],
            note="Static governance gates; witnessed per-run encounters require producer logs",
        ),
        entities=gate_entities,
    )

    # 5. Memory Sidecar (memory-sidecar)
    sidecar_id = qualify_id("memory-sidecar", "service", "local-sidecar")
    sidecar_ev = ev("memory-sidecar", "demo://memory-sidecar:/health")
    sidecar_entity = Entity(
        id=sidecar_id,
        adapter="memory-sidecar",
        kind="memory_sidecar",
        native_id="local-sidecar",
        label="Memory Sidecar",
        status="ok",
        provenance="observed",
        attrs={
            "local_status": "ok",
            "upstream_status": "ok",
            "pending_outbox": 0,
            "replaying_outbox": 0,
            "cached_recalls": 18,
            "unavailable_metrics": ["quarantined_outbox", "replayed_total"],
            "sampling_note": "Aggregate counters only; never proves individual run delivery",
        },
        evidence=sidecar_ev,
    )
    sidecar_pulse = Pulse(
        id=f"memory-sidecar:sample:{now}",
        adapter="memory-sidecar",
        band="sample",
        subject_id=sidecar_id,
        kind="sidecar-health",
        status="ok",
        observed_at=now,
        provenance="observed",
        metrics={
            "local_status": "ok",
            "upstream_status": "ok",
            "pending_outbox": 0,
            "replaying_outbox": 0,
            "cached_recalls": 18,
        },
        evidence=sidecar_ev,
    )
    sidecar_batch = AdapterBatch(
        source="memory-sidecar",
        coverage=SourceCoverage(
            source="memory-sidecar",
            status="ok",
            observed_at=now,
            record_count=1,
            error_count=0,
            unavailable_metrics=["quarantined_outbox", "replayed_total"],
            note="Demo sidecar sample; quarantined and replayed totals remain explicitly unavailable",
        ),
        entities=[sidecar_entity],
        pulses=[sidecar_pulse],
    )

    # 6. Hub Sessions (hub-sessions)
    hub_sess_id = qualify_id("hub-sessions", "hub_session", "factory-pods")
    hub_sess_ev = ev("hub-sessions", "demo://hub/projects.sqlite#projects/factory-pods", "2026-12-06T23:50:00Z")
    hub_sess_entity = Entity(
        id=hub_sess_id,
        adapter="hub-sessions",
        kind="hub_session",
        native_id="factory-pods",
        label="session:factory-pods",
        status="active",
        provenance="observed",
        attrs={
            "display_name": "factory-pods",
            "environment": "local-dev",
            "run_id": "demo-run-ok-4",
            "preferred_agent": "codex",
            "repo_id": "futr-work/factory-pods",
        },
        evidence=hub_sess_ev,
    )
    hub_sess_conduits = [
        Conduit(
            id="hub-sessions:host:factory-pods->local-dev",
            adapter="hub-sessions",
            relation="runs_on_host",
            lens="dependency",
            source_id=hub_sess_id,
            target_id=qualify_id("servers", "server", "local-dev"),
            provenance="observed",
            resolution="resolved",
            evidence=hub_sess_ev,
        ),
        Conduit(
            id="hub-sessions:ws:factory-pods->factory-pods",
            adapter="hub-sessions",
            relation="tracks_workspace",
            lens="containment",
            source_id=hub_sess_id,
            target_id=ws_fp_id,
            provenance="observed",
            resolution="resolved",
            evidence=hub_sess_ev,
        ),
    ]
    hub_sess_pulse = Pulse(
        id="hub-sessions:session:factory-pods",
        adapter="hub-sessions",
        band="sample",
        subject_id=hub_sess_id,
        kind="hub-session",
        status="active",
        observed_at=now,
        source_time="2026-12-06T23:50:00Z",
        provenance="observed",
        metrics={"environment": "local-dev", "preferred_agent": "codex", "run_id": "demo-run-ok-4"},
        evidence=hub_sess_ev,
    )
    hub_sess_batch = AdapterBatch(
        source="hub-sessions",
        coverage=SourceCoverage(
            source="hub-sessions",
            status="ok",
            observed_at=now,
            record_count=1,
            error_count=0,
            note="Demo active project hub session (worktree paths excluded)",
        ),
        entities=[hub_sess_entity],
        conduits=hub_sess_conduits,
        pulses=[hub_sess_pulse],
    )

    # 7. System Scan (system-scan): databases, daemons, memory surface, ops resource
    sys_ev = ev("system-scan", "demo://system-scan.json")
    sys_domain = Space(
        id=qualify_id("system-scan", "domain", "futr-edge-infra"),
        adapter="system-scan",
        kind="domain",
        native_id="futr-edge-infra",
        label="Futr Edge & Local Runtime",
        status="active",
        provenance="configured",
        attrs={"layer": "infra"},
        evidence=sys_ev,
    )
    sys_entities = [
        Entity(
            id=qualify_id("system-scan", "database", "measurement-pod-db"),
            adapter="system-scan",
            kind="database",
            native_id="measurement-pod-db",
            label="measurement-pod-db",
            status="active",
            provenance="configured",
            attrs={"engine": "cloudflare-d1", "pod": "measurement"},
            evidence=sys_ev,
        ),
        Entity(
            id=qualify_id("system-scan", "database", "accounts-pod-db"),
            adapter="system-scan",
            kind="database",
            native_id="accounts-pod-db",
            label="accounts-pod-db",
            status="active",
            provenance="configured",
            attrs={"engine": "cloudflare-d1", "pod": "accounts"},
            evidence=sys_ev,
        ),
        Entity(
            id=qualify_id("system-scan", "database", "authority-seo-pod-db"),
            adapter="system-scan",
            kind="database",
            native_id="authority-seo-pod-db",
            label="authority-seo-pod-db",
            status="active",
            provenance="configured",
            attrs={"engine": "cloudflare-d1", "pod": "authority-seo"},
            evidence=sys_ev,
        ),
        Entity(
            id=qualify_id("system-scan", "daemon", "cron-5m-scheduler"),
            adapter="system-scan",
            kind="daemon",
            native_id="cron-5m-scheduler",
            label="cron:*/5 * * * *",
            status="active",
            provenance="configured",
            attrs={"schedule": "*/5 * * * *", "layer": "cloudflare-cron"},
            evidence=sys_ev,
        ),
        Entity(
            id=qualify_id("system-scan", "ops_resource", "worldview-atlas-8840"),
            adapter="system-scan",
            kind="ops_resource",
            native_id="worldview-atlas-8840",
            label="Worldview Spatial Atlas (:8840)",
            status="active",
            provenance="observed",
            attrs={"port": 8840, "listening": True, "layer": "live-loopback-service"},
            evidence=sys_ev,
        ),
        Entity(
            id=qualify_id("system-scan", "memory_surface", "measurement-cursor"),
            adapter="system-scan",
            kind="memory_surface",
            native_id="measurement-cursor",
            label="measurement-cursor",
            status="active",
            provenance="configured",
            attrs={"role": "projection-cursor", "authority": "canonical", "lifecycle": "active"},
            evidence=sys_ev,
        ),
    ]
    sys_conduits = [
        Conduit(
            id="system-scan:db:measurement->measurement-pod-db",
            adapter="system-scan",
            relation="persists_to",
            lens="memory",
            source_id=meas_id,
            target_id=qualify_id("system-scan", "database", "measurement-pod-db"),
            provenance="configured",
            resolution="resolved",
            evidence=sys_ev,
        ),
        Conduit(
            id="system-scan:db:accounts->accounts-pod-db",
            adapter="system-scan",
            relation="persists_to",
            lens="memory",
            source_id=acc_id,
            target_id=qualify_id("system-scan", "database", "accounts-pod-db"),
            provenance="configured",
            resolution="resolved",
            evidence=sys_ev,
        ),
        Conduit(
            id="system-scan:db:authority-seo->authority-seo-pod-db",
            adapter="system-scan",
            relation="persists_to",
            lens="memory",
            source_id=seo_id,
            target_id=qualify_id("system-scan", "database", "authority-seo-pod-db"),
            provenance="configured",
            resolution="resolved",
            evidence=sys_ev,
        ),
        Conduit(
            id="system-scan:mem_plane:measurement-cursor->sidecar",
            adapter="system-scan",
            relation="part_of_memory_plane",
            lens="memory",
            source_id=qualify_id("system-scan", "memory_surface", "measurement-cursor"),
            target_id=sidecar_id,
            provenance="configured",
            resolution="resolved",
            evidence=sys_ev,
        ),
        Conduit(
            id="system-scan:cron:scheduler->measurement",
            adapter="system-scan",
            relation="triggers",
            lens="execution",
            source_id=qualify_id("system-scan", "daemon", "cron-5m-scheduler"),
            target_id=meas_id,
            provenance="configured",
            resolution="resolved",
            evidence=sys_ev,
        ),
        Conduit(
            id="system-scan:runs_on:worldview-atlas->local-dev",
            adapter="system-scan",
            relation="listens_on",
            lens="dependency",
            source_id=qualify_id("system-scan", "ops_resource", "worldview-atlas-8840"),
            target_id=qualify_id("servers", "server", "local-dev"),
            provenance="observed",
            resolution="resolved",
            evidence=sys_ev,
        ),
    ]
    sys_batch = AdapterBatch(
        source="system-scan",
        coverage=SourceCoverage(
            source="system-scan",
            status="ok",
            observed_at=now,
            record_count=len(sys_entities) + 1,
            error_count=0,
            note="Demo system-scan databases, cron scheduler, loopback atlas, and memory cursor",
        ),
        spaces=[sys_domain],
        entities=sys_entities,
        conduits=sys_conduits,
    )

    # 8. Execution Runs (runs-index): 4 ok + 2 failed/blocked (1 unresolved parent, 1 unregistered workspace)
    sess_id = qualify_id("runs", "session", "demo-sess-01")
    sess_ev = ev("runs-index", "demo://runs/index.jsonl#line:1", "2026-12-06T23:00:00Z")
    orphan_ws_id = qualify_id("workspaces", "workspace", "experimental-probe")
    orphan_ws_space = Space(
        id=orphan_ws_id,
        adapter="runs",
        kind="workspace",
        native_id="experimental-probe",
        label="experimental-probe (unregistered)",
        status="unregistered",
        provenance="observed",
        attrs={"registered": False, "workspace_name": "experimental-probe"},
        evidence=ev("runs-index", "demo://runs/index.jsonl#line:6", "2026-12-06T23:45:00Z"),
    )

    run_specs = [
        {
            "id": "demo-run-ok-1",
            "line": 1,
            "time": "2026-12-06T23:00:00Z",
            "ws": "factory-pods",
            "registered": True,
            "role": "builder",
            "provider": "anthropic",
            "family": "claude",
            "status": "ok",
            "exit_code": 0,
            "duration_s": 14.2,
            "parent": None,
            "parentage": "unknown",
        },
        {
            "id": "demo-run-ok-2",
            "line": 2,
            "time": "2026-12-06T23:10:00Z",
            "ws": "pod-kernel",
            "registered": True,
            "role": "verifier",
            "provider": "openai",
            "family": "gpt",
            "status": "ok",
            "exit_code": 0,
            "duration_s": 8.7,
            "parent": "demo-run-ok-1",
            "parentage": "resolved",
        },
        {
            "id": "demo-run-ok-3",
            "line": 3,
            "time": "2026-12-06T23:20:00Z",
            "ws": "worldview",
            "registered": True,
            "role": "builder",
            "provider": "anthropic",
            "family": "claude",
            "status": "ok",
            "exit_code": 0,
            "duration_s": 19.5,
            "parent": "demo-run-ok-2",
            "parentage": "resolved",
        },
        {
            "id": "demo-run-ok-4",
            "line": 4,
            "time": "2026-12-06T23:30:00Z",
            "ws": "create-factory-pod",
            "registered": True,
            "role": "verifier",
            "provider": "openai",
            "family": "gpt",
            "status": "ok",
            "exit_code": 0,
            "duration_s": 6.1,
            "parent": "demo-run-ok-3",
            "parentage": "resolved",
        },
        {
            "id": "demo-run-fail-parent",
            "line": 5,
            "time": "2026-12-06T23:40:00Z",
            "ws": "worldview",
            "registered": True,
            "role": "verifier",
            "provider": "openai",
            "family": "gpt",
            "status": "failed",
            "exit_code": 1,
            "duration_s": 4.3,
            "parent": "missing-parent-run-00",
            "parentage": "unresolved",
            "failure_category": "transport",
            "failure_code": "HTTP_429",
            "failure_reason": "Upstream rate limit (429) during cross-family verification",
        },
        {
            "id": "demo-run-blocked-orphan",
            "line": 6,
            "time": "2026-12-06T23:45:00Z",
            "ws": "experimental-probe",
            "registered": False,
            "role": "builder",
            "provider": "anthropic",
            "family": "claude",
            "status": "blocked",
            "exit_code": 2,
            "duration_s": 0.4,
            "parent": None,
            "parentage": "unknown",
            "failure_category": "policy",
            "failure_code": "UNREGISTERED_WORKSPACE",
            "failure_reason": "Blocked by policy gate: workspace experimental-probe is unregistered",
        },
    ]

    run_entities: list[Entity] = [
        Entity(
            id=sess_id,
            adapter="runs",
            kind="session",
            native_id="demo-sess-01",
            label="session:demo-sess-01",
            status="observed",
            provenance="observed",
            attrs={"session_scope": "root_session"},
            evidence=sess_ev,
        )
    ]
    run_conduits: list[Conduit] = []
    run_pulses: list[Pulse] = []

    for r in run_specs:
        rid = str(r["id"])
        rqid = qualify_id("runs", "run", rid)
        ws_name = str(r["ws"])
        ws_reg = bool(r["registered"])
        rev = ev("runs-index", f"demo://runs/index.jsonl#line:{r['line']}", str(r["time"]))
        rattrs: dict[str, object] = {
            "kind": "model-invocation",
            "role": str(r["role"]),
            "provider": str(r["provider"]),
            "family": str(r["family"]),
            "workspace_claimed": ws_name,
            "workspace_registration": "registered" if ws_reg else "unregistered",
            "parentage": str(r["parentage"]),
            "exit_code": int(r["exit_code"]),  # type: ignore[arg-type]
            "duration_s": float(r["duration_s"]),  # type: ignore[arg-type]
            "root_session_id": "demo-sess-01",
        }
        if "failure_category" in r:
            rattrs["observed_failure_category"] = str(r["failure_category"])
            rattrs["observed_failure_code"] = str(r["failure_code"])
            rattrs["failure_reason"] = str(r["failure_reason"])

        run_entities.append(
            Entity(
                id=rqid,
                adapter="runs",
                kind="run",
                native_id=rid,
                label=f"{r['role']}:{rid}",
                status=str(r["status"]),
                provenance="observed",
                space_id=qualify_id("workspaces", "workspace", ws_name),
                attrs=rattrs,
                evidence=rev,
            )
        )
        run_conduits.append(
            Conduit(
                id=f"runs:targets:{rid}->{ws_name}",
                adapter="runs",
                relation="targets_workspace",
                lens="containment",
                source_id=rqid,
                target_id=qualify_id("workspaces", "workspace", ws_name),
                provenance="observed",
                resolution="resolved" if ws_reg else "unresolved",
                attrs={"registered": ws_reg},
                evidence=rev,
            )
        )
        run_conduits.append(
            Conduit(
                id=f"runs:session:{rid}->demo-sess-01",
                adapter="runs",
                relation="member_of_session",
                lens="execution",
                source_id=rqid,
                target_id=sess_id,
                provenance="observed",
                resolution="resolved",
                evidence=rev,
            )
        )
        if r["parent"]:
            run_conduits.append(
                Conduit(
                    id=f"runs:parent:{rid}->{r['parent']}",
                    adapter="runs",
                    relation="child_of_run",
                    lens="execution",
                    source_id=rqid,
                    target_id=qualify_id("runs", "run", str(r["parent"])),
                    provenance="observed",
                    resolution="resolved" if r["parentage"] == "resolved" else "unresolved",
                    evidence=rev,
                )
            )
        pmetrics: dict[str, object] = {
            "role": str(r["role"]),
            "provider": str(r["provider"]),
            "family": str(r["family"]),
            "workspace": ws_name,
            "exit_code": int(r["exit_code"]),  # type: ignore[arg-type]
            "duration_s": float(r["duration_s"]),  # type: ignore[arg-type]
        }
        if "failure_category" in r:
            pmetrics["failure_category"] = str(r["failure_category"])
        run_pulses.append(
            Pulse(
                id=f"runs:pulse:{rid}",
                adapter="runs",
                band="receipt",
                subject_id=rqid,
                kind="model-invocation",
                status=str(r["status"]),
                observed_at=now,
                source_time=str(r["time"]),
                provenance="observed",
                metrics=pmetrics,
                evidence=rev,
            )
        )

    # Link blocked run to governance gate & one declared memory reference (declaration-only)
    run_conduits.append(
        Conduit(
            id="runs:governed:demo-run-blocked-orphan->blocked-paths-guard",
            adapter="runs",
            relation="governed_by",
            lens="governance",
            source_id=qualify_id("runs", "run", "demo-run-blocked-orphan"),
            target_id=qualify_id("governance", "gate", "blocked-paths-guard"),
            provenance="observed",
            resolution="resolved",
            evidence=ev("runs-index", "demo://runs/index.jsonl#line:6", "2026-12-06T23:45:00Z"),
        )
    )
    run_conduits.append(
        Conduit(
            id="runs:declares_mem:demo-run-ok-1->pod-kernel-spec",
            adapter="runs",
            relation="declares_memory_input",
            lens="memory",
            source_id=qualify_id("runs", "run", "demo-run-ok-1"),
            target_id=qualify_id("memory-plane", "memory_ref", "pod-kernel-spec"),
            provenance="observed",
            resolution="unresolved",
            attrs={"declaration_only": True},
            evidence=ev("runs-index", "demo://runs/index.jsonl#line:1", "2026-12-06T23:00:00Z"),
        )
    )

    runs_batch = AdapterBatch(
        source="runs-index",
        coverage=SourceCoverage(
            source="runs-index",
            status="ok",
            observed_at=now,
            oldest_retained_at="2026-12-06T23:00:00Z",
            watermark="demo:lines:6",
            record_count=len(run_specs),
            error_count=0,
            note="Demo receipt log: 4 ok runs, 2 failed/blocked runs with explicit unknowns",
        ),
        spaces=[orphan_ws_space],
        entities=run_entities,
        conduits=run_conduits,
        pulses=run_pulses,
    )

    return [ws_batch, srv_batch, runs_batch, gate_batch, sidecar_batch, fp_batch, hub_sess_batch, sys_batch]

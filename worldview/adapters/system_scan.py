"""Read-only Full System Scan adapter: ops-catalog, memory-surfaces, agent-graph, LaunchAgents, and agent scan overlay."""

from __future__ import annotations

import hashlib
import json
import plistlib
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    Conduit,
    Entity,
    EvidenceHandle,
    SourceCoverage,
    Space,
    ValidationError,
    assert_safe_text,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "system-scan"
SOURCE = "system-scan"
WS_ADAPTER = "workspaces"
SRV_ADAPTER = "servers"
SIDECAR_ID = "memory-sidecar:service:local-sidecar"

_OPERATOR_PLIST_PREFIXES = (
    "com.worldview.",
    "work.futr.",
    "com.factory-pods.",
)


def _safe_str(val: Any, max_len: int = 128) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = " ".join(val.split())
    if not cleaned:
        return None
    try:
        return assert_safe_text(cleaned[:max_len], field_name="system_scan", max_len=max_len, allow_path=False)
    except ValidationError:
        return None


def collect_system_scan(
    *,
    operator_root: Path,
    state_dir: Path,
    registered_workspaces: set[str],
    registered_servers: set[str],
    launch_agents_dir: Path | None = None,
    observed_at: str | None = None,
) -> AdapterBatch:
    """Scan local operator configs (ops-catalog, memory-surfaces, agent-graph, LaunchAgents) + optional agent overlay."""
    now = observed_at or utc_now_iso()
    spaces: list[Space] = []
    entities: list[Entity] = []
    conduits: list[Conduit] = []
    gaps: list[str] = []
    errors = 0
    total_records = 0

    ws_lower = {w.lower(): w for w in registered_workspaces}
    srv_lower = {s.lower(): s for s in registered_servers}

    # 1. config/ops-catalog.json (safe non-secret infrastructure resources)
    ops_path = operator_root / "config" / "ops-catalog.json"
    if ops_path.exists():
        try:
            raw = ops_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw.decode("utf-8"))
            resources = data.get("resources") if isinstance(data, dict) else {}
            if isinstance(resources, dict):
                for res_key in sorted(resources.keys()):
                    entry = resources[res_key]
                    if not isinstance(entry, dict):
                        continue
                    try:
                        qid = qualify_id(ADAPTER, "ops_resource", res_key)
                        category = _safe_str(entry.get("category"), 48) or "infrastructure"
                        provider = _safe_str(entry.get("provider"), 48) or "unknown"
                        network = _safe_str(entry.get("network"), 48)
                        access_status = _safe_str(entry.get("access_status"), 48) or "configured"
                        desc = _safe_str(entry.get("description"), 160)
                        attrs: dict[str, Any] = {
                            "category": category,
                            "provider": provider,
                            "access_status": access_status,
                        }
                        if network:
                            attrs["network"] = network
                        if desc:
                            attrs["description"] = desc
                        ev = [
                            EvidenceHandle(
                                source=SOURCE,
                                locator=f"config/ops-catalog.json#resources/{res_key}",
                                observed_at=now,
                                content_sha256=digest,
                            )
                        ]
                        entities.append(
                            Entity(
                                id=qid,
                                adapter=ADAPTER,
                                kind="ops_resource",
                                native_id=res_key,
                                label=res_key,
                                status="active" if access_status in ("ready", "active", "verified", "configured") else access_status,
                                provenance="configured",
                                attrs=attrs,
                                evidence=ev,
                            )
                        )
                        total_records += 1

                        # Link ops resource to matching workspace or server if declared
                        ws_name = _safe_str(entry.get("workspace"), 96)
                        if ws_name and ws_name.lower() in ws_lower:
                            matched_ws = ws_lower[ws_name.lower()]
                            conduits.append(
                                Conduit(
                                    id=f"{ADAPTER}:ops_ws:{res_key}->{matched_ws}",
                                    adapter=ADAPTER,
                                    relation="supports_workspace",
                                    lens="dependency",
                                    source_id=qid,
                                    target_id=qualify_id(WS_ADAPTER, "workspace", matched_ws),
                                    provenance="configured",
                                    resolution="resolved",
                                    evidence=ev,
                                )
                            )
                        if res_key.lower() in srv_lower:
                            matched_srv = srv_lower[res_key.lower()]
                            conduits.append(
                                Conduit(
                                    id=f"{ADAPTER}:ops_srv:{res_key}->{matched_srv}",
                                    adapter=ADAPTER,
                                    relation="catalogs_server",
                                    lens="dependency",
                                    source_id=qid,
                                    target_id=qualify_id(SRV_ADAPTER, "server", matched_srv),
                                    provenance="configured",
                                    resolution="resolved",
                                    evidence=ev,
                                )
                            )
                    except ValidationError:
                        errors += 1
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors += 1
            gaps.append(f"ops-catalog parse error: {type(exc).__name__}")
    else:
        gaps.append("config/ops-catalog.json not found")

    # 2. config/memory-surfaces.json (federated memory architecture)
    mem_path = operator_root / "config" / "memory-surfaces.json"
    if mem_path.exists():
        try:
            raw = mem_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw.decode("utf-8"))
            surfaces = data.get("surfaces") if isinstance(data, dict) else []
            if isinstance(surfaces, list):
                for surf in surfaces[:32]:
                    if not isinstance(surf, dict):
                        continue
                    sid = _safe_str(surf.get("id") or surf.get("name"), 96)
                    if not sid:
                        continue
                    try:
                        qid = qualify_id(ADAPTER, "memory_surface", sid)
                        role = _safe_str(surf.get("role"), 64) or "memory"
                        authority = _safe_str(surf.get("authority"), 48) or "unknown"
                        classification = _safe_str(surf.get("classification"), 48) or "unknown"
                        provider = _safe_str(surf.get("expected_provider"), 64)
                        lifecycle = _safe_str(surf.get("lifecycle"), 48) or "active"
                        attrs: dict[str, Any] = {
                            "role": role,
                            "authority": authority,
                            "classification": classification,
                            "lifecycle": lifecycle,
                        }
                        if provider:
                            attrs["expected_provider"] = provider
                        ev = [
                            EvidenceHandle(
                                source=SOURCE,
                                locator=f"config/memory-surfaces.json#surfaces/{sid}",
                                observed_at=now,
                                content_sha256=digest,
                            )
                        ]
                        entities.append(
                            Entity(
                                id=qid,
                                adapter=ADAPTER,
                                kind="memory_surface",
                                native_id=sid,
                                label=sid,
                                status="active" if lifecycle in ("active", "canonical", "live") else lifecycle,
                                provenance="configured",
                                attrs=attrs,
                                evidence=ev,
                            )
                        )
                        total_records += 1
                        conduits.append(
                            Conduit(
                                id=f"{ADAPTER}:mem_plane:{sid}->sidecar",
                                adapter=ADAPTER,
                                relation="part_of_memory_plane",
                                lens="memory",
                                source_id=qid,
                                target_id=SIDECAR_ID,
                                provenance="configured",
                                resolution="resolved",
                                evidence=ev,
                            )
                        )
                    except ValidationError:
                        errors += 1
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors += 1
            gaps.append(f"memory-surfaces parse error: {type(exc).__name__}")

    # 3. config/agent-graph/contract.json (pools + templates)
    graph_path = operator_root / "config" / "agent-graph" / "contract.json"
    if graph_path.exists():
        try:
            raw = graph_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw.decode("utf-8"))
            pools = data.get("pools") if isinstance(data, dict) else {}
            if isinstance(pools, dict):
                for pool_name in sorted(pools.keys()):
                    ev = [
                        EvidenceHandle(
                            source=SOURCE,
                            locator=f"config/agent-graph/contract.json#pools/{pool_name}",
                            observed_at=now,
                            content_sha256=digest,
                        )
                    ]
                    qid = qualify_id(ADAPTER, "graph_pool", pool_name)
                    entities.append(
                        Entity(
                            id=qid,
                            adapter=ADAPTER,
                            kind="ops_resource",
                            native_id=f"pool:{pool_name}",
                            label=f"pool:{pool_name}",
                            status="configured",
                            provenance="configured",
                            attrs={"category": "agent-graph-pool", "pool": pool_name},
                            evidence=ev,
                        )
                    )
                    total_records += 1
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValidationError):
            errors += 1

    # 4. Operator macOS LaunchAgents (Label + schedule metadata only; never env vars or args)
    la_dir = launch_agents_dir if launch_agents_dir is not None else (Path.home() / "Library" / "LaunchAgents")
    if la_dir.exists():
        for plist_path in sorted(la_dir.glob("*.plist")):
            fname = plist_path.name
            if not any(fname.startswith(pref) for pref in _OPERATOR_PLIST_PREFIXES):
                continue
            try:
                raw_bytes = plist_path.read_bytes()
                plist_obj = plistlib.loads(raw_bytes)
                if not isinstance(plist_obj, dict):
                    continue
                label = _safe_str(plist_obj.get("Label"), 96) or fname.removesuffix(".plist")
                short_name = label.replace("com.worldview.", "wv:").replace("work.futr.", "futr:").replace("com.factory-pods.", "fp:")
                attrs: dict[str, Any] = {
                    "plist_label": label,
                    "run_at_load": bool(plist_obj.get("RunAtLoad", False)),
                    "keep_alive": bool(plist_obj.get("KeepAlive", False)),
                }
                if isinstance(plist_obj.get("StartInterval"), int):
                    attrs["interval_s"] = plist_obj["StartInterval"]
                ev = [
                    EvidenceHandle(
                        source=SOURCE,
                        locator=f"LaunchAgents/{fname}",
                        observed_at=now,
                        content_sha256=hashlib.sha256(raw_bytes).hexdigest(),
                    )
                ]
                qid = qualify_id(ADAPTER, "daemon", label)
                entities.append(
                    Entity(
                        id=qid,
                        adapter=ADAPTER,
                        kind="daemon",
                        native_id=label,
                        label=short_name[:64],
                        status="configured",
                        provenance="configured",
                        attrs=attrs,
                        evidence=ev,
                    )
                )
                total_records += 1
                if "local-host" in registered_servers:
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:daemon_host:{label}->local-host",
                            adapter=ADAPTER,
                            relation="scheduled_on",
                            lens="containment",
                            source_id=qid,
                            target_id=qualify_id(SRV_ADAPTER, "server", "local-host"),
                            provenance="configured",
                            resolution="resolved",
                            evidence=ev,
                        )
                    )
            except (OSError, plistlib.InvalidFileException, ValidationError):
                errors += 1

    # 5. Optional agent-authored Full System Scan overlay (~/.local/state/worldview/system-scan.json)
    overlay_path = state_dir / "system-scan.json"
    overlay_loaded = False
    if overlay_path.exists():
        try:
            raw_ov = overlay_path.read_bytes()
            ov_sha = hashlib.sha256(raw_ov).hexdigest()
            ov = json.loads(raw_ov.decode("utf-8"))
            if isinstance(ov, dict):
                overlay_loaded = True
                for raw_sp in (ov.get("spaces") or [])[:100]:
                    if not isinstance(raw_sp, dict):
                        continue
                    try:
                        ev_list = _parse_overlay_evidence(raw_sp.get("evidence"), now, ov_sha)
                        spaces.append(
                            Space(
                                id=str(raw_sp["id"]),
                                adapter=str(raw_sp.get("adapter") or ADAPTER),
                                kind=str(raw_sp.get("kind") or "domain"),
                                native_id=str(raw_sp["native_id"]),
                                label=str(raw_sp["label"]),
                                status=str(raw_sp.get("status") or "observed"),
                                provenance=str(raw_sp.get("provenance") or "observed"),
                                attrs=raw_sp.get("attrs") if isinstance(raw_sp.get("attrs"), dict) else {},
                                evidence=ev_list,
                            )
                        )
                        total_records += 1
                    except (KeyError, ValidationError):
                        errors += 1

                for raw_ent in (ov.get("entities") or [])[:200]:
                    if not isinstance(raw_ent, dict):
                        continue
                    try:
                        ev_list = _parse_overlay_evidence(raw_ent.get("evidence"), now, ov_sha)
                        entities.append(
                            Entity(
                                id=str(raw_ent["id"]),
                                adapter=str(raw_ent.get("adapter") or ADAPTER),
                                kind=str(raw_ent.get("kind") or "ops_resource"),
                                native_id=str(raw_ent["native_id"]),
                                label=str(raw_ent["label"]),
                                status=str(raw_ent.get("status") or "observed"),
                                provenance=str(raw_ent.get("provenance") or "observed"),
                                attrs=raw_ent.get("attrs") if isinstance(raw_ent.get("attrs"), dict) else {},
                                evidence=ev_list,
                            )
                        )
                        total_records += 1
                    except (KeyError, ValidationError):
                        errors += 1

                for raw_c in (ov.get("conduits") or [])[:300]:
                    if not isinstance(raw_c, dict):
                        continue
                    try:
                        ev_list = _parse_overlay_evidence(raw_c.get("evidence"), now, ov_sha)
                        conduits.append(
                            Conduit(
                                id=str(raw_c["id"]),
                                adapter=str(raw_c.get("adapter") or ADAPTER),
                                relation=str(raw_c.get("relation") or "depends_on"),
                                lens=str(raw_c.get("lens") or "dependency"),
                                source_id=str(raw_c["source_id"]),
                                target_id=str(raw_c["target_id"]),
                                provenance=str(raw_c.get("provenance") or "observed"),
                                resolution=str(raw_c.get("resolution") or "unknown"),
                                attrs=raw_c.get("attrs") if isinstance(raw_c.get("attrs"), dict) else {},
                                evidence=ev_list,
                            )
                        )
                    except (KeyError, ValidationError):
                        errors += 1

                for g in (ov.get("gaps") or [])[:12]:
                    sg = _safe_str(g, 160)
                    if sg:
                        gaps.append(sg)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors += 1
            gaps.append(f"system-scan.json overlay parse failed: {type(exc).__name__}")

    note = (
        "Includes ops-catalog, memory-surfaces, agent-graph pools, operator LaunchAgents, and system-scan.json overlay"
        if overlay_loaded
        else "Local scan of ops-catalog, memory-surfaces, agent-graph pools, and LaunchAgents (run Full System Scan prompt to add deep overlay)"
    )
    cov = SourceCoverage(
        source=SOURCE,
        status="ok" if errors == 0 else "degraded",
        observed_at=now,
        record_count=total_records,
        error_count=errors,
        gaps=gaps[:16],
        note=note,
    )
    return AdapterBatch(source=SOURCE, coverage=cov, spaces=spaces, entities=entities, conduits=conduits)


def _parse_overlay_evidence(raw_list: Any, now: str, overlay_sha: str) -> list[EvidenceHandle]:
    handles: list[EvidenceHandle] = []
    if isinstance(raw_list, list):
        for item in raw_list[:6]:
            if isinstance(item, dict) and item.get("locator"):
                handles.append(
                    EvidenceHandle(
                        source=str(item.get("source") or SOURCE),
                        locator=str(item["locator"]),
                        observed_at=str(item.get("observed_at") or now),
                        source_time=item.get("source_time"),
                        content_sha256=item.get("content_sha256") or overlay_sha,
                    )
                )
    if not handles:
        handles.append(
            EvidenceHandle(
                source=SOURCE,
                locator="state/system-scan.json",
                observed_at=now,
                content_sha256=overlay_sha,
            )
        )
    return handles

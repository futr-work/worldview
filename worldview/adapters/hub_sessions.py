"""Read-only adapter for Project Hub persisted project sessions (hub/projects.sqlite)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    Conduit,
    Entity,
    EvidenceHandle,
    Pulse,
    SourceCoverage,
    ValidationError,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "hub-sessions"
SOURCE = "hub-sessions"
WS_ADAPTER = "workspaces"
SRV_ADAPTER = "servers"


def _safe_str(val: Any, max_len: int = 128) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = " ".join(val.split())
    return cleaned[:max_len] if cleaned else None


def collect_hub_sessions(
    db_path: Path,
    *,
    registered_workspaces: set[str],
    registered_servers: set[str],
    observed_at: str | None = None,
) -> AdapterBatch:
    """Open hub/projects.sqlite strictly read-only and project active sessions."""
    now = observed_at or utc_now_iso()
    if not db_path.exists():
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=0,
            gaps=["hub/projects.sqlite not present"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    entities: list[Entity] = []
    conduits: list[Conduit] = []
    pulses: list[Pulse] = []
    errors = 0

    try:
        uri = f"file:{db_path.resolve()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=1.5)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT projectKey, displayName, repoId, environment, runId, preferredAgent, updatedAt "
                "FROM projects ORDER BY updatedAt DESC LIMIT 64"
            ).fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError) as exc:
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=[f"projects.sqlite read failed: {type(exc).__name__}"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    ws_lower = {w.lower(): w for w in registered_workspaces}
    srv_lower = {s.lower(): s for s in registered_servers}
    env_aliases = {
        "local": "local-host",
    }

    for row in rows:
        try:
            proj_key = _safe_str(row["projectKey"], 96)
            if not proj_key:
                continue
            display_name = _safe_str(row["displayName"], 96) or proj_key
            repo_id = _safe_str(row["repoId"], 128)
            env_name = _safe_str(row["environment"], 64) or "local"
            run_id = _safe_str(row["runId"], 96) or "unknown"
            preferred_agent = _safe_str(row["preferredAgent"], 48) or "unspecified"
            updated_at = _safe_str(row["updatedAt"], 64)

            ev = [
                EvidenceHandle(
                    source=SOURCE,
                    locator=f"hub/projects.sqlite#projects/{proj_key}",
                    observed_at=now,
                    source_time=updated_at,
                )
            ]

            sess_qid = qualify_id(ADAPTER, "hub_session", proj_key)
            attrs: dict[str, Any] = {
                "display_name": display_name,
                "environment": env_name,
                "run_id": run_id,
                "preferred_agent": preferred_agent,
            }
            if repo_id:
                attrs["repo_id"] = repo_id
            if updated_at:
                attrs["updated_at"] = updated_at

            entities.append(
                Entity(
                    id=sess_qid,
                    adapter=ADAPTER,
                    kind="hub_session",
                    native_id=proj_key,
                    label=f"session:{display_name}",
                    status="active",
                    provenance="observed",
                    attrs=attrs,
                    evidence=ev,
                )
            )

            # Link session to host server in config/servers.json
            mapped_srv = env_aliases.get(env_name.lower(), env_name)
            matched_srv = srv_lower.get(mapped_srv.lower())
            srv_target = matched_srv or mapped_srv
            conduits.append(
                Conduit(
                    id=f"{ADAPTER}:host:{proj_key}->{srv_target}",
                    adapter=ADAPTER,
                    relation="runs_on_host",
                    lens="dependency",
                    source_id=sess_qid,
                    target_id=qualify_id(SRV_ADAPTER, "server", srv_target),
                    provenance="observed",
                    resolution="resolved" if matched_srv else "unresolved",
                    attrs={"environment": env_name},
                    evidence=ev,
                )
            )

            # Link session to workspace when projectKey or repoId matches a registered workspace
            candidates = [proj_key]
            if repo_id:
                candidates.append(repo_id.split("/")[-1])
            matched_ws = next((ws_lower[c.lower()] for c in candidates if c.lower() in ws_lower), None)
            if matched_ws:
                conduits.append(
                    Conduit(
                        id=f"{ADAPTER}:ws:{proj_key}->{matched_ws}",
                        adapter=ADAPTER,
                        relation="tracks_workspace",
                        lens="containment",
                        source_id=sess_qid,
                        target_id=qualify_id(WS_ADAPTER, "workspace", matched_ws),
                        provenance="observed",
                        resolution="resolved",
                        evidence=ev,
                    )
                )

            pulses.append(
                Pulse(
                    id=f"{ADAPTER}:session:{proj_key}",
                    adapter=ADAPTER,
                    band="sample",
                    subject_id=sess_qid,
                    kind="hub-session",
                    status="active",
                    observed_at=now,
                    source_time=updated_at,
                    provenance="observed",
                    metrics={
                        "environment": env_name,
                        "preferred_agent": preferred_agent,
                        "run_id": run_id,
                    },
                    evidence=ev,
                )
            )
        except ValidationError:
            errors += 1

    cov = SourceCoverage(
        source=SOURCE,
        status="ok" if errors == 0 else "degraded",
        observed_at=now,
        record_count=len(entities),
        error_count=errors,
        note="Read-only projection of hub/projects.sqlite (worktree paths excluded)",
    )
    return AdapterBatch(source=SOURCE, coverage=cov, entities=entities, conduits=conduits, pulses=pulses)

"""Read-only adapter for config/workspaces.json."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    EvidenceHandle,
    SourceCoverage,
    Space,
    ValidationError,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "workspaces"
SOURCE = "workspaces-registry"
VALID_STATUSES = frozenset({"active", "planned", "legacy", "deprecated"})


def _safe_str(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    return cleaned[:max_len]


def collect_workspaces(
    registry_path: Path,
    *,
    observed_at: str | None = None,
) -> tuple[AdapterBatch, set[str]]:
    """Read workspace inventory and return (AdapterBatch, set_of_registered_names)."""
    now = observed_at or utc_now_iso()
    if not registry_path.exists():
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=["workspace registry file missing"],
            note="workspaces.json not found at configured operator root",
        )
        return AdapterBatch(source=SOURCE, coverage=cov), set()

    try:
        raw_bytes = registry_path.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        data = json.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=[f"registry parse failed: {type(exc).__name__}"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov), set()

    raw_workspaces = data.get("workspaces") if isinstance(data, dict) else None
    if not isinstance(raw_workspaces, dict):
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=0,
            error_count=1,
            gaps=["workspaces key missing or non-object"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov), set()

    spaces: list[Space] = []
    registered_names: set[str] = set()
    errors = 0

    for ws_key in sorted(raw_workspaces.keys()):
        entry = raw_workspaces.get(ws_key)
        if not isinstance(entry, dict) or not isinstance(ws_key, str) or not ws_key.strip():
            errors += 1
            continue
        try:
            space_id = qualify_id(ADAPTER, "workspace", ws_key)
            status_raw = str(entry.get("status", "unknown")).strip().lower()
            status = status_raw if status_raw in VALID_STATUSES else "unknown"
            project = _safe_str(entry.get("project"), 96) or ws_key[:96]
            role = _safe_str(entry.get("role"), 160)
            team = _safe_str(entry.get("team"), 32)
            migration_status = _safe_str(entry.get("migration_status"), 64)
            aliases_raw = entry.get("aliases")
            aliases: list[str] = []
            if isinstance(aliases_raw, list):
                for a in aliases_raw[:12]:
                    sa = _safe_str(a, 64)
                    if sa:
                        aliases.append(sa)

            attrs: dict[str, Any] = {
                "project": project,
                "has_local_path": bool(_safe_str(entry.get("path"), 512)),
            }
            if role:
                attrs["role"] = role
            if team:
                attrs["team"] = team
            if aliases:
                attrs["aliases"] = aliases
            if migration_status:
                attrs["migration_status"] = migration_status

            evidence = [
                EvidenceHandle(
                    source=SOURCE,
                    locator=f"config/workspaces.json#workspaces/{ws_key}",
                    observed_at=now,
                    content_sha256=digest,
                )
            ]
            spaces.append(
                Space(
                    id=space_id,
                    adapter=ADAPTER,
                    kind="workspace",
                    native_id=ws_key,
                    label=ws_key[:128],
                    status=status,
                    provenance="configured",
                    attrs=attrs,
                    evidence=evidence,
                )
            )
            registered_names.add(ws_key)
        except ValidationError:
            errors += 1

    cov = SourceCoverage(
        source=SOURCE,
        status="ok" if errors == 0 else "degraded",
        observed_at=now,
        watermark=digest[:16],
        record_count=len(spaces),
        error_count=errors,
    )
    return AdapterBatch(source=SOURCE, coverage=cov, spaces=spaces), registered_names

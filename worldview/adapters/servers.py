"""Read-only adapter for config/servers.json."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    Conduit,
    EvidenceHandle,
    SourceCoverage,
    Space,
    ValidationError,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "servers"
SOURCE = "servers-registry"
WS_ADAPTER = "workspaces"


def _safe_str(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned[:max_len] if cleaned else None


def collect_servers(
    servers_path: Path,
    *,
    registered_workspaces: set[str],
    observed_at: str | None = None,
) -> AdapterBatch:
    """Read server inventory and emit Space landmarks + configured workspace conduits."""
    now = observed_at or utc_now_iso()
    if not servers_path.exists():
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=["servers.json not found at configured operator root"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    try:
        raw_bytes = servers_path.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        data = json.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=None,
            error_count=1,
            gaps=[f"servers.json parse failed: {type(exc).__name__}"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    raw_servers = data.get("servers") if isinstance(data, dict) else None
    if not isinstance(raw_servers, dict):
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=0,
            error_count=1,
            gaps=["servers key missing or non-object"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    spaces: list[Space] = []
    conduits: list[Conduit] = []
    errors = 0

    for alias in sorted(raw_servers.keys()):
        entry = raw_servers.get(alias)
        if not isinstance(entry, dict) or not isinstance(alias, str) or not alias.strip():
            errors += 1
            continue
        try:
            server_id = qualify_id(ADAPTER, "server", alias)
            status = _safe_str(entry.get("status"), 32) or "unknown"
            environment = _safe_str(entry.get("environment"), 32) or "unknown"
            provider = _safe_str(entry.get("provider"), 32) or "unknown"
            anchoring = entry.get("anchoring") if isinstance(entry.get("anchoring"), dict) else {}
            role = _safe_str(anchoring.get("role"), 64)
            host_label = _safe_str(entry.get("host"), 64)

            attrs: dict[str, Any] = {
                "environment": environment,
                "provider": provider,
            }
            if role:
                attrs["anchoring_role"] = role
            if host_label:
                attrs["host_label"] = host_label

            evidence = [
                EvidenceHandle(
                    source=SOURCE,
                    locator=f"config/servers.json#servers/{alias}",
                    observed_at=now,
                    content_sha256=digest,
                )
            ]
            spaces.append(
                Space(
                    id=server_id,
                    adapter=ADAPTER,
                    kind="server",
                    native_id=alias,
                    label=alias[:128],
                    status=status,
                    provenance="configured",
                    attrs=attrs,
                    evidence=evidence,
                )
            )

            ws_list = entry.get("workspaces")
            if isinstance(ws_list, list):
                for ws_name in ws_list[:24]:
                    ws_clean = _safe_str(ws_name, 128)
                    if not ws_clean:
                        continue
                    target_id = qualify_id(WS_ADAPTER, "workspace", ws_clean)
                    resolution = "resolved" if ws_clean in registered_workspaces else "unresolved"
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:serves:{alias}->{ws_clean}",
                            adapter=ADAPTER,
                            relation="serves_workspace",
                            lens="dependency",
                            source_id=server_id,
                            target_id=target_id,
                            provenance="configured",
                            resolution=resolution,
                            attrs={"environment": environment},
                            evidence=evidence,
                        )
                    )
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
    return AdapterBatch(source=SOURCE, coverage=cov, spaces=spaces, conduits=conduits)

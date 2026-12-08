"""Read-only adapter for the local memory sidecar /health surface."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from worldview.model import (
    AdapterBatch,
    Entity,
    EvidenceHandle,
    Pulse,
    SourceCoverage,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "memory-sidecar"
SOURCE = "memory-sidecar"
SIDECAR_ENTITY_ID = qualify_id(ADAPTER, "service", "local-sidecar")

_VALID_HEALTH_STATES = frozenset({"ok", "healthy", "degraded", "unhealthy", "unavailable", "unknown"})
# Known top-level contract omits quarantined and replayed totals (KTD2); always surface as unavailable.
_UNAVAILABLE_METRICS = ["quarantined_outbox", "replayed_total"]


def _bounded_int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and 0 <= val <= 10_000_000:
        return val
    return None


def _norm_state(val: Any) -> str:
    if isinstance(val, bool):
        return "ok" if val else "unavailable"
    if isinstance(val, str):
        low = val.strip().lower()
        if low in _VALID_HEALTH_STATES:
            return low
        if low in ("up", "ready", "reachable"):
            return "ok"
        if low in ("down", "offline", "error", "unreachable"):
            return "unavailable"
    return "unknown"


def parse_sidecar_health_payload(
    payload: Any,
    *,
    observed_at: str | None = None,
) -> AdapterBatch:
    """Project a sanitized sidecar /health JSON object without leaking upstream details."""
    now = observed_at or utc_now_iso()
    ev = EvidenceHandle(source=SOURCE, locator="memory-sidecar:/health", observed_at=now)

    if not isinstance(payload, dict):
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=0,
            error_count=1,
            unavailable_metrics=["pending_outbox", "replaying_outbox", "cached_recalls", *_UNAVAILABLE_METRICS],
            gaps=["malformed sidecar /health response"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    pending = _bounded_int(payload.get("pending_outbox"))
    replaying = _bounded_int(payload.get("replaying_outbox"))
    cached = _bounded_int(payload.get("cached_recalls"))

    local_state = _norm_state(payload.get("status") if "status" in payload else payload.get("ok"))
    upstream_raw = payload.get("upstream_ok") if "upstream_ok" in payload else payload.get("upstream_status")
    if upstream_raw is None and isinstance(payload.get("upstream"), dict):
        upstream_raw = payload["upstream"].get("ok") if "ok" in payload["upstream"] else payload["upstream"].get("status")
    upstream_state = _norm_state(upstream_raw)

    unavailable = list(_UNAVAILABLE_METRICS)
    if pending is None:
        unavailable.append("pending_outbox")
    if replaying is None:
        unavailable.append("replaying_outbox")
    if cached is None:
        unavailable.append("cached_recalls")

    overall = "ok" if local_state in ("ok", "healthy") and upstream_state in ("ok", "healthy") else "degraded"
    attrs: dict[str, Any] = {
        "local_status": local_state,
        "upstream_status": upstream_state,
        "pending_outbox": pending,
        "replaying_outbox": replaying,
        "cached_recalls": cached,
        "unavailable_metrics": unavailable,
        "sampling_note": "Aggregate counters only; never proves individual run delivery or recall",
    }

    entity = Entity(
        id=SIDECAR_ENTITY_ID,
        adapter=ADAPTER,
        kind="memory_sidecar",
        native_id="local-sidecar",
        label="Memory Sidecar",
        status=overall,
        provenance="observed",
        attrs=attrs,
        evidence=[ev],
    )
    pulse = Pulse(
        id=f"{ADAPTER}:sample:{now}",
        adapter=ADAPTER,
        band="sample",
        subject_id=SIDECAR_ENTITY_ID,
        kind="sidecar-health",
        status=overall,
        observed_at=now,
        provenance="observed",
        metrics={
            "local_status": local_state,
            "upstream_status": upstream_state,
            "pending_outbox": pending,
            "replaying_outbox": replaying,
            "cached_recalls": cached,
        },
        evidence=[ev],
    )
    cov = SourceCoverage(
        source=SOURCE,
        status=overall,
        observed_at=now,
        record_count=1,
        error_count=0,
        unavailable_metrics=unavailable,
        note="Sampled aggregate health; quarantined and replayed totals are not exposed by current sidecar contract",
    )
    return AdapterBatch(source=SOURCE, coverage=cov, entities=[entity], pulses=[pulse])


def collect_sidecar_health(
    url: str = "http://127.0.0.1:17890/health",
    *,
    timeout_s: float = 1.5,
    observed_at: str | None = None,
) -> AdapterBatch:
    """Poll the local memory sidecar /health endpoint with strict timeout and loopback guard."""
    now = observed_at or utc_now_iso()
    ev = EvidenceHandle(source=SOURCE, locator="memory-sidecar:/health", observed_at=now)
    if not url.startswith(("http://127.0.0.1:", "http://localhost:")):
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            unavailable_metrics=["pending_outbox", "replaying_outbox", "cached_recalls", *_UNAVAILABLE_METRICS],
            gaps=["refused non-loopback sidecar URL"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    req = Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read(32768)
            payload = json.loads(raw.decode("utf-8"))
        return parse_sidecar_health_payload(payload, observed_at=now)
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        unavailable = ["pending_outbox", "replaying_outbox", "cached_recalls", *_UNAVAILABLE_METRICS]
        entity = Entity(
            id=SIDECAR_ENTITY_ID,
            adapter=ADAPTER,
            kind="memory_sidecar",
            native_id="local-sidecar",
            label="Memory Sidecar",
            status="unavailable",
            provenance="observed",
            attrs={
                "local_status": "unavailable",
                "upstream_status": "unknown",
                "pending_outbox": None,
                "replaying_outbox": None,
                "cached_recalls": None,
                "unavailable_metrics": unavailable,
                "reason": type(exc).__name__,
            },
            evidence=[ev],
        )
        pulse = Pulse(
            id=f"{ADAPTER}:sample:{now}",
            adapter=ADAPTER,
            band="sample",
            subject_id=SIDECAR_ENTITY_ID,
            kind="sidecar-health",
            status="unavailable",
            observed_at=now,
            provenance="observed",
            metrics={"local_status": "unavailable", "upstream_status": "unknown"},
            evidence=[ev],
        )
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            unavailable_metrics=unavailable,
            gaps=[f"sidecar unreachable ({type(exc).__name__})"],
            note="Unavailable is distinct from zero; sidecar not running or unreachable on loopback",
        )
        return AdapterBatch(source=SOURCE, coverage=cov, entities=[entity], pulses=[pulse])

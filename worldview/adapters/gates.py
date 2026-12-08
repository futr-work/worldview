"""Read-only adapter for configured governance hooks."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from worldview.model import (
    AdapterBatch,
    Entity,
    EvidenceHandle,
    SourceCoverage,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "governance"
SOURCE = "governance-gates"

_HOOK_RE = re.compile(r"""pi\.on\(\s*["']([A-Za-z0-9_.-]+)["']""")

_HOOK_DESCRIPTIONS: dict[str, str] = {
    "tool_call": "Tool admission gate (restricted roles & approval binding)",
    "before_provider_request": "Model routing, credential & schema gate",
    "auto_retry_start": "Provider retry boundary hook",
    "turn_end": "Turn completion evidence hook",
    "input": "Operator input & Vibe mode routing hook",
    "session_start": "Session initialization governance hook",
    "before_agent_start": "Pre-agent execution fence",
    "session_stop": "Session shutdown & receipt capture hook",
}


def collect_governance_gates(
    extension_path: Path,
    *,
    observed_at: str | None = None,
) -> AdapterBatch:
    """Extract configured governance hooks statically without claiming witnessed run traversals."""
    now = observed_at or utc_now_iso()
    if not extension_path.exists():
        cov = SourceCoverage(
            source=SOURCE,
            status="unavailable",
            observed_at=now,
            record_count=None,
            error_count=1,
            unavailable_metrics=["witnessed_gate_encounters"],
            gaps=["governance-gates.ts not found"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    try:
        raw_bytes = extension_path.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        text = raw_bytes.decode("utf-8", errors="replace")
    except OSError as exc:
        cov = SourceCoverage(
            source=SOURCE,
            status="degraded",
            observed_at=now,
            record_count=None,
            error_count=1,
            unavailable_metrics=["witnessed_gate_encounters"],
            gaps=[f"governance extension read failed: {type(exc).__name__}"],
        )
        return AdapterBatch(source=SOURCE, coverage=cov)

    hooks_found: list[tuple[str, int]] = []
    seen: set[str] = set()
    for line_no, line in enumerate(text.splitlines(), start=1):
        for match in _HOOK_RE.finditer(line):
            hook_name = match.group(1)
            if hook_name not in seen:
                seen.add(hook_name)
                hooks_found.append((hook_name, line_no))

    entities: list[Entity] = []
    for hook_name, line_no in sorted(hooks_found, key=lambda x: x[0]):
        qid = qualify_id(ADAPTER, "gate", hook_name)
        ev = EvidenceHandle(
            source=SOURCE,
            locator=f"config/governance-gates.ts#L{line_no}:{hook_name}",
            observed_at=now,
            content_sha256=digest,
        )
        entities.append(
            Entity(
                id=qid,
                adapter=ADAPTER,
                kind="governance_gate",
                native_id=hook_name,
                label=f"gate:{hook_name}",
                version=digest[:12],
                status="configured",
                provenance="configured",
                attrs={
                    "hook_id": hook_name,
                    "description": _HOOK_DESCRIPTIONS.get(hook_name, "Configured governance hook"),
                    "witnessed_encounters": "unavailable",
                    "traversal_evidence": "configured_only_no_per_run_gate_log",
                },
                evidence=[ev],
            )
        )

    cov = SourceCoverage(
        source=SOURCE,
        status="ok" if entities else "degraded",
        observed_at=now,
        watermark=digest[:16],
        record_count=len(entities),
        error_count=0 if entities else 1,
        unavailable_metrics=["witnessed_gate_encounters"],
        gaps=[] if entities else ["no pi.on() hooks matched; possible mapping drift"],
        note="Static configured hooks only; witnessed per-run gate outcomes require producer support",
    )
    return AdapterBatch(source=SOURCE, coverage=cov, entities=entities)

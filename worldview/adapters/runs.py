"""Read-only incremental adapter for WORLDVIEW_RUNTIME_ROOT/runs/index.jsonl."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from worldview.model import (
    AdapterBatch,
    Conduit,
    Conflict,
    Entity,
    EvidenceHandle,
    Pulse,
    SourceCoverage,
    Space,
    ValidationError,
    qualify_id,
    utc_now_iso,
)

ADAPTER = "runs"
SOURCE = "runs-index"
WS_ADAPTER = "workspaces"

MAX_LINE_BYTES = 65536
_SAFE_MEM_REF_RE = re.compile(r"^[A-Za-z0-9._:/-]{2,96}$")

# Strictly allowlisted scalar metadata fields copied from receipts into safe attrs.
_ALLOWED_STR_FIELDS = (
    "kind",
    "role",
    "runner",
    "provider",
    "family",
    "family_assertion",
    "auth_state",
    "command",
    "status",
    "model_selector",
    "model_effort",
    "budget_class",
    "actual_identity_state",
    "actual_identity_reason",
    "actual_model",
    "actual_provider",
    "observed_failure_category",
    "observed_failure_code",
    "observed_stop_reason",
    "different_family_from",
    "routing_reason",
    "invocation_mode",
    "launcher_host",
    "reviewed_commit",
    "cli_version",
)
_ALLOWED_NUM_FIELDS = ("exit_code", "duration_s", "output_chars", "observed_event_count")
_ALLOWED_BOOL_FIELDS = ("output_present", "actual_model_matches_selected")


def _safe_short_str(val: Any, max_len: int = 128) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = " ".join(val.split())
    if not cleaned:
        return None
    # Drop anything that looks like a host filesystem path or secret.
    if "/Users/" in cleaned or "/home/" in cleaned or "/var/" in cleaned or "/private/" in cleaned:
        return None
    return cleaned[:max_len]


class RunsAdapter:
    """Reads runs/index.jsonl with generation/offset tracking, rotation detection, and dedup."""

    def __init__(self, index_path: Path, *, include_all_kinds: bool = False) -> None:
        self.index_path = index_path
        self.include_all_kinds = include_all_kinds
        self._inode: int | None = None
        self._offset: int = 0
        self._line_no: int = 0
        self._records: dict[str, dict[str, Any]] = {}
        self._record_lines: dict[str, int] = {}
        self._conflicts: list[Conflict] = []
        self._error_count: int = 0
        self._gaps: list[str] = []

    def _reset_file_state(self, reason: str) -> None:
        self._offset = 0
        self._line_no = 0
        self._records.clear()
        self._record_lines.clear()
        self._gaps.append(reason)
        if len(self._gaps) > 16:
            self._gaps = self._gaps[-16:]

    def collect(
        self,
        *,
        registered_workspaces: set[str],
        observed_at: str | None = None,
    ) -> AdapterBatch:
        now = observed_at or utc_now_iso()
        if not self.index_path.exists():
            cov = SourceCoverage(
                source=SOURCE,
                status="unavailable",
                observed_at=now,
                record_count=None,
                error_count=1,
                gaps=["runs/index.jsonl not found"],
            )
            return AdapterBatch(source=SOURCE, coverage=cov)

        try:
            st = os.stat(self.index_path)
        except OSError as exc:
            cov = SourceCoverage(
                source=SOURCE,
                status="unavailable",
                observed_at=now,
                record_count=None,
                error_count=1,
                gaps=[f"stat failed: {type(exc).__name__}"],
            )
            return AdapterBatch(source=SOURCE, coverage=cov)

        if self._inode is not None and st.st_ino != self._inode:
            self._reset_file_state(f"file rotated at {now}")
        elif st.st_size < self._offset:
            self._reset_file_state(f"file truncated at {now}")
        self._inode = st.st_ino

        try:
            with self.index_path.open("rb") as fh:
                fh.seek(self._offset)
                while True:
                    line_start = fh.tell()
                    raw_line = fh.readline(MAX_LINE_BYTES + 1)
                    if not raw_line:
                        break
                    if not raw_line.endswith(b"\n"):
                        # Partial/unterminated trailing line: wait for producer flush unless oversized.
                        if len(raw_line) > MAX_LINE_BYTES:
                            self._error_count += 1
                            self._gaps.append(f"oversized line skipped at byte {line_start}")
                            # Drain remainder of oversized line
                            while True:
                                chunk = fh.readline(MAX_LINE_BYTES)
                                if not chunk or chunk.endswith(b"\n"):
                                    break
                            self._line_no += 1
                            self._offset = fh.tell()
                        else:
                            fh.seek(line_start)
                            break
                        continue

                    self._line_no += 1
                    self._offset = fh.tell()
                    if len(raw_line) > MAX_LINE_BYTES:
                        self._error_count += 1
                        self._gaps.append(f"oversized line skipped at line {self._line_no}")
                        continue

                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        parsed = json.loads(stripped.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._error_count += 1
                        continue
                    if not isinstance(parsed, dict):
                        self._error_count += 1
                        continue

                    kind = str(parsed.get("kind") or "unknown").strip()
                    if not self.include_all_kinds and kind != "model-invocation":
                        continue

                    rec_id = _safe_short_str(parsed.get("id"), 128)
                    if not rec_id:
                        rec_id = f"line-{self._line_no}-{hashlib.sha256(stripped).hexdigest()[:10]}"

                    normalized = self._extract_safe_record(parsed, rec_id)
                    if rec_id in self._records:
                        prev = self._records[rec_id]
                        for conflict_key in ("status", "exit_code", "workspace", "provider", "family"):
                            if prev.get(conflict_key) != normalized.get(conflict_key):
                                self._conflicts.append(
                                    Conflict(
                                        subject_id=qualify_id(ADAPTER, "run", rec_id),
                                        field=conflict_key,
                                        values=[prev.get(conflict_key), normalized.get(conflict_key)],
                                        observed_at=now,
                                    )
                                )
                    else:
                        self._records[rec_id] = normalized
                        self._record_lines[rec_id] = self._line_no
        except OSError as exc:
            self._error_count += 1
            self._gaps.append(f"read error: {type(exc).__name__}")

        return self._build_batch(registered_workspaces=registered_workspaces, observed_at=now)

    def _extract_safe_record(self, raw: dict[str, Any], rec_id: str) -> dict[str, Any]:
        out: dict[str, Any] = {"id": rec_id}
        out["created_at"] = _safe_short_str(raw.get("created_at"), 64)
        out["started_at"] = _safe_short_str(raw.get("started_at"), 64)
        out["ended_at"] = _safe_short_str(raw.get("ended_at"), 64)
        out["workspace"] = _safe_short_str(raw.get("workspace"), 128)
        out["parent_run_id"] = _safe_short_str(raw.get("parent_run_id"), 128)
        out["root_session_id"] = _safe_short_str(raw.get("root_session_id"), 128)
        out["agent_session_id"] = _safe_short_str(raw.get("agent_session_id"), 128)

        for k in _ALLOWED_STR_FIELDS:
            v = _safe_short_str(raw.get(k), 128)
            if v is not None:
                out[k] = v
        for k in _ALLOWED_NUM_FIELDS:
            v = raw.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = v
        for k in _ALLOWED_BOOL_FIELDS:
            v = raw.get(k)
            if isinstance(v, bool):
                out[k] = v

        # Sanitized failure summary (keep only short category/code, never arbitrary raw stderr/paths)
        fail_reason = _safe_short_str(raw.get("failure_reason"), 120)
        if fail_reason:
            out["failure_reason"] = fail_reason

        # Optional declared memory references (only accept safe ID tokens; never prove retrieval)
        mem_refs_raw = raw.get("input_memory_refs")
        if isinstance(mem_refs_raw, list):
            safe_refs: list[str] = []
            for item in mem_refs_raw[:16]:
                if isinstance(item, str) and _SAFE_MEM_REF_RE.match(item.strip()):
                    safe_refs.append(item.strip())
            if safe_refs:
                out["input_memory_refs"] = safe_refs
        return out

    def _build_batch(self, *, registered_workspaces: set[str], observed_at: str) -> AdapterBatch:
        spaces: list[Space] = []
        entities: list[Entity] = []
        conduits: list[Conduit] = []
        pulses: list[Pulse] = []

        unregistered_ws_seen: set[str] = set()
        sessions_seen: dict[str, EvidenceHandle] = {}
        known_run_ids = set(self._records.keys())
        oldest_ts: str | None = None

        for rec_id in sorted(self._records.keys()):
            rec = self._records[rec_id]
            line_no = self._record_lines.get(rec_id, 0)
            source_time = rec.get("created_at") or rec.get("started_at")
            if source_time and (oldest_ts is None or source_time < oldest_ts):
                oldest_ts = source_time

            ev = EvidenceHandle(
                source=SOURCE,
                locator=f"runs/index.jsonl#line:{line_no}",
                observed_at=observed_at,
                source_time=source_time,
            )

            try:
                run_qid = qualify_id(ADAPTER, "run", rec_id)
                ws_name = rec.get("workspace")
                status = str(rec.get("status") or "unknown").strip().lower() or "unknown"
                role = rec.get("role") or "unspecified"
                provider = rec.get("provider") or "unknown"
                family = rec.get("family") or "unknown"

                attrs: dict[str, Any] = {
                    "kind": rec.get("kind", "model-invocation"),
                    "role": role,
                    "provider": provider,
                    "family": family,
                    "workspace_claimed": ws_name or "unknown",
                    "workspace_registration": (
                        "registered"
                        if ws_name and ws_name in registered_workspaces
                        else ("unregistered" if ws_name else "unknown")
                    ),
                    "parentage": (
                        "resolved"
                        if rec.get("parent_run_id") and rec["parent_run_id"] in known_run_ids
                        else ("unresolved" if rec.get("parent_run_id") else "unknown")
                    ),
                }
                for opt_key in (
                    "runner",
                    "command",
                    "exit_code",
                    "duration_s",
                    "model_selector",
                    "model_effort",
                    "actual_model",
                    "actual_provider",
                    "actual_identity_state",
                    "actual_identity_reason",
                    "observed_failure_category",
                    "observed_failure_code",
                    "observed_stop_reason",
                    "failure_reason",
                    "different_family_from",
                    "launcher_host",
                    "reviewed_commit",
                    "cli_version",
                    "root_session_id",
                    "agent_session_id",
                ):
                    if rec.get(opt_key) is not None:
                        attrs[opt_key] = rec[opt_key]

                ws_space_id: str | None = None
                if ws_name:
                    ws_space_id = qualify_id(WS_ADAPTER, "workspace", ws_name)
                    if ws_name not in registered_workspaces and ws_name not in unregistered_ws_seen:
                        unregistered_ws_seen.add(ws_name)
                        spaces.append(
                            Space(
                                id=ws_space_id,
                                adapter=ADAPTER,
                                kind="workspace",
                                native_id=ws_name,
                                label=f"{ws_name} (unregistered)",
                                status="unregistered",
                                provenance="observed",
                                attrs={"registered": False, "workspace_name": ws_name},
                                evidence=[ev],
                            )
                        )
                    ws_evidence = [ev]
                    if ws_name in registered_workspaces:
                        ws_evidence.append(
                            EvidenceHandle(
                                source="workspaces-registry",
                                locator=f"config/workspaces.json#workspaces/{ws_name}",
                                observed_at=observed_at,
                            )
                        )
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:targets:{rec_id}->{ws_name}",
                            adapter=ADAPTER,
                            relation="targets_workspace",
                            lens="containment",
                            source_id=run_qid,
                            target_id=ws_space_id,
                            provenance="observed",
                            resolution="resolved" if ws_name in registered_workspaces else "unresolved",
                            attrs={"registered": ws_name in registered_workspaces},
                            evidence=ws_evidence,
                        )
                    )

                label = f"{role}:{rec_id[:18]}"
                entities.append(
                    Entity(
                        id=run_qid,
                        adapter=ADAPTER,
                        kind="run",
                        native_id=rec_id,
                        label=label[:128],
                        status=status,
                        provenance="observed",
                        space_id=ws_space_id,
                        attrs=attrs,
                        evidence=[ev],
                    )
                )

                # Explicit parentage conduit only when parent_run_id is explicitly named (R3)
                parent_id = rec.get("parent_run_id")
                if parent_id:
                    parent_qid = qualify_id(ADAPTER, "run", parent_id)
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:parent:{rec_id}->{parent_id}",
                            adapter=ADAPTER,
                            relation="child_of_run",
                            lens="execution",
                            source_id=run_qid,
                            target_id=parent_qid,
                            provenance="observed",
                            resolution="resolved" if parent_id in known_run_ids else "unresolved",
                            evidence=[ev],
                        )
                    )

                # Session membership stays distinct from run parentage (R1)
                root_sess = rec.get("root_session_id")
                if root_sess:
                    sess_qid = qualify_id(ADAPTER, "session", root_sess)
                    if root_sess not in sessions_seen:
                        sessions_seen[root_sess] = ev
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:session:{rec_id}->{root_sess}",
                            adapter=ADAPTER,
                            relation="member_of_session",
                            lens="execution",
                            source_id=run_qid,
                            target_id=sess_qid,
                            provenance="observed",
                            resolution="resolved",
                            evidence=[ev],
                        )
                    )

                # Declared memory inputs (R7: declaration only, never proves retrieval)
                for mem_ref in rec.get("input_memory_refs") or []:
                    mem_qid = qualify_id("memory-plane", "memory_ref", mem_ref)
                    conduits.append(
                        Conduit(
                            id=f"{ADAPTER}:declares_mem:{rec_id}->{mem_ref}",
                            adapter=ADAPTER,
                            relation="declares_memory_input",
                            lens="memory",
                            source_id=run_qid,
                            target_id=mem_qid,
                            provenance="observed",
                            resolution="unresolved",
                            attrs={"declaration_only": True},
                            evidence=[ev],
                        )
                    )

                # Receipt timeline band pulse (R4)
                pulse_metrics: dict[str, Any] = {
                    "role": role,
                    "provider": provider,
                    "family": family,
                    "workspace": ws_name or "unknown",
                }
                if rec.get("exit_code") is not None:
                    pulse_metrics["exit_code"] = rec["exit_code"]
                if rec.get("duration_s") is not None:
                    pulse_metrics["duration_s"] = rec["duration_s"]
                if rec.get("observed_failure_category") is not None:
                    pulse_metrics["failure_category"] = rec["observed_failure_category"]

                pulses.append(
                    Pulse(
                        id=f"{ADAPTER}:pulse:{rec_id}",
                        adapter=ADAPTER,
                        band="receipt",
                        subject_id=run_qid,
                        kind=str(rec.get("kind") or "model-invocation"),
                        status=status,
                        observed_at=observed_at,
                        source_time=source_time,
                        provenance="observed",
                        metrics=pulse_metrics,
                        evidence=[ev],
                    )
                )
            except ValidationError:
                self._error_count += 1

        for root_sess, sess_ev in sorted(sessions_seen.items()):
            sess_qid = qualify_id(ADAPTER, "session", root_sess)
            entities.append(
                Entity(
                    id=sess_qid,
                    adapter=ADAPTER,
                    kind="session",
                    native_id=root_sess,
                    label=f"session:{root_sess[:20]}",
                    status="observed",
                    provenance="observed",
                    attrs={"session_scope": "root_session"},
                    evidence=[sess_ev],
                )
            )

        cov = SourceCoverage(
            source=SOURCE,
            status="ok" if self._error_count == 0 else "degraded",
            observed_at=observed_at,
            oldest_retained_at=oldest_ts,
            watermark=f"ino:{self._inode}:off:{self._offset}:lines:{self._line_no}",
            record_count=len(self._records),
            error_count=self._error_count,
            gaps=list(self._gaps),
        )
        return AdapterBatch(
            source=SOURCE,
            coverage=cov,
            spaces=spaces,
            entities=entities,
            conduits=conduits,
            pulses=pulses,
            conflicts=list(self._conflicts),
        )

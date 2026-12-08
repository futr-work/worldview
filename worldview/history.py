"""Single-reducer immutable revision store and bounded replay buffer (KTD4)."""

from __future__ import annotations

import copy
import secrets
import threading
from collections import deque
from typing import Any

from worldview import LAYOUT_VERSION, SCHEMA_VERSION
from worldview.model import (
    Conduit,
    Conflict,
    Entity,
    Pulse,
    SourceCoverage,
    Space,
    Tombstone,
    utc_now_iso,
    validate_snapshot_dict,
)


class ProjectionStore:
    """Holds coherent immutable snapshots and bounded ordered deltas for replay and SSE."""

    def __init__(self, *, max_revisions: int = 64, max_pulses: int = 400) -> None:
        self._lock = threading.RLock()
        self.epoch = f"ep-{secrets.token_hex(6)}"
        self.max_revisions = max(4, max_revisions)
        self.max_pulses = max(32, max_pulses)
        self._revision = 0
        self._snapshots: deque[dict[str, Any]] = deque(maxlen=self.max_revisions)
        self._deltas: deque[dict[str, Any]] = deque(maxlen=self.max_revisions)
        self._sample_pulses: deque[dict[str, Any]] = deque(maxlen=120)
        self._known_ids: set[str] = set()
        self._tombstones: dict[str, Tombstone] = {}

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    def commit(
        self,
        *,
        spaces: list[Space],
        entities: list[Entity],
        conduits: list[Conduit],
        pulses: list[Pulse],
        coverage: list[SourceCoverage],
        conflicts: list[Conflict],
        observed_at: str | None = None,
    ) -> dict[str, Any]:
        """Reduce one coherent observation pass into a new immutable revision."""
        now = observed_at or utc_now_iso()
        with self._lock:
            # Merge spaces/entities/conduits by ID (prefer configured/registered over observed fallback).
            space_map: dict[str, Space] = {}
            for sp in spaces:
                prev = space_map.get(sp.id)
                if prev is None or (prev.status == "unregistered" and sp.status != "unregistered"):
                    space_map[sp.id] = sp

            entity_map: dict[str, Entity] = {}
            for ent in entities:
                entity_map[ent.id] = ent

            conduit_map: dict[str, Conduit] = {}
            for cond in conduits:
                conduit_map[cond.id] = cond

            current_ids = set(space_map.keys()) | set(entity_map.keys())
            withdrawn = self._known_ids - current_ids
            for wid in sorted(withdrawn):
                adapter = wid.split(":", 1)[0]
                self._tombstones[wid] = Tombstone(
                    id=wid,
                    adapter=adapter,
                    withdrawn_at=now,
                    reason="absent_from_source_snapshot",
                )
            for reappeared in current_ids & set(self._tombstones.keys()):
                del self._tombstones[reappeared]
            self._known_ids = current_ids

            # Retain sampled pulses across polls in a bounded ring; receipt pulses come from current index.
            receipt_pulses: list[dict[str, Any]] = []
            for p in pulses:
                pdict = p.to_dict()
                if p.band == "sample":
                    self._sample_pulses.append(pdict)
                else:
                    receipt_pulses.append(pdict)

            # Sort receipt pulses newest-first by source_time/observed_at, bounded by max_pulses.
            receipt_pulses.sort(key=lambda item: item.get("source_time") or item.get("observed_at") or "", reverse=True)
            truncated = len(receipt_pulses) > self.max_pulses
            bounded_pulses = receipt_pulses[: self.max_pulses] + list(self._sample_pulses)

            prev_snapshot = self._snapshots[-1] if self._snapshots else None
            next_rev = self._revision + 1

            snapshot: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "epoch": self.epoch,
                "revision": next_rev,
                "layout_version": LAYOUT_VERSION,
                "observed_at": now,
                "spaces": [space_map[k].to_dict() for k in sorted(space_map.keys())],
                "entities": [entity_map[k].to_dict() for k in sorted(entity_map.keys())],
                "conduits": [conduit_map[k].to_dict() for k in sorted(conduit_map.keys())],
                "pulses": bounded_pulses,
                "coverage": [c.to_dict() for c in sorted(coverage, key=lambda x: x.source)],
                "conflicts": [c.to_dict() for c in conflicts[:64]],
                "tombstones": [self._tombstones[k].to_dict() for k in sorted(self._tombstones.keys())][:64],
                "truncated": truncated,
            }
            validate_snapshot_dict(snapshot)

            delta = self._compute_delta(prev_snapshot, snapshot)
            self._revision = next_rev
            self._snapshots.append(snapshot)
            self._deltas.append(delta)
            return copy.deepcopy(snapshot)

    def _compute_delta(self, prev: dict[str, Any] | None, curr: dict[str, Any]) -> dict[str, Any]:
        prev_spaces = {s["id"] for s in prev["spaces"]} if prev else set()
        prev_entities = {e["id"]: e["status"] for e in prev["entities"]} if prev else {}
        curr_spaces = {s["id"] for s in curr["spaces"]}
        curr_entities = {e["id"]: e["status"] for e in curr["entities"]}

        added_spaces = sorted(curr_spaces - prev_spaces)
        added_entities = sorted(set(curr_entities.keys()) - set(prev_entities.keys()))
        status_changed = sorted(
            eid for eid, st in curr_entities.items() if eid in prev_entities and prev_entities[eid] != st
        )
        return {
            "epoch": curr["epoch"],
            "revision": curr["revision"],
            "observed_at": curr["observed_at"],
            "added_spaces": added_spaces,
            "added_entities": added_entities,
            "status_changed_entities": status_changed,
            "space_count": len(curr["spaces"]),
            "entity_count": len(curr["entities"]),
            "conduit_count": len(curr["conduits"]),
            "pulse_count": len(curr["pulses"]),
            "coverage": curr["coverage"],
        }

    def get_snapshot(self, *, revision: int | None = None) -> dict[str, Any] | None:
        with self._lock:
            if not self._snapshots:
                return None
            if revision is None:
                return copy.deepcopy(self._snapshots[-1])
            for snap in self._snapshots:
                if snap["revision"] == revision:
                    return copy.deepcopy(snap)
            return None

    def retained_revisions(self) -> list[int]:
        with self._lock:
            return [snap["revision"] for snap in self._snapshots]

    def get_deltas_since(self, *, cursor_epoch: str, cursor_revision: int) -> dict[str, Any]:
        """Return ordered deltas after cursor, or require resync if epoch/retention broke."""
        with self._lock:
            if cursor_epoch != self.epoch:
                return {
                    "resync_required": True,
                    "reason": "epoch_mismatch",
                    "epoch": self.epoch,
                    "latest_revision": self._revision,
                }
            if not self._deltas:
                return {"resync_required": False, "epoch": self.epoch, "deltas": []}
            oldest_rev = self._deltas[0]["revision"]
            if cursor_revision < oldest_rev - 1:
                return {
                    "resync_required": True,
                    "reason": "retention_exceeded",
                    "epoch": self.epoch,
                    "oldest_retained_revision": oldest_rev,
                    "latest_revision": self._revision,
                }
            deltas = [copy.deepcopy(d) for d in self._deltas if d["revision"] > cursor_revision]
            return {"resync_required": False, "epoch": self.epoch, "deltas": deltas}

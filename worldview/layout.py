"""Deterministic spatial layout allocator with owner-only manifest persistence (KTD3)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from worldview import LAYOUT_VERSION
from worldview.model import Datum, Entity, Space

# Fixed 2D sector rectangles on the operational atlas plane (world units).
SECTORS: dict[str, dict[str, Any]] = {
    "control": {
        "title": "Governance & Memory Control",
        "x": 60,
        "y": 70,
        "w": 700,
        "h": 340,
        "cols": 5,
        "rows": 4,
        "accent": "#c9a25f",
    },
    "fleet": {
        "title": "Fleet & Server Hosts",
        "x": 820,
        "y": 70,
        "w": 1520,
        "h": 340,
        "cols": 8,
        "rows": 3,
        "accent": "#5fa8d3",
    },
    "workspaces_active": {
        "title": "Active Workspaces",
        "x": 60,
        "y": 470,
        "w": 1620,
        "h": 680,
        "cols": 14,
        "rows": 9,
        "accent": "#6ec28b",
    },
    "workspaces_other": {
        "title": "Planned / Legacy / Deprecated",
        "x": 1740,
        "y": 470,
        "w": 600,
        "h": 680,
        "cols": 5,
        "rows": 9,
        "accent": "#8a94a6",
    },
    "unregistered": {
        "title": "Unregistered / Orphan Workspaces",
        "x": 60,
        "y": 1210,
        "w": 700,
        "h": 360,
        "cols": 5,
        "rows": 4,
        "accent": "#e07a5f",
    },
    "runs": {
        "title": "Execution Receipts (Runs)",
        "x": 820,
        "y": 1210,
        "w": 1520,
        "h": 360,
        "cols": 14,
        "rows": 5,
        "accent": "#d97757",
    },
    "factory_pods": {
        "title": "Factory Floor & Pods Mesh",
        "x": 2400,
        "y": 70,
        "w": 620,
        "h": 1500,
        "cols": 3,
        "rows": 10,
        "accent": "#38bdf8",
    },
    "ops_memory": {
        "title": "Ops Catalog, Memory Planes & Local Daemons",
        "x": 60,
        "y": 1630,
        "w": 2960,
        "h": 420,
        "cols": 20,
        "rows": 5,
        "accent": "#a78bfa",
    },
}


def sector_for_space(space: Space) -> str:
    if space.kind == "server":
        return "fleet"
    if space.kind == "workspace":
        if space.status == "unregistered":
            return "unregistered"
        if space.status == "active":
            return "workspaces_active"
        return "workspaces_other"
    if space.kind == "domain":
        return "ops_memory"
    return "workspaces_other"


def sector_for_entity(entity: Entity) -> str:
    if entity.kind in ("governance_gate", "memory_sidecar", "session", "hub_session"):
        return "control"
    if entity.kind == "factory_pod":
        return "factory_pods"
    if entity.kind in ("ops_resource", "memory_surface", "daemon", "database", "channel", "workflow"):
        return "ops_memory"
    if entity.kind == "run":
        return "runs"
    return "control"


class LayoutAllocator:
    """Deterministically allocates and persists stable 2D coordinates per qualified ID."""

    def __init__(self, state_dir: Path, *, layout_version: str = LAYOUT_VERSION) -> None:
        self.state_dir = state_dir
        self.layout_version = layout_version
        self.manifest_path = self.state_dir / "layout-manifest.json"
        self._allocations: dict[str, dict[str, Any]] = {}
        self._occupied: dict[str, set[int]] = {name: set() for name in SECTORS}
        self._ensure_state_dir()
        self._load_manifest()

    def _ensure_state_dir(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.state_dir, 0o700)

    def _load_manifest(self) -> None:
        if not self.manifest_path.exists():
            return
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict) or raw.get("layout_version") != self.layout_version:
            return
        allocs = raw.get("allocations")
        if not isinstance(allocs, dict):
            return
        for qid, rec in allocs.items():
            if not isinstance(rec, dict):
                continue
            sector = rec.get("sector")
            slot = rec.get("slot")
            if sector in SECTORS and isinstance(slot, int) and slot >= 0:
                self._allocations[qid] = rec
                self._occupied[sector].add(slot)

    def _save_manifest(self) -> None:
        self._ensure_state_dir()
        payload = {
            "layout_version": self.layout_version,
            "allocations": dict(sorted(self._allocations.items())),
        }
        encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".layout-manifest-", suffix=".tmp", dir=str(self.state_dir))
        tmp_path = Path(tmp_name)
        try:
            os.chmod(tmp_path, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.manifest_path)
            os.chmod(self.manifest_path, 0o600)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def _slot_to_xy(self, sector_name: str, slot: int) -> tuple[float, float]:
        spec = SECTORS[sector_name]
        cols = spec["cols"]
        rows = spec["rows"]
        pad_x = 48.0
        pad_top = 64.0
        pad_bottom = 30.0
        usable_w = max(100.0, spec["w"] - 2 * pad_x)
        usable_h = max(80.0, spec["h"] - pad_top - pad_bottom)

        # Support overflow gracefully into sub-rows if a sector exceeds nominal capacity.
        layer = slot // (cols * rows)
        in_layer = slot % (cols * rows)
        col = in_layer % cols
        row = in_layer // cols

        step_x = usable_w / max(1, cols - 1) if cols > 1 else 0.0
        step_y = usable_h / max(1, rows - 1) if rows > 1 else 0.0
        x = spec["x"] + pad_x + col * step_x + (layer * 11.0)
        y = spec["y"] + pad_top + row * step_y + (layer * 11.0)
        return round(x, 2), round(y, 2)

    def _allocate_one(self, qid: str, sector_name: str) -> Datum:
        existing = self._allocations.get(qid)
        if existing is not None:
            return Datum(
                sector=existing["sector"],
                x=float(existing["x"]),
                y=float(existing["y"]),
                z=float(existing.get("z", 0.0)),
                layout_version=self.layout_version,
            )

        spec = SECTORS[sector_name]
        capacity = spec["cols"] * spec["rows"]
        digest = hashlib.sha256(f"{self.layout_version}:{sector_name}:{qid}".encode()).digest()
        start_slot = int.from_bytes(digest[:4], "big") % capacity
        occupied = self._occupied[sector_name]

        chosen: int | None = None
        for offset in range(capacity):
            candidate = (start_slot + offset) % capacity
            if candidate not in occupied:
                chosen = candidate
                break
        if chosen is None:
            # Overflow beyond nominal grid capacity: deterministic linear probe above capacity.
            chosen = capacity
            while chosen in occupied:
                chosen += 1

        occupied.add(chosen)
        x, y = self._slot_to_xy(sector_name, chosen)
        self._allocations[qid] = {
            "sector": sector_name,
            "slot": chosen,
            "x": x,
            "y": y,
            "z": 0.0,
        }
        return Datum(sector=sector_name, x=x, y=y, z=0.0, layout_version=self.layout_version)

    def assign_all(self, spaces: list[Space], entities: list[Entity]) -> bool:
        """Assign stable Datums to all spaces and entities; persist atomically if changed."""
        before_count = len(self._allocations)
        # Sort new IDs deterministically before allocating so batch ordering is invariant (KTD3).
        for sp in sorted(spaces, key=lambda item: item.id):
            sp.datum = self._allocate_one(sp.id, sector_for_space(sp))
        for ent in sorted(entities, key=lambda item: item.id):
            ent.datum = self._allocate_one(ent.id, sector_for_entity(ent))
        changed = len(self._allocations) != before_count or not self.manifest_path.exists()
        if changed:
            self._save_manifest()
        return changed

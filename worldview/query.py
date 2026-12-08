"""Shared read-only query engine used by both the browser bridge and headless agents (R5)."""

from __future__ import annotations

import json
from collections import Counter, deque
from typing import Any
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from worldview.layout import SECTORS


def _index_nodes(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {}
    for sp in snapshot.get("spaces", []):
        nodes[sp["id"]] = {"node_type": "space", **sp}
    for ent in snapshot.get("entities", []):
        nodes[ent["id"]] = {"node_type": "entity", **ent}
    return nodes


def build_summary(snapshot: dict[str, Any]) -> dict[str, Any]:
    spaces = snapshot.get("spaces", [])
    entities = snapshot.get("entities", [])
    conduits = snapshot.get("conduits", [])
    pulses = snapshot.get("pulses", [])

    ws_by_status = Counter(s["status"] for s in spaces if s["kind"] == "workspace")
    srv_by_status = Counter(s["status"] for s in spaces if s["kind"] == "server")
    runs = [e for e in entities if e["kind"] == "run"]
    pods = [e for e in entities if e["kind"] == "factory_pod"]
    hub_sessions = [e for e in entities if e["kind"] == "hub_session"]
    runs_by_status = Counter(e["status"] for e in runs)
    failed_runs = [e for e in runs if e["status"] in ("failed", "blocked", "error")]
    unresolved_conduits = [c for c in conduits if c["resolution"] == "unresolved"]

    return {
        "schema_version": snapshot["schema_version"],
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "layout_version": snapshot["layout_version"],
        "observed_at": snapshot["observed_at"],
        "counts": {
            "spaces": len(spaces),
            "entities": len(entities),
            "conduits": len(conduits),
            "pulses": len(pulses),
            "workspaces_by_status": dict(sorted(ws_by_status.items())),
            "servers_by_status": dict(sorted(srv_by_status.items())),
            "factory_pods_total": len(pods),
            "hub_sessions_total": len(hub_sessions),
            "runs_total": len(runs),
            "runs_by_status": dict(sorted(runs_by_status.items())),
            "failed_or_blocked_runs": len(failed_runs),
            "unresolved_conduits": len(unresolved_conduits),
            "conflicts": len(snapshot.get("conflicts", [])),
        },
        "coverage": snapshot.get("coverage", []),
        "sectors": SECTORS,
    }


def _parse_coord_query(needle: str) -> tuple[float, float] | None:
    """Parse coordinate searches like '(1778, 1049.25)' or '1778 1049'."""
    cleaned = needle.strip().lstrip("(").rstrip(")").replace(",", " ")
    parts = [p for p in cleaned.split() if p]
    if len(parts) != 2:
        return None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None


def _flatten_attr_text(attrs: dict[str, Any]) -> str:
    parts: list[str] = []
    for k, v in (attrs or {}).items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            parts.extend(str(item) for item in v[:20] if item is not None)
        else:
            parts.append(str(v))
        parts.append(str(k))
    return " ".join(parts)


def search_items(
    snapshot: dict[str, Any],
    *,
    q: str = "",
    kind: str = "",
    status: str = "",
    provenance: str = "",
    limit: int = 50,
) -> dict[str, Any]:
    needle = q.strip().lower()
    kind_f = kind.strip().lower()
    status_f = status.strip().lower()
    prov_f = provenance.strip().lower()
    cap = max(1, min(limit, 200))

    coord_target = _parse_coord_query(needle) if needle else None
    tokens = [t for t in needle.replace(",", " ").split() if t] if needle and coord_target is None else []

    scored_matches: list[tuple[float, dict[str, Any]]] = []
    for node in _index_nodes(snapshot).values():
        if kind_f and node["kind"].lower() != kind_f:
            continue
        if status_f and node["status"].lower() != status_f:
            continue
        if prov_f and node["provenance"].lower() != prov_f:
            continue

        datum = node.get("datum") or {}
        score = 100.0
        if coord_target is not None:
            if "x" not in datum or "y" not in datum:
                continue
            dx = float(datum["x"]) - coord_target[0]
            dy = float(datum["y"]) - coord_target[1]
            dist = (dx * dx + dy * dy) ** 0.5
            if dist > 260.0:
                continue
            score = dist
        elif tokens:
            coord_str = f"({datum.get('x')}, {datum.get('y')}) {datum.get('sector', '')}" if datum else ""
            haystack = " ".join(
                [
                    node["id"],
                    node["native_id"],
                    node["label"],
                    node["kind"],
                    node["status"],
                    node["provenance"],
                    coord_str,
                    _flatten_attr_text(node.get("attrs") or {}),
                ]
            ).lower()
            if not all(tok in haystack for tok in tokens):
                continue
            # Rank exact label/native_id prefix matches ahead of deep metadata matches
            low_label = node["label"].lower()
            low_native = node["native_id"].lower()
            if low_native == needle or low_label == needle:
                score = 0.0
            elif low_native.startswith(needle) or low_label.startswith(needle):
                score = 10.0
            elif needle in low_native or needle in low_label:
                score = 25.0
            else:
                score = 60.0

        scored_matches.append(
            (
                score,
                {
                    "id": node["id"],
                    "node_type": node["node_type"],
                    "kind": node["kind"],
                    "native_id": node["native_id"],
                    "label": node["label"],
                    "status": node["status"],
                    "provenance": node["provenance"],
                    "datum": node.get("datum"),
                },
            )
        )

    scored_matches.sort(key=lambda pair: (pair[0], pair[1]["kind"], pair[1]["id"]))
    matches = [item for _, item in scored_matches]
    return {
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "total_matches": len(matches),
        "truncated": len(matches) > cap,
        "items": matches[:cap],
    }


def inspect_item(snapshot: dict[str, Any], item_id: str) -> dict[str, Any] | None:
    nodes = _index_nodes(snapshot)
    node = nodes.get(item_id)
    if node is None:
        # Allow lookup by exact native_id only if unambiguous.
        by_native = [n for n in nodes.values() if n["native_id"] == item_id]
        if len(by_native) == 1:
            node = by_native[0]
            item_id = node["id"]
        else:
            return None

    outgoing: list[dict[str, Any]] = []
    incoming: list[dict[str, Any]] = []
    for c in snapshot.get("conduits", []):
        if c["source_id"] == item_id:
            target = nodes.get(c["target_id"])
            outgoing.append({**c, "target_label": target["label"] if target else None})
        elif c["target_id"] == item_id:
            src = nodes.get(c["source_id"])
            incoming.append({**c, "source_label": src["label"] if src else None})

    pulses = [p for p in snapshot.get("pulses", []) if p["subject_id"] == item_id][:40]
    conflicts = [cf for cf in snapshot.get("conflicts", []) if cf["subject_id"] == item_id]

    unknowns: list[str] = []
    attrs = node.get("attrs", {})
    if node["kind"] == "run":
        if attrs.get("parentage") == "unknown":
            unknowns.append("Parent run unknown: receipt contains no parent_run_id field.")
        elif attrs.get("parentage") == "unresolved":
            unknowns.append("Parent run unresolved: named parent_run_id not found in retained runs/index.jsonl.")
        if attrs.get("workspace_registration") == "unregistered":
            unknowns.append(
                f"Workspace '{attrs.get('workspace_claimed')}' is not registered in config/workspaces.json."
            )
        elif attrs.get("workspace_registration") == "unknown":
            unknowns.append("Workspace unknown: receipt contains no workspace identifier.")
        if node["status"] in ("failed", "blocked", "error") and not attrs.get("failure_reason") and not attrs.get("observed_failure_category"):
            unknowns.append("Failure cause unknown: receipt records failed status without failure_reason or observed_failure_category.")
        unknowns.append("Per-tool trajectory and witnessed gate outcomes are unavailable from summary receipts.")
    elif node["kind"] == "governance_gate":
        unknowns.append("Witnessed per-run gate traversals are unavailable; landmark reflects static configuration only.")
    elif node["kind"] == "factory_pod":
        unknowns.append("Live edge heartbeat and hub queue depth are unavailable locally; landmark reflects checked-in pod.toml/wrangler.jsonc configuration.")
    elif node["kind"] == "memory_sidecar":
        unavail = attrs.get("unavailable_metrics") or []
        if unavail:
            unknowns.append(f"Unavailable metrics (distinct from zero): {', '.join(unavail)}.")

    return {
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "observed_at": snapshot["observed_at"],
        "item": node,
        "outgoing_conduits": outgoing,
        "incoming_conduits": incoming,
        "pulses": pulses,
        "conflicts": conflicts,
        "unknowns": unknowns,
    }


def get_neighborhood(
    snapshot: dict[str, Any],
    item_id: str,
    *,
    depth: int = 1,
    lens: str = "all",
    limit: int = 80,
) -> dict[str, Any] | None:
    nodes = _index_nodes(snapshot)
    if item_id not in nodes:
        by_native = [n for n in nodes.values() if n["native_id"] == item_id]
        if len(by_native) == 1:
            item_id = by_native[0]["id"]
        else:
            return None

    max_depth = max(1, min(depth, 3))
    max_nodes = max(1, min(limit, 200))
    lens_f = lens.strip().lower()
    conduits = snapshot.get("conduits", [])

    visited: set[str] = {item_id}
    queue: deque[tuple[str, int]] = deque([(item_id, 0)])
    edges: list[dict[str, Any]] = []
    seen_edges: set[str] = set()
    truncated = False

    while queue:
        curr, d = queue.popleft()
        if d >= max_depth:
            continue
        for c in conduits:
            if lens_f != "all" and c["lens"] != lens_f:
                continue
            neighbor: str | None = None
            if c["source_id"] == curr:
                neighbor = c["target_id"]
            elif c["target_id"] == curr:
                neighbor = c["source_id"]
            if neighbor is None:
                continue
            if c["id"] not in seen_edges:
                seen_edges.add(c["id"])
                edges.append(c)
            if neighbor not in visited:
                if len(visited) >= max_nodes:
                    truncated = True
                    continue
                visited.add(neighbor)
                queue.append((neighbor, d + 1))

    neighbor_nodes = [nodes[nid] for nid in sorted(visited) if nid in nodes]
    unresolved_ids = sorted(nid for nid in visited if nid not in nodes)
    return {
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "center_id": item_id,
        "depth": max_depth,
        "lens": lens_f,
        "truncated": truncated,
        "nodes": neighbor_nodes,
        "unresolved_node_ids": unresolved_ids,
        "conduits": edges,
    }


def get_failed_runs(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return every failed or blocked run with explicit workspace, parentage, and evidence."""
    items: list[dict[str, Any]] = []
    for ent in snapshot.get("entities", []):
        if ent["kind"] != "run":
            continue
        if ent["status"] not in ("failed", "blocked", "error"):
            continue
        detail = inspect_item(snapshot, ent["id"])
        if detail:
            attrs = ent.get("attrs", {})
            items.append(
                {
                    "id": ent["id"],
                    "native_id": ent["native_id"],
                    "status": ent["status"],
                    "role": attrs.get("role"),
                    "provider": attrs.get("provider"),
                    "family": attrs.get("family"),
                    "exit_code": attrs.get("exit_code"),
                    "workspace_claimed": attrs.get("workspace_claimed"),
                    "workspace_registration": attrs.get("workspace_registration"),
                    "parentage": attrs.get("parentage"),
                    "failure_category": attrs.get("observed_failure_category"),
                    "failure_code": attrs.get("observed_failure_code"),
                    "failure_reason": attrs.get("failure_reason"),
                    "evidence": ent.get("evidence", []),
                    "conduits": detail["outgoing_conduits"],
                    "unknowns": detail["unknowns"],
                }
            )
    return {
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "count": len(items),
        "failed_runs": items,
    }


def get_timeline(snapshot: dict[str, Any], *, limit: int = 200) -> dict[str, Any]:
    """Separate receipt history and sampled observations into two explicit timeline bands (R4)."""
    cap = max(1, min(limit, 400))
    receipts = [p for p in snapshot.get("pulses", []) if p.get("band") == "receipt"]
    samples = [p for p in snapshot.get("pulses", []) if p.get("band") == "sample"]
    receipts.sort(key=lambda p: p.get("source_time") or p.get("observed_at") or "", reverse=True)
    samples.sort(key=lambda p: p.get("observed_at") or "", reverse=True)
    return {
        "epoch": snapshot["epoch"],
        "revision": snapshot["revision"],
        "observed_at": snapshot["observed_at"],
        "receipts": receipts[:cap],
        "samples": samples[:cap],
        "coverage": snapshot.get("coverage", []),
    }


class HttpWorldviewClient:
    """Headless agent/CLI HTTP client speaking to a running local Worldview bridge."""

    def __init__(self, base_url: str, token: str, *, timeout_s: float = 5.0) -> None:
        if not base_url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise ValueError("HttpWorldviewClient only connects to loopback URLs")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        qs = f"?{urlencode({k: v for k, v in (params or {}).items() if v is not None and v != ''})}" if params else ""
        url = f"{self.base_url}{path}{qs}"
        req = Request(
            url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
            },
            method="GET",
        )
        with urlopen(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def summary(self, *, revision: int | None = None) -> dict[str, Any]:
        return self._get("/api/v1/summary", {"revision": revision})

    def snapshot(self, *, revision: int | None = None) -> dict[str, Any]:
        return self._get("/api/v1/snapshot", {"revision": revision})

    def search(self, *, q: str = "", kind: str = "", status: str = "", limit: int = 50) -> dict[str, Any]:
        return self._get("/api/v1/search", {"q": q, "kind": kind, "status": status, "limit": limit})

    def inspect(self, item_id: str, *, revision: int | None = None) -> dict[str, Any]:
        return self._get(f"/api/v1/entity/{quote(item_id, safe='')}", {"revision": revision})

    def neighborhood(self, item_id: str, *, depth: int = 1, lens: str = "all") -> dict[str, Any]:
        return self._get(f"/api/v1/neighborhood/{quote(item_id, safe='')}", {"depth": depth, "lens": lens})

    def failed_runs(self, *, revision: int | None = None) -> dict[str, Any]:
        return self._get("/api/v1/failed-runs", {"revision": revision})

    def coverage(self) -> dict[str, Any]:
        return self._get("/api/v1/coverage")

    def timeline(self, *, revision: int | None = None) -> dict[str, Any]:
        return self._get("/api/v1/timeline", {"revision": revision})

    def legend(self) -> dict[str, Any]:
        return self._get("/api/v1/legend")

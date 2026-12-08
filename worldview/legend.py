"""Canonical visual Key / Legend taxonomy and safe loader for LLM-authored environment legends."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from worldview.model import ValidationError, assert_safe_text

ALLOWED_SHAPES = frozenset({
    "reactor_core",
    "server_rack",
    "gyroscope",
    "hex_deck",
    "diamond",
    "pylon",
})

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,48}$")


def default_canonical_nodes() -> list[dict[str, Any]]:
    return [
        {
            "id": "factory_pod",
            "label": "Factory Pod",
            "shape": "reactor_core",
            "color": "#38bdf8",
            "description": "Autonomous domain pod / worker mesh (double ring = Factory Hub)",
            "kinds": ["factory_pod"],
        },
        {
            "id": "server",
            "label": "Fleet / Server Host",
            "shape": "server_rack",
            "color": "#60a5fa",
            "description": "Multi-blade rack (Floor) or ringed anchor beacon (Cosmos)",
            "kinds": ["server"],
        },
        {
            "id": "control_memory",
            "label": "Control, Governance & Memory",
            "shape": "gyroscope",
            "color": "#f59e0b",
            "description": "Dual-ring gyroscope: governance gates, memory sidecar/surfaces, hub sessions",
            "kinds": ["governance_gate", "memory_sidecar", "memory_surface", "hub_session"],
        },
        {
            "id": "workspace",
            "label": "Workspace / Repo",
            "shape": "hex_deck",
            "color": "#4ade80",
            "description": "Beveled hex deck (green = active · slate = legacy · dashed coral = orphan)",
            "kinds": ["workspace", "domain"],
        },
        {
            "id": "run",
            "label": "Execution Run / Receipt",
            "shape": "diamond",
            "color": "#ef5350",
            "description": "Faceted diamond (green = ok · pulsing crimson + spire = failed/blocked)",
            "kinds": ["run"],
        },
        {
            "id": "daemon_ops",
            "label": "Daemon, Service & Ops",
            "shape": "pylon",
            "color": "#34d399",
            "description": "Cylindrical sensor pylon: local services, LaunchAgents, databases, channels",
            "kinds": ["daemon", "ops_resource", "session", "database", "channel", "workflow"],
        },
    ]


def default_conduit_legend() -> list[dict[str, Any]]:
    return [
        {"id": "factory-mesh", "label": "Factory Mesh / Pods", "color": "#38bdf8", "dashed": False},
        {"id": "containment", "label": "Containment / Ownership", "color": "#4ade80", "dashed": False},
        {"id": "dependency", "label": "Fleet / Dependency", "color": "#60a5fa", "dashed": False},
        {"id": "execution", "label": "Execution / Receipts", "color": "#a78bfa", "dashed": False},
        {"id": "memory", "label": "Memory Plane", "color": "#f472b6", "dashed": False},
        {"id": "governance", "label": "Governance / Policy", "color": "#f59e0b", "dashed": False},
        {"id": "unresolved", "label": "Unresolved / Orphan Link", "color": "#f97316", "dashed": True},
    ]


def demo_environment_legend() -> list[dict[str, Any]]:
    """Example custom environment key shown in --demo mode (matching LLM onboarding output)."""
    return [
        {
            "id": "futr-factory-pods",
            "label": "Futr Work Factory Pods",
            "shape": "reactor_core",
            "color": "#22d3ee",
            "description": "6 open-source Cloudflare Worker / MCP reference pods bound to factory-hub",
            "kinds": ["factory_pod"],
            "examples": ["starter", "model-governor", "measurement", "accounts"],
        },
        {
            "id": "runtime-fleet",
            "label": "Edge & Local Runtimes",
            "shape": "server_rack",
            "color": "#60a5fa",
            "description": "Cloudflare Workers edge runtime, CI runners, and local Wrangler dev host",
            "kinds": ["server"],
            "examples": ["Cloudflare Workers", "Local Wrangler Dev"],
        },
    ]


def _clean_text(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    try:
        return assert_safe_text(cleaned[:max_len], field_name="legend", max_len=max_len, allow_path=False)
    except ValidationError:
        return None


def sanitize_custom_legend_entries(raw_entries: Any) -> list[dict[str, Any]]:
    """Validate and sanitize optional LLM-authored environment legend entries from system-scan.json."""
    if not isinstance(raw_entries, list):
        return []
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for raw in raw_entries[:24]:
        if not isinstance(raw, dict):
            continue
        raw_id = str(raw.get("id") or "").strip()
        if not _SAFE_ID_RE.match(raw_id) or raw_id in seen_ids:
            continue
        label = _clean_text(raw.get("label"), 48)
        description = _clean_text(raw.get("description"), 180)
        if not label or not description:
            continue
        shape = str(raw.get("shape") or "pylon").strip()
        if shape not in ALLOWED_SHAPES:
            shape = "pylon"
        color = str(raw.get("color") or "#5fa8d3").strip()
        if not _HEX_COLOR_RE.match(color):
            color = "#5fa8d3"

        kinds: list[str] = []
        if isinstance(raw.get("kinds"), list):
            for k in raw["kinds"][:8]:
                if isinstance(k, str) and _SAFE_ID_RE.match(k.strip()):
                    kinds.append(k.strip())

        examples: list[str] = []
        if isinstance(raw.get("examples"), list):
            for ex in raw["examples"][:6]:
                clean_ex = _clean_text(ex, 48)
                if clean_ex:
                    examples.append(clean_ex)

        seen_ids.add(raw_id)
        entry: dict[str, Any] = {
            "id": raw_id,
            "label": label,
            "shape": shape,
            "color": color,
            "description": description,
            "kinds": kinds,
        }
        if examples:
            entry["examples"] = examples
        out.append(entry)
    return out


def build_legend_payload(
    *,
    state_dir: Path | None = None,
    custom_entries: list[dict[str, Any]] | None = None,
    demo: bool = False,
) -> dict[str, Any]:
    """Build the complete Key / Legend payload combining canonical shapes and optional custom overlay legend."""
    custom: list[dict[str, Any]] = []
    source = "canonical"
    if custom_entries is not None:
        custom = sanitize_custom_legend_entries(custom_entries)
        if custom:
            source = "custom-override"
    elif demo:
        custom = demo_environment_legend()
        source = "demo-environment"
    elif state_dir is not None:
        overlay_path = state_dir / "system-scan.json"
        if overlay_path.exists():
            try:
                ov = json.loads(overlay_path.read_text(encoding="utf-8"))
                if isinstance(ov, dict) and ov.get("legend"):
                    custom = sanitize_custom_legend_entries(ov.get("legend"))
                    if custom:
                        source = "system-scan-overlay"
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                custom = []

    return {
        "schema_version": "worldview-legend/v0.1",
        "source": source,
        "canonical_nodes": default_canonical_nodes(),
        "conduits": default_conduit_legend(),
        "custom_environment": custom,
    }

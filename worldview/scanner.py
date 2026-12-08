"""Read-only deep local Full System Scanner producing validated system-scan.json + daily archives."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from worldview import SCHEMA_VERSION
from worldview.legend import sanitize_custom_legend_entries
from worldview.model import utc_now_iso

# Allowlisted known local loopback ports -> safe service identity
_KNOWN_LOCAL_SERVICES: dict[int, tuple[str, str, str]] = {
    8787: ("wrangler-dev", "Wrangler / Local Dev (:8787)", "ops_resource"),
    8840: ("worldview-atlas", "Worldview Spatial Atlas (:8840)", "ops_resource"),
    17890: ("memory-sidecar-port", "Memory Sidecar (:17890)", "memory_surface"),
}

_PORT_RE = re.compile(r":(\d+)\s+\(LISTEN\)")

# Entries this scanner owns and regenerates on every run. Everything else in an
# existing system-scan.json (agent-authored spaces, entities, conduits, gaps)
# is carried forward untouched so a rescan never erases an onboarding map.
_SCANNER_ENTITY_LAYERS = frozenset({"live-loopback-service", "active-git-branch"})
_SCANNER_CONDUIT_PREFIXES = ("system-scan:runs_on:", "system-scan:branch_of:")
_SCANNER_GAP_PREFIXES = ("workspaces git scan skipped:",)


def _detect_listening_ports() -> set[int]:
    ports: set[int] = set()
    try:
        res = subprocess.run(
            ["lsof", "-nP", "-iTCP", "-sTCP:LISTEN"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        for line in res.stdout.splitlines():
            m = _PORT_RE.search(line)
            if m:
                ports.add(int(m.group(1)))
    except (OSError, subprocess.SubprocessError):
        pass
    return ports


def _read_git_branch(repo_path: Path) -> str | None:
    dot_git = repo_path / ".git"
    head_file: Path | None = None
    if dot_git.is_dir():
        head_file = dot_git / "HEAD"
    elif dot_git.is_file():
        try:
            first = dot_git.read_text(encoding="utf-8", errors="replace").strip()
            if first.startswith("gitdir:"):
                gitdir = Path(first.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (repo_path / gitdir).resolve()
                head_file = gitdir / "HEAD"
        except OSError:
            return None
    if head_file is None or not head_file.is_file():
        return None
    try:
        text = head_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if text.startswith("ref: refs/heads/"):
        return text[len("ref: refs/heads/") :][:96]
    if text:
        return f"detached:{text[:10]}"
    return None


def run_full_system_scan(
    *,
    operator_root: Path,
    state_dir: Path,
    write_overlay: bool = False,
) -> dict[str, Any]:
    """Run a read-only deep scan of live local services and git branch states across registered workspaces."""
    now = utc_now_iso()
    entities: list[dict[str, Any]] = []
    conduits: list[dict[str, Any]] = []
    gaps: list[str] = []

    # 1. Live loopback operator services
    listening = _detect_listening_ports()
    for port, (slug, label, kind) in sorted(_KNOWN_LOCAL_SERVICES.items()):
        is_up = port in listening
        qid = f"system-scan:{kind}:{slug}"
        entities.append(
            {
                "id": qid,
                "adapter": "system-scan",
                "kind": kind,
                "native_id": slug,
                "label": label,
                "status": "active" if is_up else "unavailable",
                "provenance": "observed",
                "attrs": {
                    "port": port,
                    "listening": is_up,
                    "layer": "live-loopback-service",
                },
                "evidence": [
                    {
                        "source": "system-scan",
                        "locator": f"loopback:tcp/{port}",
                        "observed_at": now,
                    }
                ],
            }
        )
        conduits.append(
            {
                "id": f"system-scan:runs_on:{slug}->local-host",
                "adapter": "system-scan",
                "relation": "listens_on",
                "lens": "dependency",
                "source_id": qid,
                "target_id": "servers:server:local-host",
                "provenance": "observed",
                "resolution": "resolved",
                "evidence": [
                    {
                        "source": "system-scan",
                        "locator": f"loopback:tcp/{port}",
                        "observed_at": now,
                    }
                ],
            }
        )

    # 2. Fast read-only git branch discovery on active workspaces (non-main branches surfaced as active workstreams)
    ws_file = operator_root / "config" / "workspaces.json"
    non_main_branches: list[tuple[str, str]] = []
    checked_repos = 0
    if ws_file.exists():
        try:
            data = json.loads(ws_file.read_text(encoding="utf-8"))
            workspaces = data.get("workspaces") if isinstance(data, dict) else {}
            if isinstance(workspaces, dict):
                for ws_name, entry in sorted(workspaces.items()):
                    if not isinstance(entry, dict) or entry.get("status") != "active":
                        continue
                    raw_path = entry.get("path")
                    if not isinstance(raw_path, str) or not raw_path.strip():
                        continue
                    p = Path(raw_path)
                    if not p.exists():
                        continue
                    checked_repos += 1
                    branch = _read_git_branch(p)
                    if branch and branch not in ("main", "master"):
                        non_main_branches.append((ws_name, branch))
        except (OSError, json.JSONDecodeError) as exc:
            gaps.append(f"workspaces git scan skipped: {type(exc).__name__}")

    for ws_name, branch in non_main_branches[:32]:
        safe_slug = re.sub(r"[^A-Za-z0-9._-]", "_", f"{ws_name}-{branch}")[:96]
        qid = f"system-scan:workflow:branch-{safe_slug}"
        entities.append(
            {
                "id": qid,
                "adapter": "system-scan",
                "kind": "workflow",
                "native_id": f"branch-{safe_slug}",
                "label": f"branch:{ws_name} ({branch[:24]})",
                "status": "active",
                "provenance": "observed",
                "attrs": {
                    "workspace": ws_name,
                    "git_branch": branch,
                    "layer": "active-git-branch",
                },
                "evidence": [
                    {
                        "source": "system-scan",
                        "locator": f"git-head:{ws_name}#{branch}",
                        "observed_at": now,
                    }
                ],
            }
        )
        conduits.append(
            {
                "id": f"system-scan:branch_of:{safe_slug}->{ws_name}",
                "adapter": "system-scan",
                "relation": "active_branch_of",
                "lens": "execution",
                "source_id": qid,
                "target_id": f"workspaces:workspace:{ws_name}",
                "provenance": "observed",
                "resolution": "resolved",
                "evidence": [
                    {
                        "source": "system-scan",
                        "locator": f"git-head:{ws_name}#{branch}",
                        "observed_at": now,
                    }
                ],
            }
        )

    prev = _read_previous_overlay(state_dir / "system-scan.json")
    existing_legend = sanitize_custom_legend_entries(prev.get("legend")) if prev.get("legend") else []
    kept_spaces = _dict_items(prev.get("spaces"))
    kept_entities = [e for e in _dict_items(prev.get("entities")) if not _is_scanner_entity(e)]
    kept_conduits = [c for c in _dict_items(prev.get("conduits")) if not _is_scanner_conduit(c)]
    kept_gaps = [
        g for g in (prev.get("gaps") if isinstance(prev.get("gaps"), list) else [])
        if isinstance(g, str) and not g.startswith(_SCANNER_GAP_PREFIXES)
    ]

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "scanned_at": now,
        "scanner": "worldview-local-full-scan",
        "stats": {
            "listening_services_up": sum(1 for p in _KNOWN_LOCAL_SERVICES if p in listening),
            "listening_services_checked": len(_KNOWN_LOCAL_SERVICES),
            "active_repos_checked": checked_repos,
            "non_main_branches": len(non_main_branches),
        },
        "legend": existing_legend,
        "spaces": kept_spaces,
        "entities": kept_entities + entities,
        "conduits": kept_conduits + conduits,
        "gaps": kept_gaps + gaps,
    }

    if write_overlay:
        _atomic_write_json(state_dir, "system-scan.json", payload)
        day_tag = datetime.now(UTC).strftime("%Y-%m-%d")
        daily_dir = state_dir / "daily"
        _atomic_write_json(daily_dir, f"{day_tag}.json", payload)
        # Retain at most 30 daily snapshots
        for old in sorted(daily_dir.glob("*.json"))[:-30]:
            old.unlink(missing_ok=True)

    return payload


def _read_previous_overlay(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return prev if isinstance(prev, dict) else {}


def _dict_items(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _is_scanner_entity(entity: dict[str, Any]) -> bool:
    attrs = entity.get("attrs")
    return isinstance(attrs, dict) and attrs.get("layer") in _SCANNER_ENTITY_LAYERS


def _is_scanner_conduit(conduit: dict[str, Any]) -> bool:
    cid = conduit.get("id")
    return isinstance(cid, str) and cid.startswith(_SCANNER_CONDUIT_PREFIXES)


def _atomic_write_json(target_dir: Path, filename: str, payload: dict[str, Any]) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(target_dir, 0o700)
    target = target_dir / filename
    encoded = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{filename}-", suffix=".tmp", dir=str(target_dir))
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
        os.chmod(target, 0o600)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return target

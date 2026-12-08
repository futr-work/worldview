"""macOS launchd service & daily Full System Scan cron manager for Worldview."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import Any

ATLAS_LABEL = "com.worldview.atlas"
DAILY_SCAN_LABEL = "com.worldview.daily-scan"


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def build_atlas_plist(
    *,
    state_dir: Path,
    port: int = 8840,
    poll_interval_s: float = 5.0,
    python_bin: str | None = None,
) -> dict[str, Any]:
    py = python_bin or sys.executable
    logs_dir = state_dir / "logs"
    return {
        "Label": ATLAS_LABEL,
        "ProgramArguments": [
            py,
            "-m",
            "worldview",
            "serve",
            "--port",
            str(port),
            "--poll-interval",
            str(poll_interval_s),
            "--state-dir",
            str(state_dir),
        ],
        "WorkingDirectory": str(_repo_root()),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs_dir / "atlas.out.log"),
        "StandardErrorPath": str(logs_dir / "atlas.err.log"),
    }


def build_daily_scan_plist(
    *,
    state_dir: Path,
    hour: int = 6,
    minute: int = 0,
    python_bin: str | None = None,
) -> dict[str, Any]:
    py = python_bin or sys.executable
    logs_dir = state_dir / "logs"
    return {
        "Label": DAILY_SCAN_LABEL,
        "ProgramArguments": [
            py,
            "-m",
            "worldview",
            "scan",
            "--write-overlay",
            "--state-dir",
            str(state_dir),
        ],
        "WorkingDirectory": str(_repo_root()),
        "RunAtLoad": True,
        "StartCalendarInterval": {"Hour": int(hour), "Minute": int(minute)},
        "StandardOutPath": str(logs_dir / "daily-scan.out.log"),
        "StandardErrorPath": str(logs_dir / "daily-scan.err.log"),
    }


def daemon_status(*, launch_agents_dir: Path | None = None) -> dict[str, Any]:
    la_dir = launch_agents_dir or (Path.home() / "Library" / "LaunchAgents")
    atlas_plist = la_dir / f"{ATLAS_LABEL}.plist"
    scan_plist = la_dir / f"{DAILY_SCAN_LABEL}.plist"
    loaded: set[str] = set()
    try:
        res = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=5, check=False)
        for line in res.stdout.splitlines():
            for lbl in (ATLAS_LABEL, DAILY_SCAN_LABEL):
                if lbl in line:
                    loaded.add(lbl)
    except (OSError, subprocess.SubprocessError):
        pass
    return {
        "atlas": {"label": ATLAS_LABEL, "plist_exists": atlas_plist.exists(), "loaded": ATLAS_LABEL in loaded},
        "daily_scan": {
            "label": DAILY_SCAN_LABEL,
            "plist_exists": scan_plist.exists(),
            "loaded": DAILY_SCAN_LABEL in loaded,
        },
    }


def install_daemons(
    *,
    state_dir: Path,
    port: int = 8840,
    scan_hour: int = 6,
    scan_minute: int = 0,
    dry_run: bool = False,
    launch_agents_dir: Path | None = None,
) -> dict[str, Any]:
    la_dir = launch_agents_dir or (Path.home() / "Library" / "LaunchAgents")
    atlas_plist = build_atlas_plist(state_dir=state_dir, port=port)
    scan_plist = build_daily_scan_plist(state_dir=state_dir, hour=scan_hour, minute=scan_minute)
    atlas_path = la_dir / f"{ATLAS_LABEL}.plist"
    scan_path = la_dir / f"{DAILY_SCAN_LABEL}.plist"

    if dry_run:
        return {
            "dry_run": True,
            "atlas_plist_path": str(atlas_path),
            "daily_scan_plist_path": str(scan_path),
            "atlas": atlas_plist,
            "daily_scan": scan_plist,
        }

    (state_dir / "logs").mkdir(parents=True, exist_ok=True)
    os.chmod(state_dir, 0o700)
    la_dir.mkdir(parents=True, exist_ok=True)

    for path, obj in ((atlas_path, atlas_plist), (scan_path, scan_plist)):
        with path.open("wb") as fh:
            plistlib.dump(obj, fh)
        os.chmod(path, 0o600)

    uid = os.getuid()
    actions: list[str] = []
    for lbl, path in ((ATLAS_LABEL, atlas_path), (DAILY_SCAN_LABEL, scan_path)):
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{lbl}"], capture_output=True, check=False)
        res = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True, check=False)
        actions.append(f"{lbl}: exit={res.returncode}")

    return {"dry_run": False, "installed": [str(atlas_path), str(scan_path)], "launchctl": actions}


def uninstall_daemons(*, launch_agents_dir: Path | None = None) -> dict[str, Any]:
    la_dir = launch_agents_dir or (Path.home() / "Library" / "LaunchAgents")
    uid = os.getuid()
    removed: list[str] = []
    for lbl in (ATLAS_LABEL, DAILY_SCAN_LABEL):
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{lbl}"], capture_output=True, check=False)
        p = la_dir / f"{lbl}.plist"
        if p.exists():
            p.unlink()
            removed.append(str(p))
    return {"removed": removed}

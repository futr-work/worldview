"""Worldview CLI: launch the local 3D/2D operational atlas bridge or run headless queries."""

from __future__ import annotations

import argparse
import json
import signal
import sys
from pathlib import Path
from typing import Any

from worldview.bridge import WorldviewBridge
from worldview.collector import WorldviewCollector, resolve_default_operator_root, resolve_default_state_dir
from worldview.launchd import daemon_status, install_daemons, uninstall_daemons
from worldview.legend import build_legend_payload
from worldview.query import (
    HttpWorldviewClient,
    build_summary,
    get_failed_runs,
    get_neighborhood,
    get_timeline,
    inspect_item,
    search_items,
)
from worldview.scan_prompt import build_full_system_scan_prompt
from worldview.scanner import run_full_system_scan


def _add_source_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--demo", action="store_true", help="Run zero-config offline Factory Pods demo projection")
    parser.add_argument("--operator-root", type=Path, default=None, help="Path to operator workspace root")
    parser.add_argument("--runtime-root", type=Path, default=None, help="Path to WORLDVIEW_RUNTIME_ROOT")
    parser.add_argument("--state-dir", type=Path, default=None, help="Path to Worldview-owned state directory")
    parser.add_argument("--sidecar-url", type=str, default=None, help="Loopback memory sidecar /health URL")
    parser.add_argument("--factory-pods-root", type=Path, default=None, help="Path to factory-pods checkout")
    parser.add_argument("--factory-hub-root", type=Path, default=None, help="Path to factory-hub checkout")
    parser.add_argument("--all-run-kinds", action="store_true", help="Include non-model-invocation receipt kinds")
    parser.add_argument("--no-sidecar", action="store_true", help="Skip memory sidecar /health polling")


def _token_banner(token: str, session_file: Path, *, interactive: bool) -> str:
    """Show the session token on a terminal only; never write it into captured logs."""
    if interactive:
        return f"Session token (paste into browser prompt or use Bearer auth): {token}"
    return f"Session token not printed (stdout is not a terminal); read it from {session_file} (mode 0600)."


def _load_live_client(state_dir: Path, url: str | None, token: str | None) -> HttpWorldviewClient:
    if url and token:
        return HttpWorldviewClient(url, token)
    session_file = state_dir / "bridge-session.json"
    if not session_file.exists():
        raise SystemExit(f"No running bridge session found at {session_file}; pass --url/--token or omit --live")
    data = json.loads(session_file.read_text(encoding="utf-8"))
    return HttpWorldviewClient(url or data["url"], token or data["token"])


def _cmd_serve(args: argparse.Namespace) -> int:
    state_dir = args.state_dir or resolve_default_state_dir(demo=args.demo)
    collector = WorldviewCollector(
        operator_root=args.operator_root,
        runtime_root=args.runtime_root,
        state_dir=state_dir,
        sidecar_url=args.sidecar_url,
        factory_pods_root=args.factory_pods_root,
        factory_hub_root=args.factory_hub_root,
        include_all_run_kinds=args.all_run_kinds,
        poll_sidecar=not args.no_sidecar,
        demo=args.demo,
    )
    bridge = WorldviewBridge(
        collector,
        host="127.0.0.1",
        port=args.port,
        poll_interval_s=args.poll_interval,
        max_duration_s=args.max_duration,
    )

    def _on_signal(_signum: int, _frame: Any) -> None:
        bridge.stop()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    bridge.start_background()
    snap = collector.store.get_snapshot()
    summary = build_summary(snap) if snap else {}
    mode_label = " (demo)" if args.demo else ""
    print(f"Worldview Atlas{mode_label} serving at {bridge.base_url}", flush=True)
    print(_token_banner(bridge.token, bridge._session_file, interactive=sys.stdout.isatty()), flush=True)
    print(
        f"Loaded rev {summary.get('revision', 0)}: "
        f"{summary.get('counts', {}).get('spaces', 0)} spaces, "
        f"{summary.get('counts', {}).get('entities', 0)} entities, "
        f"{summary.get('counts', {}).get('conduits', 0)} conduits, "
        f"{summary.get('counts', {}).get('failed_or_blocked_runs', 0)} failed/blocked runs.",
        flush=True,
    )
    print("Press Ctrl-C to stop.", flush=True)
    try:
        while not bridge._stop_event.is_set():
            bridge._stop_event.wait(0.25)
    finally:
        bridge.stop()
    return 0


def _cmd_query(args: argparse.Namespace) -> int:
    state_dir = args.state_dir or resolve_default_state_dir(demo=args.demo)

    if args.live:
        client = _load_live_client(state_dir, args.url, args.token)
        if args.action == "summary":
            out = client.summary(revision=args.revision)
        elif args.action == "coverage":
            out = client.coverage()
        elif args.action == "failed-runs":
            out = client.failed_runs(revision=args.revision)
        elif args.action == "timeline":
            out = client.timeline(revision=args.revision)
        elif args.action == "legend":
            out = client.legend()
        elif args.action == "search":
            out = client.search(q=args.q or "", kind=args.kind or "", status=args.status or "", limit=args.limit)
        elif args.action == "inspect":
            out = client.inspect(args.target, revision=args.revision)
        elif args.action == "neighborhood":
            out = client.neighborhood(args.target, depth=args.depth, lens=args.lens)
        else:
            raise SystemExit(f"Unknown query action: {args.action}")
    else:
        collector = WorldviewCollector(
            operator_root=args.operator_root,
            runtime_root=args.runtime_root,
            state_dir=state_dir,
            sidecar_url=args.sidecar_url,
            factory_pods_root=args.factory_pods_root,
            factory_hub_root=args.factory_hub_root,
            include_all_run_kinds=args.all_run_kinds,
            poll_sidecar=not args.no_sidecar,
            demo=args.demo,
        )
        snapshot = collector.collect_once()
        if args.action == "summary":
            out = build_summary(snapshot)
        elif args.action == "coverage":
            out = {
                "epoch": snapshot["epoch"],
                "revision": snapshot["revision"],
                "observed_at": snapshot["observed_at"],
                "coverage": snapshot["coverage"],
            }
        elif args.action == "failed-runs":
            out = get_failed_runs(snapshot)
        elif args.action == "timeline":
            out = get_timeline(snapshot, limit=args.limit)
        elif args.action == "legend":
            out = build_legend_payload(state_dir=state_dir, demo=args.demo)
        elif args.action == "search":
            out = search_items(
                snapshot,
                q=args.q or "",
                kind=args.kind or "",
                status=args.status or "",
                limit=args.limit,
            )
        elif args.action == "inspect":
            out = inspect_item(snapshot, args.target)
            if out is None:
                print(json.dumps({"error": "entity_not_found", "target": args.target}, indent=2))
                return 1
        elif args.action == "neighborhood":
            out = get_neighborhood(snapshot, args.target, depth=args.depth, lens=args.lens)
            if out is None:
                print(json.dumps({"error": "entity_not_found", "target": args.target}, indent=2))
                return 1
        else:
            raise SystemExit(f"Unknown query action: {args.action}")

    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def _cmd_scan_prompt(args: argparse.Namespace) -> int:
    operator_root = args.operator_root or resolve_default_operator_root()
    state_dir = args.state_dir or resolve_default_state_dir(demo=args.demo)
    coverage = None
    if args.demo:
        collector = WorldviewCollector(state_dir=state_dir, demo=True)
        coverage = collector.collect_once().get("coverage", [])
    print(
        build_full_system_scan_prompt(
            operator_root=operator_root,
            state_dir=state_dir,
            coverage=coverage,
            demo=args.demo,
        )
    )
    return 0


def _cmd_scan(args: argparse.Namespace) -> int:
    operator_root = args.operator_root or resolve_default_operator_root()
    state_dir = args.state_dir or resolve_default_state_dir()
    result = run_full_system_scan(
        operator_root=operator_root,
        state_dir=state_dir,
        write_overlay=args.write_overlay,
    )
    print(json.dumps(result["stats"] | {"scanned_at": result["scanned_at"], "wrote_overlay": args.write_overlay}, indent=2))
    return 0


def _cmd_daemon(args: argparse.Namespace) -> int:
    state_dir = args.state_dir or resolve_default_state_dir()
    if args.daemon_action == "status":
        out = daemon_status()
    elif args.daemon_action == "install":
        out = install_daemons(
            state_dir=state_dir,
            port=args.port,
            scan_hour=args.hour,
            scan_minute=args.minute,
            dry_run=args.dry_run,
        )
    elif args.daemon_action == "uninstall":
        out = uninstall_daemons()
    else:
        raise SystemExit(f"Unknown daemon action: {args.daemon_action}")
    print(json.dumps(out, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="worldview", description="Worldview read-only 3D & 2D operational atlas")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Run loopback HTTP/SSE bridge and static 3D/2D atlas viewer")
    _add_source_args(p_serve)
    p_serve.add_argument("--port", type=int, default=8840, help="Loopback TCP port (default 8840)")
    p_serve.add_argument("--poll-interval", type=float, default=5.0, help="Source poll interval in seconds")
    p_serve.add_argument("--max-duration", type=float, default=None, help="Optional finite session timeout in seconds")
    p_serve.set_defaults(func=_cmd_serve)

    p_query = sub.add_parser("query", help="Headless read-only inspection using the shared projection API")
    _add_source_args(p_query)
    p_query.add_argument(
        "action",
        choices=["summary", "search", "inspect", "neighborhood", "failed-runs", "coverage", "timeline", "legend"],
    )
    p_query.add_argument("target", nargs="?", default=None, help="Qualified or native ID for inspect/neighborhood")
    p_query.add_argument("--q", default="", help="Search query text")
    p_query.add_argument("--kind", default="", help="Filter by kind (workspace, server, run, governance_gate, ...)")
    p_query.add_argument("--status", default="", help="Filter by status (active, failed, unregistered, ...)")
    p_query.add_argument("--depth", type=int, default=1, help="Neighborhood hop depth (1-3)")
    p_query.add_argument("--lens", default="all", help="Conduit lens (all, containment, dependency, execution, governance, memory)")
    p_query.add_argument("--limit", type=int, default=50, help="Result limit")
    p_query.add_argument("--revision", type=int, default=None, help="Pinned revision number (live mode)")
    p_query.add_argument("--live", action="store_true", help="Query a running local worldview serve bridge over HTTP")
    p_query.add_argument("--url", default=None, help="Explicit loopback bridge URL for --live")
    p_query.add_argument("--token", default=None, help="Explicit bearer token for --live")
    p_query.set_defaults(func=_cmd_query)

    p_scan = sub.add_parser("scan-prompt", help="Print the governed Full System Scan prompt for any agent")
    p_scan.add_argument("--demo", action="store_true", help="Use zero-config demo coverage and symbolic paths")
    p_scan.add_argument("--operator-root", type=Path, default=None, help="Path to operator workspace root")
    p_scan.add_argument("--state-dir", type=Path, default=None, help="Path to Worldview-owned state directory")
    p_scan.set_defaults(func=_cmd_scan_prompt)

    p_run_scan = sub.add_parser("scan", help="Run a read-only local Full System Scan (services + git branches)")
    p_run_scan.add_argument("--operator-root", type=Path, default=None, help="Path to operator workspace root")
    p_run_scan.add_argument("--state-dir", type=Path, default=None, help="Path to Worldview-owned state directory")
    p_run_scan.add_argument("--write-overlay", action="store_true", help="Write ~/.local/state/worldview/system-scan.json and daily snapshot")
    p_run_scan.set_defaults(func=_cmd_scan)

    p_daemon = sub.add_parser("daemon", help="Manage always-on macOS launchd atlas + daily Full System Scan cron")
    p_daemon.add_argument("daemon_action", choices=["status", "install", "uninstall"])
    p_daemon.add_argument("--state-dir", type=Path, default=None, help="Path to Worldview-owned state directory")
    p_daemon.add_argument("--port", type=int, default=8840, help="Loopback port for com.worldview.atlas")
    p_daemon.add_argument("--hour", type=int, default=6, help="Daily scan hour (0-23, default 6)")
    p_daemon.add_argument("--minute", type=int, default=0, help="Daily scan minute (0-59, default 0)")
    p_daemon.add_argument("--dry-run", action="store_true", help="Preview launchd plists without installing")
    p_daemon.set_defaults(func=_cmd_daemon)

    args = parser.parse_args(argv)
    if args.cmd == "query" and args.action in ("inspect", "neighborhood") and not args.target:
        parser.error(f"query {args.action} requires a target ID")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

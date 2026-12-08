"""Authenticated loopback HTTP + SSE bridge serving the Worldview read API and static 2D viewer (KTD5)."""

from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import os
import secrets
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from worldview.collector import WorldviewCollector
from worldview.layout import SECTORS
from worldview.legend import build_legend_payload
from worldview.query import (
    build_summary,
    get_failed_runs,
    get_neighborhood,
    get_timeline,
    inspect_item,
    search_items,
)
from worldview.scan_prompt import build_full_system_scan_prompt
from worldview.scanner import run_full_system_scan


def _resolve_static_root() -> Path:
    repo_viewer = Path(__file__).resolve().parent.parent / "viewer"
    if repo_viewer.is_dir():
        return repo_viewer
    cwd_viewer = Path.cwd() / "viewer"
    if cwd_viewer.is_dir():
        return cwd_viewer
    return repo_viewer


STATIC_ROOT = _resolve_static_root()
MAX_SSE_CLIENTS = 16


class WorldviewBridge:
    """Loopback-only read API + SSE + static viewer host."""

    def __init__(
        self,
        collector: WorldviewCollector,
        *,
        host: str = "127.0.0.1",
        port: int = 8840,
        poll_interval_s: float = 5.0,
        max_duration_s: float | None = None,
        token: str | None = None,
        static_root: Path | None = None,
    ) -> None:
        if host not in ("127.0.0.1", "localhost"):
            raise ValueError("WorldviewBridge must bind to loopback (127.0.0.1 or localhost) only")
        self.collector = collector
        self.host = host
        self.requested_port = port
        self.poll_interval_s = max(0.5, float(poll_interval_s))
        self.max_duration_s = max_duration_s
        self.token = token or secrets.token_urlsafe(32)
        self.static_root = static_root or STATIC_ROOT
        self._sessions: set[str] = set()
        self._sessions_lock = threading.Lock()
        self._sse_count = 0
        self._sse_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._update_cond = threading.Condition()
        self._httpd: ThreadingHTTPServer | None = None
        self._poll_thread: threading.Thread | None = None
        self._session_file = self.collector.state_dir / "bridge-session.json"

    @property
    def port(self) -> int:
        if self._httpd is None:
            return self.requested_port
        return int(self._httpd.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _allowed_hosts(self) -> set[str]:
        p = self.port
        return {f"127.0.0.1:{p}", f"localhost:{p}", "127.0.0.1", "localhost"}

    def _allowed_origins(self) -> set[str]:
        p = self.port
        return {f"http://127.0.0.1:{p}", f"http://localhost:{p}"}

    def _is_valid_token(self, candidate: str) -> bool:
        return bool(candidate) and hmac.compare_digest(candidate, self.token)

    def _issue_browser_session(self) -> str:
        sid = secrets.token_urlsafe(32)
        with self._sessions_lock:
            if len(self._sessions) >= 32:
                self._sessions.clear()
            self._sessions.add(sid)
        return sid

    def _is_valid_session(self, sid: str) -> bool:
        if not sid:
            return False
        with self._sessions_lock:
            return any(hmac.compare_digest(sid, s) for s in self._sessions)

    def _write_session_file(self) -> None:
        self.collector.state_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.collector.state_dir, 0o700)
        payload = {
            "url": self.base_url,
            "pid": os.getpid(),
            "epoch": self.collector.store.epoch,
            "token": self.token,
        }
        tmp = self.collector.state_dir / ".bridge-session.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, self._session_file)
        os.chmod(self._session_file, 0o600)

    def _remove_session_file(self) -> None:
        try:
            self._session_file.unlink(missing_ok=True)
        except OSError:
            pass

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                # Silence default stderr access logs to prevent leaking tokens or query params.
                return

            def _check_host_and_origin(self) -> bool:
                host_hdr = (self.headers.get("Host") or "").strip().lower()
                if host_hdr not in bridge._allowed_hosts():
                    self._send_json(403, {"error": "forbidden_host"})
                    return False
                origin_hdr = (self.headers.get("Origin") or "").strip().lower()
                if origin_hdr and origin_hdr not in bridge._allowed_origins():
                    self._send_json(403, {"error": "forbidden_origin"})
                    return False
                return True

            def _is_authenticated(self) -> bool:
                auth = (self.headers.get("Authorization") or "").strip()
                if auth.lower().startswith("bearer ") and bridge._is_valid_token(auth[7:].strip()):
                    return True
                raw_cookie = self.headers.get("Cookie") or ""
                if raw_cookie:
                    jar = cookies.SimpleCookie()
                    try:
                        jar.load(raw_cookie)
                    except cookies.CookieError:
                        return False
                    morsel = jar.get("wv_session")
                    if morsel and bridge._is_valid_session(morsel.value):
                        return True
                return False

            def _send_common_headers(self, content_type: str, length: int | None = None, extra: dict[str, str] | None = None) -> None:
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'",
                )
                if length is not None:
                    self.send_header("Content-Length", str(length))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)

            def _send_json(self, code: int, payload: dict[str, Any], extra_headers: dict[str, str] | None = None) -> None:
                body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
                self.send_response(code)
                self._send_common_headers("application/json; charset=utf-8", len(body), extra_headers)
                self.end_headers()
                self.wfile.write(body)

            def _serve_static(self, rel_path: str) -> None:
                clean = rel_path.lstrip("/") or "index.html"
                if ".." in clean or clean.startswith("/") or "\\" in clean:
                    self._send_json(404, {"error": "not_found"})
                    return
                target = (bridge.static_root / clean).resolve()
                root_resolved = bridge.static_root.resolve()
                if not str(target).startswith(str(root_resolved)) or not target.is_file():
                    self._send_json(404, {"error": "not_found"})
                    return
                ctype, _ = mimetypes.guess_type(str(target))
                if target.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif target.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                elif target.suffix == ".html":
                    ctype = "text/html; charset=utf-8"
                else:
                    ctype = ctype or "application/octet-stream"
                body = target.read_bytes()
                self.send_response(200)
                self._send_common_headers(ctype, len(body))
                self.end_headers()
                self.wfile.write(body)

            def _parse_revision(self, qs: dict[str, list[str]]) -> int | None:
                raw = qs.get("revision", [None])[0]
                if raw is None or raw == "":
                    return None
                try:
                    return int(raw)
                except ValueError:
                    return -1

            def _handle_sse(self, qs: dict[str, list[str]]) -> None:
                with bridge._sse_lock:
                    if bridge._sse_count >= MAX_SSE_CLIENTS:
                        self._send_json(429, {"error": "too_many_sse_clients"})
                        return
                    bridge._sse_count += 1

                try:
                    cursor_epoch = (qs.get("epoch", [None])[0] or "").strip()
                    since_raw = qs.get("since", [None])[0]
                    cursor_rev = int(since_raw) if since_raw and since_raw.isdigit() else bridge.collector.store.revision
                    if not cursor_epoch:
                        cursor_epoch = bridge.collector.store.epoch

                    self.close_connection = True
                    self.send_response(200)
                    self._send_common_headers("text/event-stream; charset=utf-8", None, {"Connection": "close"})
                    self.end_headers()

                    # Send initial hello + catch-up or resync check immediately.
                    check = bridge.collector.store.get_deltas_since(cursor_epoch=cursor_epoch, cursor_revision=cursor_rev)
                    if check.get("resync_required"):
                        msg = f"event: resync\ndata: {json.dumps(check)}\n\n".encode()
                        self.wfile.write(msg)
                        self.wfile.flush()
                        return
                    for d in check.get("deltas", []):
                        msg = f"id: {d['revision']}\nevent: delta\ndata: {json.dumps(d)}\n\n".encode()
                        self.wfile.write(msg)
                        cursor_rev = d["revision"]
                    self.wfile.flush()

                    while not bridge._stop_event.is_set():
                        with bridge._update_cond:
                            bridge._update_cond.wait(timeout=10.0)
                        if bridge._stop_event.is_set():
                            break
                        res = bridge.collector.store.get_deltas_since(cursor_epoch=cursor_epoch, cursor_revision=cursor_rev)
                        if res.get("resync_required"):
                            self.wfile.write(f"event: resync\ndata: {json.dumps(res)}\n\n".encode())
                            self.wfile.flush()
                            break
                        deltas = res.get("deltas", [])
                        if deltas:
                            for d in deltas:
                                self.wfile.write(
                                    f"id: {d['revision']}\nevent: delta\ndata: {json.dumps(d)}\n\n".encode()
                                )
                                cursor_rev = d["revision"]
                        else:
                            self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    with bridge._sse_lock:
                        bridge._sse_count = max(0, bridge._sse_count - 1)

            def do_GET(self) -> None:
                if not self._check_host_and_origin():
                    return
                parsed = urlparse(self.path)
                path = parsed.path
                qs = parse_qs(parsed.query)

                # Static viewer assets (no secret data inside HTML/JS/CSS)
                if path == "/favicon.ico":
                    self.send_response(204)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path == "/" or path == "/index.html":
                    self._serve_static("index.html")
                    return
                if path.startswith("/assets/"):
                    self._serve_static(path[len("/assets/") :])
                    return
                if path == "/auth/status":
                    self._send_json(200, {"authenticated": self._is_authenticated()})
                    return

                # Every /api/v1/* endpoint requires authentication.
                if not path.startswith("/api/v1/"):
                    self._send_json(404, {"error": "not_found"})
                    return
                if not self._is_authenticated():
                    self._send_json(401, {"error": "unauthorized"})
                    return

                if path == "/api/v1/events":
                    self._handle_sse(qs)
                    return

                rev = self._parse_revision(qs)
                if rev == -1:
                    self._send_json(400, {"error": "invalid_revision"})
                    return
                snapshot = bridge.collector.store.get_snapshot(revision=rev)
                if snapshot is None:
                    self._send_json(404, {"error": "revision_not_found", "retained": bridge.collector.store.retained_revisions()})
                    return

                if path == "/api/v1/snapshot":
                    if qs.get("refresh", ["0"])[0] == "1" and rev is None:
                        if not bridge.collector.demo and bridge.collector.include_system_scan:
                            run_full_system_scan(
                                operator_root=bridge.collector.operator_root,
                                state_dir=bridge.collector.state_dir,
                                write_overlay=True,
                            )
                        snapshot = bridge.collector.collect_once()
                        with bridge._update_cond:
                            bridge._update_cond.notify_all()
                    self._send_json(
                        200,
                        {
                            "snapshot": snapshot,
                            "sectors": SECTORS,
                            "legend": build_legend_payload(
                                state_dir=bridge.collector.state_dir,
                                demo=bridge.collector.demo,
                            ),
                            "retained_revisions": bridge.collector.store.retained_revisions(),
                        },
                    )
                    return
                if path == "/api/v1/legend":
                    self._send_json(
                        200,
                        build_legend_payload(
                            state_dir=bridge.collector.state_dir,
                            demo=bridge.collector.demo,
                        ),
                    )
                    return
                if path == "/api/v1/scan-prompt":
                    prompt_text = build_full_system_scan_prompt(
                        operator_root=bridge.collector.operator_root,
                        state_dir=bridge.collector.state_dir,
                        coverage=snapshot.get("coverage", []),
                        demo=bridge.collector.demo,
                    )
                    self._send_json(
                        200,
                        {
                            "epoch": snapshot["epoch"],
                            "revision": snapshot["revision"],
                            "overlay_filename": "system-scan.json",
                            "prompt": prompt_text,
                        },
                    )
                    return
                if path == "/api/v1/summary":
                    self._send_json(200, build_summary(snapshot))
                    return
                if path == "/api/v1/coverage":
                    self._send_json(
                        200,
                        {
                            "epoch": snapshot["epoch"],
                            "revision": snapshot["revision"],
                            "observed_at": snapshot["observed_at"],
                            "coverage": snapshot["coverage"],
                        },
                    )
                    return
                if path == "/api/v1/failed-runs":
                    self._send_json(200, get_failed_runs(snapshot))
                    return
                if path == "/api/v1/timeline":
                    limit = int(qs.get("limit", ["200"])[0]) if qs.get("limit", ["200"])[0].isdigit() else 200
                    self._send_json(200, get_timeline(snapshot, limit=limit))
                    return
                if path == "/api/v1/search":
                    limit = int(qs.get("limit", ["50"])[0]) if qs.get("limit", ["50"])[0].isdigit() else 50
                    self._send_json(
                        200,
                        search_items(
                            snapshot,
                            q=qs.get("q", [""])[0],
                            kind=qs.get("kind", [""])[0],
                            status=qs.get("status", [""])[0],
                            provenance=qs.get("provenance", [""])[0],
                            limit=limit,
                        ),
                    )
                    return
                if path.startswith("/api/v1/entity/"):
                    item_id = unquote(path[len("/api/v1/entity/") :])
                    detail = inspect_item(snapshot, item_id)
                    if detail is None:
                        self._send_json(404, {"error": "entity_not_found"})
                    else:
                        self._send_json(200, detail)
                    return
                if path.startswith("/api/v1/neighborhood/"):
                    item_id = unquote(path[len("/api/v1/neighborhood/") :])
                    depth = int(qs.get("depth", ["1"])[0]) if qs.get("depth", ["1"])[0].isdigit() else 1
                    lens = qs.get("lens", ["all"])[0]
                    nb = get_neighborhood(snapshot, item_id, depth=depth, lens=lens)
                    if nb is None:
                        self._send_json(404, {"error": "entity_not_found"})
                    else:
                        self._send_json(200, nb)
                    return

                self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                if not self._check_host_and_origin():
                    return
                path = urlparse(self.path).path
                if path != "/auth/session":
                    self._send_json(405, {"error": "read_only_api"})
                    return
                length_raw = self.headers.get("Content-Length") or "0"
                try:
                    length = min(4096, max(0, int(length_raw)))
                except ValueError:
                    self._send_json(400, {"error": "invalid_content_length"})
                    return
                raw = self.rfile.read(length)
                try:
                    body = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"error": "invalid_json"})
                    return
                token_candidate = str(body.get("token", "")).strip() if isinstance(body, dict) else ""
                if not bridge._is_valid_token(token_candidate):
                    self._send_json(401, {"error": "invalid_token"})
                    return
                sid = bridge._issue_browser_session()
                cookie_val = f"wv_session={sid}; HttpOnly; SameSite=Strict; Path=/"
                self._send_json(200, {"authenticated": True}, extra_headers={"Set-Cookie": cookie_val})

            def do_PUT(self) -> None:
                if not self._check_host_and_origin():
                    return
                self._send_json(405, {"error": "read_only_api"})

            def do_PATCH(self) -> None:
                if not self._check_host_and_origin():
                    return
                self._send_json(405, {"error": "read_only_api"})

            def do_DELETE(self) -> None:
                if not self._check_host_and_origin():
                    return
                self._send_json(405, {"error": "read_only_api"})

        return Handler

    def _poll_loop(self, started_at: float) -> None:
        while not self._stop_event.wait(self.poll_interval_s):
            if self.max_duration_s is not None and (time.monotonic() - started_at) >= self.max_duration_s:
                self.stop()
                return
            try:
                self.collector.collect_once()
                with self._update_cond:
                    self._update_cond.notify_all()
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                # Collection failure must never crash the bridge or touch source systems.
                logging.getLogger(__name__).debug("collector poll failed: %s", exc)

    def start_background(self) -> None:
        """Start initial collection, HTTP server thread, and bounded polling thread."""
        self.collector.collect_once()
        self._httpd = ThreadingHTTPServer((self.host, self.requested_port), self._make_handler())
        self._httpd.daemon_threads = True
        self._write_session_file()

        started_at = time.monotonic()
        self._poll_thread = threading.Thread(target=self._poll_loop, args=(started_at,), name="worldview-poller", daemon=True)
        self._poll_thread.start()

        self._serve_thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.25}, name="worldview-http", daemon=True)
        self._serve_thread.start()

    def serve_forever(self) -> None:
        """Start bridge and block until stopped or max_duration_s expires."""
        self.start_background()
        try:
            while not self._stop_event.is_set():
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self) -> None:
        if self._stop_event.is_set():
            return
        self._stop_event.set()
        with self._update_cond:
            self._update_cond.notify_all()
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except OSError:
                pass
        self._remove_session_file()

# Security Policy

Worldview is a **read-only local operational atlas** toward source systems. Its security boundary is designed so that inspecting local configs, Factory Pods manifests, and run receipts never exposes credentials, never mutates source repositories or databases, and never binds to external network interfaces.

> **Local state & daemon scope:** Worldview writes its own owner-only (`0600`) runtime state (`bridge-session.json`, `layout-manifest.json`, and optional `system-scan.json`) under `~/.local/state/worldview/`. The optional `worldview daemon install` helper writes user-level macOS `launchd` plists under `~/Library/LaunchAgents/` only when explicitly invoked.

## Security Boundaries Enforced by Design

1. **Loopback-Only HTTP/SSE Bridge**: `WorldviewBridge` binds strictly to `127.0.0.1` or `localhost` and validates `Host` and `Origin` headers on every request.
2. **Per-Launch Session Authentication**: All `/api/v1/*` endpoints require either an `Authorization: Bearer <token>` header or an `HttpOnly; SameSite=Strict` session cookie (`wv_session`) exchanged via `POST /auth/session`.
3. **Zero Token Leakage**: Session tokens are never embedded in URLs, HTML, JavaScript, CSS, or access logs (`log_message` is silenced). `worldview serve` prints the token only when stdout is an interactive terminal; under `launchd` or any redirected output it prints the path of the `0600` `bridge-session.json` instead, so daemon log files never contain it.
4. **Read-Only API**: `PUT`, `PATCH`, `DELETE`, and any `POST` other than `POST /auth/session` return `405 read_only_api`.
5. **Content Security Policy**: Responses include `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Cache-Control: no-store`.
6. **DOM & Payload Sanitization**:
   - `worldview/model.py` (`assert_safe_text`, `sanitize_attrs`) enforces the contract boundary across all adapters and LLM-authored `system-scan.json` overlays, rejecting:
     - Secret-shaped tokens and headers (`sk-`, `sk_`, `rk_live_`/`pk_live_`, `whsec_`, Slack `xox[baprs]-`, Google `AIza...`, GitHub `gh*_`/`github_pat_`, AWS `AKIA`/`ASIA`, JWTs, `Bearer`/`Basic` auth headers, inline `token`/`password`/`secret`/`api_key` assignments, credentialed database/HTTP URIs, Slack/Discord webhook URLs, Twilio API keys, Telegram bot tokens, and PEM private keys in any letter case).
     - Non-loopback raw IPv4 addresses (only `127.0.0.1` and `0.0.0.0` are permitted).
     - Raw host paths (Unix `/Users/...`, `/home/...`, `/etc/...`, `/var/...`, `/private/...`, `/Volumes/...`, `/opt/...`, `/root/...`; Windows drive paths like `C:\Users\...`; and sensitive dotpaths like `~/.ssh/...`, `~/.aws/...`, `~/.gnupg/...`, `~/.kube/...`).
     - Control characters and oversized values.
   - `viewer/scene.js` and `viewer/inspector.js` render strictly with DOM text APIs (`textContent`) and never use `innerHTML`.
   - `worldview/adapters/system_scan.py` never reads `EnvironmentVariables` or `ProgramArguments` from LaunchAgent plists.
7. **Owner-Only State Files**: State directories use `0700` and `bridge-session.json`, `layout-manifest.json`, and `system-scan.json` use `0600`.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities via:
- GitHub Private Vulnerability Reporting on `futr-work/worldview` (preferred), or
- Email to `security@futr.work` with reproduction steps and affected commit/version.

Include:
- Description of the issue and potential impact (e.g., path/secret leakage, auth bypass, non-loopback exposure, XSS in `viewer/`).
- Minimal reproduction steps or failing test case.
- Any suggested remediation.

We aim to acknowledge reports within 48 hours and coordinate a fix before public disclosure.

## Supported Versions

| Version | Supported |
|---|---|
| `0.1.x` / `main` | Yes |

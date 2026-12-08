# Changelog

All notable changes to **Worldview** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- **Rescan no longer erases agent-authored maps**: `worldview scan --write-overlay`, the viewer's **Run Live Local Rescan** button, and the daily `daemon install` job now replace only scanner-owned entries (loopback services, active-branch workflows, and their conduits) and carry forward every agent-written space, entity, conduit, and gap in `system-scan.json`.
- **Session token kept out of daemon logs**: `worldview serve` prints the token only to an interactive terminal; under `launchd` or redirected output it points to the `0600` `bridge-session.json` instead.

### Security
- Sanitizer now also rejects Slack/Discord webhook URLs, Twilio API keys, Telegram bot tokens, lowercase PEM headers, Tailscale `*.ts.net` hostnames, `file://` URIs, `/Users/` and `/Volumes/` paths without a leading separator, and zero-padded dotted-quad IPv4 (`010.0.0.1`).
- CI verifies the gitleaks download against its published SHA-256 and pins `ruff`.

### Changed
- Port `8787` is labelled **Wrangler / Local Dev** (`system-scan:ops_resource:wrangler-dev`) instead of Factory Pod Dev.
- Docs mark `factory-hub` as optional and not yet public, and document IPv6 rejection.

## [0.1.0] - 2026-12-08

### Added
- **Initial open-source release of Worldview** (`futr-worldview`): zero-dependency Python 3.11+ read-only 3D & 2D spatial operational atlas and evidence projection with first-class support for [futr-work/factory-pods](https://github.com/futr-work/factory-pods).
- **Three spatial views (`V`)**: **3D Data Center Floor** (`?mode=floor`), **3D Cosmos Universe** (`?mode=cosmos` / `?mode=3d`), and **2D Schematic** (`?mode=2d`), with curved 3D Bézier conduits, `Links: All | Focus | Off` (`L`), and instant deselection (`Esc`, empty-canvas click, or **Clear**).
- **Semantic 3D geometry & interactive Key (`K`)**: distinct 3D silhouettes per entity class (`reactor_core`, `server_rack`, `gyroscope`, `hex_deck`, `diamond`, `pylon`), floating glass Key & Legend overlay with inline SVG icons and click-to-isolate filtering, `/api/v1/legend`, and `worldview query legend`.
- **Stack-agnostic Onboarding & Full System Scan (`worldview scan-prompt`)**: governed prompt for any AI coding agent to author a validated, zero-secret `~/.local/state/worldview/system-scan.json` overlay with custom `legend`, `spaces`, `entities`, and `conduits` (preserved across rescans).
- **Offline `--demo` mode**: zero-config showcase of all 6 open-source Factory Pods reference pods (`starter`, `model-governor`, `sentinel-radar`, `authority-seo`, `measurement`, `accounts`) bound to `factory-hub`.
- **Hardened security & privacy boundary**:
  - Loopback-only (`127.0.0.1` / `localhost`) HTTP + SSE bridge with per-launch token auth (`HttpOnly; SameSite=Strict` cookie + `Bearer`), `Host`/`Origin` validation, strict CSP, DOM-text-only rendering, and `405 read_only_api` on write verbs.
  - Contract-boundary sanitizer (`worldview/model.py`) rejecting secret keys/tokens (OpenAI, Anthropic, Stripe, Slack, Google, GitHub, AWS, JWT, PEM, `Bearer`/`Basic`, inline credentials, npm, Hugging Face, GitLab, PyPI, Slack app-level, DigitalOcean, Shopify, Linear, SendGrid), credentialed URIs, non-loopback raw IPv4 and IPv6 addresses, Unix/Windows host paths, and sensitive dotpaths (`~/.ssh/`, `~/.aws/`, etc.) across all adapters and overlays.
  - Friendly Python 3.11+ version guard for stock macOS Python 3.9.
  - Generic public-hygiene scanner (`scripts/check_public_hygiene.py`) supporting CI-injected `PUBLIC_HYGIENE_DENYLIST` secrets alongside `gitleaks` in GitHub Actions.

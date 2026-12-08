# Contributing to Worldview

Thank you for contributing to Worldview. This guide covers local development, testing, and the architectural rules that keep Worldview read-only, epistemically honest, and safe for public repositories.

## Development Setup

Worldview has **zero required runtime Python dependencies** beyond Python 3.11+ standard library.

```bash
git clone https://github.com/futr-work/worldview.git
cd worldview

# Optional: install editable CLI entrypoint (`worldview`)
python3 -m pip install -e .
```

For linting and tests, install `ruff` (and optionally `pytest` and `jsonschema`):

```bash
python3 -m pip install ruff pytest jsonschema
```

## Verification Suite

Run these checks before opening a pull request:

```bash
# 1. Python lint
ruff check .

# 2. Unit & integration tests (includes schema, adapter, bridge, demo, and public-hygiene tests)
python3 -m unittest discover -s tests -p "test_*.py" -v

# 3. Viewer JavaScript syntax check
node --check viewer/scene.js
node --check viewer/inspector.js

# 4. Public hygiene & secret scan
python3 scripts/check_public_hygiene.py --check-git
gitleaks detect --source . --no-git --no-banner --redact --exit-code 1
```

You can also run the zero-config demo CLI smoke commands:

```bash
python3 -m worldview query --demo --state-dir /tmp/wv-dev summary
python3 -m worldview query --demo --state-dir /tmp/wv-dev failed-runs
python3 -m worldview query --demo --state-dir /tmp/wv-dev coverage
python3 -m worldview query --demo --state-dir /tmp/wv-dev timeline
python3 -m worldview query --demo --state-dir /tmp/wv-dev search --q measurement
python3 -m worldview query --demo --state-dir /tmp/wv-dev inspect factory-mesh:pod:measurement
python3 -m worldview query --demo --state-dir /tmp/wv-dev neighborhood factory-mesh:pod:measurement --depth 2
python3 -m worldview scan-prompt --demo --state-dir /tmp/wv-dev > /dev/null
```

## Non-Negotiable Contribution Rules

1. **Read-only toward source systems**: Adapters and the scanner must never mutate source repositories, configs, SQLite databases (`?mode=ro`), LaunchAgents, or Factory Pods. Worldview writes only inside its own `--state-dir` (default `~/.local/state/worldview`).
2. **Epistemic integrity**:
   - Always label `provenance` accurately (`observed`, `derived`, `configured`, `unknown`).
   - Always label conduit `resolution` accurately (`resolved`, `unresolved`, `unknown`).
   - Preserve the distinction between `0` and `unavailable` (`null` / explicit `unavailable_metrics`).
   - Never fabricate causal conduits from timestamp proximity alone.
3. **Human + Agent parity**: Any new view, query filter, or inspection detail added to `viewer/` should have corresponding support in `worldview/query.py`, `worldview/bridge.py` (`/api/v1/*`), and `python3 -m worldview query`.
4. **Security & DOM safety**:
   - Keep `WorldviewBridge` loopback-only (`127.0.0.1` / `localhost`) and authenticated.
   - Never use `innerHTML` in `viewer/`; build DOM nodes with `document.createElement` and `textContent`.
   - Never copy raw host paths (`/Users/...`, `/home/...`), secrets, `EnvironmentVariables`, or prompt text into projected records.
5. **Public hygiene**: Never commit personal paths, usernames, real Cloudflare `*.workers.dev` URLs, real D1 `database_id` UUIDs, or credentials—including inside test fixtures (construct negative test canaries dynamically or use safe placeholders).

## Pull Request Process

1. Create a focused branch off `main`.
2. Add or update tests in `tests/` for any behavior or schema change.
3. Ensure all checks in the Verification Suite pass.
4. Fill out `.github/PULL_REQUEST_TEMPLATE.md` and submit your PR.

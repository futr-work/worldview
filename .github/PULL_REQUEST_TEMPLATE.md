## Summary
What changed and why.

## Verification
- [ ] `ruff check .` passes with 0 errors
- [ ] `python3 -m unittest discover -s tests -p "test_*.py" -v` passes
- [ ] `node --check viewer/scene.js viewer/inspector.js` passes
- [ ] `python3 scripts/check_public_hygiene.py --check-git` passes with 0 findings
- [ ] `gitleaks detect --source . --no-git --no-banner --redact --exit-code 1` passes with 0 leaks

## Architecture & Hygiene Checklist
- [ ] Read-only source boundary preserved (no mutations outside `--state-dir`)
- [ ] Zero secrets, credentials, real cloud IDs, or raw host paths in code, tests, docs, or exported payloads
- [ ] Epistemic states (`observed` / `configured` / `derived` / `unknown`, `resolved` / `unresolved`, `0` vs `unavailable`) preserved
- [ ] Human + Agent parity maintained (`viewer/` and `worldview query` / `/api/v1/*`)

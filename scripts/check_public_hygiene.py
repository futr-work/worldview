#!/usr/bin/env python3
"""Public-repository hygiene gate for Futr Work Worldview.

Scans repository files (and optionally git commits/tags with --check-git)
for absolute host paths, tailnet hostnames, real cloud IDs, credential/secret
patterns, and optional operator-specific terms supplied via the
PUBLIC_HYGIENE_DENYLIST environment variable (comma- or newline-separated)
or --denylist-file.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SELF_PATH = "scripts/check_public_hygiene.py"


@dataclass(frozen=True)
class HygieneRule:
    name: str
    pattern: re.Pattern[str]


BASE_RULES: tuple[HygieneRule, ...] = (
    HygieneRule(
        "absolute host/home path",
        re.compile(
            r"/(?:Users|home)/(?!runner\b)[A-Za-z0-9._-]+(?:/|$|\s|\"|')"
            r"|/private/var/"
            r"|(?i:(?:^|[\s\"'=(])[A-Z]:[/\\](?:Users|Windows|ProgramData|Program Files)(?:[/\\]|$))"
        ),
    ),
    HygieneRule(
        "tailnet hostname",
        re.compile(r"(?i)\b[a-z0-9-]+\.(?:tail[0-9a-f]{4,}\.)?ts\.net\b|\btail[0-9a-f]{6}\b"),
    ),
    HygieneRule(
        "real Cloudflare workers.dev subdomain",
        re.compile(r"(?i)(?<![a-z0-9-])(?!your-worker\.|example\.)[a-z0-9][a-z0-9-]*\.workers\.dev\b"),
    ),
    HygieneRule(
        "real D1 database_id UUID",
        re.compile(r'(?i)"database_id"\s*:\s*"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"'),
    ),
    HygieneRule(
        "secrets manager projectId",
        re.compile(r"(?i)--projectId=[0-9a-f-]{36}"),
    ),
    HygieneRule(
        "secret or private key pattern",
        re.compile(
            r"\bsk-[A-Za-z0-9_-]{12,}\b"
            r"|\bsk_[A-Za-z0-9_-]{12,}\b"
            r"|\b(?:rk|pk)_(?:live|test)_[A-Za-z0-9_-]{12,}\b"
            r"|\bwhsec_[A-Za-z0-9_-]{12,}\b"
            r"|\bxox[baprs]-[A-Za-z0-9-]{10,}\b"
            r"|\bAIza[0-9A-Za-z_-]{20,}\b"
            r"|\bgh[pousr]_[A-Za-z0-9]{20,}\b"
            r"|\bgithub_pat_[A-Za-z0-9_]{20,}\b"
            r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
            r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
            r"|(?i:\b[a-z][a-z0-9+.-]*://[^\s/@]*:[^\s/@]+@[^\s/]+)"
            r"|-----BEGIN [A-Z ]+PRIVATE KEY-----"
        ),
    ),
)

_SKIP_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "venv", "node_modules"})


def load_denylist_terms(*, env_value: str | None = None, denylist_file: Path | None = None) -> list[str]:
    """Load optional operator-specific terms from PUBLIC_HYGIENE_DENYLIST or a local file."""
    raw_chunks: list[str] = []
    if env_value is None:
        env_value = os.environ.get("PUBLIC_HYGIENE_DENYLIST", "")
    if env_value:
        raw_chunks.append(env_value)
    if denylist_file is not None and denylist_file.is_file():
        raw_chunks.append(denylist_file.read_text(encoding="utf-8"))

    terms: list[str] = []
    seen: set[str] = set()
    for chunk in raw_chunks:
        for line in chunk.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for part in stripped.split(","):
                term = part.strip()
                if term and term.lower() not in seen:
                    seen.add(term.lower())
                    terms.append(term)
    return terms


def build_rules(*, extra_terms: list[str] | None = None) -> tuple[HygieneRule, ...]:
    rules = list(BASE_RULES)
    terms = extra_terms if extra_terms is not None else load_denylist_terms()
    if terms:
        joined = "|".join(re.escape(t) for t in terms)
        rules.append(HygieneRule("custom denylist term", re.compile(rf"(?i)(?:{joined})")))
    return tuple(rules)


def scan_text_lines(text: str, *, label: str, rules: tuple[HygieneRule, ...] | None = None) -> list[str]:
    active_rules = rules if rules is not None else build_rules()
    findings: list[str] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for rule in active_rules:
            if rule.pattern.search(line):
                snippet = line.strip()[:120]
                findings.append(f"{label}:{line_no}: {rule.name}: {snippet}")
    return findings


def list_repo_files(repo_root: Path) -> list[Path]:
    """List tracked + untracked non-ignored files in repo_root."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "-co", "--exclude-standard", "-z"],
            capture_output=True,
            check=True,
        )
        raw_paths = [p for p in res.stdout.decode("utf-8", errors="replace").split("\0") if p]
        return sorted(repo_root / p for p in raw_paths if (repo_root / p).is_file())
    except (OSError, subprocess.SubprocessError):
        files: list[Path] = []
        for p in repo_root.rglob("*"):
            if not p.is_file():
                continue
            if any(part in _SKIP_DIRS for part in p.relative_to(repo_root).parts):
                continue
            files.append(p)
        return sorted(files)


def scan_files(
    repo_root: Path,
    *,
    paths: list[Path] | None = None,
    rules: tuple[HygieneRule, ...] | None = None,
) -> tuple[int, list[str]]:
    active_rules = rules if rules is not None else build_rules()
    targets = paths if paths is not None else list_repo_files(repo_root)
    scanned = 0
    findings: list[str] = []
    for path in targets:
        try:
            rel = path.relative_to(repo_root).as_posix()
        except ValueError:
            rel = str(path)
        if rel == SELF_PATH:
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        scanned += 1
        text = raw.decode("utf-8", errors="replace")
        findings.extend(scan_text_lines(text, label=rel, rules=active_rules))
    return scanned, findings


def scan_git_metadata(repo_root: Path, *, rules: tuple[HygieneRule, ...] | None = None) -> list[str]:
    active_rules = rules if rules is not None else build_rules()
    findings: list[str] = []
    if not (repo_root / ".git").exists():
        return findings

    checks = (
        ("commit_meta", ["git", "-C", str(repo_root), "log", "--all", "--format=%H %an <%ae> %cn <%ce>"]),
        ("commit_message", ["git", "-C", str(repo_root), "log", "--all", "--format=%H %B"]),
        ("tag_meta", ["git", "-C", str(repo_root), "for-each-ref", "refs/tags", "--format=%(refname:short) %(taggername) %(taggeremail) %(subject) %(body)"]),
    )
    for label, cmd in checks:
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except OSError:
            continue
        if res.returncode != 0 or not res.stdout.strip():
            continue
        findings.extend(scan_text_lines(res.stdout, label=f"git:{label}", rules=active_rules))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Worldview public repository hygiene")
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--check-git", action="store_true", help="Also scan git commit/author/tag metadata")
    parser.add_argument("--denylist-file", type=Path, default=None, help="Optional local denylist file (outside repo)")
    args = parser.parse_args(argv)

    terms = load_denylist_terms(denylist_file=args.denylist_file)
    rules = build_rules(extra_terms=terms)
    scanned, findings = scan_files(args.repo_root, rules=rules)
    if args.check_git:
        findings.extend(scan_git_metadata(args.repo_root, rules=rules))

    if findings:
        sys.stderr.write(f"public-hygiene: {len(findings)} finding(s) across {scanned} files:\n")
        for f in findings:
            sys.stderr.write(f"  - {f}\n")
        return 1

    sys.stdout.write(f"public-hygiene: {scanned} files clean\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

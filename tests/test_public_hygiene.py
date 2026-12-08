"""Tests for scripts/check_public_hygiene.py generic rules and PUBLIC_HYGIENE_DENYLIST support."""

from __future__ import annotations

import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from scripts.check_public_hygiene import (
    build_rules,
    list_repo_files,
    load_denylist_terms,
    scan_files,
    scan_git_metadata,
    scan_text_lines,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class PublicHygieneTests(unittest.TestCase):
    def test_generic_rules_catch_synthetic_leaks_and_allow_clean_placeholders(self) -> None:
        base_rules = build_rules(extra_terms=[])
        positives = [
            "/" + "Users/sample/repo/file.txt",
            "/" + "home/alice/secrets.txt",
            "/" + "private/var/tmp/x",
            "C:\\" + "Users\\alice\\project",
            "host.ts" + ".net",
            "tail" + "a1b2c3",
            "my-private-app" + ".workers.dev",
            '"database_id": "' + ("0" * 8) + "-" + ("1" * 4) + "-" + ("2" * 4) + "-" + ("3" * 4) + "-" + ("4" * 12) + '"',
            "--projectId=" + ("a" * 8) + "-" + ("b" * 4) + "-" + ("c" * 4) + "-" + ("d" * 4) + "-" + ("e" * 12),
            "sk-" + "canary-1234567890abcd",
            "rk_" + "live_1234567890abcdef",
            "xox" + "b-1234567890-abcdef",
            "AIza" + "SyDummyKey1234567890abcd",
            "ghp_" + "A" * 24,
            "AKIA" + "0123456789ABCDEF",
            "postgres://" + "admin:s3cr3t@db.internal:5432/prod",
            "-----BEGIN RSA " + "PRIVATE KEY-----",
        ]
        for canary in positives:
            hits = scan_text_lines(canary, label="synthetic", rules=base_rules)
            self.assertGreaterEqual(len(hits), 1, msg=f"Expected rule match for canary: {canary}")

        clean_lines = [
            "/home/runner/work/worldview/worldview",
            "https://your-worker.workers.dev",
            '"database_id": "REPLACE_WITH_D1_DATABASE_ID"',
            "~/factory-pods/pods/starter/pod.toml",
            "factory-mesh:pod:measurement",
            "hub-sessions:hub_session:factory-pods",
            "memory-sidecar:service:local-sidecar",
        ]
        for line in clean_lines:
            self.assertEqual(scan_text_lines(line, label="clean", rules=base_rules), [], msg=f"Unexpected hit for: {line}")

    def test_custom_denylist_env_var_and_file(self) -> None:
        terms = load_denylist_terms(env_value="acme-secret-codename, internal-node-42\n")
        self.assertEqual(terms, ["acme-secret-codename", "internal-node-42"])
        rules = build_rules(extra_terms=terms)
        self.assertGreaterEqual(len(scan_text_lines("deploy to INTERNAL-NODE-42", label="env", rules=rules)), 1)
        self.assertEqual(scan_text_lines("deploy to public-edge", label="env", rules=rules), [])

        with tempfile.TemporaryDirectory() as td:
            dl = Path(td) / "denylist.txt"
            dl.write_text("# comment\nproject-obsidian\n", encoding="utf-8")
            file_terms = load_denylist_terms(env_value="", denylist_file=dl)
            self.assertEqual(file_terms, ["project-obsidian"])

    def test_repo_public_hygiene_scope(self) -> None:
        all_files = list_repo_files(REPO_ROOT)
        scanned, findings = scan_files(REPO_ROOT, paths=all_files, rules=build_rules(extra_terms=[]))
        self.assertGreater(scanned, 0)
        self.assertEqual(findings, [], msg="\n".join(findings))

    def test_git_metadata_hygiene_check(self) -> None:
        rules = build_rules(extra_terms=["acme-codename"])
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.name", "Futr Work"], cwd=repo, capture_output=True, check=True)
            subprocess.run(["git", "config", "user.email", "noreply@futr.work"], cwd=repo, capture_output=True, check=True)
            (repo / "README.md").write_text("# Clean Repo\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=repo, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "feat: clean initial commit"], cwd=repo, capture_output=True, check=True)
            self.assertEqual(scan_git_metadata(repo, rules=rules), [])

            subprocess.run(
                ["git", "commit", "--allow-empty", "-m", "chore: leak acme-codename ref"],
                cwd=repo,
                capture_output=True,
                check=True,
            )
            hits = scan_git_metadata(repo, rules=rules)
            self.assertTrue(any("commit_message" in h for h in hits))

    def test_pyproject_pep621_authors_and_entrypoint(self) -> None:
        data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        authors = project.get("authors", [])
        self.assertGreater(len(authors), 0)
        for author in authors:
            self.assertIsInstance(author, dict)
            self.assertTrue(set(author.keys()).issubset({"name", "email"}), msg=f"Invalid PEP 621 author keys: {author}")
        self.assertEqual(project.get("scripts", {}).get("worldview"), "worldview.__main__:main")


if __name__ == "__main__":
    unittest.main()

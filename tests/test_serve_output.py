"""`worldview serve` must not write the session token into captured (non-TTY) output."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from worldview.__main__ import _token_banner


class ServeTokenOutputTests(unittest.TestCase):
    def test_redirected_serve_output_omits_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            proc = subprocess.Popen(
                [sys.executable, "-m", "worldview", "serve", "--demo", "--port", "0",
                 "--max-duration", "2", "--state-dir", str(state_dir)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            first_lines = [proc.stdout.readline() for _ in range(2)]
            token = json.loads((state_dir / "bridge-session.json").read_text(encoding="utf-8"))["token"]
            rest, _ = proc.communicate(timeout=15)
            output = "".join(first_lines) + rest
            self.assertNotIn(token, output)
            self.assertIn("bridge-session.json", output)

    def test_interactive_banner_shows_token(self) -> None:
        banner = _token_banner("tok123", Path("/tmp/x/bridge-session.json"), interactive=True)
        self.assertIn("tok123", banner)


if __name__ == "__main__":
    unittest.main()

"""U4 tests: owner-only permissions, deterministic landmark permanence, and replay/resync."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

from worldview.history import ProjectionStore
from worldview.layout import LayoutAllocator
from worldview.model import EvidenceHandle, SourceCoverage, Space


def _ws(name: str) -> Space:
    return Space(
        id=f"workspaces:workspace:{name}",
        adapter="workspaces",
        kind="workspace",
        native_id=name,
        label=name,
        status="active",
        provenance="configured",
        evidence=[EvidenceHandle(source="test", locator=f"ws#{name}", observed_at="2026-12-06T00:00:00Z")],
    )


class LayoutAndReplayTests(unittest.TestCase):
    def test_owner_only_permissions_and_permanence_across_additions_and_restart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_dir = Path(td) / "wv-state"
            alloc1 = LayoutAllocator(state_dir)
            s1 = [_ws("beta"), _ws("gamma")]
            alloc1.assign_all(s1, [])

            dir_mode = stat.S_IMODE(os.stat(state_dir).st_mode)
            file_mode = stat.S_IMODE(os.stat(state_dir / "layout-manifest.json").st_mode)
            self.assertEqual(dir_mode, 0o700)
            self.assertEqual(file_mode, 0o600)

            orig_coords = {s.id: (s.datum.x, s.datum.y) for s in s1}

            # Simulate restart + adding an alphabetically earlier workspace ("aaa-new")
            alloc2 = LayoutAllocator(state_dir)
            s2 = [_ws("aaa-new"), _ws("gamma"), _ws("beta")]
            alloc2.assign_all(s2, [])

            new_coords = {s.id: (s.datum.x, s.datum.y) for s in s2}
            self.assertEqual(new_coords["workspaces:workspace:beta"], orig_coords["workspaces:workspace:beta"])
            self.assertEqual(new_coords["workspaces:workspace:gamma"], orig_coords["workspaces:workspace:gamma"])
            self.assertNotEqual(new_coords["workspaces:workspace:aaa-new"], orig_coords["workspaces:workspace:beta"])

    def test_replay_retention_eviction_and_epoch_resync(self) -> None:
        store = ProjectionStore(max_revisions=4)
        cov = [SourceCoverage(source="test", status="ok", observed_at="2026-12-06T00:00:00Z", record_count=1)]
        for i in range(6):
            store.commit(
                spaces=[_ws(f"ws-{j}") for j in range(i + 1)],
                entities=[],
                conduits=[],
                pulses=[],
                coverage=cov,
                conflicts=[],
                observed_at=f"2026-12-06T00:0{i}:00Z",
            )

        self.assertEqual(store.retained_revisions(), [3, 4, 5, 6])
        self.assertIsNone(store.get_snapshot(revision=1))
        snap4 = store.get_snapshot(revision=4)
        self.assertIsNotNone(snap4)
        self.assertEqual(len(snap4["spaces"]), 4)

        # Expired cursor triggers resync
        expired = store.get_deltas_since(cursor_epoch=store.epoch, cursor_revision=1)
        self.assertTrue(expired["resync_required"])
        self.assertEqual(expired["reason"], "retention_exceeded")

        # Wrong epoch triggers resync
        wrong_ep = store.get_deltas_since(cursor_epoch="ep-old", cursor_revision=5)
        self.assertTrue(wrong_ep["resync_required"])
        self.assertEqual(wrong_ep["reason"], "epoch_mismatch")

        # Valid cursor returns exact delta
        ok = store.get_deltas_since(cursor_epoch=store.epoch, cursor_revision=5)
        self.assertFalse(ok["resync_required"])
        self.assertEqual([d["revision"] for d in ok["deltas"]], [6])


if __name__ == "__main__":
    unittest.main()

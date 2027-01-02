from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tools import rehearse_release


@unittest.skipUnless(
    os.name == "posix", "The stand-in for a launcher is a shell script"
)
class RehearsalTests(unittest.TestCase):
    def test_a_rehearsal_that_fails_leaves_no_server_behind(self) -> None:
        with tempfile.TemporaryDirectory(prefix="catlabel-rehearsal-") as directory:
            root = Path(directory)
            launcher = root / "launcher"
            launcher.write_text(
                f'#!/bin/sh\nsleep 60 &\necho $! > "{root}/child"\nwait\n'
            )
            launcher.chmod(0o755)
            with (
                mock.patch.object(rehearse_release, "START_SECONDS", 1),
                self.assertRaisesRegex(RuntimeError, "did not start"),
            ):
                rehearse_release._start_and_quit(launcher, root)
            child = int((root / "child").read_text())
        deadline = time.monotonic() + 5
        while self._is_running(child):
            self.assertLess(time.monotonic(), deadline, "The server still runs.")
            time.sleep(0.01)

    def _is_running(self, process: int) -> bool:
        try:
            os.kill(process, 0)
        except ProcessLookupError:
            return False
        # Whoever adopts a stopped process may take a moment to forget it.
        state = Path(f"/proc/{process}/stat")
        return not (state.exists() and ") Z " in state.read_text())


if __name__ == "__main__":
    unittest.main()

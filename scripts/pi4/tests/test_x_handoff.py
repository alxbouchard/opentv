"""Press/release across a page replacement. Packaged extension; no upstream X traffic."""
import json
import os
import subprocess
import tempfile
import unittest

from tests.test_x_tv import EXT_DST, INSTALL, NODE, full_chrome, sh


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "requires full Chromium and Playwright")
class TestNativeHandoff(unittest.TestCase):
    def test_release_keeps_the_original_gesture(self):
        with tempfile.TemporaryDirectory(prefix="otvx-release-") as root:
            install = sh([INSTALL, "--root", root, "--skip-preflight"])
            self.assertEqual(install.returncode, 0, install.stderr.decode()[-900:])
            cfg = {"ext": os.path.join(root, EXT_DST.lstrip("/")), "chrome": full_chrome()}
            script = os.path.join(os.path.dirname(__file__), "e2e_x_handoff.js")
            assert NODE
            run = subprocess.run([NODE, script, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)],
                                 capture_output=True, text=True, timeout=235)
            self.assertEqual(run.returncode, 0, run.stdout[-900:] + run.stderr[-2200:])
            self.assertEqual(run.stdout.strip(), "PASS")

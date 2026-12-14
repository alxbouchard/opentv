"""Real packaged extension on local pages only. No account or upstream request."""
import json
import os
import subprocess
import tempfile
import unittest

from opentv_pi import xcontext
from tests.test_x_tv import EXT_DST, INSTALL, NODE, full_chrome, sh


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "requires full Chromium and Playwright")
class TestIntent(unittest.TestCase):
    def test_manual_alternative(self):
        with tempfile.TemporaryDirectory(prefix="otvxintent") as root:
            p = sh([INSTALL, "--root", root, "--skip-preflight"])
            self.assertEqual(p.returncode, 0, p.stderr.decode()[-1000:])
            cfg = {"ext": os.path.join(root, EXT_DST.lstrip("/")), "chrome": full_chrome(),
                   "ext_id": xcontext.EXTENSION_ID}
            script = os.path.join(os.path.dirname(__file__), "e2e_x_like_intent.js")
            assert NODE
            run = subprocess.run([NODE, script, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)],
                                 timeout=110, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout[-800:] + run.stderr[-1800:])
            self.assertEqual(run.stdout.strip(), "PASS")

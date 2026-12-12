"""TFCE in the GUI: the tick box runs the CLI action, and the viewer shows a finished TFCE folder."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from lib import group_tfce
from spm_bids_runner_gui import app
from tests.browser_support import (chromium_available, go_to_stage, make_dataset, start_server, sync_playwright)
from tests.test_group_tfce import OUT, SUBJECTS, make_group
from tests.test_results_viewer import REL, make_analysis


class TestRunEndpoint(unittest.TestCase):
    def run_with(self, n_perm):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp) / "s.json"
            settings.write_text(json.dumps({"WD": tmp}))
            with patch("webapp.web_execution_api.subprocess.Popen", return_value=MagicMock(pid=4242)) as popen:
                res = app.test_client().post("/run", json={"actions": ["tfce"], "settings": str(settings),
                                                           "n_perm": n_perm})
        return res, popen

    def test_permutations_reach_the_command_line(self):
        res, popen = self.run_with(5000)
        self.assertEqual(res.status_code, 200, res.get_json())
        command = popen.call_args[0][0]
        self.assertEqual(command[command.index("--n-perm") + 1], "5000")

    def test_nonsense_permutations_are_refused(self):
        for bad in (0, -1, "1000; rm", True, 10 ** 9):
            res, popen = self.run_with(bad)
            self.assertEqual(res.status_code, 400, bad)
            popen.assert_not_called()


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name).resolve()
        make_dataset(root)
        make_group(root / "derivs")
        group_tfce.run_group_tfce(root / "derivs", SUBJECTS, n_perm=100, log=lambda *_: None)
        shutil.rmtree(root / "derivs" / REL)  # sub-01 gets a folder the first-level viewer can show
        make_analysis(root / "derivs")
        cls.server, cls.base, cls.pid = start_server(root)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.kill()
        cls.server.wait()
        cls.tmp.cleanup()

    def test_options_stage_offers_tfce_with_permutations(self):
        page = self.browser.new_page()
        page.goto(f"{self.base}/analysis/{self.pid}")
        go_to_stage(page, "options")
        page.check("#tfce")
        self.assertIn("tfce", page.evaluate("getFullFormData().actions"))
        self.assertEqual(page.evaluate("getFullFormData().n_perm"), 1000)
        page.select_option("#n_perm", "5000")
        self.assertEqual(page.evaluate("getFullFormData().n_perm"), 5000)
        page.close()

    def test_viewer_switches_to_tfce_mode(self):
        page = self.browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{self.base}/results/{self.pid}")
        page.wait_for_selector("#res-table tbody tr")
        page.select_option("#res-analysis", f"{OUT}/blob")
        page.wait_for_function("document.getElementById('res-info').textContent.includes('TFCE')")
        self.assertEqual(page.input_value("#res-correction"), "tfce")
        offered = "[...document.getElementById('res-correction').options].filter(o => !o.hidden).map(o => o.value)"
        self.assertEqual(page.evaluate(offered), ["tfce", "cluster-perm"])
        self.assertEqual(page.input_value("#res-p"), "0.05")
        self.assertFalse(page.is_visible("#res-design"))
        self.assertGreaterEqual(page.locator("#res-table tbody tr button").count(), 1)
        page.select_option("#res-correction", "cluster-perm")
        page.wait_for_function("document.getElementById('res-info').textContent.includes('cluster FWE')")
        self.assertEqual((page.input_value("#res-p"), page.input_value("#res-cp")), ("0.001", "0.05"))
        self.assertTrue(page.is_disabled("#res-p"))  # the permutations were run with this value
        self.assertGreaterEqual(page.locator("#res-table tbody tr button").count(), 1)
        # and back to a first-level analysis
        page.select_option("#res-analysis", REL)
        page.wait_for_function("document.getElementById('res-correction').value === 'none'")
        self.assertEqual(page.evaluate(offered), ["none", "fwe", "cluster"])
        self.assertFalse(page.is_disabled("#res-p"))
        self.assertFalse(page.is_visible("#res-cp"))
        self.assertEqual(errors, [])
        page.close()

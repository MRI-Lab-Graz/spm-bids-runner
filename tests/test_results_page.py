"""The results page and its read-only API."""
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tests.browser_support import chromium_available, make_dataset, start_server, sync_playwright
from tests.test_results_viewer import REL, make_analysis


class TestResultsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name).resolve()
        make_dataset(root)
        make_analysis(root / "derivs")
        cls.server, cls.base, cls.pid = start_server(root)

    @classmethod
    def tearDownClass(cls):
        cls.server.kill()
        cls.server.wait()
        cls.tmp.cleanup()

    def get(self, path, **query):
        url = f"{self.base}{path}?{urllib.parse.urlencode(query)}"
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_lists_design_and_map(self):
        api = f"/api/results/{self.pid}"
        self.assertEqual(self.get(f"{api}/analyses")[1]["analyses"], [REL])
        status, data = self.get(f"{api}/analysis", analysis=REL)
        self.assertEqual((status, data["contrasts"]), (200, [{"index": 1, "name": "a_gt_b"}]))
        self.assertTrue(data["design"].startswith("data:image/png"))
        status, data = self.get(f"{api}/map", analysis=REL, contrast=1, p=0.001, k=3)
        self.assertEqual((status, [c["voxels"] for c in data["clusters"]]), (200, [27]))
        status, data = self.get(f"{api}/map", analysis=REL, contrast=1, p=0.05, k=0, correction="fwe")
        self.assertEqual((status, data["correction"]), (200, "fwe"))
        self.assertGreater(data["t_threshold"], 3)
        status, data = self.get(f"{api}/map", analysis=REL, contrast=1, p=0.001, k=0, correction="cluster",
                                cluster_p=0.05)
        self.assertEqual((status, [c["voxels"] for c in data["clusters"]]), (200, [27]))
        status, data = self.get(f"{api}/map", analysis=REL, contrast=1, p=0.001, k=0, correction="cluster",
                                cluster_p=0.5)
        self.assertEqual((status, len(data["clusters"])), (200, 2))

    def test_only_found_analyses_and_sane_numbers_are_accepted(self):
        api = f"/api/results/{self.pid}"
        for analysis in ("../..", "/etc", REL + "/../../..", ""):
            self.assertEqual(self.get(f"{api}/analysis", analysis=analysis)[0], 404, analysis)
        self.assertEqual(self.get(f"{api}/map", analysis=REL, contrast="x", p=0.001, k=0)[0], 400)
        self.assertEqual(self.get(f"{api}/map", analysis=REL, contrast=1, p=2, k=0)[0], 400)
        self.assertEqual(self.get("/api/results/nope/analyses")[0], 404)

    @unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
    def test_page_shows_brain_table_design_and_follows_the_threshold(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"{self.base}/results/{self.pid}")
            page.wait_for_selector("#res-table tbody tr")
            self.assertEqual(page.locator("#res-table tbody tr").count(), 1)  # default: at least 10 voxels
            self.assertTrue(page.get_attribute("#res-brain", "src").startswith("data:image/png"))
            self.assertTrue(page.get_attribute("#res-design", "src").startswith("data:image/png"))
            page.fill("#res-k", "0")
            page.press("#res-k", "Enter")
            page.wait_for_function("document.querySelectorAll('#res-table tbody tr').length === 2")
            page.click("#res-table tbody tr button")
            page.wait_for_function("document.getElementById('res-at').textContent.includes('12, -16, -10')")
            page.select_option("#res-correction", "fwe")
            self.assertEqual(page.input_value("#res-p"), "0.05")
            page.wait_for_function("document.getElementById('res-info').textContent.includes('FWE')")
            self.assertFalse(page.is_visible("#res-cp"))
            page.select_option("#res-correction", "cluster")
            self.assertEqual((page.input_value("#res-p"), page.input_value("#res-cp")), ("0.001", "0.05"))
            page.wait_for_function("document.getElementById('res-info').textContent.includes('cluster FWE')")
            self.assertTrue(page.is_visible("#res-p-cluster"))
            self.assertEqual(page.locator("#res-table tbody tr").count(), 1)
            self.assertEqual(page.locator("#res-table tbody tr td:visible").count(), 6)
            page.fill("#res-cp", "0.5")
            page.press("#res-cp", "Enter")
            page.wait_for_function("document.querySelectorAll('#res-table tbody tr').length === 2")
            page.select_option("#res-correction", "none")
            self.assertEqual(page.input_value("#res-p"), "0.001")
            self.assertFalse(page.is_visible("#res-cp"))
            self.assertFalse(page.is_visible("#res-p-cluster"))
            page.goto(f"{self.base}/analysis/{self.pid}")
            self.assertEqual(page.get_attribute("#btn-view-results", "href"), f"/results/{self.pid}")
            self.assertEqual(errors, [])
            browser.close()

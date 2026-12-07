"""Project cards: fMRIPrep progress badge and the on-demand Validate button (the validator itself is never run)."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.browser_support import chromium_available, make_dataset, post_json, start_server, sync_playwright


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestCardStatus(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        make_dataset(self.root)  # bids/sub-01, bids/sub-02
        func = self.root / "fmriprep" / "sub-01" / "func"
        func.mkdir(parents=True)
        (func / "sub-01_task-motor_space-MNI152NLin2009cAsym_desc-preproc_bold.nii.gz").write_bytes(b"")
        self.server, base, _ = start_server(self.root)
        self.project_id = post_json(base + "/api/projects", {"name": "half done", "config": {
            "bids_folder": str(self.root / "bids"), "fmriprep_folder": str(self.root / "fmriprep")}})["project"]["id"]
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=True)
        self.page = self.browser.new_page()
        self.page.goto(base + "/projects")
        self.card = f".preflight-checks[data-project-id='{self.project_id}']"

    def tearDown(self):
        self.browser.close()
        self.pw.stop()
        self.server.kill()
        self.server.wait()
        self.tmp.cleanup()

    def test_fmriprep_badge_shows_progress_in_yellow(self):
        badge = self.page.locator(f"{self.card} [data-check='fmriprep_folder']")
        badge.locator("text=fMRIPrep 1/2").wait_for()
        self.assertIn("warning", badge.get_attribute("class"))
        self.assertIn("sub-02", badge.get_attribute("title"))
        self.assertEqual(self.page.locator(f"{self.card} [data-check='bids_folder'] span").text_content(), "BIDS")

    def test_validate_shows_the_messages_as_text(self):
        report = {"status": "error", "items": [
            {"id": "validator", "severity": "error", "subject": None, "message": "<img src=x onerror=alert(1)>E1",
             "fix": "Fix the dataset."}]}
        calls = []
        self.page.route(f"**/api/projects/{self.project_id}/validate",
                        lambda route: calls.append(route.request.method) or route.fulfill(
                            status=200, content_type="application/json", body=json.dumps(report)))
        out = self.page.locator(f"{self.card} .validate-result")
        self.page.click(f"{self.card} .btn-validate")
        out.locator("text=<img src=x onerror=alert(1)>E1").wait_for()
        self.assertEqual(calls, ["POST"])
        self.assertIn("error", out.text_content().lower())
        self.assertIn("Fix the dataset.", out.text_content())
        self.assertEqual(out.locator("img").count(), 0)
        self.assertFalse(self.page.locator(f"{self.card} .btn-validate").is_disabled())


if __name__ == "__main__":
    unittest.main()

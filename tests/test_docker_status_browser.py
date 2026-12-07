"""The top-bar Docker badge (static/js/docker_status.js); /api/docker-status is stubbed in the browser."""
import tempfile
import unittest
from pathlib import Path

from tests.browser_support import chromium_available, start_server, sync_playwright


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestDockerBadge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server, cls.base, cls.project_id = start_server(Path(cls.tmp.name))
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.terminate()
        cls.server.wait(timeout=10)
        cls.tmp.cleanup()

    def open(self, path, *replies):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        asked, queue = [], list(replies)

        def answer(route):
            asked.append(route.request.url.split("/api/docker-status")[1])
            reply = queue.pop(0) if len(queue) > 1 else queue[0]
            route.fulfill(status=500) if reply is None else route.fulfill(json=reply)
        page.route("**/api/docker-status*", answer)
        page.set_default_timeout(10000)
        with page.expect_response("**/api/docker-status*"):
            page.goto(self.base + path, wait_until="domcontentloaded")
        page.wait_for_function("!document.getElementById('docker-status').disabled")  # the reply is applied
        return page, asked

    def test_shows_label_and_fix_as_text_and_rechecks_on_click(self):
        page, asked = self.open(f"/analysis/{self.project_id}",
                                {"state": "not_running", "label": "<b>Docker not running</b>", "fix": "Start it."},
                                {"state": "ready", "label": "Docker ready", "fix": ""})
        badge = page.locator("#docker-status")
        self.assertEqual(badge.inner_text(), "<b>Docker not running</b>")
        self.assertEqual(badge.get_attribute("title"), "Start it.")
        self.assertIn("btn-outline-danger", badge.get_attribute("class"))
        badge.click()
        page.wait_for_function("document.getElementById('docker-status').textContent === 'Docker ready'")
        self.assertIn("btn-outline-success", badge.get_attribute("class"))
        self.assertNotIn("btn-outline-danger", badge.get_attribute("class"))
        self.assertEqual(asked, [f"?project_id={self.project_id}"] * 2)
        self.assertEqual(page.locator("#server-status").count(), 0)

    def test_hidden_for_apptainer_and_on_a_failed_request_and_no_id_outside_project_pages(self):
        for reply in ({"state": "hidden", "label": "", "fix": ""}, None):
            page, asked = self.open("/", reply)
            self.assertEqual(page.locator("#docker-status").count(), 1)
            self.assertFalse(page.locator("#docker-status").is_visible())
            self.assertEqual(asked, [""])


if __name__ == "__main__":
    unittest.main()

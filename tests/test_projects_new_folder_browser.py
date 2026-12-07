"""The projects page's folder picker can create a folder (students need an empty working directory)."""
import tempfile
import unittest
from pathlib import Path

from tests.browser_support import chromium_available, make_dataset, start_server, sync_playwright


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestPickerNewFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        make_dataset(self.root)
        self.server, base, _ = start_server(self.root)
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=True)
        self.page = self.browser.new_page()
        self.page.goto(base + "/projects")

    def tearDown(self):
        self.browser.close()
        self.pw.stop()
        self.server.kill()
        self.server.wait()
        self.tmp.cleanup()

    def open_picker(self, start: Path):
        self.page.click("#btn-new-project")
        self.page.fill("#project-output-folder", str(start))
        self.page.click(".folder-browse-btn[data-target='project-output-folder']")
        self.page.wait_for_function("p => document.getElementById('folder-selected-path').textContent === p",
                                    arg=str(start))

    def new_folder(self, name: str):
        self.page.once("dialog", lambda d: d.accept(name))
        self.page.click("#btn-folder-mkdir")

    def test_creates_the_folder_opens_it_and_selects_it(self):
        self.open_picker(self.root / "derivs")
        self.new_folder("flanker out")
        target = self.root / "derivs" / "flanker out"
        self.page.wait_for_function("p => document.getElementById('folder-selected-path').textContent === p",
                                    arg=str(target))
        self.assertTrue(target.is_dir())
        self.page.click("#btn-select-folder")
        self.assertEqual(self.page.input_value("#project-output-folder"), str(target))

    def test_refusal_is_shown_in_the_picker(self):
        self.open_picker(self.root / "derivs")
        self.new_folder("a/b")
        self.page.wait_for_selector("#folder-browse-list .alert-danger")
        self.assertFalse((self.root / "derivs" / "a").exists())

"""The GUI has no login, so it only listens to its own pages: another website in the same browser must not be able to
change anything (cross-site requests), nor read anything by pointing its own name at 127.0.0.1 (DNS rebinding)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import spm_bids_runner_gui
from lib.project_manager import ProjectManager
from spm_bids_runner_gui import app

EVIL = "https://evil.example"


class TestRequestOrigin(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        swap = patch.object(spm_bids_runner_gui, "project_manager", ProjectManager(Path(tmp.name) / "projects"))
        swap.start()
        self.addCleanup(swap.stop)

    def projects(self):
        return self.client.get("/api/projects").get_json()

    def test_a_foreign_host_name_is_refused(self):
        for host in ("evil.example", "evil.example:5000", "127.0.0.1.evil.example", "localhost.evil.example"):
            res = self.client.get("/api/projects", headers={"Host": host})
            self.assertEqual(res.status_code, 403, host)

    def test_this_machines_names_are_accepted(self):
        for host in ("localhost", "localhost:5000", "127.0.0.1:5000", "[::1]:5000"):
            self.assertEqual(self.client.get("/api/projects", headers={"Host": host}).status_code, 200, host)

    def test_another_website_cannot_change_anything(self):
        before = self.projects()
        for origin in (EVIL, "null", "http://localhost:9999"):
            res = self.client.post("/api/projects", data=json.dumps({"name": "x", "config": {}}),
                                   content_type="text/plain", headers={"Origin": origin})
            self.assertEqual(res.status_code, 403, origin)
        self.assertEqual(self.projects(), before)

    def test_another_website_cannot_stop_the_server(self):
        with patch("os._exit") as stop:
            res = self.client.post("/shutdown", headers={"Origin": EVIL})
        self.assertEqual(res.status_code, 403)
        stop.assert_not_called()

    def test_the_own_pages_and_command_line_clients_still_work(self):
        for headers in ({"Origin": "http://localhost"}, {"Origin": "http://127.0.0.1:5000", "Host": "127.0.0.1:5000"}, {}):
            res = self.client.post("/api/nothing-here", json={}, headers=headers)
            self.assertEqual(res.status_code, 404, headers)  # reaches routing: not refused

    def test_on_a_network_address_any_host_name_is_fine_but_cross_site_changes_are_not(self):
        with patch.dict(app.config, {"BIND_HOST": "0.0.0.0"}):
            self.assertEqual(self.client.get("/api/projects", headers={"Host": "labserver:5000"}).status_code, 200)
            res = self.client.post("/api/projects", json={}, headers={"Host": "labserver:5000", "Origin": EVIL})
            self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()

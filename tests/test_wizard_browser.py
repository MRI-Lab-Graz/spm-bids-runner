import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from tests.browser_support import chromium_available, post_json, start_server, sync_playwright
from tests.preflight_support import make_trees, write_model
from tests.test_readiness_panel_browser import HEAD, done, sse, subject_step

EVENTS = ("onset\tduration\ttrial_type\tresponse_validity\trt\n"
          "1\t1\ta\tvalid\t0.5\n5\t1\titem\tvalid\t0.7\n9\t1\titem\tinvalid\t0.4\n13\t1\tb\tvalid\t0.6\n")


STEPS = ["task", "transform", "regressors", "nuisance", "contrasts", "review"]
STATE_KEY = "bidspm.wizardState"
LAUNCH_KEY = "bidspm.transformerLaunchContext"
PENDING_KEY = "bidspm.pendingTransformerModel"
FILTER = {"Name": "Filter", "Input": ["trial_type"], "Query": "response_validity==valid", "Output": "ok"}


def wizard_go_to(page, step):
    """Click the strip button of a step (every earlier step must be complete) and wait until it is current."""
    page.wait_for_function("wiz.edit === wiz.built")  # moving on is refused while the preview is updating
    page.click(f"[data-wiz-btn={step}]")
    page.wait_for_selector(f"[data-wiz-btn={step}][aria-current=step]")


def box(cond):
    return f"#wiz-conditions input[value='trial_type.{cond}']"


def click_box(page, cond):
    """Toggle a condition even while the Regressors step is hidden."""
    page.evaluate("sel => document.querySelector(sel).click()", box(cond))


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestWizardPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name).resolve()  # macOS /var is a symlink
        _, fmriprep = make_trees(cls.root, task="x", events=EVENTS, space="MNI152NLin2009cAsym")
        bids, _ = make_trees(cls.root, task="y", runs=("1", "2"), space="MNI152NLin2009cAsym")  # b has no trial in run 2
        (bids / "sub-01" / "func" / "sub-01_task-y_run-2_events.tsv").write_text("onset\tduration\ttrial_type\n1\t1\ta\n")
        write_model(cls.root)
        cls.server, cls.base, cls.project_id = start_server(cls.root)
        req = urllib.request.Request(
            f"{cls.base}/api/projects/{cls.project_id}", json.dumps({"config": {"fmriprep_folder": str(fmriprep)}}).encode(),
            {"Content-Type": "application/json"}, method="PUT")
        urllib.request.urlopen(req, timeout=10)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.terminate()
        cls.server.wait(timeout=10)
        cls.tmp.cleanup()

    def tearDown(self):  # leaked pages (e.g. the analysis page after a save) keep server connections busy
        for ctx in self.browser.contexts:
            for pg in ctx.pages:
                pg.close()

    def open_wizard(self):
        page = self.browser.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        return page

    def test_page_loads_scans_and_previews(self):
        page = self.open_wizard()
        self.assertIn("trial_type.a", page.inner_text("#wiz-review"))
        self.assertEqual(page.input_value("#wiz-task"), "x")
        self.assertEqual(self.errors, [])

    def test_unchecking_a_condition_excludes_it(self):
        page = self.open_wizard()
        bodies = self.build_bodies(page)
        wizard_go_to(page, "regressors")
        page.uncheck(box("b"))
        page.wait_for_function("!document.getElementById('wiz-review').innerText.includes('trial_type.b')")
        self.assertIn("trial_type.a", page.inner_text("#wiz-review"))
        self.assertEqual(bodies[-1]["choices"]["regressors"], ["trial_type.a", "trial_type.item"])
        self.assertFalse({"recipes", "exclude"} & set(bodies[-1]["choices"]))

    def test_engine_error_is_shown_not_thrown(self):
        page = self.open_wizard()
        wizard_go_to(page, "regressors")
        page.route("**/api/wizard/build", lambda r: r.fulfill(
            status=400, body=json.dumps({"error": "x <b>y</b>"}), content_type="application/json"))
        page.uncheck(box("b"))
        page.wait_for_function("document.getElementById('wiz-error').innerText.includes('x <b>y</b>')")
        self.assertEqual(page.locator("#wiz-error b").count(), 0)
        self.assertIn("trial_type.a", page.inner_text("#wiz-review"))  # previous preview stays
        page.unroute("**/api/wizard/build")
        page.check(box("b"))
        page.wait_for_function("document.getElementById('wiz-error').innerText === ''")
        self.assertEqual(self.errors, [])

    def test_server_strings_in_the_review_are_text(self):
        page = self.open_wizard()
        page.evaluate("""renderReview({regressors: ['trial_type.<i>q</i>'], nuisance: [], contrasts: [], warnings: ['w <b>x</b>']})""")
        self.assertEqual(page.locator("#wiz-review b, #wiz-review i").count(), 0)
        self.assertIn("w <b>x</b>", page.inner_text("#wiz-review"))

    def test_save_writes_the_model_and_returns_to_analysis(self):
        page = self.open_wizard()
        wizard_go_to(page, "review")
        target = self.root / "out" / "saved.json"
        page.fill("#wiz-save-path", str(target))
        page.click("#wiz-save")
        page.wait_for_url(f"**/analysis/{self.project_id}")
        self.assertEqual(json.loads(target.read_text())["Nodes"][0]["Level"], "Run")
        cfg = json.loads(urllib.request.urlopen(f"{self.base}/api/projects/{self.project_id}/config").read())
        self.assertEqual(cfg["models_file"], str(target))

    def test_default_save_path_turns_the_model_name_into_a_safe_file_stem(self):
        page = self.open_wizard()
        wizard_go_to(page, "review")
        page.evaluate("WIZ.modelsDir = '/data/derivatives/models'")
        for name in ("../../etc/x y", "-x", "1abc", "a/b\\c", "..", "ünï", ""):
            page.fill("#wiz-name", name)
            path = page.evaluate("defaultSavePath()")
            self.assertRegex(path, r"^/data/derivatives/models/[A-Za-z0-9_][A-Za-z0-9_.-]*\.json$", name)
            self.assertNotIn("..", path)

    def test_new_model_button_opens_the_wizard(self):
        page = self.browser.new_page()
        page.goto(f"{self.base}/analysis/{self.project_id}", wait_until="load")
        page.evaluate("createNewModel()")
        page.wait_for_url(f"**/model-wizard/{self.project_id}")

    def add_contrast(self, page, name="", **weights):
        """Add a row on the Contrasts step and fill its name and weights (condition value -> text)."""
        wizard_go_to(page, "contrasts")
        page.click("#wiz-contrast-table .ct-add")
        row = page.locator("#wiz-contrast-table .ct-row").last
        if name:
            row.locator(".ct-name").fill(name)
        for cond, text in weights.items():
            row.locator(f".ct-weight[data-condition='trial_type.{cond}']").fill(text)
        return row

    def test_scan_failures_are_shown_and_disable_the_form(self):
        for status, body, ctype, expect in [(500, "<html>boom</html>", "text/html", "500"),
                                            (404, json.dumps({"error": "gone <b>x</b>"}), "application/json", "gone <b>x</b>")]:
            page = self.browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/api/wizard/scan", lambda r: r.fulfill(status=status, body=body, content_type=ctype))
            page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
            page.wait_for_function("document.getElementById('wiz-error').innerText !== ''")
            self.assertIn(expect, page.inner_text("#wiz-error"))
            self.assertEqual(page.locator("#wiz-error b").count(), 0)
            self.assertTrue(page.is_disabled("#wiz-save"))
            self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "true")
            self.assertIn("scan", page.inner_text("#wiz-hint").lower())
            self.assertEqual(errors, [])

    def test_a_late_build_response_does_not_wipe_typing(self):
        import time
        page = self.open_wizard()
        self.add_contrast(page)
        page.route("**/api/wizard/build", lambda r: (time.sleep(0.6), r.continue_()))
        click_box(page, "b")
        box = page.locator("#wiz-contrast-table .ct-name")
        box.click()
        box.press_sequentially("a_vs")
        page.wait_for_function("!document.getElementById('wiz-review').innerText.includes('trial_type.b')")
        self.assertEqual(box.input_value(), "a_vs")
        self.assertTrue(box.evaluate("e => e === document.activeElement"))

    def test_overwrite_flow_on_409(self):
        page = self.open_wizard()
        wizard_go_to(page, "review")
        seen = []

        def handler(route):
            body = route.request.post_data_json
            if body.get("save_path") and not seen:
                seen.append(1)
                return route.fulfill(status=409, body=json.dumps({"error": "exists"}), content_type="application/json")
            route.continue_()
        page.route("**/api/wizard/build", handler)
        asked = []
        page.on("dialog", lambda d: (asked.append(d.message), d.accept()))
        page.fill("#wiz-save-path", str(self.root / "o409" / "m.json"))
        page.click("#wiz-save")
        page.wait_for_url(f"**/analysis/{self.project_id}")
        self.assertIn("Force", asked[0])  # replaced model, same folders: finished subjects would keep the old results
        self.assertTrue((self.root / "o409" / "m.json").exists())

    def test_custom_nuisance_list(self):
        page = self.open_wizard()
        wizard_go_to(page, "nuisance")
        page.click("#wiz-nuisance-details > summary")
        page.check("#wiz-nuisance input[value=custom]")
        page.fill("#wiz-nuisance-custom", "trans_x, trans_y")
        page.press("#wiz-nuisance-custom", "Tab")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('2 columns')")

    def test_a_comparison_broken_by_unticking_a_condition_does_not_trap_the_user(self):
        page = self.open_wizard()
        self.add_contrast(page, "a_vs_b", a="1", b="-1")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('a_vs_b')")
        wizard_go_to(page, "regressors")
        page.uncheck(box("a"))
        page.wait_for_selector("#wiz-error:not([hidden])")
        self.assertIn("contrast", page.inner_text("#wiz-error"))

        wizard_go_to(page, "contrasts")  # the step that holds the broken comparison must stay reachable
        self.assertEqual(page.locator("#wiz-contrast-table th.ct-extra").inner_text(), "trial_type.a")
        page.click("[data-wiz-btn=review]")  # but a broken model is still not passed on to review/save
        self.assertIn('Finish "Contrasts" first', page.inner_text("#wiz-hint"))

        page.click("#wiz-contrast-table .ct-remove")
        wizard_go_to(page, "review")

    def test_contrast_table_adds_a_contrast(self):
        page = self.open_wizard()
        bodies = self.build_bodies(page)
        self.add_contrast(page, "a_vs_b", a="1", b="-1")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('a_vs_b')")
        self.assertEqual(bodies[-1]["choices"]["contrasts"]["rows"],
                         [{"Name": "a_vs_b", "ConditionList": ["trial_type.a", "trial_type.b"], "Weights": [1, -1]}])
        self.assertEqual(self.errors, [])

    def test_a_row_still_being_filled_is_not_sent_but_blocks_review_and_save(self):
        page = self.open_wizard()
        bodies = self.build_bodies(page)
        target = self.root / "never_written_row.json"
        page.evaluate(f"document.getElementById('wiz-save-path').value = {json.dumps(str(target))}")
        row = self.add_contrast(page, "half")  # a name, no weight yet
        page.wait_for_function("document.getElementById('wiz-hint').innerText.includes('weight')")
        page.wait_for_function("wiz.edit === wiz.built")
        self.assertTrue(bodies and all(b["choices"]["contrasts"]["rows"] == [] for b in bodies))
        self.assertTrue(page.locator("#wiz-error").is_hidden())
        page.click("[data-wiz-btn=review]")
        self.assertIn('Finish "Contrasts" first', page.inner_text("#wiz-hint"))
        page.evaluate("save()")
        page.wait_for_function("document.getElementById('wiz-error').innerText.includes('contrast')")
        self.assertFalse(any(b.get("save_path") for b in bodies))
        self.assertFalse(target.exists())
        row.locator(".ct-weight[data-condition='trial_type.a']").fill("1")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('half')")
        wizard_go_to(page, "review")

    def test_next_right_after_editing_a_comparison_row_still_moves_on(self):
        # walkthrough finding 6: the first Next after an edit only said "Updating the preview" and stayed
        page = self.open_wizard()
        self.add_contrast(page, "a_vs_b", a="1", b="-1")
        page.click("#wiz-next")
        page.wait_for_selector("[data-wiz-btn=review][aria-current=step]", timeout=5000)
        self.assertEqual(self.errors, [])

    def test_event_values_in_the_condition_list_and_modulator_rows_are_text(self):
        page = self.browser.new_page()

        def counts(route):
            data = route.fetch().json()
            data["conditions"].append({"ref": "trial_type.<i>q</i>", "total": 1, "min": 0, "max": 1, "zero_runs": 1,
                                       "zero_examples": ["<b>f</b>"], "default": False})
            data["warnings"].append("w <b>x</b>")
            route.fulfill(status=200, body=json.dumps(data), content_type="application/json")

        def scan(route):
            data = route.fetch().json()
            data["numeric"].append("<b>n</b>")
            route.fulfill(status=200, body=json.dumps(data), content_type="application/json")
        page.route("**/api/transform/conditions", counts)
        page.route("**/api/wizard/scan", scan)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        wizard_go_to(page, "regressors")
        page.click("#wiz-add-modulator")
        self.assertEqual(page.locator("#wiz-conditions i, #wiz-conditions b, #wiz-cond-warnings b, #wiz-modulators b").count(), 0)
        self.assertIn("trial_type.<i>q</i>", page.inner_text("#wiz-conditions"))
        self.assertIn("w <b>x</b>", page.inner_text("#wiz-cond-warnings"))
        self.assertIn("<b>n</b>", page.locator("#wiz-modulators option").all_text_contents())

    def test_deferred_rerender_runs_after_focus_leaves_the_contrast_table(self):
        import time
        page = self.open_wizard()
        self.add_contrast(page)
        page.route("**/api/wizard/build", lambda r: (time.sleep(0.6), r.continue_()))
        click_box(page, "b")
        box = page.locator("#wiz-contrast-table .ct-name")
        box.click()
        box.press_sequentially("zz")
        page.wait_for_function("!document.getElementById('wiz-review').innerText.includes('trial_type.b')")
        self.assertEqual(box.input_value(), "zz")
        self.assertTrue(box.evaluate("e => e === document.activeElement"))
        self.assertEqual(page.locator("#wiz-contrast-table th[title='trial_type.b']").count(), 1)  # not replaced while typing
        page.evaluate("document.activeElement.blur()")
        page.wait_for_function("!document.querySelector(\"#wiz-contrast-table th[title='trial_type.b']\")")
        self.assertEqual(page.locator("#wiz-contrast-table .ct-name").input_value(), "zz")

    def test_failed_scan_keeps_task_select_for_retry(self):
        page = self.browser.new_page()
        calls = []

        def scan(route):
            calls.append(1)
            if len(calls) == 2:
                return route.fulfill(status=500, body="<html>x</html>", content_type="text/html")
            data = route.fetch().json()
            data["tasks"] = ["x", "y"]
            route.fulfill(status=200, body=json.dumps(data), content_type="application/json")
        page.route("**/api/wizard/scan", scan)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        page.select_option("#wiz-task", "y")
        page.wait_for_function("document.getElementById('wiz-error').innerText !== ''")
        self.assertTrue(page.is_disabled("#wiz-save"))
        self.assertTrue(page.is_enabled("#wiz-task"))
        page.select_option("#wiz-task", "x")
        page.wait_for_function("document.getElementById('wiz-error').innerText === ''")
        self.assertTrue(page.is_enabled("#wiz-save"))

    def build_bodies(self, page):
        bodies = []
        page.on("request", lambda r: bodies.append(json.loads(r.post_data)) if r.url.endswith("/api/wizard/build") else None)
        return bodies

    def test_preview_builds_do_not_request_preflight(self):
        page = self.browser.new_page()
        bodies = self.build_bodies(page)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        click_box(page, "b")
        page.wait_for_function("!document.getElementById('wiz-review').innerText.includes('trial_type.b')")
        self.assertTrue(bodies and all(b["preflight"] is False for b in bodies))
        self.assertEqual(page.locator("#wiz-review .preflight-verdict, #wiz-review .preflight-pending").count(), 0)

    # ---- stepper ---------------------------------------------------------------------------------------
    def visible_steps(self, page):
        return page.eval_on_selector_all("[data-wiz-step]", "els => els.filter(e => e.offsetParent !== null).map(e => e.dataset.wizStep)")

    def test_only_one_step_is_visible_at_a_time(self):
        page = self.open_wizard()
        for i, step in enumerate(STEPS):
            self.assertEqual(self.visible_steps(page), [step])
            self.assertTrue(page.locator("#wiz-rail").is_visible())
            if i < len(STEPS) - 1:
                page.click("#wiz-next")
                page.wait_for_selector(f"[data-wiz-btn={STEPS[i + 1]}][aria-current=step]")
        self.assertTrue(page.locator("#wiz-next").is_hidden())

    def test_strip_marks_done_current_upcoming_with_summaries(self):
        page = self.open_wizard()
        cls = lambda s: page.get_attribute(f"[data-wiz-btn={s}]", "class").split()
        self.assertIn("current", cls("task"))
        self.assertIn("done", cls("transform"))  # filled in (no steps), so ticked even after the current step
        self.assertIn("upcoming", cls("review"))
        self.assertEqual(page.inner_text("[data-wiz-btn=task] .stage-btn-summary").strip(), "")
        click_box(page, "b")
        wizard_go_to(page, "nuisance")
        page.check("#wiz-nuisance input[value=motion6]")
        wizard_go_to(page, "contrasts")
        for step in ("task", "transform", "regressors"):
            self.assertIn("done", cls(step))
        self.assertIn("current", cls("contrasts"))
        self.assertIn("upcoming", cls("review"))
        self.assertIn("x", page.inner_text("[data-wiz-btn=task] .stage-btn-summary"))
        self.assertIn("none", page.inner_text("[data-wiz-btn=transform] .stage-btn-summary"))
        self.assertIn("2 regressors", page.inner_text("[data-wiz-btn=regressors] .stage-btn-summary"))
        page.wait_for_function("document.querySelector('[data-wiz-btn=nuisance] .stage-btn-summary').innerText.includes('motion6')")
        self.assertIn("6", page.inner_text("[data-wiz-btn=nuisance] .stage-btn-summary"))

    def test_next_is_blocked_when_no_regressor_is_left(self):
        page = self.open_wizard()
        wizard_go_to(page, "regressors")
        for c in ("a", "item", "b"):
            page.uncheck(box(c))
        page.wait_for_function("document.getElementById('wiz-next').getAttribute('aria-disabled') === 'true'")
        self.assertIn("regressor", page.inner_text("#wiz-hint"))
        page.click("#wiz-next", force=True)  # aria-disabled keeps it focusable and clickable
        self.assertEqual(self.visible_steps(page), ["regressors"])
        page.wait_for_function("wiz.edit === wiz.built")
        page.click("[data-wiz-btn=review]")  # a forward jump is refused with a reason too
        self.assertEqual(self.visible_steps(page), ["regressors"])
        self.assertIn("regressor", page.inner_text("#wiz-hint"))
        page.check(box("a"))
        page.wait_for_function("document.getElementById('wiz-next').getAttribute('aria-disabled') === 'false'")

    def test_scan_failure_keeps_next_blocked(self):
        page = self.browser.new_page()
        page.route("**/api/wizard/scan", lambda r: r.fulfill(status=500, body="boom", content_type="text/plain"))
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_function("document.getElementById('wiz-error').innerText !== ''")
        self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "true")
        self.assertIn("scan", page.inner_text("#wiz-hint").lower())
        page.click("#wiz-next", force=True)
        self.assertEqual(self.visible_steps(page), ["task"])

    def test_rail_is_visible_on_every_step_and_updates(self):
        page = self.open_wizard()
        click_box(page, "b")
        page.wait_for_function("!document.getElementById('wiz-rail').innerText.includes('trial_type.b')")
        for step in STEPS:
            wizard_go_to(page, step)
            self.assertTrue(page.locator("#wiz-rail").is_visible())
            self.assertIn("trial_type.a", page.inner_text("#wiz-rail"))
        self.assertTrue(page.locator("#wiz-rail #wiz-review").count() == 1)

    def test_advanced_disclosures_are_collapsed_by_default(self):
        page = self.open_wizard()
        wizard_go_to(page, "nuisance")
        self.assertFalse(page.evaluate("document.getElementById('wiz-nuisance-details').open"))
        self.assertTrue(page.locator("#wiz-nuisance-custom").is_hidden())
        wizard_go_to(page, "contrasts")
        self.assertTrue(page.locator("#wiz-contrast-table .ct-add").is_visible())
        self.assertEqual(page.get_by_role("link", name="contrast builder").count(), 0)
        self.assertTrue(page.is_checked("#wiz-auto-contrasts"))

    def test_back_and_strip_jump(self):
        page = self.open_wizard()
        for _ in range(3):
            page.click("#wiz-next")
        page.wait_for_selector("[data-wiz-btn=nuisance][aria-current=step]")
        page.click("#wiz-back")
        page.wait_for_selector("[data-wiz-btn=regressors][aria-current=step]")
        wizard_go_to(page, "contrasts")
        wizard_go_to(page, "task")  # a visited step is one click away
        self.assertEqual(self.visible_steps(page), ["task"])
        self.assertTrue(page.locator("#wiz-back").is_hidden())

    def test_keyboard_navigation_moves_aria_current_and_focus(self):
        page = self.open_wizard()
        page.focus("#wiz-next")
        page.keyboard.press("Enter")
        page.wait_for_selector("[data-wiz-btn=transform][aria-current=step]")
        self.assertEqual(page.locator("[aria-current=step]").count(), 1)
        self.assertEqual(page.evaluate("document.activeElement.id"), "wiz-heading")
        self.assertEqual(page.inner_text("#wiz-heading"), "Step 2 of 6: Transform")
        self.assertEqual(page.get_attribute("#wiz-next", "type"), "button")

    def test_six_steps_in_order_with_their_titles(self):
        page = self.open_wizard()
        self.assertEqual(page.eval_on_selector_all("[data-wiz-btn]", "els => els.map(e => e.dataset.wizBtn)"), STEPS)
        self.assertEqual(page.eval_on_selector_all("[data-wiz-step]", "els => els.map(e => e.dataset.wizStep)"), STEPS)
        titles = ["Task", "Transform", "Regressors", "Nuisance regressors", "Contrasts", "Review and save"]
        for i, (step, title) in enumerate(zip(STEPS, titles), 1):
            wizard_go_to(page, step)
            self.assertEqual(page.inner_text("#wiz-heading"), f"Step {i} of 6: {title}")
        wizard_go_to(page, "task")
        self.assertEqual(page.locator("[data-wiz-step=task] input[type=checkbox]").count(), 0)  # the ticks moved to Regressors
        wizard_go_to(page, "transform")
        self.assertIn("Optional. Skip to model the trial_type values as they are.", page.inner_text("[data-wiz-step=transform]"))
        self.assertTrue(page.locator("#wiz-open-builder").is_visible())

    def test_server_strings_in_the_rail_and_strip_are_text(self):
        page = self.browser.new_page()

        def build(route):
            data = route.fetch().json()
            data["preview"]["regressors"].append("trial_type.<i>q</i>")
            route.fulfill(status=200, body=json.dumps(data), content_type="application/json")
        page.route("**/api/wizard/build", build)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_function("document.getElementById('wiz-rail').innerText.includes('<i>q</i>')")
        page.evaluate("wiz.instructions = [{Name: 'Filter', Input: ['<b>c</b>'], Query: '<i>q</i>==1', Output: '<b>o</b>'}]; renderSteps()")
        self.assertEqual(page.inner_text("#wiz-steps-list"), "Filter: <b>c</b> where <i>q</i>==1 \u2192 <b>o</b>")
        self.assertEqual(page.locator("#wiz-rail i, #wiz-rail b, [data-wiz-btn] i, #wiz-steps-list b, #wiz-steps-list i").count(), 0)

    # ---- trial counts, modulators, contrast columns --------------------------------------------------
    def test_conditions_show_their_trial_counts_and_runs_without_trials(self):
        page = self.open_wizard()
        page.select_option("#wiz-task", "y")
        page.wait_for_function("wiz.scan && wiz.scan.task === 'y' && wiz.edit === wiz.built")
        wizard_go_to(page, "regressors")
        rows = page.locator("#wiz-conditions label.cond-row")
        self.assertEqual(rows.count(), 2)
        a, b = rows.nth(0), rows.nth(1)
        self.assertIn("trial_type.a", a.inner_text())
        self.assertIn("2 trials \u00b7 1\u20131 per run", a.inner_text())
        self.assertNotIn("cond-empty", a.get_attribute("class"))
        self.assertIn("1 trials \u00b7 0\u20131 per run", b.inner_text())
        self.assertIn("cond-empty", b.get_attribute("class"))
        self.assertIn("none in 1 of 2 runs", b.inner_text())
        self.assertIn("sub-01_task-y_run-2_events.tsv", b.locator("[title]").get_attribute("title"))
        self.assertEqual(page.locator("#wiz-conditions input:checked").count(), 2)  # still ticked, but warned about
        self.assertIn("no trials in 1 of 2 runs", page.inner_text("#wiz-review .wiz-warnings"))

    def test_unticking_a_condition_removes_its_contrast_column(self):
        page = self.open_wizard()
        wizard_go_to(page, "contrasts")
        head = "#wiz-contrast-table th[title='trial_type.b']"
        self.assertEqual(page.inner_text(head), "b")  # the full ref is the cell's key, the header is short
        wizard_go_to(page, "regressors")
        page.uncheck(box("b"))
        wizard_go_to(page, "contrasts")
        page.wait_for_function(f"!document.querySelector(\"{head}\")")
        self.assertEqual(page.locator("#wiz-contrast-table th[title='trial_type.a']").count(), 1)

    def test_a_modulator_adds_a_contrast_column(self):
        page = self.open_wizard()
        bodies = self.build_bodies(page)
        wizard_go_to(page, "regressors")
        self.assertEqual(page.locator("#wiz-modulators .wiz-modulator").count(), 0)
        page.click("#wiz-add-modulator")
        row = page.locator("#wiz-modulators .wiz-modulator")
        row.locator("[data-field=regressor]").select_option("trial_type.item")
        self.assertEqual(row.locator("[data-field=column]").input_value(), "rt")
        row.locator("[data-field=polynomial]").select_option("2")
        wizard_go_to(page, "contrasts")
        page.wait_for_selector("#wiz-contrast-table th[title='trial_type.item:rt_mod^2']")
        self.assertEqual(bodies[-1]["choices"]["modulators"], [{"regressor": "trial_type.item", "column": "rt", "polynomial": 2}])
        wizard_go_to(page, "regressors")
        row.get_by_label("Remove modulator").click()
        wizard_go_to(page, "contrasts")
        page.wait_for_function("!document.querySelector(\"#wiz-contrast-table th[title='trial_type.item:rt_mod^1']\")")

    # ---- review round fixes -----------------------------------------------------------------------------
    def two_task_page(self):
        page = self.browser.new_page()

        def scan(route):
            body = route.request.post_data_json
            data = route.fetch(post_data=json.dumps({**body, "task": "x"})).json()
            data["tasks"] = ["x", "y"]
            data["task"] = body.get("task") or "x"
            route.fulfill(status=200, body=json.dumps(data), content_type="application/json")
        def build(route):  # builds as task x
            body = route.request.post_data_json
            body["choices"]["task"] = "x"
            route.continue_(post_data=json.dumps(body))
        page.route("**/api/wizard/scan", scan)
        page.route("**/api/wizard/build", build)
        bodies = self.build_bodies(page)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        return page, bodies

    def test_custom_nuisance_survives_a_task_change(self):
        page, bodies = self.two_task_page()
        wizard_go_to(page, "nuisance")
        page.click("#wiz-nuisance-details > summary")
        page.fill("#wiz-nuisance-custom", "trans_x, trans_y")
        page.press("#wiz-nuisance-custom", "Tab")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('2 columns')")
        wizard_go_to(page, "task")
        page.select_option("#wiz-task", "y")
        page.wait_for_function("wiz.scan && wiz.scan.task === 'y' && wiz.edit === wiz.built")
        wizard_go_to(page, "nuisance")
        self.assertTrue(page.is_checked("#wiz-nuisance input[value=custom]"))
        self.assertEqual(page.input_value("#wiz-nuisance-custom"), "trans_x, trans_y")
        self.assertTrue(page.evaluate("document.getElementById('wiz-nuisance-details').open"))
        self.assertEqual(bodies[-1]["choices"]["nuisance"], ["trans_x", "trans_y"])

    def test_a_task_change_asks_before_clearing_steps_and_rows(self):
        page = self.open_wizard()
        self.add_contrast(page, "a_vs_b", a="1", b="-1")
        page.evaluate("wiz.instructions = [%s]; renderSteps()" % json.dumps(FILTER))
        wizard_go_to(page, "task")
        dialogs = []
        page.once("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
        page.select_option("#wiz-task", "y")
        self.assertEqual(len(dialogs), 1)
        self.assertEqual(page.input_value("#wiz-task"), "x")  # cancelled: nothing changes
        self.assertEqual(page.evaluate("wiz.instructions.length"), 1)
        page.once("dialog", lambda d: d.accept())
        page.select_option("#wiz-task", "y")
        page.wait_for_function("wiz.scan && wiz.scan.task === 'y' && wiz.edit === wiz.built")
        self.assertEqual(page.evaluate("[wiz.instructions.length, wiz.table.getContrasts().length]"), [0, 0])

    def test_nuisance_radios_form_one_group_with_arrow_keys(self):
        page = self.open_wizard()
        wizard_go_to(page, "nuisance")
        self.assertEqual(page.locator("#wiz-nuisance legend").inner_text().strip(), "Nuisance regressors")
        radios = page.locator("#wiz-nuisance input[type=radio]")
        n = radios.count()
        self.assertEqual(page.locator("input[name=wiz-nuisance]").count(), n)
        page.focus("#wiz-nuisance input:checked")
        for _ in range(n):
            page.keyboard.press("ArrowDown")
        self.assertTrue(page.evaluate("document.activeElement.name === 'wiz-nuisance'"))

    def test_next_is_blocked_while_the_build_fails(self):
        page = self.open_wizard()
        wizard_go_to(page, "regressors")
        page.route("**/api/wizard/build", lambda r: r.fulfill(
            status=400, body=json.dumps({"error": "bad choice"}), content_type="application/json")
            if "trial_type.b" not in r.request.post_data_json["choices"]["regressors"] else r.continue_())
        page.uncheck(box("b"))
        page.wait_for_function("document.getElementById('wiz-next').getAttribute('aria-disabled') === 'true'")
        self.assertIn("do not build", page.inner_text("#wiz-hint"))
        page.click("#wiz-next", force=True)
        self.assertEqual(self.visible_steps(page), ["regressors"])
        page.check(box("b"))
        page.wait_for_function("document.getElementById('wiz-next').getAttribute('aria-disabled') === 'false'")

    def test_next_is_refused_while_the_preview_is_stale(self):
        page = self.open_wizard()
        wizard_go_to(page, "regressors")
        held = []
        page.route("**/api/wizard/build", lambda r: held.append(r))
        with page.expect_request("**/api/wizard/build"):
            page.uncheck(box("b"))
        self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "false")  # no flash during the debounce
        page.click("#wiz-next")
        self.assertEqual(self.visible_steps(page), ["regressors"])
        self.assertIn("Updating the preview", page.inner_text("#wiz-hint"))
        page.click("[data-wiz-btn=review]")
        self.assertEqual(self.visible_steps(page), ["regressors"])
        held.pop().continue_()
        page.wait_for_function("wiz.edit === wiz.built")
        page.wait_for_selector("[data-wiz-btn=nuisance][aria-current=step]")  # the waiting Next click completes

    # ---- round trip to the transformer builder ------------------------------------------------------
    def storage(self, page):
        return page.evaluate("ks => ks.map(k => sessionStorage.getItem(k))", [STATE_KEY, LAUNCH_KEY, PENDING_KEY])

    def come_back(self, instructions, project_id=None, **state):
        """The wizard as the builder's Apply leaves it: a saved wizard state plus the returned steps."""
        project_id = project_id or self.project_id
        page = self.browser.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        full = {"projectId": project_id, "task": "x", "name": "kept", "savePath": "/k/kept.json", "nameEdited": True,
                "pathEdited": True, "instructions": [], "ticks": {}, "modulators": [], "nuisance": "motion6",
                "nuisanceCustom": "", "auto": True, "rows": [], "launchId": "L1", **state}
        back = {"launchId": "L1", "returnTo": "wizard", "projectId": project_id,
                "transformations": {"Transformer": "bidspm", "Instructions": instructions}}
        page.evaluate("([k, v, pk, p]) => { sessionStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem(pk, JSON.stringify(p)); }",
                      [STATE_KEY, full, PENDING_KEY, back])
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_function("wiz.scan && wiz.counts && wiz.edit === wiz.built")
        return page

    def test_round_trip_through_the_builder_keeps_the_other_choices(self):
        page = self.open_wizard()
        wizard_go_to(page, "nuisance")
        page.check("#wiz-nuisance input[value=motion6]")
        wizard_go_to(page, "review")
        page.fill("#wiz-name", "my model")
        page.press("#wiz-name", "Tab")
        wizard_go_to(page, "transform")
        with page.expect_navigation():
            page.click("#wiz-open-builder")
        self.assertTrue(page.url.endswith(f"/transformer-builder/{self.project_id}"), page.url)
        ctx = json.loads(page.evaluate(f"sessionStorage.getItem('{LAUNCH_KEY}')"))
        self.assertEqual((ctx["returnTo"], ctx["taskFilter"], ctx["nodeLevel"], ctx["sourceScope"]), ("wizard", "x", "Run", "events"))
        page.wait_for_function("document.getElementById('scan-status').textContent.includes('Found')", timeout=15000)
        self.assertIn("model wizard", page.inner_text("#launch-context-hint"))
        page.click('.btn-add-op[data-op="Filter"]')
        page.click("#op-1 .col-drop-zone")
        page.click(".col-picker-item >> text=trial_type")
        page.fill('#op-1 input[data-field="Query"]', "response_validity==valid")
        page.fill('#op-1 input[data-field="Output"]', "ok")
        with page.expect_navigation():
            page.click("#btn-apply-model")
        self.assertTrue(page.url.endswith(f"/model-wizard/{self.project_id}"), page.url)
        page.wait_for_selector("[data-wiz-btn=transform][aria-current=step]")
        page.wait_for_function("document.getElementById('wiz-review').innerText.includes('ok.item')")
        self.assertEqual(page.inner_text("#wiz-steps-list"), "Filter: trial_type where response_validity==valid \u2192 ok")
        self.assertEqual(page.input_value("#wiz-name"), "my model")
        self.assertTrue(page.is_checked("#wiz-nuisance input[value=motion6]"))
        self.assertEqual(self.storage(page), [None, None, None])
        self.assertNotIn("trial_type.item", page.inner_text("#wiz-review .wiz-regressors"))  # filtered from: unticked by default

    def test_the_builder_opens_with_the_current_steps_and_can_remove_them_all(self):
        page = self.come_back([FILTER])
        self.assertEqual(page.locator("#wiz-steps-list li").count(), 1)
        with page.expect_navigation():
            page.click("#wiz-open-builder")
        page.wait_for_selector("#op-pipeline .op-card")
        self.assertEqual(page.locator("#op-pipeline .op-card").count(), 1)
        self.assertEqual(page.input_value('#op-1 input[data-field="Output"]'), "ok")
        page.click("#op-pipeline .op-card .btn-op-remove")
        with page.expect_navigation():
            page.click("#btn-apply-model")  # no model file needed, and zero steps are fine
        page.wait_for_selector("[data-wiz-btn=transform][aria-current=step]")
        page.wait_for_function("wiz.edit === wiz.built")
        self.assertEqual(page.evaluate("wiz.instructions"), [])
        self.assertEqual(page.locator("#wiz-steps-list li").count(), 0)
        self.assertIn("trial_type.item", page.inner_text("#wiz-review .wiz-regressors"))

    def test_a_saved_state_of_another_project_is_ignored(self):
        page = self.come_back([FILTER], project_id="other")
        self.assertEqual(page.input_value("#wiz-name"), "x_model")
        self.assertEqual(page.evaluate("wiz.instructions"), [])
        self.assertEqual(self.visible_steps(page), ["task"])

    def test_steps_that_remove_a_ticked_condition_name_it(self):
        only_a = {"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==a"}
        page = self.come_back([only_a], rows=[{"Name": "b_only", "ConditionList": ["trial_type.b"], "Weights": [1], "Test": "t"}])
        wizard_go_to(page, "regressors")
        warn = page.inner_text("#wiz-cond-warnings")
        self.assertIn("trial_type.b", warn)
        self.assertIn("trial_type.item", warn)
        self.assertEqual(page.locator("#wiz-conditions input").count(), 1)
        self.assertIn("trial_type.b", page.inner_text("#wiz-error"))  # the contrast that used it is not dropped either
        self.assertEqual(page.input_value("#wiz-name"), "kept")
        self.assertEqual(self.errors, [])

    def test_a_filter_on_a_modulated_condition_does_not_trap_the_user_on_transform(self):
        # trial_type.item carries a modulator; the Filter makes ok.item, so trial_type.item is unticked by default
        page = self.come_back([FILTER], modulators=[{"regressor": "trial_type.item", "column": "rt", "polynomial": 1}])
        self.assertEqual(self.visible_steps(page), ["transform"])
        self.assertIn("trial_type.item", page.inner_text("#wiz-error"))  # the build error names it
        self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "false")
        page.click("#wiz-next")
        page.wait_for_selector("[data-wiz-btn=regressors][aria-current=step]")
        self.assertIn("trial_type.item", page.inner_text("#wiz-modulator-note"))  # the modulator is marked, not dropped
        self.assertEqual(page.locator("#wiz-modulators .wiz-modulator").count(), 1)
        self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "true")  # the problem blocks here, not before
        self.assertIn("do not build", page.inner_text("#wiz-hint"))
        click_box(page, "item")
        self.assertEqual(page.inner_text("#wiz-modulator-note"), "")
        page.wait_for_function("document.getElementById('wiz-error').innerText.includes('same name')")  # ok.item is ticked too
        page.uncheck("#wiz-conditions input[value='ok.item']")
        page.wait_for_function("wiz.edit === wiz.built && !wiz.buildError")
        self.assertEqual(page.get_attribute("#wiz-next", "aria-disabled"), "false")
        self.assertEqual(self.errors, [])

    def test_after_the_builder_round_trip_filled_later_steps_are_ticked(self):
        page = self.come_back([])
        cls = lambda s: page.get_attribute(f"[data-wiz-btn={s}]", "class").split()
        self.assertIn("current", cls("transform"))
        for step in ("task", "regressors", "nuisance", "contrasts"):
            self.assertIn("done", cls(step), step)
        self.assertIn("motion6", page.inner_text("[data-wiz-btn=nuisance] .stage-btn-summary"))
        self.assertNotIn("done", cls("review"))

    def test_steps_returned_after_a_task_change_are_counted_for_the_current_task(self):
        page = self.come_back([], task="y", ticks={"trial_type.item": True, "trial_type.a": False})
        self.assertEqual(page.input_value("#wiz-task"), "y")
        wizard_go_to(page, "regressors")
        self.assertEqual(page.eval_on_selector_all("#wiz-conditions input", "els => els.map(e => [e.value, e.checked])"),
                         [["trial_type.a", False], ["trial_type.b", True]])
        self.assertIn("trial_type.item", page.inner_text("#wiz-cond-warnings"))

    def test_the_builder_is_not_opened_while_a_contrast_row_is_unfinished(self):
        for name, weights in (("", {"a": "1"}), ("half", {"a": "abc"})):
            page = self.open_wizard()
            self.add_contrast(page, name, **weights)
            page.evaluate("wiz.step = 'transform'; WizardSteps.render()")  # an unfinished row blocks the strip
            page.click("#wiz-open-builder")
            page.wait_for_function("document.getElementById('wiz-error').innerText.includes('Row 1')")
            self.assertIn("/model-wizard/", page.url)
            self.assertEqual(self.storage(page), [None, None, None])
            page.close()

    def test_a_count_error_stays_visible_after_the_build(self):
        page = self.browser.new_page()
        page.route("**/api/transform/conditions", lambda r: r.fulfill(
            status=400, body=json.dumps({"error": "bad <b>step</b>"}), content_type="application/json"))
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")  # the build itself works (default ticks)
        page.wait_for_function("wiz.edit === wiz.built")
        self.assertIn("could not be counted: bad <b>step</b>", page.inner_text("#wiz-error"))

    def test_a_task_change_during_the_restore_keeps_the_new_task_clean(self):
        page = self.browser.new_page()
        held = []

        def counts(route):
            if not held and route.request.post_data_json["task"] == "x":
                held.append(route)  # the first count of the restore (the old steps) hangs
            else:
                route.continue_()
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.route("**/api/transform/conditions", counts)
        page.evaluate("([k, v, pk, p]) => { sessionStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem(pk, JSON.stringify(p)); }",
                      [STATE_KEY, {"projectId": self.project_id, "task": "x", "instructions": [], "launchId": "L9"}, PENDING_KEY,
                       {"launchId": "L9", "returnTo": "wizard", "projectId": self.project_id,
                        "transformations": {"Instructions": [FILTER]}}])
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="load")
        page.wait_for_function("wiz.scan !== null")
        while not held:
            page.wait_for_timeout(50)
        page.evaluate("wiz.step = 'task'; WizardSteps.render()")
        page.select_option("#wiz-task", "y")
        page.wait_for_function("wiz.scan.task === 'y' && wiz.counts && wiz.edit === wiz.built")
        held.pop().continue_()
        page.wait_for_timeout(1000)
        self.assertEqual(page.evaluate("[wiz.instructions, $('wiz-task').value]"), [[], "y"])

    def test_back_from_the_builder_restores_the_saved_choices(self):
        page = self.browser.new_page()
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.evaluate("([k, v, lk, l]) => { sessionStorage.setItem(k, JSON.stringify(v)); sessionStorage.setItem(lk, JSON.stringify(l)); }",
                      [STATE_KEY, {"projectId": self.project_id, "task": "x", "name": "kept", "nameEdited": True,
                                   "instructions": [FILTER], "nuisance": "motion6", "launchId": "L3"},
                       LAUNCH_KEY, {"launchId": "L3", "returnTo": "wizard", "projectId": self.project_id}])
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_function("wiz.scan && wiz.counts && wiz.edit === wiz.built")
        self.assertEqual(page.input_value("#wiz-name"), "kept")
        self.assertEqual(page.evaluate("wiz.instructions"), [FILTER])
        self.assertTrue(page.is_checked("#wiz-nuisance input[value=motion6]"))
        self.assertEqual(self.storage(page), [None, None, None])

    def test_an_unknown_return_target_is_the_analysis_hand_off(self):
        page = self.browser.new_page()
        page.goto(f"{self.base}/transformer-builder/{self.project_id}", wait_until="networkidle")
        page.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [LAUNCH_KEY, {
            "launchId": "L2", "returnTo": "https://example.com", "projectId": self.project_id, "taskFilter": "x",
            "nodeLevel": "Run", "sourceScope": "events"}])
        page.goto(f"{self.base}/transformer-builder/{self.project_id}", wait_until="networkidle")
        page.wait_for_function("document.getElementById('scan-status').textContent.includes('Found')", timeout=15000)
        page.wait_for_function("document.getElementById('select-target-model').value !== ''")
        page.click('.btn-add-op[data-op="Concatenate"]')
        page.click("#op-1 .col-drop-zone")
        page.click(".col-picker-item >> text=trial_type")
        page.fill('#op-1 input[data-field="Output"]', "cond_out")
        with page.expect_navigation():
            page.click("#btn-apply-model")
        self.assertTrue(page.url.startswith(f"{self.base}/analysis/{self.project_id}"), page.url)

    # ---- live readiness check in the review step ---------------------------------------------------
    def readiness_page(self, stream=None, hold_builds=False):
        """Wizard with the start/stream/cancel endpoints mocked; returns (page, builds, starts, cancels)."""
        page = self.browser.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        builds, starts, cancels = [], [], []

        def build(route):
            if hold_builds:
                return None
            resp = route.fetch()
            if resp.status == 200:
                builds.append(resp.json())
            route.fulfill(response=resp)

        page.route("**/api/wizard/build", build)
        page.route("**/api/preflight/start", lambda r: (starts.append(r.request.post_data_json), r.fulfill(
            status=200, body='{"id": "j1"}', content_type="application/json")))
        page.route("**/api/preflight/stream/**", (lambda r: r.fulfill(status=200, body=stream, content_type="text/event-stream"))
                   if stream is not None else (lambda r: None))
        page.route("**/api/preflight/cancel/**", lambda r: (cancels.append(r.request.url), r.fulfill(
            status=200, body='{"status": "cancelling"}', content_type="application/json")))
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="load")
        if not hold_builds:
            page.wait_for_selector("#wiz-review .wiz-regressor")
            wizard_go_to(page, "review")
        else:
            page.wait_for_function("wiz.scan !== null")
            page.evaluate("wiz.step = 'review'; WizardSteps.render()")
        return page, builds, starts, cancels

    def test_check_posts_the_built_model_with_stats_and_no_validator(self):
        page, builds, starts, _ = self.readiness_page(sse(HEAD + [subject_step(1), done()]))
        page.click("#wiz-check")
        page.wait_for_function("document.querySelector('#wiz-readiness .preflight-verdict')")
        body = starts[0]
        self.assertEqual(body["model_json"], builds[-1]["model"])
        self.assertEqual((body["validator"], body["actions"]), ("off", ["stats"]))
        self.assertEqual(body["config"]["TASKS"], ["x"])
        self.assertEqual({"BIDS_DIR", "FMRIPREP_DIR", "SPACE"} - set(body["config"]), set())

    def test_check_uses_the_folders_the_scan_resolved(self):
        page = self.browser.new_page()
        starts = []
        page.route("**/api/wizard/scan", lambda r: r.fulfill(response=r.fetch(), json={
            **r.fetch().json(), "bids_dir": "/resolved/bids", "fmriprep_dir": "/resolved/fmriprep"}))
        page.route("**/api/preflight/start", lambda r: (starts.append(r.request.post_data_json), r.fulfill(
            status=200, body='{"id": "j1"}', content_type="application/json")))
        page.route("**/api/preflight/stream/**", lambda r: None)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="load")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        wizard_go_to(page, "review")
        page.click("#wiz-check")
        page.wait_for_function("document.querySelector('#wiz-readiness .rp-cancel')")
        self.assertEqual((starts[0]["config"]["BIDS_DIR"], starts[0]["config"]["FMRIPREP_DIR"]),
                         ("/resolved/bids", "/resolved/fmriprep"))

    def test_a_scan_failure_leaves_the_readiness_panels_buttons_usable(self):
        page, *_ = self.readiness_page()  # the stream never answers: Cancel is showing
        page.click("#wiz-check")
        page.wait_for_selector("#wiz-readiness .rp-cancel")
        page.route("**/api/wizard/scan", lambda r: r.fulfill(status=500, body='{"error": "boom"}', content_type="application/json"))
        page.evaluate("loadScan('')")
        page.wait_for_function("wiz.scanError === true")
        self.assertTrue(page.is_disabled("#wiz-save"))  # the form itself is disabled
        self.assertTrue(page.is_enabled("#wiz-readiness .rp-cancel"))

    def test_verdict_renders_inside_the_review_step_not_the_rail(self):
        page, *_ = self.readiness_page(sse(HEAD + [subject_step(1), done()]))
        page.click("#wiz-check")
        page.wait_for_selector("#wiz-readiness .preflight-verdict")
        self.assertEqual(page.locator("#wiz-rail .preflight-verdict").count(), 0)
        self.assertTrue(page.evaluate("!!document.querySelector('[data-wiz-step=review] #wiz-readiness')"))

    def test_check_is_disabled_with_a_reason_before_the_first_build(self):
        page, *_ = self.readiness_page(hold_builds=True)
        self.assertTrue(page.is_disabled("#wiz-check"))
        self.assertIn("Build a valid preview first", page.inner_text("#wiz-check-hint"))
        self.assertTrue(page.is_visible("#wiz-check-hint"))

    def test_check_right_after_editing_the_name_still_runs_on_the_new_preview(self):
        # walkthrough finding 6: the blur-triggered rebuild disabled the button between mousedown and click
        page, builds, starts, _ = self.readiness_page(sse(HEAD + [subject_step(1), done()]))
        page.fill("#wiz-name", "renamed")
        page.click("#wiz-check")
        page.wait_for_function("document.querySelector('#wiz-readiness .preflight-verdict')")
        self.assertEqual(starts[0]["model_json"]["Name"], "renamed")

    def test_check_waits_for_a_dirty_preview_and_runs_once_it_is_built(self):
        page, builds, starts, _ = self.readiness_page(sse(HEAD + [subject_step(1), done()]))
        self.assertTrue(page.is_enabled("#wiz-check"))
        held = []
        page.route("**/api/wizard/build", lambda r: held.append(r))
        with page.expect_request("**/api/wizard/build"):
            click_box(page, "b")
        page.click("#wiz-check")
        self.assertEqual(starts, [])  # not started on the stale model
        self.assertIn("Updating the preview", page.inner_text("#wiz-check-hint"))
        page.unroute("**/api/wizard/build")
        held.pop().continue_()
        page.wait_for_function("document.querySelector('#wiz-readiness .preflight-verdict')")
        self.assertEqual(len(starts), 1)
        self.assertEqual(page.inner_text("#wiz-check-hint"), "")

    def test_a_choice_change_after_a_finished_check_marks_it_out_of_date(self):
        page, *_ = self.readiness_page(sse(HEAD + [subject_step(1), done()]))
        page.click("#wiz-check")
        page.wait_for_selector("#wiz-readiness .preflight-verdict")
        self.assertEqual(page.locator("#wiz-readiness .wiz-stale").count(), 0)
        click_box(page, "b")
        page.wait_for_selector("#wiz-readiness .wiz-stale")
        note = page.locator("#wiz-readiness .wiz-stale")
        self.assertIn("out of date", note.inner_text().lower())
        self.assertEqual(note.get_attribute("aria-live"), "off")
        self.assertIn("Readiness:", page.inner_text("#wiz-readiness"))  # the old verdict stays visible, labelled
        page.wait_for_function("wiz.edit === wiz.built")
        page.click("#wiz-check")
        page.wait_for_function("!document.querySelector('#wiz-readiness .wiz-stale')")

    def test_cancel_posts_to_the_job(self):
        page, _, _, cancels = self.readiness_page()  # the stream never answers
        page.click("#wiz-check")
        page.click("#wiz-readiness .rp-cancel")
        page.wait_for_function("document.getElementById('wiz-readiness').innerText.includes('Cancelled')")
        self.assertTrue(any(u.endswith("/api/preflight/cancel/j1") for u in cancels))

    def test_real_readiness_check_reaches_a_verdict_for_the_built_model(self):
        page = self.browser.new_page()
        sent = []
        page.on("request", lambda r: sent.append(r.post_data_json) if r.url.endswith("/api/preflight/start") else None)
        page.goto(f"{self.base}/model-wizard/{self.project_id}", wait_until="networkidle")
        page.wait_for_selector("#wiz-review .wiz-regressor")
        wizard_go_to(page, "review")
        page.click("#wiz-check")
        page.wait_for_selector("#wiz-readiness .preflight-verdict", timeout=60000)
        self.assertRegex(page.inner_text("#wiz-readiness .preflight-verdict"), r"ready")
        self.assertIn("1 / 1 subject checks", page.inner_text("#wiz-readiness .rp-count"))
        self.assertEqual(sent[0]["model_json"]["Nodes"][0]["Level"], "Run")

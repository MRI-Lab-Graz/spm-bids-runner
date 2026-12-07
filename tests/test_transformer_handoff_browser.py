"""The analysis page <-> transformer builder hand-off, end to end in headless Chromium.

analysis: openTransformerBuilder() stores a launch context in sessionStorage and navigates to the builder;
builder:  reads it (target level, task, node), builds a pipeline, Apply stores the payload in sessionStorage and
          navigates back;
analysis: openModelEditor() consumes the payload into the model draft, which can then be saved to disk.
Skips itself where Playwright or Chromium is not installed.
"""
import json
import tempfile
import unittest
from pathlib import Path

from tests.browser_support import chromium_available, make_dataset, start_server, sync_playwright

LAUNCH_KEY = "bidspm.transformerLaunchContext"
PENDING_KEY = "bidspm.pendingTransformerModel"


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestTransformerHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        # a fresh project and model file per test: the round trip rewrites the model on disk
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_dataset(self.root)
        self.server, self.base, self.project_id = start_server(self.root)
        self.errors = []
        self.page = self.browser.new_page()
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        self.page.on("console", lambda m: self.errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

    def tearDown(self):
        self.page.close()
        self.server.terminate()
        self.server.wait(timeout=10)
        self.tmp.cleanup()

    # ---- helpers -------------------------------------------------------
    def open_analysis_editor(self):
        page = self.page
        page.goto(f"{self.base}/analysis/{self.project_id}", wait_until="networkidle")
        page.evaluate("openModelEditor({scrollIntoView: false, showStatus: false})")
        page.wait_for_function("modelEditorDraft && modelEditorDraft.Nodes && modelEditorDraft.Nodes.length > 0")

    def go_to_builder(self, open_node=True):
        if open_node:  # the node's accordion panel is open when the user clicks "Transformer Builder"
            self.page.evaluate("modelEditorOpenPaths = new Set(['Nodes[0]'])")
        with self.page.expect_navigation():
            self.page.evaluate("openTransformerBuilder('Run')")
        self.page.wait_for_function("document.getElementById('scan-status').textContent.includes('Found 3 columns')",
                                    timeout=15000)

    def add_concatenate(self, output="cond_out"):
        page = self.page
        page.click('.btn-add-op[data-op="Concatenate"]')
        page.click("#op-1 .col-drop-zone")
        page.click(".col-picker-item >> text=trial_type")
        page.fill('#op-1 input[data-field="Output"]', output)

    # ---- tests ---------------------------------------------------------
    def test_launch_context_reaches_the_builder(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.assertTrue(self.page.url.endswith(f"/transformer-builder/{self.project_id}"), self.page.url)
        ctx = json.loads(self.page.evaluate(f"sessionStorage.getItem('{LAUNCH_KEY}')"))
        self.assertEqual(ctx["projectId"], self.project_id)
        self.assertTrue(ctx["modelPath"].endswith("model.json"))
        self.assertEqual((ctx["nodeLevel"], ctx["nodeIndex"], ctx["nodeName"]), ("Run", 0, "run"))
        self.assertEqual((ctx["taskFilter"], ctx["sourceScope"]), ("motor", "events"))
        self.assertEqual(ctx["modelSnapshot"]["Name"], "browser test model")
        # ... and the builder honours it
        self.assertEqual(self.page.input_value("#select-target-level"), "Run")
        self.assertEqual(self.page.input_value("#select-task"), "motor")
        self.assertTrue(self.page.input_value("#select-target-model").endswith("model.json"))
        self.assertEqual(self.page.inner_text("#launch-context-hint"),
                         "Preselected from active model: target level Run and task motor.")
        self.assertEqual(self.errors, [])

    def test_launch_without_an_open_node_has_no_node_but_keeps_level_and_task(self):
        self.open_analysis_editor()
        self.go_to_builder(open_node=False)
        ctx = json.loads(self.page.evaluate(f"sessionStorage.getItem('{LAUNCH_KEY}')"))
        self.assertEqual((ctx["nodeLevel"], ctx["nodeIndex"], ctx["nodeName"], ctx["taskFilter"]), ("Run", None, None, "motor"))

    def test_applied_pipeline_comes_back_into_the_model_and_can_be_saved(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_concatenate("cond_out")
        with self.page.expect_navigation():
            self.page.click("#btn-apply-model")
        self.assertTrue(f"/analysis/{self.project_id}" in self.page.url and "#analysis-model-workspace-section" in self.page.url,
                        self.page.url)
        self.page.wait_for_function(
            "modelEditorDraft && modelEditorDraft.Nodes && modelEditorDraft.Nodes[0].Transformations", timeout=15000)

        transformations = self.page.evaluate("modelEditorDraft.Nodes[0].Transformations")
        self.assertEqual(transformations["Transformer"], "bidspm")
        instruction = transformations["Instructions"][0]
        self.assertEqual((instruction["Name"], instruction["Input"], instruction["Output"]),
                         ("Concatenate", ["trial_type"], "cond_out"))
        # the payload and the launch context are consumed, not left behind for the next visit
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{LAUNCH_KEY}')"))
        self.assertIn("transformer", self.page.inner_text("#model-editor-status").lower())

        # saving writes it into the model file on disk
        self.page.click("#btn-save-model-editor")
        self.page.wait_for_function(
            "document.getElementById('model-editor-status').innerText.toLowerCase().includes('saved')", timeout=10000)
        saved = json.loads((self.root / "model.json").read_text())
        self.assertEqual(saved["Nodes"][0]["Transformations"]["Instructions"][0]["Output"], "cond_out")
        self.assertEqual(self.errors, [])

    def test_new_conditions_are_listed_and_added_to_the_model(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_concatenate("cond_out")
        with self.page.expect_navigation():
            self.page.click("#btn-apply-model")
        self.page.wait_for_function("document.querySelectorAll('#new-conditions input').length === 2", timeout=15000)
        self.assertNotIn("manually", self.page.inner_text("#model-editor-status"))
        listed = self.page.inner_text("#new-conditions")
        self.assertIn("cond_out.a", listed)
        self.assertIn("cond_out.b", listed)
        self.assertIn("1 trials", listed)
        x = "modelEditorDraft.Nodes[0].Model.X"

        # trial_type.a already gives SPM the name "a": refused, nothing written
        self.page.click("#btn-add-new-conditions")
        self.assertIn("would get the same name ('a') in SPM", self.page.inner_text("#new-conditions-status"))
        self.assertIn("Replace", self.page.inner_text("#new-conditions-status"))
        self.assertEqual(self.page.evaluate(x), ["trial_type.a", "trial_type.b", 1])

        # the user removes the old regressors in the design-matrix panel (the editor keeps HRF.Variables within X), then adds
        self.page.evaluate(f"{x} = [1]")
        self.page.click("#btn-add-new-conditions")
        self.assertEqual(self.page.evaluate(x), ["cond_out.a", "cond_out.b", 1])
        self.assertEqual(self.page.evaluate("modelEditorDraft.Nodes[0].Model.HRF.Variables"),
                         ["cond_out.a", "cond_out.b"])

        # unticking does not remove what is there; adding again adds nothing twice
        self.page.uncheck('#new-conditions input[value="cond_out.a"]')
        self.page.click("#btn-add-new-conditions")
        self.assertEqual(self.page.evaluate(x), ["cond_out.a", "cond_out.b", 1])
        self.assertEqual(self.page.evaluate("modelEditorDraft.Nodes[0].Model.HRF.Variables"),
                         ["cond_out.a", "cond_out.b"])
        self.assertEqual(self.errors, [])

    # ---- the new-conditions list never offers refs counted for another apply, model, task or steps ----
    def steps(self, output):
        return [{"Name": "Concatenate", "Input": ["trial_type"], "Output": output}]

    def list_for(self, output, wait=True):
        """Puts the steps into the draft (as an apply does) and lists their conditions; wait=False leaves it pending."""
        self.page.evaluate("""(steps) => {
            modelEditorDraft.Nodes[0].Transformations = {Transformer: 'bidspm', Instructions: steps};
            window.listing = showNewConditions({instructions: steps, generatedColumns: [steps[0].Output]});
        }""", self.steps(output))
        if wait:
            self.page.evaluate("window.listing")

    def listed(self):
        return self.page.evaluate("[...document.querySelectorAll('#new-conditions input')].map(b => b.value)")

    def add_disabled(self):
        return self.page.evaluate("document.getElementById('btn-add-new-conditions').disabled")

    def hold_requests(self, count=1):
        held = []
        self.page.route("**/api/transform/conditions",
                        lambda route: held.append(route) if len(held) < count else route.continue_())
        return held

    def wait_held(self, held, n=1):
        for _ in range(100):
            if len(held) >= n:
                return
            self.page.wait_for_timeout(50)
        self.fail("request not seen")

    def test_a_step_without_output_lists_what_it_writes_in_place(self):
        self.open_analysis_editor()
        steps = [{"Name": "Replace", "Input": ["trial_type"], "Replace": [{"key": "a", "value": "c"}]}]
        self.page.evaluate("""(steps) => {
            modelEditorDraft.Nodes[0].Transformations = {Transformer: 'bidspm', Instructions: steps};
            return showNewConditions({instructions: steps, generatedColumns: []});
        }""", steps)
        self.assertEqual(sorted(self.listed()), ["trial_type.b", "trial_type.c"])

    def test_adding_next_to_a_pattern_in_x_is_refused(self):
        self.open_analysis_editor()
        self.list_for("cond_out")
        x = "modelEditorDraft.Nodes[0].Model.X"
        self.page.evaluate(f"{x} = ['trial_type.*', 1]")
        self.page.evaluate("addNewConditionsToModel()")
        self.assertEqual(self.page.evaluate(x), ["trial_type.*", 1])
        self.assertIn("'trial_type.*'", self.page.inner_text("#new-conditions-status"))

    def test_a_failed_count_leaves_no_list_to_add(self):
        self.open_analysis_editor()
        self.list_for("cond_out")
        self.assertEqual(self.listed(), ["cond_out.a", "cond_out.b"])
        self.assertFalse(self.add_disabled())
        self.page.route("**/api/transform/conditions",
                        lambda route: route.fulfill(status=400, content_type="application/json", body='{"error": "task not found: x"}'))
        self.list_for("cond_out")
        self.assertEqual(self.listed(), [])
        self.assertTrue(self.add_disabled())
        self.assertIn("task not found: x", self.page.inner_text("#new-conditions-status"))

    def test_a_count_that_returns_after_another_model_was_loaded_is_dropped(self):
        self.open_analysis_editor()
        self.list_for("cond_out")
        held = self.hold_requests()
        self.list_for("cond_out", wait=False)
        self.wait_held(held)
        self.assertEqual(self.listed(), [])  # cleared at once, not left from the last apply
        self.assertTrue(self.add_disabled())
        self.page.evaluate("showNewConditions(null)")  # what openModelEditor does for another model
        held[0].continue_()
        self.page.evaluate("window.listing")
        self.assertEqual(self.listed(), [])
        self.assertTrue(self.add_disabled())
        self.assertTrue(self.page.evaluate("document.getElementById('new-conditions-panel').hidden"))

    def test_a_second_apply_wins_over_a_slow_first_one(self):
        self.open_analysis_editor()
        held = self.hold_requests()
        self.list_for("first", wait=False)
        self.wait_held(held)
        self.page.evaluate("() => { window.first = window.listing; }")  # a returned promise would be awaited
        self.list_for("second")
        held[0].continue_()
        self.page.evaluate("window.first")
        self.assertEqual(self.listed(), ["second.a", "second.b"])

    def test_add_is_refused_when_the_task_or_steps_changed_after_listing(self):
        self.open_analysis_editor()
        x = "modelEditorDraft.Nodes[0].Model.X"
        for change in ("modelEditorDraft.Input.task = ['other']",
                       "modelEditorDraft.Nodes[0].Transformations.Instructions[0].Output = 'renamed'"):
            with self.subTest(change=change):
                self.list_for("cond_out")
                self.page.evaluate(f"{x} = [1]")
                self.page.evaluate(change)
                self.page.evaluate("addNewConditionsToModel()")  # the workspace stage is not on screen here
                self.assertEqual(self.page.evaluate(x), [1])
                self.assertIn("changed since the conditions were counted", self.page.inner_text("#new-conditions-status"))
                self.page.evaluate("modelEditorDraft.Input.task = ['motor']")

    def test_a_leftover_wizard_payload_is_not_applied_to_the_analysis_model(self):
        self.open_analysis_editor()
        self.go_to_builder()
        ctx = json.loads(self.page.evaluate(f"sessionStorage.getItem('{LAUNCH_KEY}')"))
        self.open_analysis_editor()  # the payload is checked against this open model
        self.page.evaluate("([k, v]) => sessionStorage.setItem(k, JSON.stringify(v))", [PENDING_KEY, {
            "launchId": ctx["launchId"], "returnTo": "wizard", "projectId": self.project_id,
            "transformations": {"Transformer": "bidspm", "Instructions": [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==a"}]}}])
        result = self.page.evaluate("consumePendingTransformerPayload(document.getElementById('input-MODELS_FILE').value)")
        self.assertIsNone(result)

    def test_apply_without_instructions_warns_and_stays_on_the_builder(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.page.click("#btn-apply-model")
        self.page.wait_for_function("document.getElementById('scan-status').textContent.includes('Add at least one')")
        self.assertIn("/transformer-builder/", self.page.url)
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))

    def test_apply_with_an_operation_missing_its_input_names_the_field_and_stays(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.page.click('.btn-add-op[data-op="Filter"]')
        self.page.fill('#op-1 input[data-field="Query"]', "trial_type == 'a'")
        self.page.fill('#op-1 input[data-field="Output"]', "only_a")
        self.page.click("#btn-apply-model")
        self.page.wait_for_function("document.getElementById('scan-status').textContent.includes('Input')")
        self.assertIn("Op 1 (Filter)", self.page.inner_text("#scan-status"))
        self.assertIn("/transformer-builder/", self.page.url)
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))

    def add_filter(self):
        page = self.page
        page.click('.btn-add-op[data-op="Filter"]')
        page.click("#op-1 .col-drop-zone")
        page.click(".col-picker-item >> text=trial_type")

    def test_apply_with_a_quoted_filter_value_is_refused(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_filter()
        self.page.fill('#op-1 input[data-field="Output"]', "o")
        for query in ("trial_type == 'a'", 'trial_type~="a"'):
            with self.subTest(query=query):
                self.page.fill('#op-1 input[data-field="Query"]', query)
                self.page.click("#btn-apply-model")
                self.assertIn("/transformer-builder/", self.page.url)
                self.assertIn("Remove the quotes in the Filter query: bidspm treats them as part of the value, "
                              "so no trial would match.", self.page.inner_text("#scan-status"))
                self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))

    def test_value_pill_builds_an_unquoted_query(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_filter()
        self.page.select_option("#op-1 .query-col-select", "trial_type")
        self.page.click('#op-1 .val-pill[data-val="a"]')
        self.assertEqual(self.page.input_value('#op-1 input[data-field="Query"]'), "trial_type==a")

    def open_filter_pills(self, *values):
        rows = "".join(f"{i}\t1\t{v}\n" for i, v in enumerate(values))
        (self.root / "bids" / "sub-01" / "func" / "sub-01_task-motor_events.tsv").write_text(
            "onset\tduration\ttrial_type\n" + rows)
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_filter()
        self.page.fill('#op-1 input[data-field="Output"]', "o")  # without it the pills narrow to the query's own values
        self.page.select_option("#op-1 .query-col-select", "trial_type")

    def test_value_pill_does_not_write_a_value_read_as_a_pattern(self):
        self.open_filter_pills("a(1)", "b")
        query, pill = '#op-1 input[data-field="Query"]', '#op-1 .val-pill[data-val="a(1)"]'
        for before in ("", "trial_type==b"):  # alone, and as part of a multi-value selection
            with self.subTest(before=before):
                if before:
                    self.page.click('#op-1 .val-pill[data-val="b"]')
                self.page.click(pill)
                self.assertEqual(self.page.input_value(query), before)
                self.assertNotIn("active", self.page.get_attribute(pill, "class").split())
                self.assertEqual(self.page.inner_text("#scan-status"),
                                 '"a(1)" contains characters bidspm reads as a pattern; type the query by hand.')

    def test_value_pill_still_writes_a_numeric_value_with_a_dot(self):
        self.open_filter_pills("1.5", "2")
        self.page.click('#op-1 .val-pill[data-val="1.5"]')
        self.assertEqual(self.page.input_value('#op-1 input[data-field="Query"]'), "trial_type==1.5")

    def test_value_pills_refuse_several_numbers_and_a_dotted_number_among_text(self):
        self.open_filter_pills("1", "2", "1.5", "b")
        query = '#op-1 input[data-field="Query"]'
        cases = (("1", "2", "bidspm cannot filter a number column on several values; "
                            "use one value or a range such as >= with a second Filter step."),
                 ("b", "1.5", '"1.5" contains characters bidspm reads as a pattern; type the query by hand.'))
        for first, second, warning in cases:
            with self.subTest(second=second):
                self.page.fill(query, "")
                self.page.select_option("#op-1 .query-col-select", "trial_type")  # re-renders the pills from the query
                self.page.click(f'#op-1 .val-pill[data-val="{first}"]')
                self.page.click(f'#op-1 .val-pill[data-val="{second}"]')
                self.assertEqual(self.page.input_value(query), f"trial_type=={first}")
                self.assertNotIn("active", self.page.get_attribute(f'#op-1 .val-pill[data-val="{second}"]', "class").split())
                self.assertEqual(self.page.inner_text("#scan-status"), warning)

    def test_apply_with_a_threshold_without_bounds_is_refused_not_dropped(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.page.click('.btn-add-op[data-op="Threshold"]')
        self.page.click("#op-1 .col-drop-zone")
        self.page.click(".col-picker-item >> text=trial_type")
        self.page.fill('#op-1 input[data-field="Output"]', "limited")
        self.page.click("#btn-apply-model")
        self.page.wait_for_function("document.getElementById('scan-status').textContent.includes('threshold')")
        self.assertIn("/transformer-builder/", self.page.url)
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))

    def test_apply_with_a_missing_output_name_warns_and_stays(self):
        self.open_analysis_editor()
        self.go_to_builder()
        self.add_concatenate(output="")
        self.page.click("#btn-apply-model")
        self.page.wait_for_function("document.getElementById('scan-status').textContent.includes('Output name')")
        self.assertIn("/transformer-builder/", self.page.url)
        self.assertIsNone(self.page.evaluate(f"sessionStorage.getItem('{PENDING_KEY}')"))


if __name__ == "__main__":
    unittest.main()

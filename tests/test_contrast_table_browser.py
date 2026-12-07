"""The contrast weight table (static/js/contrast_table.js), mounted on a blank page."""
import unittest

from tests.browser_support import REPO_ROOT, chromium_available, sync_playwright

JS = REPO_ROOT / "static" / "js" / "contrast_table.js"
AB = [{"id": "trial_type.a", "label": "a"}, {"id": "trial_type.b", "label": "b"}]
CASES = [("", 0), ("1", 1), ("-1", -1), ("0.5", 0.5), ("1/3", 1/3), (" -1/2 ", -0.5),
         ("a", None), ("1/0", None), ("1,5", None), ("Infinity", None), ("1e999", None)]
X = {"Name": "x", "ConditionList": ["trial_type.b", "1"], "Weights": ["1", "-1"], "Test": "t"}
F = {"Name": "f", "ConditionList": ["trial_type.a", "trial_type.b"], "Weights": [[1, 0], [0, 1]],
     "Test": "F", "Description": "d"}
ODD = {"Name": "g", "ConditionList": ["trial_type.a", 1], "Weights": [None, 1]}  # the table cannot hold it


@unittest.skipUnless(chromium_available(), "Playwright + Chromium not available")
class TestContrastTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def mount(self, columns=AB, contrasts=()):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.set_default_timeout(5000)
        page.set_content('<div id="c"></div>')
        page.add_script_tag(path=str(JS))
        page.evaluate("""([columns, contrasts]) => {
            window.changes = 0;
            window.t = ContrastTable.mount(document.getElementById('c'),
                {columns, contrasts, onChange: () => { window.changes += 1; }});
        }""", [columns, list(contrasts)])
        return page

    def contrasts(self, page):
        return page.evaluate("t.getContrasts()")

    def add_row(self, page, name, cells):
        page.click("button.ct-add")
        row = page.locator(".ct-row").last
        row.locator("input.ct-name").fill(name)
        for condition, text in cells.items():
            row.locator(f'input.ct-weight[data-condition="{condition}"]').fill(text)

    def test_parse_weight(self):
        page = self.mount()
        for text, expected in CASES:
            self.assertEqual(page.evaluate("t => ContrastTable.parseWeight(t)", text), expected, text)

    def test_typing_makes_a_contrast(self):
        page = self.mount()
        self.add_row(page, "a_gt_b", {"trial_type.a": "1", "trial_type.b": "-1"})
        self.assertEqual(self.contrasts(page), [{"Name": "a_gt_b", "ConditionList": ["trial_type.a", "trial_type.b"],
                                                 "Weights": [1, -1], "Test": "t"}])
        self.assertGreater(page.evaluate("window.changes"), 0)
        self.assertEqual(page.evaluate("t.problems()"), [])

    def test_untouched_contrasts_round_trip(self):
        page = self.mount(contrasts=[X, F, ODD])
        self.assertEqual(self.contrasts(page), [X, F, ODD])
        for read_only in (1, 2):
            self.assertEqual(page.locator(".ct-row").nth(read_only).locator("input:enabled").count(), 0)
        self.assertEqual(page.locator("th.ct-extra").all_inner_texts(), ["1"])
        self.assertEqual(page.locator(".ct-row").nth(1).locator('input[data-condition="trial_type.a"]').input_value(),
                         "1 0")
        self.assertEqual(page.evaluate("t.problems()"), [])

    def test_editing_a_cell_keeps_the_rest_of_the_contrast(self):
        page = self.mount(contrasts=[dict(X, Description="d"), F])
        page.locator(".ct-row").first.locator('input[data-condition="trial_type.a"]').fill("0.5")
        self.assertEqual(self.contrasts(page), [
            {"Name": "x", "ConditionList": ["trial_type.b", "1", "trial_type.a"], "Weights": ["1", "-1", 0.5],
             "Test": "t", "Description": "d"}, F])

    def test_typing_the_original_text_back_changes_nothing(self):
        page = self.mount(contrasts=[X])
        cell = page.locator('input.ct-weight[data-condition="trial_type.b"]')
        cell.fill("2")
        cell.fill("1")
        self.assertEqual(self.contrasts(page), [X])

    def test_clearing_every_cell_is_a_problem(self):
        page = self.mount(contrasts=[X])
        for condition in X["ConditionList"]:
            page.locator(f'input.ct-weight[data-condition="{condition}"]').fill("")
        problems = page.evaluate("t.problems()")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("every weight is 0", problems[0])

    def test_entries_that_are_not_objects_are_kept_read_only(self):
        page = self.mount(contrasts=[None, "junk", X])
        self.assertEqual(self.contrasts(page), [None, "junk", X])
        for i in (0, 1):
            self.assertEqual(page.locator(".ct-row").nth(i).locator("input:enabled").count(), 0)
        page.locator(".ct-row").nth(2).locator('input[data-condition="trial_type.a"]').fill("1")
        self.assertEqual(self.contrasts(page)[:2], [None, "junk"])

    def test_an_array_entry_shows_its_value_like_other_non_objects(self):
        page = self.mount(contrasts=[["a", 1], None])
        self.assertEqual(self.contrasts(page), [["a", 1], None])
        placeholders = page.locator("input.ct-name").evaluate_all("els => els.map(e => e.placeholder)")
        self.assertEqual(placeholders, ['["a",1]', "null"])

    def test_a_number_name_stays_a_number_when_a_cell_is_edited(self):
        page = self.mount(contrasts=[dict(X, Name=5)])
        page.locator('input.ct-weight[data-condition="trial_type.a"]').fill("1")
        self.assertEqual(self.contrasts(page)[0]["Name"], 5)
        page.locator("input.ct-name").fill("y")
        self.assertEqual(self.contrasts(page)[0]["Name"], "y")

    def test_test_cell_shows_what_the_contrast_has(self):
        no_test = {k: v for k, v in X.items() if k != "Test"}
        page = self.mount(contrasts=[no_test, F])
        page.click("button.ct-add")
        tests = [page.locator(".ct-row").nth(i).locator("td").nth(-2).inner_text() for i in range(3)]
        self.assertEqual(tests, ["", "F", "t"])

    def test_problems(self):
        for name, cells, needle in [("", {"trial_type.a": "1"}, "Row 2"),
                                    ("x", {"trial_type.a": "1"}, "x"),
                                    ("a b", {"trial_type.a": "1"}, "a b"),
                                    ("zero", {}, "zero"),
                                    ("bad", {"trial_type.a": "x"}, "bad")]:
            page = self.mount(contrasts=[X])
            self.add_row(page, name, cells)
            problems = page.evaluate("t.problems()")
            self.assertEqual(len(problems), 1, (name, problems))
            self.assertIn(needle, problems[0])

    def test_set_columns_keeps_values(self):
        page = self.mount()
        self.add_row(page, "c1", {"trial_type.a": "1"})
        page.evaluate("cols => t.setColumns(cols)", AB[1:])
        self.assertEqual(self.contrasts(page), [{"Name": "c1", "ConditionList": ["trial_type.a"], "Weights": [1],
                                                 "Test": "t"}])
        self.assertEqual(page.locator("th.ct-extra").all_inner_texts(), ["trial_type.a"])
        self.assertEqual(page.locator('input.ct-weight[data-condition="trial_type.a"]').input_value(), "1")
        self.assertEqual(page.locator("input.ct-name").input_value(), "c1")

    def test_names_are_text(self):
        label = "<img src=x onerror=window.pwned=1>"
        page = self.mount(columns=[{"id": "trial_type.x", "label": label}])
        self.assertEqual(page.locator("th").nth(1).inner_text(), label)
        self.assertIsNone(page.evaluate("window.pwned"))


if __name__ == "__main__":
    unittest.main()

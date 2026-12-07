# Transform-first GUI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Three GUI fixes, one weight table for contrasts, and a wizard that goes transform → regressors (with trial counts) → contrasts.

**Architecture:** The Transformer Builder is the only transformer tool. `lib/transform_preview.py` applies its steps to the real events files and is the single source of the condition list and counts. One JS module renders the contrast table for the wizard and the Analysis page.

**Tech Stack:** Python/Flask, plain browser JS, pytest + Playwright (`tests/browser_support.py`). No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-07-transform-first-gui-design.md` (read it first).

## Global Constraints

- TDD: failing test first, every task. Tests: `python -m pytest -q tests`.
- The GUI only triggers CLI commands; model-building and counting logic lives in `lib/`, `webapp/` holds thin routes.
- No new dependencies. Nothing listens beyond `127.0.0.1`.
- Text from events files or model files goes into the page as text, never as HTML (`tests/test_no_unsafe_html_sinks.py`).
- Nothing a model file already contains is dropped silently (transformations, contrasts, F contrasts, unknown keys).
- Three merges: Part 1 = Tasks 1–4, Part 2 = Tasks 5–7, Part 3 = Tasks 8–13. Each merge needs the `CLAUDE.md` gates: tests green, `/ponytail:ponytail-review` (plus `/ponytail:ponytail-audit` for Part 3), `/security-review`; deferrals written in the merge message.
- Branches: Part 1 on `feat/transform-first-gui`; Parts 2 and 3 on new branches from `main`.
- `docs/assignment-notes.md` and `docs/assignment/` hold the user's uncommitted work: never `git add -A`.

## Review Focus

1. An events column that is `n/a` throughout one run (bidspm reads it as numeric) and is filtered on: counts warn and name the file, no crash (Task 8).
2. A query on an already-filtered column: a warning naming the step, not a 500 (Task 8).
3. A saved wizard state from another project or task: ignored, not applied (Task 11).
4. A model with string weights, `"1"` constant or 2-row F contrast, opened in the table and applied untouched: byte-identical contrasts (Task 5).
5. A transformer Apply that arrives after the user switched task in the wizard: conditions are recomputed for the current task, vanished ticks are named (Task 12).

---

## Part 1: small fixes

### Task 1: Remove "Load"

**Files:**
- Modify: `templates/analysis.html` (button `#btn-load-config`, modal `#loadConfigModal`), `static/js/analysis_buttons.js` (its click handler), `webapp/web_config_fs_api.py` (routes `/configs`, `/load_config`)
- Test: `tests/test_web_routes.py`, `tests/test_path_safety.py`, `tests/test_form_fidelity_browser.py`

- [ ] **Step 1: Failing test** in `tests/test_web_routes.py`, same client as its neighbours:

```python
    def test_load_button_and_its_routes_are_gone(self):
        self.assertNotIn(b"btn-load-config", self.client.get("/analysis", follow_redirects=True).data)
        self.assertEqual(self.client.get("/configs").status_code, 404)
        self.assertEqual(self.client.get("/load_config").status_code, 404)
```

- [ ] **Step 2:** `python -m pytest -q tests/test_web_routes.py -k load_button` → FAIL.
- [ ] **Step 3:** Delete button, modal, handler, both routes and any helper only they used. Keep `/load_config_file` and `setFullFormData`.
- [ ] **Step 4:** Delete the tests of the removed routes (`test_load_config_legacy_traversal_and_errors`, the `/load_config` route test near `test_web_routes.py:500`, class `TestLoadConfigQuery`). Full suite green.
- [ ] **Step 5:** Commit `feat(gui): drop the Load button and its routes`.

### Task 2: Docker status badge

**Files:**
- Modify: `lib/preflight.py`, `webapp/web_preflight_api.py`, `spm_bids_runner_gui.py` (registration), `templates/base.html`, `templates/analysis.html` (remove `navbar_extra` "Connected")
- Create: `static/js/docker_status.js`
- Test: `tests/test_preflight_image_atlas.py`, `tests/test_preflight_route.py`

**Interfaces:**
- Produces: `docker_status(container_type: str, image: str) -> {"state": str, "label": str, "fix": str}` in `lib/preflight.py`; `GET /api/docker-status?project_id=<id>`; `register_preflight_routes(app, get_project_manager)`.

States and labels: `ready` "Docker ready", `not_running` "Docker not running", `image_missing` "Image missing", `not_installed` "Docker not installed", `hidden` "" (apptainer). `fix` is the `fix` text of the matching `check_image`/`check_container` item, `""` when ready.

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.parametrize("which, present, state", [
    (None, True, "not_installed"), ("/usr/bin/docker", None, "not_running"),
    ("/usr/bin/docker", False, "image_missing"), ("/usr/bin/docker", True, "ready")])
def test_docker_status(monkeypatch, which, present, state):
    monkeypatch.setattr(preflight.shutil, "which", lambda name: which)
    monkeypatch.setattr(preflight, "_image_present", lambda image: present)
    result = preflight.docker_status("docker", "img:1")
    assert result["state"] == state and bool(result["fix"]) == (state != "ready")

def test_docker_status_hidden_for_apptainer():
    assert preflight.docker_status("apptainer", "")["state"] == "hidden"
```

Route test: unknown or absent `project_id` → 200 with the status of `DEFAULT_DOCKER_IMAGE`; a project with its own `docker_image` → that image is the one passed to `_image_present`.

- [ ] **Step 2:** Run → FAIL (`docker_status` missing).
- [ ] **Step 3:** Implement function and route (project values from `project.config.container_type` / `.docker_image`, the same ones the templates read).
- [ ] **Step 4:** Badge `<button id="docker-status">` in `base.html`'s navbar; `docker_status.js` fetches on load and on click, sets `textContent`, `title` = fix, colour class by state, hides itself for `hidden` or a failed fetch. It passes the project id from the URL's last segment on `/analysis/…`, `/model-wizard/…`, `/transformer-builder/…`, `/results/…`.
- [ ] **Step 5:** Suite green. Commit `feat(gui): real Docker status in the top bar`.

### Task 3: Step strip ticks every filled step

**Files:** Modify `static/js/analysis_stages.js` (`render`). Test: `tests/test_analysis_stages_browser.py`.

- [ ] **Step 1: Failing test:** on a fully configured project, `goTo('folders')`; the `model` and `options` buttons have class `done` and a non-empty `.stage-btn-summary`; the `run` button never has `done`, also when `goTo('options')`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** `const done = name !== cur && name !== 'run' && !blocker(name);`
- [ ] **Step 4:** Suite green (adjust older assertions that expected "later steps are never done"). Commit `fix(gui): filled-in steps look filled in`.

### Task 4: Refuse quoted Filter values

**Files:** Modify `static/js/transformer_builder_pipeline.js` (placeholder at the `Filter` case; `collectIncompleteOpIssues`). Test: `tests/test_transformer_handoff_browser.py`.

- [ ] **Step 1: Failing test:** add a `Filter` with Input `trial_type`, Output `o`, Query `trial_type == 'a'`; click `#btn-apply-model`; `#scan-status` contains `Remove the quotes`, URL still `/transformer-builder/`, no pending payload.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Issue text: `Remove the quotes in the Filter query: bidspm treats them as part of the value, so no trial would match.` Applies when the text after the operator starts with `'` or `"`. Placeholder becomes `trial_type == value`.
- [ ] **Step 4:** Suite green. Commit `fix(builder): quoted Filter values match nothing, so refuse them`.
- [ ] **Step 5: Merge gate for Part 1** (Global Constraints), then merge to `main`.

---

## Part 2: contrast weight table

### Task 5: The table module

**Files:**
- Create: `static/js/contrast_table.js`, `static/css/contrast_table.css`
- Test: `tests/test_contrast_table_browser.py` (blank page, `page.add_script_tag(path=...)`)

**Interfaces:**
- Produces: `window.ContrastTable.mount(container, {columns, contrasts, onChange}) -> {getContrasts(), problems(), setColumns(columns)}` and `window.ContrastTable.parseWeight(text) -> number | null`.
  - `columns`: `[{id: 'trial_type.a', label: 'a'}]`. `contrasts`: BIDS objects `{Name, ConditionList, Weights, Test}`.
  - `getContrasts()`: same shape; `problems()`: `string[]`, empty when valid; `onChange()` after every edit.
  - DOM hooks: row `.ct-row`, name `input.ct-name`, cell `input.ct-weight[data-condition]`, remove `button.ct-remove`, add `button.ct-add`.

Rules: empty = 0 and left out of `ConditionList`; new rows get `Test: "t"`; the Test column is text, not editable; an untouched contrast is returned as the identical object (order, string weights, extra keys); a condition used by a contrast but missing from `columns` gets a column with class `ct-extra`; a contrast whose `Weights[0]` is an array is a read-only row. `setColumns` keeps typed values and keeps (as `ct-extra`) any removed column that still has a weight.

- [ ] **Step 1: Failing tests**

```python
CASES = [("", 0), ("1", 1), ("-1", -1), ("0.5", 0.5), ("1/3", 1/3), (" -1/2 ", -0.5),
         ("a", None), ("1/0", None), ("1,5", None), ("Infinity", None), ("1e999", None)]
# test_parse_weight: page.evaluate("t => ContrastTable.parseWeight(t)", text) == expected for every case
# test_typing_makes_a_contrast: name "a_gt_b", cells 1 and -1 ->
#   [{"Name": "a_gt_b", "ConditionList": ["trial_type.a", "trial_type.b"], "Weights": [1, -1], "Test": "t"}]
# test_untouched_contrasts_round_trip: input holds {"Name":"x","ConditionList":["trial_type.b","1"],"Weights":["1","-1"],"Test":"t"}
#   and {"Name":"f","ConditionList":["trial_type.a","trial_type.b"],"Weights":[[1,0],[0,1]],"Test":"F","Description":"d"};
#   getContrasts() == input exactly; the F row has no enabled input; column "1" has class ct-extra
# test_problems: empty name, duplicate name, name "a b", all-zero row, cell "x" each give one message containing the name or row number
# test_set_columns_keeps_values: type 1 under a, setColumns([b]) -> contrast still has trial_type.a, its column is ct-extra
# test_names_are_text: a column label '<img src=x onerror=window.pwned=1>' shows literally; window.pwned undefined
```

Write these as real test functions with exactly those values.

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement with DOM APIs only; name column `position: sticky; left: 0`, wrapper `overflow-x: auto`. Names must match `^[A-Za-z0-9_]+$`, but only for rows the user created or renamed.
- [ ] **Step 4:** Pass. Commit `feat(gui): contrast weight table module`.

### Task 6: Analysis page uses the table

**Files:**
- Modify: `static/js/analysis_contrast_builder.js` (rewrite; same export `BidspmAnalysisContrastBuilder.createContrastBuilder(config) -> {openContrastBuilder(nodeIdx)}`), `templates/analysis.html` (modal body, script/css tags), `static/css/analysis.css` (delete dead `.cb-*` rules)
- Test: `tests/test_form_fidelity_browser.py` (`TestContrastBuilderValidation`), `tests/test_xss_browser.py` (~line 193)

**Interfaces:** Consumes Task 5. Keeps ids `contrastBuilderModal`, `cb-node-tabs`, `cb-no-nodes-msg`, `cb-contrast-list` (mount point), `cb-apply-btn`, `cb-status`.

- [ ] **Step 1:** Rewrite the two test classes against the `.ct-*` hooks, with the same cases: duplicate name, blank name, non-number weight are refused in `#cb-status`; an injected condition name stays text. Add: open a node, change one weight, Apply → `modelEditorDraft.Nodes[0].Contrasts` has it and the other contrasts are unchanged.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Keep the existing condition-pool function (Model.X without nuisance, factor levels, parametric-modulation terms and their labels) as the column source, without adding `'1'` itself. Delete presets, drag and drop, custom-condition box, equation preview. Apply is refused while `problems()` is non-empty; an empty table deletes `Contrasts` as before. Title "Contrasts".
- [ ] **Step 4:** Suite green. Commit `feat(gui): contrast table replaces the drag-and-drop builder`.

### Task 7: Wizard uses the table

**Files:**
- Modify: `lib/model_wizard.py` (`_run_contrasts`), `templates/model_wizard.html` (step `contrasts`: remove pair table and the "use the contrast builder" link; add `#wiz-contrast-table`), `static/js/model_wizard.js` (replace `wiz.pairs`, `multiSelect`, `renderPairs`)
- Test: `tests/test_model_wizard.py`, `tests/test_model_wizard_hardening.py`, `tests/test_wizard_route.py`, `tests/test_wizard_browser.py`, `tests/test_wizard_contrast_name_message.py`

**Interfaces:** `choices["contrasts"] = {"auto": bool, "rows": [{"Name", "ConditionList", "Weights"}]}`; `pairs` is gone. Columns: preview gains `"columns": [ref, ...]` = regressors followed by modulator refs `"<ref>:<pm>^<k>"`.

- [ ] **Step 1: Failing tests**

```python
def test_contrast_rows_are_written_as_given():
    rows = [{"Name": "a_gt_bi", "ConditionList": ["trial_type.a", "trial_type.b", "trial_type.item"], "Weights": [1, -0.5, -0.5]}]
    run = run_node(build_model(choices(contrasts={"auto": False, "rows": rows}), SCAN))
    assert run["Contrasts"] == [{**rows[0], "Test": "t"}]

@pytest.mark.parametrize("row", [
    {"Name": "bad name", "ConditionList": ["trial_type.a"], "Weights": [1]},
    {"Name": "x", "ConditionList": ["trial_type.nope"], "Weights": [1]},
    {"Name": "x", "ConditionList": [], "Weights": []},
    {"Name": "x", "ConditionList": ["trial_type.a"], "Weights": [1, 2]},
    {"Name": "x", "ConditionList": ["trial_type.a"], "Weights": [0]},
    {"Name": "x", "ConditionList": ["trial_type.a"], "Weights": ["1"]},
    {"Name": "x", "ConditionList": ["trial_type.a"], "Weights": [True]},
    {"Name": "x", "ConditionList": ["trial_type.a"], "Weights": [float("inf")]},
    {"Name": "x", "ConditionList": ["trial_type.a", "trial_type.a"], "Weights": [1, -1]},
])
def test_invalid_contrast_row_is_rejected(row):
    with pytest.raises(WizardError, match="^contrast "):
        build_model(choices(contrasts={"auto": False, "rows": [row]}), SCAN)
```

(Messages start with `contrast ` because `model_wizard.js` uses that to keep the Contrasts step reachable.)
Browser test: tick two conditions, type 1 / -1, Summary lists the name; untick a condition used by a row → build error, Contrasts step still reachable, its column is `ct-extra`.

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; port the pair tests to rows. **Step 4:** Suite green. Commit `feat(wizard): contrasts as a weight table`.
- [ ] **Step 5: Merge gate for Part 2**, then merge.

---

## Part 3: transform first, with trial counts

### Task 8: Apply transformations to real events

**Files:**
- Create: `lib/transform_preview.py`, `tests/fixtures/transform_parity/{events.tsv,cases.json,generate.m,expected.json,README.md}`, `tests/test_transform_preview.py`

**Interfaces:**
- Produces:
  - `read_columns(path) -> dict[str, list[str | float | None]]` — as bids-matlab reads it: a column whose values are all numbers or `n/a` is numeric (`n/a` → `None`), else strings.
  - `apply_steps(columns, instructions) -> tuple[dict, dict[str, str], list[str]]` — new columns, `{column: reason}` for columns whose content is unknown, warnings (each starting `step <n> (<Name>)`, 1-based). The input is not modified.

Behaviour (from the bidspm sources in the image):
- Filter: operator = first of `>=, <=, ==, ~=, >, <` found; sides stripped, quotes kept. Missing left column → nothing happens. String column: right side is a regex anchored with `^`/`$` unless already there; ordering operators → warning, output unknown. Numeric column: float comparison, `None` matches only `~=`. Left column mixing strings and `None` → warning `bidspm cannot filter on an already filtered column`, output unknown. Output = input where matched, else `None`.
- Replace: rules applied in order; string column: anchored regex; mixed column: unanchored regex on its strings; numeric key against numeric column: equality. Writes `Output` (default `Input`), starting from the existing output column if there is one. `Attribute` other than `value` → unknown.
- Concatenate: values joined with `_`; numbers as `%g`, `None` as `NaN`. Missing input → nothing happens.
- Factor: one boolean column per level combination, named `col_level[_col_level]` with `[^A-Za-z0-9_]` removed.
- Copy, Delete, Select: as named; `onset`, `duration` always survive.
- Anything else: every name in `Output` (else `Input`) is unknown. Unknown spreads to any output built from an unknown column.
- A bad regex is a warning, not an exception.

- [ ] **Step 1: Record bidspm's answers.** `cases.json` = `{case_name: [instructions]}` over `events.tsv` (columns `onset duration trial_type accuracy response_time`; include `congruent`, `congruent_x`, `incorrect`, one `n/a` RT). Cases: the three-step chain (`trial_type==congruent` → `accuracy==correct` → `response_time>0.2`), `~=` on string and on numeric, regex alternation `^(a|b)$` form, quoted value, Replace in place, Replace on a filtered column, Concatenate of a filtered column, Factor, Copy. `generate.m` does `addpath(genpath('/home/neuro/bidspm/lib/bids-matlab'))`, calls `bids.transformers(instructions_cell, data)` per case and writes `expected.json` (NaN → null, logical → true/false). README holds the command:

```bash
docker run --rm --platform linux/amd64 -v "$PWD/tests/fixtures/transform_parity":/p --entrypoint octave \
  ghcr.io/mri-lab-graz/spm-bids-runner:latest --no-gui --quiet /p/generate.m
```

Expected for the chain: only the first correct congruent trial with RT > 0.2 is non-null.
- [ ] **Step 2: Failing tests:** `test_matches_bidspm` parametrized over `cases.json`, comparing every output column with `expected.json`; plus
  - an all-`n/a` `accuracy` column then `accuracy==correct` → one warning naming step 1, no exception;
  - a query on a filtered column → warning contains `already filtered`, output in `unknown`;
  - `Threshold` then `Concatenate` of its output → both unknown;
  - `Query: "trial_type==("` → warning, no exception.
- [ ] **Step 3:** Run → FAIL. **Step 4:** Implement until it matches the recorded output; where the text above and `expected.json` disagree, `expected.json` wins. **Step 5:** Commit `feat(lib): apply transformer steps to events, checked against bidspm`.

### Task 9: Conditions with trial counts

**Files:** Modify `lib/transform_preview.py`, `webapp/web_wizard_api.py`. Test: `tests/test_transform_preview.py`, `tests/test_wizard_route.py`.

**Interfaces:**
- Produces `condition_counts(bids_dir, task, instructions) -> {"runs": int, "conditions": [C], "warnings": [str]}` with
  `C = {"ref": "col.value" | "factorcol", "total": int, "min": int, "max": int, "zero_runs": int, "zero_examples": [file names, max 5], "default": bool}`.
- `POST /api/transform/conditions {bids_dir, task, instructions}` → that dict; 400 when `instructions` is not a list of objects, 404 for a missing folder (resolved like `/api/wizard/scan`).

Refs: values of `trial_type` and of every column a step outputs (not unknown). Files: the task's events from `func_files`; the root `task-<t>_events.tsv` only if there are none; at most 300 (warn if more). `default`: without instructions every `trial_type.*` is true. With instructions: refs of *final* derived columns (output not used as `Input` of a later step with another output) are true; `trial_type.v` is false when any trial of `v` is in a default derived ref, else true.

- [ ] **Step 1: Failing tests** on a two-run dataset where run 2 has no fast congruent trial:
  - chain → `con_fast.congruent`: `total 2, min 0, max 2, zero_runs 1, zero_examples [run-2 file]`, default true; `con.congruent` and `con_ok.congruent` default false; `trial_type.congruent` false; `trial_type.incongruent` true;
  - no instructions → only `trial_type.*`, all default;
  - a step leaving no trial anywhere → warning contains `leaves no trials` and the step number;
  - route: 200 shape, 400, 404.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass. Commit `feat(lib): conditions and trial counts per run`.

### Task 10: `build_model` takes steps and regressors

**Files:** Modify `lib/model_wizard.py`, `webapp/web_wizard_api.py`. Test: `tests/test_model_wizard.py`, `_hardening.py`, `test_wizard_route.py`, `test_preflight_filter_column.py`, `test_preflight_runs.py`, `test_multi_run_pipeline.py`.

**Interfaces:**
- `build_model(choices, scan, conditions=None) -> {"model", "preview"}`; `conditions` = Task 9's result, `None` = plain `trial_type` conditions from `scan`.
- `choices`: `task, name, transformations: [instruction], regressors: [ref] | absent (= defaults), modulators: [{regressor, column, polynomial}], nuisance, contrasts`. `recipes` and `exclude` are gone.
- Removed: `RECIPES`, `RECIPE_CATALOG`, `catalog()`, the recipe functions, `"catalog"` in the scan response. The modulator checks of `parametric_modulator` stay, as a plain function.

- [ ] **Step 1: Failing tests:** steps are written to the Run node's `Transformations` as `{"Transformer": "bidspm", "Instructions": ...}` (absent when empty); `X` = ticked refs in the given order + `1` + nuisance; unknown ref → `WizardError`; `fast.a` with `trial_type.a` → `WizardError` mentioning `Replace`; a regressor with `zero_runs > 0` → warning with ref and number of runs; one with `total == 0` → same warning (still builds); instruction without a string `Name` → `WizardError`; modulator on an unticked regressor → `WizardError`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; the build route computes `condition_counts` (cache beside `_SCANS`, key includes the instructions as JSON) and passes it in. **Step 4:** Move still-valid recipe tests to modulator/regressor tests, delete the rest. Suite green apart from the wizard browser tests (Task 11–12). Commit `feat(wizard)!: build from transformer steps; recipes removed`.

### Task 11: Builder round trip from the wizard

**Files:** Modify `static/js/transformer_builder_page.js` (`applyToModel`, hint text), `static/js/model_wizard.js`. Test: `tests/test_wizard_browser.py`.

**Interfaces:**
- Launch context (key `bidspm.transformerLaunchContext`): `{launchId, returnTo: 'wizard', projectId, bidsDir, fmriprepDir, taskFilter, inputTasks: [task], nodeLevel: 'Run', sourceScope: 'events', modelSnapshot: {Nodes: [{Level: 'Run', Name: 'run_level', Transformations: {Instructions}}]}}`. The snapshot makes the builder load the current steps with no further code.
- Return payload (key `bidspm.pendingTransformerModel`): `{launchId, returnTo: 'wizard', projectId, transformations}`.
- Wizard state: `sessionStorage['bidspm.wizardState']` = `{projectId, task, name, savePath, nameEdited, pathEdited, instructions, ticks: {ref: bool}, modulators, nuisance, nuisanceCustom, auto, rows, launchId}`.

In wizard mode Apply needs no model file, accepts zero instructions (removes all steps), and goes to `/model-wizard/<projectId>`. `returnTo` is compared with the literal `'wizard'`; no URL from storage is ever navigated to.

- [ ] **Step 1: Failing tests:** round trip (set name and nuisance, open builder, add a Filter, Apply → back on step Transform, step listed, name and nuisance intact, storage keys cleared); existing steps appear in the builder; apply with all cards removed → no steps; state with another `projectId` → ignored; `returnTo: 'https://example.com'` → treated as the Analysis hand-off, no external navigation.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass. Commit `feat(wizard): open the transformer builder and come back`.

### Task 12: Wizard steps and the Regressors list

**Files:** Modify `templates/model_wizard.html`, `static/js/model_wizard.js`, `static/js/model_wizard_steps.js`. Create `static/js/condition_list.js`. Test: `tests/test_wizard_browser.py`, `tests/test_xss_browser.py`.

**Interfaces:**
- `window.ConditionList.render(container, conditions, ticks, onChange)` — one `label.cond-row` per condition: checkbox (value = ref), ref, `<total> trials · <min>–<max> per run`, and when `zero_runs > 0` class `cond-empty` plus `none in <zero_runs> of <runs> runs` with `zero_examples` as tooltip. `runs` is passed on `conditions` (`{runs, conditions}` = Task 9's result). Used again in Task 13.
- `STEPS = ['task', 'transform', 'regressors', 'nuisance', 'contrasts', 'review']`, titles Task, Transform, Regressors, Nuisance regressors, Contrasts, Review and save.

Transform step: numbered plain-text list of steps (`Filter: trial_type where accuracy==correct → con_ok`, other ops `Name: Input → Output`), button `#wiz-open-builder`, text "Optional. Skip to model the trial_type values as they are." Regressors step: the condition list, warnings, and the modulator rows (regressor, numeric column, order 1–3; add/remove). Ticks: user choice wins; new refs take `default`; refs that vanished are named in a warning. Task step loses the condition checkboxes; changing task clears steps, ticks, rows after a `confirm()` if there are steps or rows.

- [ ] **Step 1: Failing tests:** six steps in order; counts text and `cond-empty` on the two-run dataset; unticking removes the contrast column; a vanished ticked condition is named after changing steps; payload applied after a task change is recomputed for the current task and names what vanished; modulator adds a contrast column; condition value with HTML stays text.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; delete gallery/recipe code and its CSS. **Step 4:** Full suite green. Commit `feat(wizard): transform, then regressors with trial counts, then contrasts`.

### Task 13: Analysis page "Add to model", docs, verification

**Files:** Modify `static/js/model_editor_transformer_payload.js`, `static/js/analysis_api_actions.js`, `templates/analysis.html` (container `#new-conditions` in the model workspace; load `condition_list.js`), `docs/source/prerequisites/stats-model.md`, `events.md`. Test: `tests/test_transformer_handoff_browser.py`, `tests/test_docs_site.py`.

**Interfaces:** Consumes `/api/transform/conditions` and `ConditionList.render`.

- [ ] **Step 1: Failing test:** after the existing Concatenate round trip, `#new-conditions` lists `cond_out.a` and `cond_out.b` with counts; "Add to model" writes ticked refs into `Nodes[0].Model.X` (before the `1`) and `Model.HRF.Variables`, unticks nothing already there and adds nothing twice; the status no longer says "manually"; refs whose SPM name already exists are refused with the `Replace` message.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; removing an old `trial_type` regressor stays the user's edit in the design-matrix panel. **Step 4:** Pass; commit `feat(gui): add transformed conditions to the model with one click`.
- [ ] **Step 5:** Update the two docs pages: recipes → Transformer Builder, the wizard's six steps, no quotes in queries, query original columns only, chaining example. Commit.
- [ ] **Step 6: Verification run.** With the Flanker dataset (see `docs/assignment-notes.md` for where it is): wizard model with `trial_type==congruent_correct` then `response_time > 0.2` (use the dataset's actual RT column), run smooth + stats for sub-01, check the log ends with `Subjects failed: 0` and the SPM.mat's condition names and onset counts equal the wizard's counts for sub-01. Report the numbers; if they differ, stop and debug before merging.
- [ ] **Step 7: Merge gate for Part 3**, then merge.

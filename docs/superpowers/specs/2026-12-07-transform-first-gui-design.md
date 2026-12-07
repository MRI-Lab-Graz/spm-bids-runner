# GUI: transform first, one contrast table, three small fixes

Status: approved 2026-12-07; trial counts added at approval.

## Why

Students and the instructor walked through the GUI. Transformations were the hard part, although they are
central: the lab rule is that everything known about a trial goes into `events.tsv`, and the conditions that
are modelled (only correct trials, only RT > 200 ms, ...) are made from those columns by transformers. So the
order must be **transform, then pick regressors, then write contrasts**, and what a transformer makes must be
directly usable in a contrast.

Today it is not: the wizard has its own equality-only "recipes" that cannot be chained, it never opens the
Transformer Builder, and after the builder is applied on the Analysis page the new conditions must be added to
`Model.X` by hand. There are also two contrast editors.

## Goals

1. One transformer tool (the Transformer Builder), used by the wizard and the Analysis page.
2. Conditions made by transformers are listed automatically and can be ticked as regressors; nobody types
   `column.value`.
3. One contrast editor, a weight table, easy for a student and able to express any t contrast.
4. No "Load" button; a real Docker status in the top bar; filled-in steps look filled in.

## Non-goals

- No editor for multi-row F contrasts. Ones already in a model file are shown read-only and saved unchanged.
- No new transformer operations, no redesign of the builder page.
- Editing contrasts on the Analysis page still changes only the node being edited (Subject node and Edge
  filter are not rewritten), as today.

Failure even if it "works": a student still has to type a condition name, or a model silently loses
transformations, contrasts or F contrasts it already had.

## Constraints

- The GUI only triggers CLI commands; model-building logic stays in `lib/`.
- TDD; the merge gates in `CLAUDE.md`.
- No new dependencies.

## Approaches

**Contrast editor.** Weight table (picked: quick to learn, any t contrast, far less code) vs. keeping the
drag-and-drop builder (too much for students, two misleading presets) vs. positive/negative lists (no custom
weights).

**Transformations in the wizard.** The builder replaces the recipes (picked: one tool, handles chained
filters) vs. keeping recipes as shortcuts next to it (two tools producing the same thing, which interfere).

## Design

### 1. Load button

Remove the button, its modal, its handler, and the `/configs` and `/load_config` routes with their tests (the
button is their only user). `/load_config_file` stays. *Consequence:* old config JSON files can no longer be
opened from the Analysis page without a project.

### 2. Docker status

The fixed "Connected" text becomes a badge in the top bar of every page, checked on page load and again on
click: `Docker ready` / `Docker not running` / `Image missing` / `Docker not installed`, with the fix as
tooltip (same wording as the readiness check, reusing `lib.preflight.check_image`). It checks the open
project's image, otherwise the default image; hidden for an apptainer project. The request must not delay the
page.

### 3. Step strip

A step shows its tick and summary whenever it is filled in, before or after the current one. "Review and run"
never gets a tick. Which step opens first is unchanged.

### 4. Contrast table

One shared module used by the wizard and the Analysis page.

```
Name                        congruent   incongruent   Test
incongruent_gt_congruent  [   -1    ] [     1     ]    t     x
+ Add contrast
```

- One column per regressor of interest (including parametric modulator terms), one row per contrast; empty = 0.
  Scrolls sideways when wide, name column stays visible.
- Cells take decimals and simple fractions (`1/3`). Anything else is marked and blocks apply/save.
- Names unique, non-empty, letters/digits/underscore; a row needs at least one non-zero weight.
- A condition used by an existing contrast but not in the regressors (including the constant `1`) still gets a
  column, marked as such. Nothing is dropped silently.
- On the Analysis page it replaces the Contrast Builder modal, keeping the node selector. The builder's
  presets, drag and drop and custom-condition box are deleted.
- In the wizard it replaces the Positive/Negative table. "One contrast per regressor" stays.

### 5. Transform first

Wizard steps: **Task → Transform → Regressors → Nuisance → Contrasts → Review**.

- **Task:** task and model name. Condition ticks move to Regressors.
- **Transform:** optional. Shows the current steps as a readable list and opens the Transformer Builder.
  Applying returns to the wizard with all other choices intact.
- **Regressors:** every `trial_type.*` condition plus every `column.value` the pipeline makes, as ticks.
  Plain `trial_type` conditions are ticked by default when there are no transformations; once there are,
  newly made conditions are ticked and the `trial_type` values they were filtered from are unticked. The
  parametric modulator (not a transformer) lives here.
- Each condition shows its trial counts (see Trial counts).
- Changing the transformations keeps earlier ticks and contrast weights for conditions that still exist and
  names those that disappeared.

Analysis page: after applying from the builder, show the new conditions with ticks and an "Add to model"
button that writes `Model.X` and `HRF.Variables`. This replaces the "add them manually" message.

### Trial counts

`lib/transform_preview.py` applies the steps to the task's real events files and returns every resulting
condition with its trials in total, per run (min to max) and the number of runs without any. It is the one
source of the condition list in the wizard and on the Analysis page. A condition with a run without trials is
marked and warned about; it can still be ticked.

It copies bidspm's behaviour for `Filter`, `Replace`, `Concatenate`, `Copy`, `Factor`, `Select` and `Delete`,
and is tested against output recorded from bidspm in the pipeline image. For any other step it says the counts
for the affected columns are unknown instead of guessing.

Observed in the image on 2026-12-07, and reported by the counts rather than hidden:
- quotes in a query (`trial_type == 'a'`) match no trial. The builder's placeholder suggests them: fix it and
  refuse quoted values on Apply (done with sections 1-3).
- a query on an already-filtered column makes bidspm fail. Filter that column's *rows* using an original column.

`lib/model_wizard.py`: `build_model` takes the instruction list, the ticked regressors, the modulators and the
contrast rows. The recipe catalog, recipe functions and their tests are deleted. It still rejects two
regressors that would get the same SPM name (the part after the first `.`) and says how to fix it with a
`Replace` step. It accepts only regressors from `trial_type` or from a column a step outputs.

Security: the builder's "return to" target is chosen from a fixed set of local pages, never taken as a URL;
condition names from events files are shown as text, not HTML.

Docs that describe the recipes (`docs/source/prerequisites/stats-model.md`, `events.md`) are updated.

## Verification

Chained filters (condition, then correct, then `response_time > 0.2`) were run through bidspm's transformers
in the image on 2026-12-07 and keep exactly the expected trial. Still to do before merging section 5: one real
model with such filters through the stats step, checking the design matrix's columns and onsets.

## Order of work (three merges)

1. Sections 1–3 and the quoted-query fix.
2. Section 4.
3. Trial counts and section 5, then the verification run.

## Left to the builder

Badge and table styling, how wizard state survives the trip to the builder, internal names.

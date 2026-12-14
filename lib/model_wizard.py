"""Model wizard: build a BIDS-StatsModel from the scanned events/confounds plus the user's choices.

Pure functions, no Flask: scan_events reads the events files, build_model turns the user's choices (transformer steps,
ticked regressors, modulators, nuisance, contrasts) into a model.
"""
import copy
import csv
import fnmatch
import math
import os
import re
from pathlib import Path

from lib.tsv import QUOTE_WARNING, duplicates, quoted, read_tsv

NAME_RE = re.compile(r"[A-Za-z0-9_]+")
MOTION6 = ["trans_x", "trans_y", "trans_z", "rot_x", "rot_y", "rot_z"]
NUISANCE_PRESETS = {
    "none": [],
    "motion6": MOTION6,
    "motion24": MOTION6 + [f"{n}_{s}" for s in ("derivative1", "power2", "derivative1_power2") for n in MOTION6],
    "motion6_fd": MOTION6 + ["framewise_displacement"],
}
POLY_SUFFIX = {1: "lin", 2: "quad", 3: "cub"}  # modulators allow orders 1-3
NA = {"n/a", "N/A", "nan", "NaN", ""}
UNSAFE = re.compile(r"[^A-Za-z0-9_]")  # a modulator column is read by its field name


class WizardError(ValueError):
    """The choices cannot be turned into a model bidspm would run correctly."""


def _t_contrast(name, conditions, weights):
    return {"Name": name, "ConditionList": conditions, "Weights": weights, "Test": "t"}


def _contrast_name(ref):
    name = re.sub(r"[^A-Za-z0-9_]+", "_", ref.removeprefix("trial_type.")).strip("_")
    if not name:
        value = ref.removeprefix("trial_type.")
        raise WizardError(f"trial_type value {value!r} has no ASCII letter, digit or underscore characters, so no contrast name can be derived from it; "
                          f"rename it in the events file or with a Replace step, or untick it")
    return name


def run_node_name(name):
    """First-level node name for a model called `name`. bidspm names the subject folders after it, but drops the label
    for run / run_level (and, via its '[ -_]' range, for only capitals and digits): such models would share folders.
    'dataset' and 'subject_level' are the names of the other nodes."""
    node = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_")
    if re.sub(r"[ -_]", "", node) in ("", "run", "runlevel") or node.lower() in ("dataset", "subject_level"):
        node = f"model_{node}".rstrip("_")
    return node


def _expect(value, kind, what):
    if not isinstance(value, kind):
        raise WizardError(f"{what} has the wrong type")
    return value


def second_level_nodes(contrasts, source="run_level"):
    """Default Subject and Dataset nodes plus Edges for the run-level t contrasts; returns (nodes, edges).

    Verified in a real bidspm 4.0.0 run (the SPM 26 Octave image, study 141 crom, 2 subjects, dataset df = N-1); why this shape
    (paths under /home/neuro/bidspm/src, our overrides in bidspm_overrides/src):
    - Subject: X [1] plus the Run node's contrasts copied verbatim (Run ConditionList and Weights).
      specifySubLvlContrasts.m (override) takes the averageAtSubjectLevel branch only for a numeric X == 1 and builds
      each contrast from its ConditionList via getRegressorIdx, so it gets the run contrast's own name and vector. A
      list of contrast names as X goes to crossRunContrast ("Cannot parse run/contrast", no contrast at all).
    - No Subject DummyContrasts: specifyDummyContrasts.m then adds one contrast per Run HRF variable named after the
      SPM condition (``item`` for ``valid_item.item``) besides the run contrasts, and removeDuplicates in
      specifyContrasts.m matches names as regexes (``rating`` hits ``..._ai_rating_...``), so same-name contrasts stay and
      the dataset level reads ``con_0007.niicon_0009.nii``. An Edge Filter on run->subject to suppress them crashes
      getDummyContrastFromParentNode.m:38 (empty filtered list).
    - Dataset: the subject->dataset Edge Filter.contrast is what getContrastsListForFactorialDesign.m uses for the
      one-sample t tests; DummyContrasts.Contrasts is still needed because reports/boilerplate.m calls
      getDummyContrastsList(bm, 'dataset'), which without it filters the Run HRF variables and fails the same way.
    """
    names = [c["Name"] for c in contrasts]
    # bidsResults (the SPM Results export) reads this per node; without it it only logs a warning and writes nothing
    # nidm/png off: the image has no Java (SPM's NIDM export crashes the run) and cannot draw png headless; csv tables are written
    software = {"bidspm": {"Results": [{"name": list(names), "nidm": False, "png": False}]}}
    nodes = [
        {"Level": "Subject", "Name": "subject_level", "GroupBy": ["subject", "contrast"],
         "Model": {"Type": "glm", "X": [1], "Software": copy.deepcopy(software)}, "Contrasts": copy.deepcopy(contrasts)},
        {"Level": "Dataset", "Name": "dataset", "GroupBy": ["contrast"],
         "Model": {"Type": "glm", "X": [1], "Software": copy.deepcopy(software)},
         "DummyContrasts": {"Test": "t", "Contrasts": names}},
    ]
    edges = [{"Source": source, "Destination": "subject_level"},
             {"Source": "subject_level", "Destination": "dataset", "Filter": {"contrast": list(names)}}]
    return nodes, edges


def _nuisance(value, regressors=()):
    if isinstance(value, str):
        if value not in NUISANCE_PRESETS:
            raise WizardError(f"unknown nuisance preset {value!r}; choose one of {', '.join(NUISANCE_PRESETS)} or a list of columns")
        return list(NUISANCE_PRESETS[value])
    if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
        raise WizardError("nuisance must be a preset name or a list of confound column names")
    out = []
    for name in (v.strip() for v in value):
        if not name:
            raise WizardError("nuisance has an empty confound column name")
        if name in ("0", "1"):
            raise WizardError(f"nuisance entry {name!r} is a constant, not a confound column (the model already has its intercept)")
        if name.startswith("trial_type.") or name in regressors:
            raise WizardError(f"nuisance entry {name!r} is a regressor of the model, not a confound column")
        if name not in out:
            out.append(name)
    return out


def _unknown_confounds(nuisance, scan):
    """Warnings for custom nuisance names (globs allowed, as in the readiness check) missing from the scanned confound columns."""
    known = scan.get("confound_columns") or []
    if not known:
        return []
    return [f"nuisance column {n!r} is not among the confound columns of the dataset (found {len(known)}); the readiness check will flag it"
            for n in nuisance if not fnmatch.filter(known, n)]


def _modulator_terms(pmods):
    """(regressor, modulator name, order, "<regressor>:<modulator>^<order>") per term, as bidspm names the parametric columns."""
    return [(pm["Conditions"][0], pm["Name"], k, f"{pm['Conditions'][0]}:{pm['Name']}^{k}")
            for pm in pmods for k in range(1, pm.get("PolynomialExpansion", 1) + 1)]


def _contrast_row(row, columns):
    """One user contrast {Name, ConditionList, Weights} as a t contrast; every message starts with 'contrast '."""
    if not isinstance(row, dict):
        raise WizardError("contrast row has the wrong type")
    name, conds, weights = row.get("Name"), row.get("ConditionList"), row.get("Weights")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise WizardError(f"contrast name {name!r}: use letters, digits and underscores only")
    if not isinstance(conds, list) or not conds or not all(isinstance(c, str) for c in conds):
        raise WizardError(f"contrast {name!r} needs a list of conditions")
    if not isinstance(weights, list) or len(weights) != len(conds):
        raise WizardError(f"contrast {name!r} needs one weight per condition")
    if not all(type(w) in (int, float) and math.isfinite(w) for w in weights):
        raise WizardError(f"contrast {name!r} has a weight that is not a number")
    if not any(weights):
        raise WizardError(f"contrast {name!r}: every weight is 0")
    unknown = [c for c in conds if c not in columns]
    if unknown:
        raise WizardError(f"contrast {name!r} uses {', '.join(unknown)}, which is not a regressor of the model")
    if len(set(conds)) != len(conds):
        raise WizardError(f"contrast {name!r} uses a condition twice")
    return _t_contrast(name, conds, weights)


def _run_contrasts(columns, regressors, pmods, spec):
    out = []
    _expect(spec, dict, "contrasts")
    if spec.get("auto", True):
        out += [_t_contrast(_contrast_name(r), [r], [1]) for r in regressors]
        for ref, pm, k, term in _modulator_terms(pmods):  # no trailing _<digit>: bidspm warns it may break results
            out.append(_t_contrast(f"{_contrast_name(ref)}_{pm}_{POLY_SUFFIX[k]}", [term], [1]))
    out += [_contrast_row(row, columns) for row in _expect(spec.get("rows", []), list, "contrasts.rows")]
    if not out:
        raise WizardError("the model has no contrasts; keep the automatic contrasts or add a contrast")
    names = [c["Name"] for c in out]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise WizardError(f"duplicate contrast names: {', '.join(dupes)}")
    return out



def _modulator(m, regressors, numeric, pmods):
    """One {regressor, column, polynomial} as a ParametricModulations entry, named <column>_mod[<n>]."""
    _expect(m, dict, "modulator")
    ref, column = _expect(m.get("regressor"), str, "modulator regressor"), _expect(m.get("column"), str, "modulator column")
    poly = 1 if m.get("polynomial") is None else m["polynomial"]  # 0 must be rejected, not defaulted
    if ref not in regressors:
        raise WizardError(f"regressor {ref!r} of the parametric modulator is not ticked")
    if column not in numeric:
        raise WizardError(f"column {column!r} is not a numeric events column")
    if UNSAFE.search(column):
        raise WizardError(f"column {column!r}: bidspm reads the modulator by its field name, so only letters, digits and underscores work; rename the column in the events first")
    if not isinstance(poly, int) or isinstance(poly, bool) or not 1 <= poly <= 3:
        raise WizardError("polynomial order must be 1, 2 or 3")
    name, n = f"{column}_mod", 1
    while any(pm["Name"] == name for pm in pmods):
        n += 1
        name = f"{column}_mod{n}"
    pm = {"Name": name, "Conditions": [ref], "Values": [column]}
    if poly > 1:
        pm["PolynomialExpansion"] = poly
    return pm


def transformation_steps(choices):
    """The transformer instructions of the choices; each needs a text Name (bidspm looks the transformer up by it)."""
    out = _expect(choices.get("transformations", []), list, "transformations")
    for n, step in enumerate(out, 1):
        if not isinstance(step, dict) or not isinstance(step.get("Name"), str) or not step["Name"]:
            raise WizardError(f"transformation step {n} has no Name")
    return out


def _not_offered(ref, conditions):
    """Why a ref is not among the counted conditions, from the counts' warnings about its column."""
    column = re.compile(rf"(?<![\w.]){re.escape(ref.split('.', 1)[0])}(?!\w)")
    why = [w for w in conditions["warnings"] if column.search(w) or "no condition can be counted" in w]
    return WizardError(f"regressor {ref!r} is not a condition the events give after the transformations"
                       + (f": {'; '.join(why)}" if why else f" (they give {', '.join(c['ref'] for c in conditions['conditions'][:10])})"))


def build_model(choices, scan, conditions=None):
    """The model for the choices. conditions: lib.transform_preview.condition_counts of the task and the steps;
    None = the scanned trial_type values, uncounted."""
    _expect(choices, dict, "choices")
    _expect(scan, dict, "scan")
    task = choices.get("task")
    if task not in scan.get("tasks", []):
        raise WizardError(f"task {task!r} was not found in the dataset (found: {', '.join(scan.get('tasks', [])) or 'none'})")
    if conditions is None:
        conditions = {"runs": 0, "warnings": [], "conditions": [
            {"ref": f"trial_type.{v}", "zero_runs": 0, "default": True} for v in scan.get("columns", {}).get("trial_type", [])]}
    offered = {c["ref"]: c for c in conditions["conditions"]}
    if not offered:
        raise WizardError(f"the events of task-{task} give no conditions; the wizard needs a trial_type column (or a step that makes conditions)"
                          + "".join(f"; {w}" for w in conditions["warnings"]))
    name = _expect(choices.get("name") or "", str, "name")
    if len(name) > 200 or any(ord(ch) < 32 or ord(ch) == 127 for ch in name):  # a label: any text, but one printable line
        raise WizardError("name must be a single line of at most 200 characters")
    instructions = transformation_steps(choices)
    regressors = choices.get("regressors")
    if regressors is None:
        regressors = [r for r, c in offered.items() if c["default"]]
    if not isinstance(regressors, list) or not all(isinstance(r, str) for r in regressors):
        raise WizardError("regressors must be a list of conditions")
    regressors = list(dict.fromkeys(regressors))
    if not regressors:
        raise WizardError("the model has no regressors; tick at least one condition")
    for r in regressors:
        if r not in offered:
            raise _not_offered(r, conditions)
    seen = {}
    for r in regressors:
        spm_name = r.split(".", 1)[-1]
        if spm_name in seen:
            raise WizardError(f"{seen[spm_name]!r} and {r!r} would get the same name ({spm_name!r}) in SPM; untick one, "
                              f"or add a Replace step that gives the values of one of them another name")
        seen[spm_name] = r
    warnings = list(conditions["warnings"])
    warnings += [f"{r} has no trials in {offered[r]['zero_runs']} of {conditions['runs']} runs (e.g. {', '.join(offered[r]['zero_examples'])})"
                 for r in regressors if offered[r]["zero_runs"]]
    pmods = []
    numeric = set(scan.get("numeric", []))
    for m in _expect(choices.get("modulators", []), list, "modulators"):
        pmods.append(_modulator(m, regressors, numeric, pmods))
    nuisance = _nuisance(choices.get("nuisance", "none"), regressors)
    if isinstance(choices.get("nuisance"), list):
        warnings += _unknown_confounds(nuisance, scan)
    columns = list(regressors) + [term for *_, term in _modulator_terms(pmods)]
    try:
        contrasts = _run_contrasts(columns, regressors, pmods, choices.get("contrasts", {}))
    except WizardError as exc:
        exc.columns = columns  # the wizard's contrast table marks the conditions a broken row still uses
        raise
    spm = {"SerialCorrelation": "FAST"}  # lab default (as in studies/141*.json); bidspm's own default is AR(1)
    if pmods:
        spm["ParametricModulations"] = pmods
    model_name = choices.get("name") or "wizard-model"
    run = {"Level": "Run", "Name": run_node_name(model_name), "GroupBy": ["run", "subject"],
           "Model": {"Type": "glm", "X": regressors + [1] + nuisance,
                     "HRF": {"Variables": list(regressors), "Model": "spm"},
                     "Options": {"HighPassFilterCutoffHz": 0.0078, "Mask": {"desc": ["brain"], "suffix": ["mask"]}},
                     "Software": {"SPM": spm}},
           "Contrasts": contrasts}
    if instructions:
        run["Transformations"] = {"Transformer": "bidspm", "Instructions": instructions}
    names = [c["Name"] for c in contrasts]
    second, edges = second_level_nodes(contrasts, source=run["Name"])
    model = {"Name": model_name, "BIDSModelVersion": "1.0.0",
             "Description": "Generated by the model wizard.", "Input": {"task": [task]},
             "Nodes": [run, *second], "Edges": edges}
    return {"model": model, "preview": {"regressors": list(regressors), "nuisance": nuisance, "contrasts": names, "columns": columns,
                                        "transformations": instructions, "warnings": warnings}}


def func_files(bids_dir):
    """Every file in sub-*/func and sub-*/ses-*/func: a few scandir calls instead of a walk over the imaging folders."""
    root = Path(bids_dir)
    out = []
    for sub in sorted(root.glob("sub-*")):
        for func in [sub / "func", *sorted(sub.glob("ses-*/func"))]:
            try:
                out += [Path(e.path) for e in os.scandir(func) if e.is_file()]
            except OSError:
                continue
    return out


def bids_tasks(bids_dir):
    """Task names seen in the file names of the func folders (same rule as lib.core.discover_tasks, minus the slow walk)."""
    return sorted({p.name.split("_task-", 1)[1].split("_")[0].split(".")[0] for p in func_files(bids_dir) if "_task-" in p.name})


def events_files(bids_dir, task):
    """The subjects' events files of a task: sub-*_task-<t>[_*]_events.tsv (no physioevents, no ._ AppleDouble files)."""
    return sorted(p for p in func_files(bids_dir)
                  if p.name.startswith("sub-") and p.name.endswith("_events.tsv") and f"_task-{task}_" in p.name)


MAX_FILES = 300  # events files read per task by the scan and the counts


def scan_events(bids_dir, task, max_files=MAX_FILES):
    """Union of every events column and value over all subjects of a task (plus a dataset-level events file)."""
    root = Path(bids_dir)
    files = sorted(set(events_files(root, task)) | set(root.glob(f"task-{task}_events.tsv")))
    values, numeric_bad, used, warnings, all_na = {}, set(), 0, [], {}
    for path in files[:max_files]:
        try:
            cols, rows = read_tsv(path)
        except (OSError, UnicodeError, csv.Error):
            continue
        used += 1
        if QUOTE_WARNING not in warnings and (quoted(cols) or quoted(rows[0].values() if rows else [])):
            warnings.append(QUOTE_WARNING)
        warnings += [w for c in duplicates(cols) if (w := f"duplicate column {c} (e.g. {path.name})") and not any(x.startswith(f"duplicate column {c} ") for x in warnings)]
        for col in cols:  # bids-matlab reads such a column as numeric: a Filter on it crashes that subject
            if col not in ("onset", "duration", "trial_type") and rows and all((r.get(col) or "").strip() in NA for r in rows):
                all_na.setdefault(col, []).append(path.name)
        for row in rows:
            for col, val in row.items():
                if not col or col in ("onset", "duration") or val is None:
                    continue
                seen = values.setdefault(col, set())
                if val in NA:
                    continue
                try:
                    float(val)
                except ValueError:
                    numeric_bad.add(col)
                seen.add(val)
    warnings += [f"column {c} is n/a in every row of {len(f)} events file(s) (e.g. {f[0]}); a Filter on it "
                 f"crashes those subjects in bidspm: exclude them or fix the events"
                 for c, f in sorted(all_na.items()) if values.get(c)]  # columns without any value are not offered
    return {"files_truncated": len(files) > max_files, "all_na_files": {c: len(f) for c, f in sorted(all_na.items())},
            "columns": {c: sorted(v) for c, v in values.items()},
            "numeric": sorted(c for c, v in values.items() if v and c not in numeric_bad),
            "files": used, "warnings": warnings}

"""Thin routes for the model wizard; the model is built in lib/model_wizard.py, conditions counted in lib/transform_preview.py."""
import json
import os
import tempfile
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request

from lib.model_wizard import NUISANCE_PRESETS, bids_tasks, build_model, scan_events, transformation_steps
from lib.preflight import run_preflight_from_config
from lib.safe_paths import UnsafePath, safe_target
from lib.transform_preview import condition_counts
from webapp.web_discovery_model_api import _discover_confound_info


SCAN_TTL = 60
_SCANS = {}  # (bids_dir, fmriprep_dir, requested task) -> (monotonic time, scan)
_COUNTS = {}  # (bids_dir, task, steps as JSON) -> (monotonic time, condition_counts)
_SCANS_LOCK = threading.Lock()


def _put(store, keys, now, value):
    with _SCANS_LOCK:
        for k in keys:
            store[k] = (now, value)
        while len(store) > 8:
            del store[next(iter(store))]


def _cached_scan(bids_dir, fmriprep_dir, task, refresh=False):
    """The scan of a dataset folder, shared by the scan route (refresh=True: always rescans) and the builds.

    ponytail: events edited within SCAN_TTL (60 s) are not seen by builds; the scan route (page load, task change) refreshes
    the entry. An in-process dict capped at 8 entries; add per-file mtimes if edits-while-open ever matter."""
    key = (bids_dir, fmriprep_dir, str(task or ""))
    now = time.monotonic()
    with _SCANS_LOCK:
        hit = _SCANS.get(key)
    if hit and not refresh and now - hit[0] < SCAN_TTL:
        return hit[1]
    scan = _scan(bids_dir, fmriprep_dir, task, with_confounds=refresh)  # the builds never read confound columns
    if refresh:
        with _SCANS_LOCK:
            _COUNTS.clear()  # counts read the same events files
    _put(_SCANS, {key, (bids_dir, fmriprep_dir, scan["task"])}, now, scan)
    return scan


def _cached_counts(bids_dir, task, instructions):
    """condition_counts for a build, kept like the scans (same TTL; the scan route clears them)."""
    key = (bids_dir, task, json.dumps(instructions, sort_keys=True))
    now = time.monotonic()
    with _SCANS_LOCK:
        hit = _COUNTS.get(key)
    if hit and now - hit[0] < SCAN_TTL:
        return hit[1]
    counts = condition_counts(bids_dir, task, instructions)
    _put(_COUNTS, [key], now, counts)
    return counts


def _scan(bids_dir, fmriprep_dir, task, with_confounds=True):
    tasks = bids_tasks(bids_dir)
    task = task if task in tasks else (tasks[0] if tasks else "")
    events = scan_events(bids_dir, task) if task else {"columns": {}, "numeric": [], "files": 0, "files_truncated": False, "warnings": []}
    confounds = (_discover_confound_info(Path(fmriprep_dir), [task] if task else None)
                 if with_confounds and fmriprep_dir else {"columns": []})
    return {"tasks": tasks, "task": task, "columns": events["columns"],
            "numeric": events["numeric"], "confound_columns": confounds["columns"],
            "events_files": events["files"],
            "files_truncated": events.get("files_truncated", False), "warnings": events.get("warnings", [])}


def _preflight(model, bids_dir, fmriprep_dir, space, task):
    """Preflight of the proposed model against the real data (validator "off": the dataset is not what is being checked)."""
    fd, name = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(model, fh)
        report = run_preflight_from_config(
            {"BIDS_DIR": bids_dir, "FMRIPREP_DIR": fmriprep_dir, "SPACE": space or "", "TASKS": [task]},
            model=name, validator="off", actions=["stats"])
    finally:
        os.unlink(name)
    return report


def register_wizard_routes(app: Flask, resolve_fs_path, is_inside_bids_dir=None) -> None:
    def _body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else None

    def _dirs(data):
        return (resolve_fs_path(str(data.get("bids_dir") or "")), resolve_fs_path(str(data.get("fmriprep_dir") or "")))

    @app.route("/api/wizard/scan", methods=["POST"])
    def wizard_scan():
        data = _body()
        if data is None:
            return jsonify({"error": "expected a JSON object"}), 400
        bids_dir, fmriprep_dir = _dirs(data)
        if not os.path.isdir(bids_dir):
            return jsonify({"error": f"BIDS folder not found: {bids_dir}"}), 404
        return jsonify({**_cached_scan(bids_dir, fmriprep_dir, data.get("task"), refresh=True), "bids_dir": bids_dir, "fmriprep_dir": fmriprep_dir,  # resolved (~, relative): the readiness job needs real paths
                        "nuisance_presets": NUISANCE_PRESETS})

    @app.route("/api/transform/conditions", methods=["POST"])
    def transform_conditions():
        data = _body()
        steps = (data or {}).get("instructions")
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            return jsonify({"error": "expected a JSON object with 'instructions', a list of objects"}), 400
        bids_dir = _dirs(data)[0]
        if not os.path.isdir(bids_dir):
            return jsonify({"error": f"BIDS folder not found: {bids_dir}"}), 404
        try:
            return jsonify(condition_counts(bids_dir, data.get("task"), steps))
        except ValueError as exc:  # unknown task
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/wizard/build", methods=["POST"])
    def wizard_build():
        data = _body()
        if data is None or not isinstance(data.get("choices"), dict):
            return jsonify({"error": "expected a JSON object with 'choices'"}), 400
        choices = {k: v for k, v in data["choices"].items() if v is not None}  # JSON null means omitted
        bids_dir, fmriprep_dir = _dirs(data)
        if not os.path.isdir(bids_dir):
            return jsonify({"error": f"BIDS folder not found: {bids_dir}"}), 404
        save_path = str(data.get("save_path") or "").strip()
        if save_path:
            try:  # never into the BIDS tree (the request's own folder included), never over dataset files
                save_path = safe_target(save_path, inside=is_inside_bids_dir, protect=(bids_dir,), resolve=resolve_fs_path)
            except UnsafePath as exc:
                return jsonify({"error": str(exc)}), exc.status
            if not save_path.endswith(".json"):
                return jsonify({"error": "save_path must end with .json"}), 400
            if os.path.exists(save_path) and not data.get("overwrite"):
                return jsonify({"error": "File already exists. Set overwrite=true to replace it."}), 409
        try:
            # build_model never reads confound columns, so skip reading every confounds TSV
            scan = _cached_scan(bids_dir, fmriprep_dir, choices.get("task"))
            if isinstance(choices.get("nuisance"), list) and fmriprep_dir:  # only a custom list needs the columns (headers only)
                scan = {**scan, "confound_columns": _discover_confound_info(Path(fmriprep_dir), [scan["task"]] if scan["task"] else None)["columns"]}
            task = choices.get("task")
            counts = _cached_counts(bids_dir, task, transformation_steps(choices)) if task in scan["tasks"] else None  # else build_model names the tasks
            result = build_model(choices, scan, counts)
        except ValueError as exc:  # a WizardError, or condition_counts' unknown task (gone since the cached scan)
            return jsonify({"error": str(exc), "columns": getattr(exc, "columns", None)}), 400
        result["preview"]["warnings"] += scan.get("warnings", [])
        if scan.get("files_truncated"):
            result["preview"]["warnings"].append(f"the task has more events files than were scanned (only the first {scan['events_files']} were read); later subjects are not considered")
        if data.get("preflight", True):  # the live preview skips the slow readiness check
            try:
                result["preflight"] = _preflight(result["model"], bids_dir, fmriprep_dir, data.get("space"), choices["task"])
            except Exception as exc:  # JSON instead of an HTML 500
                return jsonify({"error": f"preflight failed: {exc}"}), 500
        if save_path:
            try:
                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                with open(save_path, "w", encoding="utf-8") as fh:
                    json.dump(result["model"], fh, indent=2)
                    fh.write("\n")
            except OSError as exc:
                return jsonify({"error": f"could not save: {exc}"}), 400
            result["saved"] = save_path
        return jsonify(result)

"""Group result folders are named after the contrast only: a second model with the same name would replace them."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from scipy.io import savemat

from lib.config import ContainerConfig
from lib.core import Pipeline, PipelineOptions
from lib.preflight import check_group_outputs, run_preflight
from tests.preflight_support import make_trees
from tests.test_core_helpers import _make_config


def _model(path, run_name="mine", contrasts=("a_gt_b",)):
    path.write_text(json.dumps({"Name": "m", "BIDSModelVersion": "1.0.0", "Input": {"task": ["x"]}, "Nodes": [
        {"Level": "Run", "Name": run_name, "GroupBy": ["run", "subject"], "Model": {"X": ["trial_type.a", 1], "Type": "glm"},
         "Contrasts": [{"Name": n, "ConditionList": ["trial_type.a"], "Weights": [1], "Test": "t"} for n in contrasts]},
        {"Level": "Dataset", "Name": "dataset", "GroupBy": ["contrast"], "Model": {"X": [1], "Type": "glm"},
         "DummyContrasts": {"Test": "t", "Contrasts": list(contrasts)}}]}))
    return path


def _group_folder(deriv, contrast, made_by_node, space="MNI", fwhm=6, task="x"):
    """A finished group result whose inputs came from the first-level folder of `made_by_node` ('' = unnamed)."""
    base = deriv / "bidspm-stats" / "derivatives" / "bidspm-groupStats"
    folder = base / f"sub-ALL_task-{task}_space-{space}_FWHM-{fwhm}_conFWHM-0_node-dataset_contrast-{contrast}"
    folder.mkdir(parents=True)
    suffix = f"_node-{made_by_node}" if made_by_node else ""
    inputs = np.array([f"/derivatives/bidspm-stats/sub-{s}/task-{task}_space-{space}_FWHM-{fwhm}{suffix}/con_0001.nii,1"
                       for s in ("01", "02")], dtype=object)
    savemat(folder / "SPM.mat", {"SPM": {"xY": {"P": inputs}}})
    return folder


def _items(tmp_path, actions=("stats", "dataset"), **model):
    bids, fmri = make_trees(tmp_path)
    report = run_preflight(bids_dir=bids, fmriprep_dir=fmri, tasks=["x"], space="MNI", validator="skip",
                           model_file=_model(tmp_path / "model.json", **model), actions=list(actions),
                           derivatives_dir=tmp_path / "deriv", fwhm=6)
    return [c for c in report["checks"] if c["id"] == "group_results"]


def test_another_models_group_results_block_the_run(tmp_path):
    _group_folder(tmp_path / "deriv", "aGtB", "theirs")
    (item,) = _items(tmp_path)
    assert item["severity"] == "error"
    assert "'a_gt_b'" in item["message"] and "theirs" in item["message"]
    assert "rename the contrast" in item["fix"].lower()


def test_a_named_node_does_not_own_results_of_an_unnamed_one(tmp_path):
    _group_folder(tmp_path / "deriv", "aGtB", "")
    (item,) = _items(tmp_path)
    assert item["severity"] == "error"


@pytest.mark.parametrize("run_name,made_by", [("mine", "mine"), ("run_level", ""), ("my model 2", "myModel2")])
def test_own_or_indistinguishable_results_only_say_they_are_replaced(tmp_path, run_name, made_by):
    _group_folder(tmp_path / "deriv", "aGtB", made_by)
    (item,) = _items(tmp_path, run_name=run_name)
    assert item["severity"] == "warn" and "'a_gt_b'" in item["message"] and "replaced" in item["message"]


def test_no_item_without_earlier_group_results_of_that_name(tmp_path):
    _group_folder(tmp_path / "deriv", "other", "theirs")
    _group_folder(tmp_path / "deriv", "aGtB", "theirs", fwhm=8)
    _group_folder(tmp_path / "deriv", "aGtB", "theirs", task="y")
    assert _items(tmp_path) == []


def test_unreadable_group_spm_only_warns(tmp_path):
    folder = _group_folder(tmp_path / "deriv", "aGtB", "theirs")
    (folder / "SPM.mat").write_bytes(b"not a mat file")
    (item,) = _items(tmp_path)
    assert item["severity"] == "warn"


def test_without_the_dataset_step_nothing_is_replaced(tmp_path):
    _group_folder(tmp_path / "deriv", "aGtB", "theirs")
    assert _items(tmp_path, actions=["smooth", "stats"]) == []


@pytest.mark.parametrize("source", ["edge filter", "first level"])
def test_group_contrast_names_without_a_dataset_list(tmp_path, source):
    _group_folder(tmp_path / "deriv", "aGtB", "theirs")
    model = json.loads(_model(tmp_path / "model.json").read_text())
    del model["Nodes"][1]["DummyContrasts"]
    if source == "edge filter":
        del model["Nodes"][0]["Contrasts"]
        model["Edges"] = [{"Source": "mine", "Destination": "dataset", "Filter": {"contrast": ["a_gt_b"]}}]
    (tmp_path / "model.json").write_text(json.dumps(model))
    (item,) = check_group_outputs(tmp_path / "model.json", tmp_path / "deriv", ["x"], "MNI", 6)
    assert item["severity"] == "error" and "'a_gt_b'" in item["message"]


def test_a_model_without_a_dataset_node_makes_no_group_folders(tmp_path):
    _group_folder(tmp_path / "deriv", "aGtB", "theirs")
    model = json.loads(_model(tmp_path / "model.json").read_text())
    del model["Nodes"][1]
    (tmp_path / "model.json").write_text(json.dumps(model))
    assert check_group_outputs(tmp_path / "model.json", tmp_path / "deriv", ["x"], "MNI", 6) == []


@pytest.mark.parametrize("made_by,runs", [("theirs", False), ("mine", True)])
def test_the_run_itself_refuses_to_replace_another_models_group_results(made_by, runs):
    """The command line has no readiness gate."""
    tmp = Path(tempfile.mkdtemp())
    errors = []
    pipeline = Pipeline(PipelineOptions(actions=["dataset"], on_error=errors.append))
    pipeline.config = _make_config(tmp)
    pipeline.container_config = ContainerConfig(container_type="docker", docker_image="x:latest")
    pipeline.model_file_path = _model(tmp / "model.json")
    _group_folder(pipeline.config.DERIVATIVES_DIR, "aGtB", made_by, space=pipeline.config.SPACE,
                  fwhm=6, task="motor")  # bidspm writes FWHM-6 for 6.0
    with patch("lib.core.build_container_command", return_value=(["docker"], None)), \
         patch("lib.core.run_command", return_value=True) as run:
        assert pipeline._run_container_dataset_action("motor") is runs
    assert run.called is runs
    assert runs or "another model" in errors[0]

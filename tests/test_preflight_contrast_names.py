"""A dataset node or edge filter that names a contrast no earlier level makes: bidspm empties the group folder of that
name and only then fails for lack of scans, so readiness blocks the run."""
import json
from pathlib import Path

import pytest

from lib.preflight import check_contrast_names, run_preflight
from tests.preflight_support import make_trees


def _model(tmp, run=None, dataset=("quad",), filters=("quad",), dataset_extra=None):
    run = run if run is not None else {"Contrasts": [{"Name": "quad", "ConditionList": ["trial_type.a"], "Weights": [1]}]}
    nodes = [{"Level": "Run", "Name": "run_level", "Model": {"Type": "glm", "X": ["trial_type.a", "trial_type.b", 1],
                                                            "HRF": {"Variables": ["trial_type.a", "trial_type.b"]}}, **run},
             {"Level": "Subject", "Name": "subject_level", "Model": {"Type": "glm", "X": [1]},
              "DummyContrasts": {"Test": "t"}},
             {"Level": "Dataset", "Name": "dataset", "Model": {"Type": "glm", "X": [1]},
              **(dataset_extra or {"DummyContrasts": {"Test": "t", "Contrasts": list(dataset)}})}]
    edges = [{"Source": "subject_level", "Destination": "dataset", "Filter": {"contrast": list(filters)}}]
    path = Path(tmp) / "model.json"
    path.write_text(json.dumps({"Name": "m", "BIDSModelVersion": "1.0.0", "Input": {"task": ["x"]},
                                "Nodes": nodes, "Edges": edges}))
    return path


def _messages(path):
    return " | ".join(c["message"] for c in check_contrast_names(path))


def test_matching_names_pass(tmp_path):
    assert check_contrast_names(_model(tmp_path)) == []


@pytest.mark.parametrize("kw, where", [
    ({"filters": ["linear"]}, "edge"),
    ({"dataset": ["linear"]}, "dataset"),
    ({"dataset_extra": {"Contrasts": [{"Name": "g", "ConditionList": ["linear"], "Weights": [1]}]}}, "dataset"),
])
def test_an_unknown_name_is_an_error_naming_it_and_where(tmp_path, kw, where):
    (item,) = check_contrast_names(_model(tmp_path, **kw))
    assert item["severity"] == "error" and item["id"] == "contrast_name"
    assert "'linear'" in item["message"] and where in item["message"].lower() and "quad" in item["fix"]


@pytest.mark.parametrize("run", [
    {"DummyContrasts": {"Test": "t", "Contrasts": ["trial_type.a", "trial_type.b"]}},
    {"DummyContrasts": {"Test": "t"}},  # no list: one contrast per modelled condition
    {"DummyContrasts": {"Test": "t", "Contrasts": ["trial_type.*"]}},
])
def test_dummy_contrasts_define_condition_names_with_or_without_prefix(tmp_path, run):
    assert _messages(_model(tmp_path, run=run, dataset=["a", "trial_type.b"], filters=["a", "b_ses-1"])) == ""


def test_dummy_contrasts_with_a_list_define_only_those(tmp_path):
    run = {"DummyContrasts": {"Test": "t", "Contrasts": ["trial_type.a"]}}
    assert "'b'" in _messages(_model(tmp_path, run=run, dataset=["b"], filters=["a"]))


@pytest.mark.parametrize("content", ["not json", "[]", '{"Nodes": "x"}', '{"Nodes": [1], "Edges": [2]}'])
def test_a_broken_model_is_left_to_the_model_validation(tmp_path, content):
    (tmp_path / "m.json").write_text(content)
    assert check_contrast_names(tmp_path / "m.json") == [] and check_contrast_names("") == []


def test_readiness_is_blocked_even_when_model_validation_is_skipped(tmp_path):
    bids, fmriprep = make_trees(tmp_path)
    report = run_preflight(bids, fmriprep, model_file=_model(tmp_path, filters=["linear"]), tasks=["x"], space="MNI",
                           validator="skip", skip_model_validation=True, actions=["dataset"])
    assert report["verdict"] == "blocked"
    assert [c["id"] for c in report["checks"]].count("contrast_name") == 1


def test_group_levels_in_a_between_group_design_are_not_contrast_names(tmp_path):
    path = _model(tmp_path, dataset_extra={"Model": {"Type": "glm", "X": [1, "group"]}, "Contrasts": [
        {"Name": "B>I", "ConditionList": ["group.B", "group.I"], "Weights": [1, -1]}]})
    assert _messages(path) == ""

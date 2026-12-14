"""bidspm names the subject folders after the first-level node, so two models with the same node name share them."""
import json

import pytest

from lib.model_wizard import build_model, run_node_name
from lib.preflight import _run_folder_node, run_preflight
from tests.preflight_support import make_trees
from tests.test_model_wizard import SCAN, choices, run_node
from webapp.web_discovery_model_api import _build_default_model


@pytest.mark.parametrize("name", ["crom_model", "run", "run_level", "Run Level", "M2", "ABC", "dataset", "subject_level",
                                  "a.b (v2)", "Modell für x"])
def test_every_model_name_gets_its_own_folder_label(name):
    node = run_node_name(name)
    assert _run_folder_node({"Nodes": [{"Level": "Run", "Name": node}]})
    assert node not in ("dataset", "subject_level")
    assert all(c.isascii() and (c.isalnum() or c == "_") for c in node)


def test_the_wizard_names_the_first_level_after_the_model():
    result = build_model(choices(name="crom model 2"), SCAN)
    assert run_node(result)["Name"] == "crom_model_2"
    assert result["model"]["Edges"][0] == {"Source": "crom_model_2", "Destination": "subject_level"}


def test_an_unnamed_wizard_model_still_gets_a_folder_label():
    assert run_node(build_model(choices(name=""), SCAN))["Name"] == "wizard_model"


def test_the_default_model_names_the_first_level_after_its_file():
    single = _build_default_model(["motor"], {}, "my_glm")
    assert single["Nodes"][0]["Name"] == "my_glm" and single["Edges"][0]["Source"] == "my_glm"
    several = _build_default_model(["motor", "rest"], {}, "my_glm")
    assert [n["Name"] for n in several["Nodes"] if n["Level"] == "Run"] == ["my_glm_motor", "my_glm_rest"]


def _write(path, node="glm", x=("trial_type.a", 1), task="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"Name": path.stem, "BIDSModelVersion": "1.0.0", "Input": {"task": [task]}, "Nodes": [
        {"Level": "Run", "Name": node, "GroupBy": ["run", "subject"], "Model": {"X": list(x), "Type": "glm"}}]}))
    return path


def _items(tmp_path, model, actions=("smooth", "stats")):
    bids, fmri = make_trees(tmp_path)
    report = run_preflight(bids_dir=bids, fmriprep_dir=fmri, tasks=["x"], space="MNI", validator="skip", model_file=model,
                           actions=list(actions), derivatives_dir=tmp_path / "deriv", fwhm=6)
    return [c for c in report["checks"] if c["id"] == "shared_folders"]


@pytest.mark.parametrize("node", ["glm", "run_level"])
def test_a_second_model_with_the_same_node_name_is_reported(tmp_path, node):
    models = tmp_path / "deriv" / "models"
    mine = _write(models / "a.json", node)
    _write(models / "b.json", node, x=("trial_type.b", 1))
    (item,) = _items(tmp_path, mine)
    assert item["severity"] == "warn" and "b.json" in item["message"] and "Force" in item["message"]


def test_models_that_cannot_clash_are_not_reported(tmp_path):
    models = tmp_path / "deriv" / "models"
    mine = _write(models / "a.json")
    _write(models / "copy.json")  # same first level: same results
    _write(models / "other_name.json", "glm2", x=("trial_type.b", 1))
    _write(models / "other_task.json", x=("trial_type.b", 1), task="y")
    (models / "settings.json").write_text("{}")
    (models / "broken.json").write_text("{")
    (models / "list.json").write_text("[1]")
    assert _items(tmp_path, mine) == []


def test_only_a_model_from_the_models_folder_is_compared(tmp_path):
    mine = _write(tmp_path / "elsewhere" / "a.json")
    _write(tmp_path / "elsewhere" / "b.json", x=("trial_type.b", 1))
    assert _items(tmp_path, mine) == []


def test_without_stats_nothing_is_written_to_the_subject_folders(tmp_path):
    models = tmp_path / "deriv" / "models"
    mine = _write(models / "a.json")
    _write(models / "b.json", x=("trial_type.b", 1))
    assert _items(tmp_path, mine, actions=["smooth"]) == []

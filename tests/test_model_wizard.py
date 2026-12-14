# tests/test_model_wizard.py
import pytest

from lib.model_wizard import NUISANCE_PRESETS, WizardError, build_model, second_level_nodes

SCAN = {
    "tasks": ["x"],
    "columns": {"trial_type": ["a", "b", "item"], "response_validity": ["valid", "invalid"],
                "rt": ["0.5", "0.7"], "ai_rating": ["1", "2"]},
    "numeric": ["rt", "ai_rating"],
    "confound_columns": ["trans_x", "trans_y", "trans_z", "rot_x", "rot_y", "rot_z", "framewise_displacement"],
}


def choices(**over):
    base = {"task": "x", "name": "m", "nuisance": "none", "contrasts": {"auto": True, "rows": []}}
    base.update(over)
    return base


def run_node(result):
    return next(n for n in result["model"]["Nodes"] if n["Level"] == "Run")


def test_base_model_has_run_subject_dataset_nodes():
    model = build_model(choices(), SCAN)["model"]
    assert [n["Level"] for n in model["Nodes"]] == ["Run", "Subject", "Dataset"]
    assert model["Input"] == {"task": ["x"]} and model["Name"] == "m"


def test_run_node_models_every_condition_plus_intercept():
    node = run_node(build_model(choices(), SCAN))
    assert node["Model"]["X"] == ["trial_type.a", "trial_type.b", "trial_type.item", 1]
    assert node["Model"]["HRF"]["Variables"] == ["trial_type.a", "trial_type.b", "trial_type.item"]
    assert node["Name"] == "m" and node["Model"]["Software"]["SPM"]["SerialCorrelation"] == "FAST"
    assert "Transformations" not in node


def test_unticked_conditions_are_left_out():
    node = run_node(build_model(choices(regressors=["trial_type.a", "trial_type.item"]), SCAN))
    assert node["Model"]["X"] == ["trial_type.a", "trial_type.item", 1]


def test_auto_contrasts_one_per_regressor_and_second_level_mirrors_them():
    result = build_model(choices(), SCAN)
    names = result["preview"]["contrasts"]
    assert names == ["a", "b", "item"]
    run = run_node(result)
    assert run["Contrasts"][0] == {"Name": "a", "ConditionList": ["trial_type.a"], "Weights": [1], "Test": "t"}
    subject, dataset = result["model"]["Nodes"][1:]
    assert subject["Contrasts"] == run["Contrasts"] and dataset["DummyContrasts"]["Contrasts"] == names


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
    {"Name": "x", "ConditionList": [["trial_type.a"]], "Weights": [1]},
    {"Name": "x", "ConditionList": [5], "Weights": [1]},
    {"Name": 5, "ConditionList": ["trial_type.a"], "Weights": [1]},
    "x",
])
def test_invalid_contrast_row_is_rejected(row):
    with pytest.raises(WizardError, match="^contrast "):
        build_model(choices(contrasts={"auto": False, "rows": [row]}), SCAN)


def test_duplicate_contrast_names_are_rejected():
    row = {"Name": "a", "ConditionList": ["trial_type.a", "trial_type.b"], "Weights": [1, -1]}  # clashes with auto "a"
    with pytest.raises(WizardError):
        build_model(choices(contrasts={"auto": True, "rows": [row]}), SCAN)


def test_preview_columns_are_regressors_then_modulator_terms():
    pmod = {"regressor": "trial_type.a", "column": "rt", "polynomial": 2}
    result = build_model(choices(modulators=[pmod]), SCAN)
    assert result["preview"]["columns"] == ["trial_type.a", "trial_type.b", "trial_type.item",
                                            "trial_type.a:rt_mod^1", "trial_type.a:rt_mod^2"]
    row = {"Name": "lin_gt_quad", "ConditionList": ["trial_type.a:rt_mod^1", "trial_type.a:rt_mod^2"], "Weights": [1, -1]}
    run = run_node(build_model(choices(modulators=[pmod], contrasts={"auto": False, "rows": [row]}), SCAN))
    assert run["Contrasts"] == [{**row, "Test": "t"}]


def test_a_contrast_error_carries_the_design_columns():
    row = {"Name": "x", "ConditionList": ["trial_type.b"], "Weights": [1]}
    with pytest.raises(WizardError) as e:
        build_model(choices(regressors=["trial_type.a", "trial_type.item"], contrasts={"auto": False, "rows": [row]}), SCAN)
    assert e.value.columns == ["trial_type.a", "trial_type.item"]


def test_nuisance_presets_and_custom_list():
    assert "framewise_displacement" in NUISANCE_PRESETS["motion6_fd"] and len(NUISANCE_PRESETS["motion24"]) == 24
    x = run_node(build_model(choices(nuisance="motion6"), SCAN))["Model"]["X"]
    assert x[-6:] == NUISANCE_PRESETS["motion6"] and 1 in x
    x = run_node(build_model(choices(nuisance=["trans_x", "csf"]), SCAN))["Model"]["X"]
    assert x[-2:] == ["trans_x", "csf"]


@pytest.mark.parametrize("bad", [
    {"task": "nope"}, {"nuisance": "everything"}, {"regressors": []}, {"regressors": ["trial_type.typo"]},
])
def test_invalid_choices_raise_wizard_error(bad):
    with pytest.raises(WizardError):
        build_model(choices(**bad), SCAN)


def test_missing_trial_type_column_raises():
    with pytest.raises(WizardError):
        build_model(choices(), {**SCAN, "columns": {"rt": ["1"]}})


RUN_CONTRASTS = [{"Name": "a", "ConditionList": ["trial_type.a"], "Weights": [1], "Test": "t"},
                 {"Name": "a_gt_b", "ConditionList": ["trial_type.a", "trial_type.b"], "Weights": [1, -1], "Test": "t"}]


RESULTS_ALL = {"bidspm": {"Results": [{"name": ["a", "a_gt_b"], "nidm": False, "png": False}]}}  # bidsResults reads Model.Software.bidspm.Results per node


def test_subject_and_dataset_nodes_ask_for_results_of_every_contrast():
    # without it the "SPM Results export" logs 'Specify node names and levels in "opt.results"' and writes nothing
    model = build_model(choices(), SCAN)["model"]
    run, subject, dataset = model["Nodes"]
    names = [c["Name"] for c in run["Contrasts"]]
    assert "bidspm" not in run["Model"]["Software"]
    for node in (subject, dataset):
        assert node["Model"]["Software"] == {"bidspm": {"Results": [{"name": names, "nidm": False, "png": False}]}}


def test_second_level_structure_is_the_one_verified_in_bidspm():
    # Golden: this exact structure ran to a dataset-level SPM.mat per contrast in bidspm 4.0.0 (track W report, attempt C).
    nodes, edges = second_level_nodes(RUN_CONTRASTS)
    assert nodes == [
        {"Level": "Subject", "Name": "subject_level", "GroupBy": ["subject", "contrast"],
         "Model": {"Type": "glm", "X": [1], "Software": RESULTS_ALL}, "Contrasts": RUN_CONTRASTS},
        {"Level": "Dataset", "Name": "dataset", "GroupBy": ["contrast"],
         "Model": {"Type": "glm", "X": [1], "Software": RESULTS_ALL},
         "DummyContrasts": {"Test": "t", "Contrasts": ["a", "a_gt_b"]}},
    ]
    assert edges == [{"Source": "run_level", "Destination": "subject_level"},
                     {"Source": "subject_level", "Destination": "dataset", "Filter": {"contrast": ["a", "a_gt_b"]}}]
    assert "DummyContrasts" not in nodes[0]  # Subject DummyContrasts add condition-named duplicates in bidspm
    assert nodes[0]["Contrasts"] is not RUN_CONTRASTS  # a copy, not shared with the Run node


def test_build_model_emits_the_verified_second_level_and_edges():
    model = build_model(choices(), SCAN)["model"]
    run, subject, dataset = model["Nodes"]
    assert "DummyContrasts" not in run and "DummyContrasts" not in subject
    assert subject["Contrasts"] == run["Contrasts"]
    assert model["Edges"] == second_level_nodes(run["Contrasts"], source=run["Name"])[1]


@pytest.mark.parametrize("bad", [
    {"contrasts": []}, {"contrasts": {"rows": {}}}, {"contrasts": {"auto": False, "rows": ["x"]}},
    {"transformations": {}}, {"transformations": ["x"]}, {"regressors": "trial_type.a"}, {"regressors": [1]},
    {"modulators": {}}, {"modulators": ["x"]}, {"name": 5}, {"task": ["x"]},
])
def test_malformed_choice_shapes_raise_wizard_error(bad):
    with pytest.raises(WizardError):
        build_model(choices(**bad), SCAN)


@pytest.mark.parametrize("args", [("nope", SCAN), (choices(), "nope")])
def test_non_dict_choices_or_scan_raise_wizard_error(args):
    with pytest.raises(WizardError):
        build_model(*args)


def _scan_with(values):
    return {**SCAN, "columns": {"trial_type": values}}


def test_auto_contrast_names_are_sanitized():
    result = build_model(choices(), _scan_with(["a-b"]))
    (contrast,) = run_node(result)["Contrasts"]
    assert contrast["Name"] == "a_b" and contrast["ConditionList"] == ["trial_type.a-b"]


@pytest.mark.parametrize("values", [["a-b", "a_b"], [""]])
def test_auto_contrast_names_colliding_or_empty_are_rejected(values):
    with pytest.raises(WizardError):
        build_model(choices(), _scan_with(values))


def test_dataset_node_is_named_dataset():
    # bidspm looks the Dataset node up by exact name; preflight warns otherwise
    assert second_level_nodes(RUN_CONTRASTS)[0][1]["Name"] == "dataset"



def test_auto_false_without_rows_is_rejected():
    with pytest.raises(WizardError, match="no contrasts"):
        build_model(choices(contrasts={"auto": False, "rows": []}), SCAN)



# ---- transformer steps and ticked regressors ------------------------------------------------------
FILTER = {"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==a", "Output": ["fast"]}


def cond(ref, runs=2, zero=0, total=None, default=True):
    total = runs - zero if total is None else total
    return {"ref": ref, "total": total, "min": 0 if zero else 1, "max": 1, "zero_runs": zero,
            "zero_examples": [f"sub-0{i}_task-x_events.tsv" for i in range(1, zero + 1)], "default": default}


def counted(*conds, runs=2, warnings=()):
    return {"runs": runs, "conditions": list(conds), "warnings": list(warnings)}


def test_steps_go_to_the_run_node_and_x_is_the_ticked_refs_in_order():
    conditions = counted(cond("trial_type.a", default=False), cond("trial_type.b"), cond("fast.a"))
    result = build_model(choices(transformations=[FILTER], regressors=["fast.a", "trial_type.b"], nuisance="motion6"),
                         SCAN, conditions)
    node = run_node(result)
    assert node["Transformations"] == {"Transformer": "bidspm", "Instructions": [FILTER]}
    assert node["Model"]["X"] == ["fast.a", "trial_type.b", 1, *NUISANCE_PRESETS["motion6"]]
    assert node["Model"]["HRF"]["Variables"] == ["fast.a", "trial_type.b"]
    assert result["preview"]["transformations"] == [FILTER]


def test_without_regressors_the_default_ticks_are_used():
    conditions = counted(cond("trial_type.a", default=False), cond("trial_type.b"), cond("fast.a"))
    x = run_node(build_model(choices(transformations=[FILTER]), SCAN, conditions))["Model"]["X"]
    assert x == ["trial_type.b", "fast.a", 1]


def test_no_steps_means_no_transformations_key():
    assert "Transformations" not in run_node(build_model(choices(transformations=[]), SCAN, counted(cond("trial_type.a"))))


@pytest.mark.parametrize("step", [{"Input": ["trial_type"]}, {"Name": 5}, {"Name": ""}, "Filter"])
def test_a_step_without_a_string_name_is_rejected(step):
    with pytest.raises(WizardError, match="Name"):
        build_model(choices(transformations=[step]), SCAN, counted(cond("trial_type.a")))


def test_an_unknown_regressor_is_rejected_naming_it():
    with pytest.raises(WizardError, match="trial_type.zzz"):
        build_model(choices(regressors=["trial_type.zzz"]), SCAN, counted(cond("trial_type.a")))


@pytest.mark.parametrize("ref, warning", [
    ("trial_type.1", "numeric values in trial_type are not offered"),
    ("trial_type.a*", "values of trial_type with * or ? (a*) are not offered: bidspm reads them as name patterns, "
                      "so their trials cannot be counted"),
    ("split_out.a", "split_out: Split is not reproduced here; its conditions are not counted (2 files, e.g. x.tsv)"),
])
def test_a_ref_that_is_not_offered_says_why(ref, warning):
    other = "values of other with * or ? (b*) are not offered: bidspm reads them as name patterns, so their trials cannot be counted"
    with pytest.raises(WizardError) as e:
        build_model(choices(regressors=[ref]), SCAN, counted(cond("trial_type.b"), warnings=[warning, other]))
    assert ref in str(e.value) and warning in str(e.value) and other not in str(e.value)


def test_two_regressors_with_the_same_spm_name_point_to_replace():
    conditions = counted(cond("trial_type.a"), cond("fast.a"))
    with pytest.raises(WizardError, match="Replace"):
        build_model(choices(transformations=[FILTER], regressors=["trial_type.a", "fast.a"]), SCAN, conditions)


def test_a_regressor_missing_in_some_runs_is_a_warning_with_the_number_of_runs():
    result = build_model(choices(), SCAN, counted(cond("trial_type.a", runs=3, zero=2), cond("trial_type.b", runs=3), runs=3))
    warnings = [w for w in result["preview"]["warnings"] if "trial_type.a" in w]
    assert len(warnings) == 1 and "2 of 3 runs" in warnings[0]
    assert not [w for w in result["preview"]["warnings"] if "trial_type.b" in w]


def test_a_regressor_without_any_trial_is_warned_about_and_still_builds():
    result = build_model(choices(), SCAN, counted(cond("trial_type.a", zero=2, total=0), cond("trial_type.b")))
    assert any("trial_type.a" in w and "2 of 2 runs" in w for w in result["preview"]["warnings"])
    assert "trial_type.a" in run_node(result)["Model"]["X"]


def test_the_counts_warnings_reach_the_preview():
    result = build_model(choices(), SCAN, counted(cond("trial_type.a"), warnings=["numeric values in rt are not offered"]))
    assert "numeric values in rt are not offered" in result["preview"]["warnings"]


def test_no_conditions_at_all_names_trial_type():
    with pytest.raises(WizardError, match="trial_type"):
        build_model(choices(), SCAN, counted())


# ---- parametric modulators ----------------------------------------------------------------------
def pmod(**over):
    return {"regressor": "trial_type.item", "column": "ai_rating", **over}


def test_parametric_modulator_matches_the_141_format_and_adds_contrasts():
    conditions = counted(cond("trial_type.a"), cond("valid_item.item"))
    result = build_model(choices(regressors=["trial_type.a", "valid_item.item"],
                                 modulators=[pmod(regressor="valid_item.item", polynomial=2)]), SCAN, conditions)
    node = run_node(result)
    assert node["Model"]["Software"]["SPM"]["ParametricModulations"] == [
        {"Name": "ai_rating_mod", "Conditions": ["valid_item.item"], "Values": ["ai_rating"], "PolynomialExpansion": 2}]
    by_name = {c["Name"]: c for c in node["Contrasts"]}
    assert by_name["valid_item_item_ai_rating_mod_lin"]["ConditionList"] == ["valid_item.item:ai_rating_mod^1"]
    assert by_name["valid_item_item_ai_rating_mod_quad"]["ConditionList"] == ["valid_item.item:ai_rating_mod^2"]


def test_pmod_contrast_names_do_not_end_in_a_digit():
    # bidspm (BidsModel.validateConditionNames) warns that names ending in _<digit> may break results
    result = build_model(choices(modulators=[pmod(polynomial=3), pmod(polynomial=1)]), SCAN)
    names = result["preview"]["contrasts"]
    assert "item_ai_rating_mod_cub" in names and "item_ai_rating_mod2_lin" in names
    assert not [n for n in names if n[-1].isdigit()] and len(set(names)) == len(names)


def test_polynomial_one_omits_the_expansion_key():
    node = run_node(build_model(choices(modulators=[pmod()]), SCAN))
    assert "PolynomialExpansion" not in node["Model"]["Software"]["SPM"]["ParametricModulations"][0]


SCAN_HYPHEN_COLUMN = {**SCAN, "columns": {**SCAN["columns"], "ai-rating": ["1", "2"]},
                      "numeric": ["rt", "ai_rating", "ai-rating"]}


@pytest.mark.parametrize("bad", [
    pmod(regressor="trial_type.nope"),          # not a regressor
    pmod(column="response_validity"),           # not numeric
    pmod(polynomial=0), pmod(polynomial=4),     # out of range 1..3
    pmod(polynomial=True), pmod(polynomial="2"), pmod(polynomial=1.5),
    pmod(regressor=None), pmod(regressor=["trial_type.item"]),
    pmod(column=None), pmod(column=3), pmod(column=["rt"]),
])
def test_invalid_pmod_raises(bad):
    with pytest.raises(WizardError):
        build_model(choices(modulators=[bad]), SCAN)


def test_a_modulator_on_an_unticked_regressor_is_rejected():
    with pytest.raises(WizardError, match="not ticked"):
        build_model(choices(regressors=["trial_type.a"], modulators=[pmod()]), SCAN)


def test_pmod_column_with_non_word_characters_is_rejected():
    with pytest.raises(WizardError, match="rename"):
        build_model(choices(modulators=[pmod(column="ai-rating")]), SCAN_HYPHEN_COLUMN)


def test_two_pmods_on_the_same_column_get_unique_names():
    modulators = [pmod(), pmod(regressor="trial_type.a")]
    names = [m["Name"] for m in run_node(build_model(choices(modulators=modulators), SCAN))["Model"]["Software"]["SPM"]["ParametricModulations"]]
    assert len(set(names)) == 2


def test_pmod_on_a_split_regressor_and_row_contrast():
    conditions = counted(cond("valid_item.valid_item"), cond("invalid_item.invalid_item"))
    row = {"Name": "valid_gt_invalid", "ConditionList": ["valid_item.valid_item", "invalid_item.invalid_item"], "Weights": [1, -1]}
    node = run_node(build_model(choices(modulators=[pmod(regressor="valid_item.valid_item", column="rt")],
                                        contrasts={"auto": True, "rows": [row]}), SCAN, conditions))
    assert node["Model"]["Software"]["SPM"]["ParametricModulations"][0]["Conditions"] == ["valid_item.valid_item"]
    assert node["Contrasts"][-1]["ConditionList"] == ["valid_item.valid_item", "invalid_item.invalid_item"]
    assert "valid_item.valid_item:rt_mod^1" in [c["ConditionList"][0] for c in node["Contrasts"]]

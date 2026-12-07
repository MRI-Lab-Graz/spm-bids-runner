"""lib/transform_preview.py against output recorded from bidspm's own transformers (tests/fixtures/transform_parity)."""
import json
from pathlib import Path

import pytest

from lib.transform_preview import apply_steps, condition_counts, read_columns

FIX = Path(__file__).parent / "fixtures" / "transform_parity"
CASES = json.loads((FIX / "cases.json").read_text())
EXPECTED = json.loads((FIX / "expected.json").read_text())


ALL = {"onset", "duration", "trial_type", "accuracy", "response_time"}
# The exact columns each case must call unknown (every other case: none, or bidspm fails and nothing is shown).
PINNED = {
    "unknown_word_boundary": {"tt_b"}, "unknown_posix_class": {"tt_p"}, "unknown_posix_negated": {"tt_p"},
    "unknown_posix_inner": {"tt_p"}, "unknown_ignorecase_nonascii": {"tt_i"}, "unknown_named_group": {"tt_g"},
    "unknown_label_then_filter": {"trial_type_label", "rt_l"},
    "unknown_threshold_then_missing_column": {"rt_t", "tt_m"},
    "unknown_merge_without_columns": ALL,
    "error_bad_regex": {"trial_type"},  # Python rejects it; PCRE might not, so we cannot say bidspm stops
}


def test_pins_name_real_cases():
    assert set(PINNED) <= set(CASES) and all(n in PINNED for n in CASES if n.startswith("unknown_"))


@pytest.mark.parametrize("name", sorted(CASES))
def test_matches_bidspm(name):
    columns = read_columns(FIX / "events.tsv")
    before = json.dumps(columns)
    out, unknown, warnings = apply_steps(columns, CASES[name])
    assert json.dumps(columns) == before  # input untouched
    expected = EXPECTED[name]
    if "error" in expected and name not in PINNED:  # bidspm fails: we must say so, never show a result
        assert warnings and unknown and out == {}, (warnings, unknown, out)
        return
    assert set(unknown) == PINNED.get(name, set()), (unknown, warnings)
    if "error" in expected:
        assert warnings
        return
    assert set(out) == set(expected) - set(unknown), sorted(out)
    for col, values in expected.items():
        if col in unknown:
            continue
        assert len(out[col]) == len(values), col
        for got, want in zip(out[col], values):
            if isinstance(want, (int, float)) and not isinstance(want, bool):
                assert type(got) is float and got == pytest.approx(want), (col, got, want)
            else:
                assert type(got) is type(want) and got == want, (col, got, want)


def test_recorded_chain_keeps_one_trial():
    assert EXPECTED["chain"]["trial_type"] == ["congruent"] + [None] * 8


def test_all_na_column_queried_with_text_warns_once():
    cols = {"onset": [1.0, 2.0], "duration": [1.0, 1.0], "trial_type": ["a", "b"], "accuracy": [None, None]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["trial_type"], "Query": "accuracy==correct"}])
    assert len(warnings) == 1 and warnings[0].startswith("step 1 (Filter)")
    assert "trial_type" in unknown and "trial_type" not in out


def test_query_on_filtered_column_is_unknown():
    cols = {"onset": [1.0, 2.0], "duration": [1.0, 1.0], "trial_type": ["a", "b"]}
    steps = [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==a"},
             {"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==b", "Output": ["tt_b"]}]
    out, unknown, warnings = apply_steps(cols, steps)
    assert any(w.startswith("step 2 (Filter)") and "already filtered" in w for w in warnings)
    assert "tt_b" in unknown and "trial_type" in unknown and out == {}  # bidspm stops: nothing can be counted


def test_unsupported_step_spreads_unknown():
    cols = {"onset": [1.0], "duration": [1.0], "rt": [0.3], "trial_type": ["a"]}
    steps = [{"Name": "Threshold", "Input": ["rt"], "Output": ["rt_t"], "Threshold": 0.2},
             {"Name": "Concatenate", "Input": ["trial_type", "rt_t"], "Output": ["both"]}]
    out, unknown, warnings = apply_steps(cols, steps)
    assert {"rt_t", "both"} <= set(unknown) and "both" not in out and "rt_t" not in out
    assert out["rt"] == [0.3]


def test_bad_regex_is_a_warning():
    cols = {"onset": [1.0], "duration": [1.0], "trial_type": ["a"]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==("}])
    assert warnings and "trial_type" in unknown


def test_query_number_we_cannot_parse_is_unknown():
    cols = {"onset": [1.0], "duration": [1.0], "rt": [0.3]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["rt"], "Query": "rt>1-0.8"}])
    assert warnings and "rt" in unknown


def test_factor_of_unknown_column_names_its_outputs_unknown():
    cols = {"onset": [1.0], "duration": [1.0], "x": [1.0]}
    steps = [{"Name": "Scale", "Input": ["x"]}, {"Name": "Factor", "Input": ["x"]}]
    _, unknown, _ = apply_steps(cols, steps)
    assert "x" in unknown and "x_*" in unknown


def test_replace_onset_attribute_is_unknown():
    cols = {"onset": [1.0], "duration": [1.0], "trial_type": ["a"]}
    step = {"Name": "Replace", "Input": ["trial_type"], "Attribute": "onset", "Replace": [{"key": "a", "value": 2}]}
    out, unknown, _ = apply_steps(cols, [step])
    assert {"onset", "duration"} <= set(unknown)


def test_read_columns_like_bids_matlab(tmp_path):
    p = tmp_path / "e.tsv"
    p.write_text("onset\tduration\tRT (s)\tlabel\tn\n1\t1\t n/a\t a b \tNaN\n2\t1\t1,5\tc\t1\n")
    cols = read_columns(p)
    assert cols == {"onset": [1.0, 2.0], "duration": [1.0, 1.0], "RT__s_": [None, 15.0],
                    "label": ["a b ", "c"], "n": ["NaN", "1"]}


def test_read_columns_refuses_what_bids_matlab_cannot_read(tmp_path):
    p = tmp_path / "e.tsv"
    p.write_text("onset\tduration\ttrial_type\n1\t1\ta#b\n")
    with pytest.raises(ValueError):
        read_columns(p)


def test_read_columns_numbers_with_blanks_and_header_names(tmp_path):
    # recorded with bids.util.tsvread in the image (probes r_trailing_space_num, r_ws_only, r_header, t3)
    p = tmp_path / "e.tsv"
    p.write_text("onset\tduration\tcode\tn\tm\tend\tReaktion_ü\tü\t1st\n"
                 "1\t1\t1 \t 4\tn/a \t4\t1\t1\t2\n2\t1\t2\t3 \t1\t4\t2\t2\t2\n", encoding="utf-8")
    cols = read_columns(p)
    assert cols["code"] == [1.0, 2.0] and cols["n"] == [4.0, 3.0]
    assert cols["m"] == ["n/a ", "1"]  # n/a must be exact; the column stays text, values as read
    assert list(cols)[5:] == ["xEnd", "Reaktion_ü", "ü", "x1st"]


@pytest.mark.parametrize("query", ["rt<INF", "rt<iNf", "rt==1 2", "rt==-", "rt==nan"])
def test_query_numbers_bidspm_fails_on(query):
    cols = {"onset": [1.0], "duration": [1.0], "rt": [0.3]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["rt"], "Query": query}])
    assert out == {} and "bidspm stops" in warnings[0]


@pytest.mark.parametrize("query", ["t==\\<go\\>", "t==[[:lower:]]+", "t==[[a]", "t==[a--b]", "t==[[=g=]]o", "t==[[.g.]]o", "t==[^x[=g=]]+", "t==[x[.g.]]o"])
def test_regex_outside_the_shared_dialect_is_unknown(query):
    cols = {"onset": [1.0], "duration": [1.0], "t": ["go"]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["t"], "Query": query, "Output": ["x"]}])
    assert "x" in unknown and out["t"] == ["go"] and warnings


def test_after_an_unreproduced_step_a_missing_column_is_unknown_not_absent():
    cols = {"onset": [1.0], "duration": [1.0], "t": ["go"], "rt": [0.3]}
    steps = [{"Name": "Threshold", "Input": ["rt"], "Output": ["rt_t"]},
             {"Name": "Filter", "Input": ["t"], "Query": "nobody==1", "Output": ["x"]},
             {"Name": "Concatenate", "Input": ["t", "nobody"], "Output": ["c"]}]
    out, unknown, _ = apply_steps(cols, steps)
    assert {"rt_t", "x", "c"} <= set(unknown) and out["t"] == ["go"]


def test_constant_naming_no_column_stops():
    cols = {"onset": [1.0], "duration": [1.0], "t": ["go"]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Constant", "Value": 1}])
    assert out == {} and "bidspm stops" in warnings[0]


def test_read_columns_blanks_and_bytes_like_octave(tmp_path):
    # rr8 probe: a no-break space is not trimmed by str2double; a° in a header becomes a__b (one _ per byte)
    p = tmp_path / "e.tsv"
    p.write_text("onset\tduration\tn\ta°b\n1\t1\t1 \t1\n2\t1\t2\t1\n", encoding="utf-8")
    cols = read_columns(p)
    assert cols["n"] == ["1 ", "2"] and "a__b" in cols


@pytest.mark.parametrize("step, stops", [({"Name": "Sum"}, True), ({"Name": "Power"}, True), ({"Name": "Split"}, True),
                                         ({"Name": "Scale"}, False), ({"Name": "Rename"}, False),
                                         ({"Name": "Threshold"}, False), ({"Name": "Assign"}, False)])
def test_unreproduced_steps_without_columns(step, stops):
    cols = {"onset": [1.0], "duration": [1.0], "t": ["go"]}
    out, unknown, warnings = apply_steps(cols, [step])
    assert (out == {}) == stops and ("bidspm stops" in warnings[0]) == stops


def test_query_keeps_non_ascii_blanks():
    cols = {"onset": [1.0], "duration": [1.0], "t": ["go"]}
    out, unknown, _ = apply_steps(cols, [{"Name": "Filter", "Input": ["t"], "Query": "t==go ", "Output": ["x"]}])
    assert out["x"] == [None]
    out, unknown, _ = apply_steps(cols, [{"Name": "Filter", "Input": ["t"], "Query": "t ==go", "Output": ["x"]}])
    assert "x" not in out and "x" not in unknown  # no column called "t ": bidspm does nothing


def test_full_width_digits_are_not_numbers(tmp_path):
    p = tmp_path / "e.tsv"
    p.write_text("onset\tduration\tn\n1\t1\t１\n2\t1\t2\n", encoding="utf-8")
    assert read_columns(p)["n"] == ["１", "2"]
    cols = {"onset": [1.0], "duration": [1.0], "rt": [0.3]}
    out, unknown, warnings = apply_steps(cols, [{"Name": "Filter", "Input": ["rt"], "Query": "rt>０.2"}])
    assert "rt" in unknown and warnings


RUN1 = ("onset\tduration\ttrial_type\taccuracy\tresponse_time\n1\t1\tcongruent\tcorrect\t0.25\n"
        "3\t1\tcongruent\tcorrect\t0.3\n5\t1\tcongruent\tincorrect\t0.4\n7\t1\tincongruent\tcorrect\t0.5\n")
RUN2 = ("onset\tduration\ttrial_type\taccuracy\tresponse_time\n1\t1\tcongruent\tcorrect\t0.1\n"
        "3\t1\tincongruent\tcorrect\t0.5\n")
CHAIN = [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==congruent", "Output": ["con"]},
         {"Name": "Filter", "Input": ["con"], "Query": "accuracy==correct", "Output": ["con_ok"]},
         {"Name": "Filter", "Input": ["con_ok"], "Query": "response_time>0.2", "Output": ["con_fast"]}]


def two_runs(tmp_path, *contents):
    func = tmp_path / "sub-01" / "func"
    func.mkdir(parents=True)
    names = []
    for i, text in enumerate(contents or (RUN1, RUN2), 1):
        names.append(f"sub-01_task-x_run-{i}_events.tsv")
        (func / names[-1]).write_text(text)
    return tmp_path, names


def by_ref(result):
    return {c["ref"]: c for c in result["conditions"]}


def test_condition_counts_of_a_chain(tmp_path):
    bids, names = two_runs(tmp_path)
    res = condition_counts(bids, "x", CHAIN)
    assert res["runs"] == 2
    c = by_ref(res)
    assert set(c) == {"trial_type.congruent", "trial_type.incongruent", "con.congruent", "con_ok.congruent", "con_fast.congruent"}
    assert c["con_fast.congruent"] == {"ref": "con_fast.congruent", "total": 2, "min": 0, "max": 2, "zero_runs": 1,
                                       "zero_examples": [names[1]], "default": True}
    assert not c["con.congruent"]["default"] and not c["con_ok.congruent"]["default"]
    assert not c["trial_type.congruent"]["default"] and c["trial_type.incongruent"]["default"]
    assert c["trial_type.congruent"]["total"] == 4 and c["con_ok.congruent"]["total"] == 3


def test_condition_counts_without_instructions(tmp_path):
    bids, _ = two_runs(tmp_path)
    c = by_ref(condition_counts(bids, "x", []))
    assert set(c) == {"trial_type.congruent", "trial_type.incongruent"} and all(v["default"] for v in c.values())
    assert c["trial_type.incongruent"]["min"] == 1 and c["trial_type.incongruent"]["zero_runs"] == 0


def test_step_leaving_no_trials_warns(tmp_path):
    bids, _ = two_runs(tmp_path)
    res = condition_counts(bids, "x", [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==Congruent", "Output": ["c"]}])
    assert any("leaves no trials" in w and "step 1" in w for w in res["warnings"])


def test_factor_columns_are_bare_refs(tmp_path):
    bids, _ = two_runs(tmp_path)
    c = by_ref(condition_counts(bids, "x", [{"Name": "Factor", "Input": ["accuracy"]}]))
    assert c["accuracy_correct"]["total"] == 5 and c["accuracy_correct"]["default"]
    assert not c["trial_type.congruent"]["default"]


def test_unreadable_file_and_unknown_column_warn(tmp_path):
    bids, names = two_runs(tmp_path, RUN1, RUN2, "onset\tduration\ttrial_type\n1\t1\ta#b\n")
    steps = [{"Name": "Threshold", "Input": ["response_time"], "Output": ["rt_t"]},
             {"Name": "Filter", "Input": ["trial_type"], "Query": "rt_t==1", "Output": ["t"]}]
    res = condition_counts(bids, "x", steps)
    assert res["runs"] == 2
    assert any(names[2] in w and "not counted" in w for w in res["warnings"])
    assert not any(r.startswith(("t.", "rt_t")) for r in by_ref(res))
    threshold = [w for w in res["warnings"] if w.startswith("step 1 (Threshold)")]
    assert len(threshold) == 1 and "2 files" in threshold[0]


def test_root_events_only_when_no_subject_events(tmp_path):
    (tmp_path / "sub-01" / "func").mkdir(parents=True)
    (tmp_path / "sub-01" / "func" / "sub-01_task-x_bold.nii.gz").write_text("")
    (tmp_path / "task-x_events.tsv").write_text(RUN2)
    assert condition_counts(tmp_path, "x", [])["runs"] == 1


def test_task_without_events_says_so(tmp_path):
    (tmp_path / "sub-01" / "func").mkdir(parents=True)
    (tmp_path / "sub-01" / "func" / "sub-01_task-x_bold.nii.gz").write_text("")
    res = condition_counts(tmp_path, "x", [])
    assert res["runs"] == 0 and res["conditions"] == [] and "no events files" in res["warnings"][0]


def test_factor_unknown_in_one_file_is_not_counted_in_others(tmp_path):
    run2 = RUN2.replace("response_time\n", "response_time\tflag\n").replace("\n1\t", "\n1\t").replace("0.1\n", "0.1\tok\n").replace("0.5\n", "0.5\tok\n")
    bids, _ = two_runs(tmp_path, RUN1, run2)  # flag only in run 2: the query is unknown there, a no-op in run 1
    steps = [{"Name": "Filter", "Input": ["accuracy"], "Query": "flag==[[:lower:]]+"}, {"Name": "Factor", "Input": ["accuracy"]}]
    res = condition_counts(bids, "x", steps)
    assert not any(r.startswith("accuracy_") for r in by_ref(res)), by_ref(res)


def test_only_events_files_are_runs(tmp_path):
    from lib.model_wizard import scan_events
    bids, _ = two_runs(tmp_path, RUN1)
    func = bids / "sub-01" / "func"
    (func / "sub-01_task-x_run-1_recording-c_physioevents.tsv").write_text("onset\tduration\tcol\n1\t1\tz\n")
    (func / "._sub-01_task-x_run-1_events.tsv").write_bytes(b"\x00\x05\x16\x07garbage")
    res = condition_counts(bids, "x", [])
    assert res["runs"] == 1 and res["warnings"] == []
    assert scan_events(bids, "x")["files"] == 1


def test_unreadable_files_warn_once_by_reason(tmp_path):
    bids, _ = two_runs(tmp_path, *["onset\tduration\ttrial_type\n1\t1\ta#b\n"] * 4)
    res = condition_counts(bids, "x", [])
    assert res["runs"] == 0 and len(res["warnings"]) == 1
    assert "4 files" in res["warnings"][0] and "not counted" in res["warnings"][0] and str(bids) not in res["warnings"][0]


def test_glob_and_empty_values_are_not_offered(tmp_path):
    bids, _ = two_runs(tmp_path, "onset\tduration\ttrial_type\n1\t1\ta*\n2\t1\tab\n3\t1\twhat?\n4\t1\t\n")
    res = condition_counts(bids, "x", [])
    assert [c["ref"] for c in res["conditions"]] == ["trial_type.ab"]
    assert len(res["warnings"]) == 1 and "a*" in res["warnings"][0] and "pattern" in res["warnings"][0]


def test_bidspm_failing_gives_one_warning(tmp_path):
    bids, _ = two_runs(tmp_path, RUN1)
    steps = [{"Name": "Filter", "Input": ["trial_type"], "Query": "trial_type==congruent", "Output": ["c"]},
             {"Name": "Filter", "Input": ["trial_type"], "Query": "c==congruent", "Output": ["d"]}]
    res = condition_counts(bids, "x", steps)
    assert res["conditions"] == [] and len(res["warnings"]) == 1 and "bidspm stops" in res["warnings"][0]


def test_numeric_values_warn(tmp_path):
    bids, _ = two_runs(tmp_path, "onset\tduration\ttrial_type\n1\t1\t1\n2\t1\t2\n")
    assert condition_counts(bids, "x", [])["warnings"] == ["numeric values in trial_type are not offered"]

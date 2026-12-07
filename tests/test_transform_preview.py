"""lib/transform_preview.py against output recorded from bidspm's own transformers (tests/fixtures/transform_parity)."""
import json
from pathlib import Path

import pytest

from lib.transform_preview import apply_steps, read_columns

FIX = Path(__file__).parent / "fixtures" / "transform_parity"
CASES = json.loads((FIX / "cases.json").read_text())
EXPECTED = json.loads((FIX / "expected.json").read_text())


@pytest.mark.parametrize("name", sorted(CASES))
def test_matches_bidspm(name):
    columns = read_columns(FIX / "events.tsv")
    before = json.dumps(columns)
    out, unknown, warnings = apply_steps(columns, CASES[name])
    assert json.dumps(columns) == before  # input untouched
    expected = EXPECTED[name]
    if "error" in expected:  # bidspm fails: we must say so, never show a result
        assert warnings and unknown and out == {}, (warnings, unknown, out)
        return
    assert unknown == {}, (unknown, warnings)
    assert sorted(out) == sorted(expected)
    for col, values in expected.items():
        assert len(out[col]) == len(values), col
        for got, want in zip(out[col], values):
            if isinstance(want, (int, float)) and not isinstance(want, bool):
                assert type(got) is float and got == pytest.approx(want), (col, got, want)
            else:
                assert type(got) is type(want) and got == want, (col, got, want)


def test_recorded_chain_keeps_one_trial():
    assert EXPECTED["chain"]["trial_type"] == ["congruent"] + [None] * 7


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

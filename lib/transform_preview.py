"""What bidspm's transformers make of an events file, so conditions can be counted before a run.

A Python copy of bids-matlab's Filter, Replace, Concatenate, Factor, Copy, Delete and Select (bidspm in the pipeline
image), checked against output recorded there: tests/fixtures/transform_parity. Any other step, or anything bidspm
would fail on, makes the affected columns unknown: a wrong trial count is worse than none.

Column values: str, float (a number), None (bidspm's NaN: n/a or filtered out) or bool (Factor output).
"""
import csv
import fnmatch
import math
import re
import warnings as _warnings
from itertools import product
from pathlib import Path

from lib.model_wizard import MAX_FILES, bids_tasks, events_files
from lib.tsv import duplicates, read_tsv

_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?|[+-]?inf", re.I | re.A)  # what str2double reads, minus complex
_QUERY_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?|[+-]?[Ii]nf", re.A)  # str2num: INF is an error
_ARITHMETIC = re.compile(r"(?=.*\d)[\d.eE+\-*/()]+", re.A)  # str2num evaluates it; we do not
_DIALECT = ("[:", "[=", "[.", "\\<", "\\>")  # POSIX classes/equivalents/collating (anywhere in a set), word edges: PCRE and Python disagree
_KEYWORDS = set("__FILE__ __LINE__ break case catch classdef continue do else elseif end end_try_catch "
                "end_unwind_protect endarguments endclassdef endenumeration endevents endfor endfunction endif "
                "endmethods endparfor endproperties endspmd endswitch endwhile for function global if otherwise "
                "parfor persistent return spmd switch try until unwind_protect unwind_protect_cleanup while".split())
_BLANKS = " \t\r\n\v\f"  # what Octave trims; a no-break space is kept
_OPS = (">=", "<=", "==", "~=", ">", "<")  # bids-matlab's search order: the first one found wins
_BIDSPM_STEPS = {"add", "divide", "multiply", "power", "subtract", "and", "or", "not", "assign", "concatenate",
                 "constant", "copy", "delete", "dropna", "filter", "factor", "labelidenticalrows",
                 "mergeidenticalrows", "rename", "replace", "select", "split", "mean", "product", "scale", "stddev",
                 "sum", "threshold"}  # transformers.m: any other Name is an error
_ROWS_OR_NAMES_CHANGE = {"assign", "mergeidenticalrows", "split"}  # not reproduced, and may touch every column
_FAIL_WITHOUT_COLUMNS = {"add", "subtract", "multiply", "divide", "power", "and", "or", "not", "sum", "product",
                         "constant", "split"}  # checked in the image: these error with neither Input nor Output


def condition_counts(bids_dir, task, instructions):
    """Every condition the steps leave (trial_type.* and the values of the columns steps write; a true/false Factor
    column is a bare ref) with its trials per events file, and whether the wizard ticks it by default."""
    root = Path(bids_dir)
    if task not in bids_tasks(root):  # also keeps the file names below inside the dataset
        raise ValueError(f"task not found: {task}")
    # ponytail: subject/session-level inherited events files (sub-01/sub-01_task-x_events.tsv) are not counted
    # ponytail: events with an onset at or after the run's end are counted, though bidspm drops them, so a count can
    # exceed the design matrix's trials; reading each run's length from its BOLD file would fix it
    files = events_files(root, task) or [p for p in [root / f"task-{task}_events.tsv"] if p.is_file()]
    warnings, notes, unknown, runs = [] if files else [f"no events files for task {task}"], {}, set(), []
    if len(files) > MAX_FILES:
        warnings.append(f"only the first {MAX_FILES} of {len(files)} events files are counted")
    for path in files[:MAX_FILES]:
        try:
            out, unk, ws = apply_steps(read_columns(path), instructions)
        except (OSError, UnicodeError, ValueError, csv.Error) as e:
            reason = ("not UTF-8 text" if isinstance(e, UnicodeError) else
                      getattr(e, "strerror", None) or str(e).removeprefix(f"{path}: "))
            notes.setdefault(f"{reason}; not counted", []).append(path.name)
            continue
        if not any("no condition can be counted" in w for w in ws):  # else bidspm stops: its warning says it all
            ws = ws + [f"{c}: {why}; its conditions are not counted" for c, why in unk.items()]
        for w in ws:
            notes.setdefault(w, []).append(path.name)
        unknown |= set(unk)
        runs.append((path.name, out))
    warnings += [f"{w} ({len(f)} files, e.g. {f[0]})" if len(f) > 1 else f"{w} ({f[0]})" for w, f in notes.items()]

    steps = [(n, str(s.get("Name", "")), _names(s.get("Input")), [_coerce(o) for o in _names(s.get("Output"))])
             for n, s in enumerate(instructions, 1)]
    writers, not_final = {}, set()  # written column -> the last step writing it; columns a later step turns into others
    for n, name, inputs, outputs in steps:
        not_final |= {c for c in inputs if name.lower() == "factor" or set(outputs) - {c}}
        if name.lower() in ("filter", "replace", "copy", "concatenate"):
            written = outputs or inputs
            writers.update((c, (n, name)) for c in written)
            not_final -= set(written)

    rows, numeric, globs, order = {}, set(), {}, ["trial_type", *writers]  # ref -> {file: [row]}
    for fname, out in runs:
        for col, values in out.items():
            if col in unknown or any(fnmatch.fnmatchcase(col, u) for u in unknown if u.endswith("_*")) \
                    or not (col in order or any(type(v) is bool for v in values)):
                continue
            for r, v in enumerate(values):
                if type(v) is str and ("*" in v or "?" in v):
                    globs.setdefault(col, set()).add(v)
                elif v is True or type(v) is str and v:
                    rows.setdefault(col if v is True else f"{col}.{v}", {}).setdefault(fname, []).append(r)
                elif _is_number(v):
                    numeric.add(col)
    warnings += [f"numeric values in {c} are not offered" for c in sorted(numeric)]
    warnings += [f"values of {c} with * or ? ({', '.join(sorted(v)[:3])}) are not offered: bidspm reads them as "
                 f"name patterns, so their trials cannot be counted" for c, v in globs.items()]
    for c, (n, name) in writers.items():
        if c not in unknown and c not in numeric and c not in globs and any(c in out for _, out in runs) \
                and not any(r == c or r.startswith(c + ".") for r in rows):
            warnings.append(f"step {n} ({name}) leaves no trials in {c}")

    def col(ref):
        return ref.split(".", 1)[0]
    final = {r for r in rows if col(r) != "trial_type" and col(r) not in not_final}
    taken = {(f, i) for r in final for f, rs in rows[r].items() for i in rs}
    conditions = []
    for ref in sorted(rows, key=lambda r: (order.index(col(r)) if col(r) in order else len(order), r)):
        counts = [len(rows[ref].get(f, [])) for f, _ in runs]
        zero = [f for f, _ in runs if f not in rows[ref]]
        default = (ref in final or col(ref) == "trial_type" and
                   not any((f, i) in taken for f, rs in rows[ref].items() for i in rs))
        conditions.append({"ref": ref, "total": sum(counts), "min": min(counts), "max": max(counts),
                           "zero_runs": len(zero), "zero_examples": zero[:5], "default": default})
    return {"runs": len(runs), "conditions": conditions, "warnings": warnings}


def read_columns(path):
    """Columns as bids.util.tsvread reads them: all numbers or n/a -> floats (n/a -> None), else strings."""
    names, rows = read_tsv(path)
    if duplicates(names) or any(None in r or None in r.values() for r in rows):
        raise ValueError(f"{path}: repeated column names or rows with a different number of fields")
    if any("#" in n for n in names) or any("#" in v for r in rows for v in r.values()):
        raise ValueError(f"{path}: bids-matlab cannot read a '#' in an events file")
    columns = {}
    for name in names:
        values = [r[name].lstrip(" \b") for r in rows]  # textscan drops leading blanks, keeps trailing ones
        numbers = [None if v == "n/a" else _str2double(v.strip(_BLANKS)) for v in values]  # str2double trims, strcmp not
        if all(v == "n/a" or n is not None for v, n in zip(values, numbers)):
            values = numbers
        columns[_genvarname(name)] = values
    if duplicates(list(columns)):
        raise ValueError(f"{path}: column names collide once bids-matlab makes them valid names")
    return columns


def _str2double(s):
    s = s.replace(",", "")  # str2double reads "1,5" as 15
    return float(s) if _NUMBER.fullmatch(s) else None


def _genvarname(name):
    """Octave's genvarname as checked in the image: ASCII non-word -> _, non-ASCII kept, keywords and names
    starting with a digit or _ get an x. A non-ASCII non-letter becomes one _ per UTF-8 byte."""
    name = "".join(c if c.isascii() and (c.isalnum() or c == "_") or not c.isascii() and c.isalpha()
                   else "_" * len(c.encode()) for c in name)
    if name in _KEYWORDS:
        return "x" + name[0].upper() + name[1:]
    return "x" + name if re.match(r"[0-9_]|$", name) else name


class _Unknown(Exception):
    """This step's outputs cannot be reproduced; later steps go on."""


class _Fails(Exception):
    """bidspm itself fails here: nothing after this step exists."""


def apply_steps(columns, instructions):
    """(new columns, {column: why its content is unknown}, warnings). Unknown columns are left out of the first."""
    d = _Data({k: list(v) for k, v in columns.items()})
    warnings = []
    for n, step in enumerate(instructions, 1):
        step = step if isinstance(step, dict) else {}
        name = str(step.get("Name", ""))
        label = f"step {n} ({name})"
        inputs, outputs = _names(step.get("Input")), [_coerce(o) for o in _names(step.get("Output"))]
        targets = outputs or inputs
        key = name.lower()
        try:
            handler = _HANDLERS.get(key)
            if handler is None:
                if key not in _BIDSPM_STEPS:
                    raise _Fails(f"bidspm has no transformer called {name!r}")
                if not targets and key in _FAIL_WITHOUT_COLUMNS:
                    raise _Fails(f"{name} names no Input or Output")
                d.blind = True  # it may have made columns we do not know of
                if key in _ROWS_OR_NAMES_CHANGE and (targets or key == "mergeidenticalrows"):
                    targets = list(d.cols)
                elif key == "rename":
                    targets = outputs + inputs
                elif key == "labelidenticalrows":
                    targets = [o if o != i else f"{o}_label" for i, o in zip(inputs, outputs or inputs)]
                raise _Unknown(f"{name} is not reproduced here")
            if key == "replace" and step.get("Attribute", "value") not in ("value", ["value"]):
                targets = targets + ["onset", "duration"]
            reads = inputs + (outputs if key == "replace" else [])  # Replace starts from an existing Output
            if key == "filter" and _query(step):
                reads.append(_query(step)[0])
            hidden = next((c for c in reads if c in d.unknown or (d.blind and c not in d.cols)), None)
            if hidden and key not in ("select", "delete"):
                if key == "factor":  # its output names come from the unknown values
                    targets = inputs + [f"{c}_*" for c in inputs]
                    d.blind = True
                d.mark(targets, f"made from {hidden}, whose content is unknown")
                continue
            handler(d, step, inputs, outputs)
        except _Fails as e:
            warnings.append(f"{label}: {e}; bidspm stops here, so no condition can be counted")
            d.mark(list(d.cols) + targets, f"bidspm fails at {label}")
            break
        except _Unknown as e:
            warnings.append(f"{label}: {e}; {', '.join(targets) or 'its output'} unknown")
            d.mark(targets, str(e))
        except Exception as e:  # a malformed step; bidspm would most likely fail on it too
            warnings.append(f"{label}: cannot be checked ({e}); no condition can be counted")
            d.mark(list(d.cols) + targets, f"{label} cannot be checked")
            break
    return d.cols, d.unknown, warnings


class _Data:
    def __init__(self, cols):
        self.cols, self.unknown, self.blind = cols, {}, False  # blind: columns may exist that we do not know
        self.kinds = {k: _kind(v) for k, v in cols.items()}

    def set(self, name, values, kind):
        self.cols[name], self.kinds[name] = values, kind
        self.unknown.pop(name, None)

    def drop(self, name):
        for store in (self.cols, self.kinds, self.unknown):
            store.pop(name, None)

    def mark(self, names, reason):
        for name in names:
            self.drop(name)
            self.unknown[name] = reason


def _kind(values):
    """bidspm's type: num (double), str (cellstr), cell (strings mixed with numbers or NaN), bool (logical)."""
    if values and all(type(v) is bool for v in values):
        return "bool"
    return "num" if all(v is None or _is_number(v) for v in values) else _cell_kind(values)


def _cell_kind(values):
    return "str" if all(type(v) is str for v in values) else "cell"


def _names(value):
    if value is None or value == "":
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def _coerce(name):
    return re.sub(r"[^a-zA-Z0-9_]", "", name)


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _search(pattern, text):
    """regexp(text, pattern, 'match') is non-empty: zero-length matches do not count."""
    return any(m.end() > m.start() for m in pattern.finditer(text))


def _regexify(s):
    return "^$" if not s else ("" if s.startswith("^") else "^") + s + ("" if s.endswith("$") else "$")


def _compile(pattern):
    if any(m in pattern for m in _DIALECT) or (re.search(r"\(\?[a-zA-Z]*i", pattern) and not pattern.isascii()):
        raise _Unknown(f"the regular expression {pattern!r} uses syntax Python and bidspm read differently")
    try:
        with _warnings.catch_warnings():
            _warnings.simplefilter("error", FutureWarning)  # nested sets and the like: read differently
            return re.compile(pattern, re.ASCII)  # bidspm's \w and \d are ASCII only
    except FutureWarning:
        raise _Unknown(f"the regular expression {pattern!r} uses syntax Python and bidspm read differently")
    except re.error as e:  # PCRE may still accept it
        raise _Unknown(f"cannot evaluate the regular expression {pattern!r} ({e}); bidspm may fail on it")


def _query(step):
    """(left, operator, right) as get_query splits it, or None for an empty query (bidspm then does nothing)."""
    q = step.get("Query")
    if isinstance(q, list):
        q = q[0] if q else ""
    if not q:
        return None
    if not isinstance(q, str):
        raise _Fails(f"the query {q!r} is not text")
    op = next((o for o in _OPS if o in q), None)
    if op is None:
        raise _Fails(f"no comparison ({', '.join(_OPS)}) in the query {q!r}")
    parts = q.split(op)
    return parts[0].strip(_BLANKS), op, parts[1].strip(_BLANKS)


def _rows(d, left, op, right):
    values, kind = d.cols[left], d.kinds[left]
    if kind == "str":
        if op not in ("==", "~="):
            raise _Fails(f"bidspm cannot use {op} on the text column {left}")
        pattern = _compile(_regexify(right))
        return [_search(pattern, v) != (op == "~=") for v in values]
    if kind == "num":
        if not _QUERY_NUMBER.fullmatch(right):  # bidspm runs str2num on it: text fails, arithmetic may work
            if _ARITHMETIC.fullmatch(right):
                raise _Unknown(f"{right!r} is not a plain number")
            raise _Fails(f"{left} holds numbers and bidspm cannot compare them with {right!r}")
        r = float(right)
        compare = {"==": float.__eq__, "~=": float.__ne__, ">": float.__gt__, "<": float.__lt__,
                   ">=": float.__ge__, "<=": float.__le__}[op]
        return [op == "~=" if v is None else compare(float(v), r) for v in values]
    if kind == "cell":
        raise _Fails(f"bidspm cannot filter on an already filtered column ({left} mixes text with n/a or numbers);"
                     " query an original column instead")
    raise _Fails(f"bidspm cannot filter on the true/false column {left}")


def _filter(d, step, inputs, outputs):
    query = _query(step)
    if query is None or query[0] not in d.cols:
        return  # bidspm: missing query column, nothing happens
    rows = _rows(d, *query)
    outputs = outputs or inputs
    for i, col in enumerate(inputs):
        if col not in d.cols:
            continue
        if i >= len(outputs):
            raise _Fails("fewer Output than Input names")
        if d.kinds[col] == "bool":
            raise _Fails(f"bidspm cannot filter the true/false column {col}")
        new = [v if keep else None for v, keep in zip(d.cols[col], rows)]
        d.set(outputs[i], new, "num" if d.kinds[col] == "num" else _cell_kind(new))


def _replace(d, step, inputs, outputs):
    attribute = step.get("Attribute", "value")
    if attribute not in ("value", ["value"]):
        raise _Unknown(f"Replace on the attribute {attribute!r} is not reproduced")
    rules, outputs = step.get("Replace"), outputs or inputs
    if not isinstance(rules, list) or not all(isinstance(r, dict) and {"key", "value"} <= set(r) for r in rules):
        raise _Fails('"Replace" must be a list of {"key": ..., "value": ...}')
    for i, col in enumerate(inputs):
        if col not in d.cols:
            continue
        if i >= len(outputs):
            raise _Fails("fewer Output than Input names")
        out = outputs[i]
        for rule in rules:  # re-read every rule: replacing in place chains
            src, kind, key, value = d.cols[col], d.kinds[col], rule["key"], rule["value"]
            if not isinstance(value, str) and not _is_number(value):
                raise _Unknown(f"the replacement value {value!r} is not text or a number")
            if isinstance(key, str) and kind == "str":
                pattern = _compile(_regexify(key))
                idx = [_search(pattern, v) for v in src]
            elif _is_number(key) and kind == "num":
                idx = [v is not None and v == key for v in src]
            elif isinstance(key, str) and kind == "cell":
                pattern = _compile(key)  # not anchored here
                idx = [isinstance(v, str) and _search(pattern, v) for v in src]
            elif _is_number(key) and kind in ("str", "cell"):
                idx = [_is_number(v) and v == key for v in src]
            else:
                continue
            new, out_kind = (list(d.cols[out]), d.kinds[out]) if out in d.cols else (list(src), kind)
            if out_kind != "bool":
                value = value if isinstance(value, str) else float(value)
                new = [value if hit else v for v, hit in zip(new, idx)]
                # a number column given a text value becomes a cell even when nothing matched
                out_kind = "num" if out_kind == "num" and not isinstance(value, str) else _cell_kind(new)
            d.set(out, new, out_kind)


def _concatenate(d, step, inputs, outputs):
    if any(c not in d.cols for c in inputs):
        return
    if not outputs or not inputs:
        raise _Fails("Concatenate needs Input and Output")
    if any(d.kinds[c] == "bool" for c in inputs):
        raise _Fails("bidspm cannot concatenate a true/false column")
    text = [[v if isinstance(v, str) else _num2str([v])[0] for v in d.cols[c]] for c in inputs]
    d.set(outputs[0], ["_".join(parts) for parts in zip(*text)], "str")


def _factor(d, step, inputs, outputs):
    cols, levels, values = [], [], []
    for col in inputs:
        if col not in d.cols or d.kinds[col] == "bool":
            continue
        vals = d.cols[col]
        if d.kinds[col] == "num":
            vals = [s.rstrip() for s in _num2str(vals)]
        else:
            vals = [v if isinstance(v, str) else "n/a" for v in vals]
        d.set(col, vals, "str")  # bidspm rewrites the input column in place
        cols.append(col), levels.append(sorted(set(vals))), values.append(vals)
    for combo in product(*reversed(levels)):  # bidspm varies the first column fastest; a name clash keeps the last
        combo = combo[::-1]
        field = _coerce("_".join(f"{c}_{lv}" for c, lv in zip(cols, combo)))
        hits = [all(vals[r] == lv for vals, lv in zip(values, combo)) for r in range(len(values[0]))]
        d.set(field, hits, "bool")


def _copy(d, step, inputs, outputs):
    outputs = outputs or inputs
    if len(inputs) != len(outputs):
        raise _Fails("Copy needs as many Output as Input names")
    for col, out in zip(inputs, outputs):
        if col in d.cols:
            d.set(out, list(d.cols[col]), d.kinds[col])


def _delete(d, step, inputs, outputs):
    for col in inputs:
        d.drop(col)


def _select(d, step, inputs, outputs):
    present = set(d.cols) | set(d.unknown)
    if d.blind:
        d.mark([c for c in inputs if c not in present], "may have been made by a step not reproduced here")
        present = set(d.cols) | set(d.unknown)
    keep = [c for c in inputs if c in present]
    if {"onset", "duration"} <= present:
        keep += ["onset", "duration"]
    if not keep:
        raise _Fails("Select keeps no column")
    for col in list(present):
        if col not in keep:
            d.drop(col)


def _threshold(d, step, inputs, outputs):
    """bidspm keeps values strictly above (or below) the cut-off and sets all others to 0; it drops no trial."""
    cut, above, signed, binarize = (step.get(k, v) for k, v in
                                    (("Threshold", 0), ("Above", True), ("Signed", True), ("Binarize", False)))
    if not _is_number(cut) or any(type(v) is not bool for v in (above, signed, binarize)):
        raise _Unknown("Threshold with a Threshold that is not a number or an option that is not true/false")
    outputs = outputs or inputs
    for i, col in enumerate(inputs):
        if col not in d.cols:
            continue
        if i >= len(outputs):
            raise _Fails("fewer Output than Input names")
        if d.kinds[col] == "bool":
            raise _Unknown("Threshold of a true/false column")
        if d.kinds[col] != "num":
            raise _Fails(f"bidspm cannot threshold the text column {col}")
        new = []
        for v in d.cols[col]:
            x = None if v is None else abs(v) if not signed else v  # n/a is NaN: it compares false
            keep = x is not None and (x > cut if above else x < cut)
            new.append(float(binarize) if keep and binarize else float(v) if keep else 0.0)
        d.set(outputs[i], new, "num")


_HANDLERS = {"filter": _filter, "replace": _replace, "concatenate": _concatenate, "factor": _factor,
             "copy": _copy, "delete": _delete, "select": _select, "threshold": _threshold}


def _num2str(values):
    """Octave's num2str on a column of numbers (None = NaN), one string per row, padded as Octave pads them."""
    xs = [math.nan if v is None else float(v) for v in values]
    finite = [abs(x) for x in xs if math.isfinite(x)]
    top = max(finite, default=0)
    ndgt = math.floor(math.log10(top)) if top else 0
    if ndgt > 15 or any(x != int(x) for x in xs if math.isfinite(x)):
        ndgt = min(max(ndgt + 5, 5), 16)
        fmt = f"%{ndgt + 7}.{ndgt}g"
    else:
        ndgt += 3
        if len(finite) < len(xs):
            ndgt = max(ndgt, 5)
        fmt = f"%{ndgt}.0f"
    rows = [(fmt % x).replace("nan", "NaN").replace("inf", "Inf") for x in xs]
    width = max(map(len, rows))
    rows = [r.ljust(width) for r in rows]  # char() pads, then strtrim drops columns blank in every row
    lead = min(len(r) - len(r.lstrip()) for r in rows)
    trail = min(len(r) - len(r.rstrip()) for r in rows)
    return [r[lead:width - trail] for r in rows]

"""Unit tests of skills/jreview-verify/bin/check_findings.py, run as a program the way the
skill runs it."""
import copy
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
CHECKER = os.path.join(
    ROOT, "skills", "jreview-verify", "bin", "check_findings.py"
)
FIXTURE = os.path.join(HERE, "fixtures", "findings-7.8.json")


def run(path):
    proc = subprocess.run(
        [sys.executable, CHECKER, str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return proc.returncode, proc.stdout, proc.stderr


def write(tmp_path, doc, name="findings.json"):
    path = tmp_path / name
    path.write_text(json.dumps(doc) if not isinstance(doc, str) else doc)
    return path


def base_doc():
    with open(FIXTURE) as handle:
        return json.load(handle)


def finding(**overrides):
    item = {
        "id": "F1",
        "path": "pkg/a.py",
        "line": 3,
        "severity": "medium",
        "claim": "Something is wrong.",
        "repro": None,
    }
    item.update(overrides)
    return item


def doc_with(*findings):
    return {"schema": 1, "reviewer": {"label": "jreview"}, "findings": list(findings)}


def assert_rejected(tmp_path, doc, json_path):
    code, out, _ = run(write(tmp_path, doc))
    assert code == 1, "expected exit 1, got %d with output %r" % (code, out)
    lines = out.splitlines()
    assert any(line.startswith(json_path + ": ") for line in lines), (
        "no problem line for %s in %r" % (json_path, out)
    )


# ---------------------------------------------------------------- accepted


def test_fixture_from_design_passes_unchanged():
    code, out, _ = run(FIXTURE)
    assert code == 0
    assert out.strip() == "ok: 2 findings"


def test_empty_findings_pass(tmp_path):
    code, out, _ = run(write(tmp_path, doc_with()))
    assert code == 0
    assert out.strip() == "ok: 0 findings"


def test_cmd_repro_passes(tmp_path):
    repro = {"kind": "cmd", "cmd": "python3 -c 'import sys; sys.exit(1)'", "expect_exit": 1}
    code, out, _ = run(write(tmp_path, doc_with(finding(repro=repro))))
    assert code == 0, out


def test_three_low_pass(tmp_path):
    doc = doc_with(*[finding(id="F%d" % i, severity="low") for i in range(3)])
    code, out, _ = run(write(tmp_path, doc))
    assert code == 0, out
    assert out.strip() == "ok: 3 findings"


# ---------------------------------------------------------------- top level


@pytest.mark.parametrize("value", [2, 0, True, 1.0, "1", None])
def test_schema_must_be_integer_one(tmp_path, value):
    doc = base_doc()
    doc["schema"] = value
    assert_rejected(tmp_path, doc, "$.schema")


def test_schema_missing(tmp_path):
    doc = base_doc()
    del doc["schema"]
    assert_rejected(tmp_path, doc, "$.schema")


def test_top_level_not_object(tmp_path):
    assert_rejected(tmp_path, [], "$")


def test_unknown_top_level_key(tmp_path):
    doc = base_doc()
    doc["extra"] = 1
    assert_rejected(tmp_path, doc, "$.extra")


@pytest.mark.parametrize("reviewer", [None, {}, {"label": ""}, {"label": 3}, "a"])
def test_reviewer_label_non_empty_string(tmp_path, reviewer):
    doc = base_doc()
    doc["reviewer"] = reviewer
    path = "$.reviewer" if not isinstance(reviewer, dict) else "$.reviewer.label"
    assert_rejected(tmp_path, doc, path)


def test_unknown_reviewer_key(tmp_path):
    doc = base_doc()
    doc["reviewer"]["model"] = "x"
    assert_rejected(tmp_path, doc, "$.reviewer.model")


@pytest.mark.parametrize("value", [None, {}, "F1"])
def test_findings_must_be_list(tmp_path, value):
    doc = base_doc()
    doc["findings"] = value
    assert_rejected(tmp_path, doc, "$.findings")


def test_finding_not_object(tmp_path):
    assert_rejected(tmp_path, doc_with("F1"), "$.findings[0]")


# ---------------------------------------------------------------- finding fields


@pytest.mark.parametrize("key", ["id", "path", "line", "severity", "claim", "repro"])
def test_required_finding_key(tmp_path, key):
    item = finding()
    del item[key]
    assert_rejected(tmp_path, doc_with(item), "$.findings[0].%s" % key)


@pytest.mark.parametrize("value", ["", 1, None])
def test_id_non_empty_string(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(id=value)), "$.findings[0].id")


def test_id_unique(tmp_path):
    doc = doc_with(finding(id="F1"), finding(id="F1", line=9))
    assert_rejected(tmp_path, doc, "$.findings[1].id")


@pytest.mark.parametrize(
    "value", ["", "/etc/passwd", "../outside.py", "pkg/../../x.py", "pkg/..", 7, None]
)
def test_path_relative_without_dotdot(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(path=value)), "$.findings[0].path")


@pytest.mark.parametrize("value", [0, -1, True, 1.0, 2.5, "3", None])
def test_line_integer_at_least_one(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(line=value)), "$.findings[0].line")


@pytest.mark.parametrize("value", ["critical", "High", "", None, 1])
def test_severity_value(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(severity=value)), "$.findings[0].severity")


@pytest.mark.parametrize("value", ["", "   ", None, 5])
def test_claim_non_empty(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(claim=value)), "$.findings[0].claim")


def test_unknown_finding_key(tmp_path):
    assert_rejected(tmp_path, doc_with(finding(source="find")), "$.findings[0].source")


def test_four_low_fail(tmp_path):
    doc = doc_with(*[finding(id="F%d" % i, severity="low") for i in range(4)])
    assert_rejected(tmp_path, doc, "$.findings")


# ---------------------------------------------------------------- repro


def good_test_repro():
    return copy.deepcopy(base_doc()["findings"][1]["repro"])


@pytest.mark.parametrize("value", ["cmd", 1, [], True])
def test_repro_null_or_object(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(repro=value)), "$.findings[0].repro")


@pytest.mark.parametrize("kind", [None, "shell", ""])
def test_repro_kind(tmp_path, kind):
    repro = {"kind": kind, "cmd": "true", "expect_exit": 0}
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.kind")


def test_repro_kind_missing(tmp_path):
    repro = {"cmd": "true", "expect_exit": 0}
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.kind")


@pytest.mark.parametrize("cmd", ["", "  ", None, ["true"]])
def test_cmd_non_empty_string(tmp_path, cmd):
    repro = {"kind": "cmd", "cmd": cmd, "expect_exit": 1}
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.cmd")


@pytest.mark.parametrize("value", [True, 1.0, "1", None])
def test_cmd_expect_exit_integer(tmp_path, value):
    repro = {"kind": "cmd", "cmd": "false", "expect_exit": value}
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.expect_exit"
    )


def test_cmd_expect_exit_missing(tmp_path):
    repro = {"kind": "cmd", "cmd": "false"}
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.expect_exit"
    )


def test_cmd_unknown_key(tmp_path):
    repro = {"kind": "cmd", "cmd": "false", "expect_exit": 1, "file": "a.py"}
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.file")


@pytest.mark.parametrize("key", ["file", "test", "expect", "code"])
def test_test_repro_required_key(tmp_path, key):
    repro = good_test_repro()
    del repro[key]
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.%s" % key
    )


@pytest.mark.parametrize("key", ["file", "test", "code"])
def test_test_repro_non_empty_strings(tmp_path, key):
    repro = good_test_repro()
    repro[key] = ""
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.%s" % key
    )


@pytest.mark.parametrize("value", ["/abs/test.py", "../x_test.py"])
def test_test_repro_file_relative(tmp_path, value):
    repro = good_test_repro()
    repro["file"] = value
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.file")


@pytest.mark.parametrize("value", ["pass", "Fail", None])
def test_test_repro_expect_fail(tmp_path, value):
    repro = good_test_repro()
    repro["expect"] = value
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.expect"
    )


def test_test_repro_unknown_key(tmp_path):
    repro = good_test_repro()
    repro["expect_exit"] = 1
    assert_rejected(
        tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.expect_exit"
    )


# ---------------------------------------------------------------- file level


def test_non_json_exits_1(tmp_path):
    code, out, _ = run(write(tmp_path, "{not json"))
    assert code == 1
    assert out.startswith("$: ")


def test_missing_file_exits_2(tmp_path):
    code, _, err = run(tmp_path / "missing.json")
    assert code == 2
    assert err.strip()


def test_no_argument_exits_2():
    proc = subprocess.run(
        [sys.executable, CHECKER],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert proc.returncode == 2
    assert "usage" in proc.stderr.lower()


def test_every_problem_is_reported(tmp_path):
    doc = doc_with(finding(line=0, severity="bad"))
    code, out, _ = run(write(tmp_path, doc))
    assert code == 1
    assert "$.findings[0].line: " in out
    assert "$.findings[0].severity: " in out


# ---------------------------------------------------------------- review finding L2


@pytest.mark.parametrize(
    "value",
    [".", "./.", "pkg/", "pkg\\\\", "C:/x.py", "c:x.py", "~/x.py", " /etc/passwd", "a.py ",
     "a\x00b.py", "a\nb.py", "a\tb.py"],
)
def test_path_odd_values_rejected(tmp_path, value):
    assert_rejected(tmp_path, doc_with(finding(path=value)), "$.findings[0].path")


def test_test_repro_file_odd_value_rejected(tmp_path):
    repro = good_test_repro()
    repro["file"] = "~/x_test.py"
    assert_rejected(tmp_path, doc_with(finding(repro=repro)), "$.findings[0].repro.file")


def test_duplicate_key_rejected(tmp_path):
    text = (
        '{"schema": 1, "reviewer": {"label": "x"}, "findings": [{"id": "F1", '
        '"path": "/abs.py", "path": "a.py", "line": 1, "severity": "low", '
        '"claim": "c", "repro": null}]}'
    )
    assert_rejected(tmp_path, text, "$.findings[0].path")


def test_duplicate_top_level_key_rejected(tmp_path):
    text = '{"schema": 1, "schema": 1, "reviewer": {"label": "x"}, "findings": []}'
    assert_rejected(tmp_path, text, "$.schema")


def test_deep_nesting_is_one_problem_line(tmp_path):
    code, out, err = run(write(tmp_path, "[" * 100000 + "]" * 100000))
    assert code == 1
    assert out.strip() == "$: nested too deeply"
    assert "Traceback" not in err


# ---------------------------------------------------------------- odd key names (review N10)


def test_unknown_key_lone_surrogate_is_one_line_without_traceback(tmp_path):
    text = r'{"schema": 1, "reviewer": {"label": "x"}, "findings": [], "\ud800": 1}'
    code, out, err = run(write(tmp_path, text))
    assert code == 1
    assert "Traceback" not in err
    assert out.splitlines() == ['$."\\ud800": unknown key']


def test_unknown_key_with_newline_is_one_line(tmp_path):
    text = r'{"schema": 1, "reviewer": {"label": "x"}, "findings": [], "a\nb": 1}'
    code, out, _ = run(write(tmp_path, text))
    assert code == 1
    assert out.splitlines() == ['$."a\\nb": unknown key']


def test_duplicate_key_with_control_character_is_one_line(tmp_path):
    text = r'{"schema": 1, "reviewer": {"label": "x"}, "findings": [], "a\tb": 1, "a\tb": 2}'
    code, out, _ = run(write(tmp_path, text))
    assert code == 1
    lines = out.splitlines()
    assert '$."a\\tb": duplicate key' in lines
    assert all(line.startswith("$") for line in lines)

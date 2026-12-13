"""Unit tests of skills/jreview-verify/bin/check_run.py, run as a program the way the skill
runs it."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
SCRIPT = os.path.join(ROOT, "skills", "jreview-verify", "bin", "check_run.py")
META = "base: main\nmerge base: aaa\nhead: bbb\n"
ROW = {"candidate": "C1", "source": "find", "path": "a.py", "line": 3, "claim": "x",
       "outcome": None}
DEFAULT = object()


def run(folder):
    proc = subprocess.run([sys.executable, SCRIPT, str(folder)], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, proc.stdout


def folder(tmp_path, meta=META, rules=True, report=None, candidates=DEFAULT, status=None):
    path = tmp_path / "run"
    (path / "packet").mkdir(parents=True)
    if meta is not None:
        (path / "packet" / "meta.txt").write_text(meta)
    if rules:
        (path / "packet" / "rules.md").write_text("rules\n")
    if report is not None:
        (path / "report.md").write_text(report)
    if candidates is DEFAULT:
        candidates = json.dumps([ROW])
    if candidates is not None:
        (path / "candidates.json").write_text(candidates)
    if status is not None:
        (path / "find-status.txt").write_text(status)
    return path


def snapshot(path):
    return sorted((root, tuple(sorted(files))) for root, _, files in os.walk(str(path)))


def test_ok(tmp_path):
    path = folder(tmp_path)
    before = snapshot(path)
    code, out = run(path)
    assert code == 0
    assert out.splitlines() == ["base: main", "merge base: aaa", "head: bbb", "candidates: 1",
                                "unfinished: no"]
    assert snapshot(path) == before


def test_zero_candidates(tmp_path):
    code, out = run(folder(tmp_path, candidates="[]"))
    assert code == 0 and "candidates: 0" in out.splitlines()


def test_unfinished_earlier_verify(tmp_path):
    code, out = run(folder(tmp_path, report="status: failed (not finished)\n"))
    assert code == 0 and out.splitlines()[-1] == "unfinished: yes"


def test_relative_path(tmp_path):
    folder(tmp_path)
    proc = subprocess.run([sys.executable, SCRIPT, "run"], cwd=str(tmp_path),
                          stdout=subprocess.PIPE, universal_newlines=True)
    assert proc.returncode == 0


@pytest.mark.parametrize("kwargs, wrong", [
    (dict(meta=None), "no packet/meta.txt"),
    (dict(meta="base: main\nhead: bbb\n"), "no packet/meta.txt"),
    (dict(meta="base: main\nmerge base: \nhead: bbb\n"), "no packet/meta.txt"),
    (dict(rules=False), "no packet/rules.md"),
    (dict(report="status: complete\n"), "already verified"),
    (dict(report="status: failed\n"), "already verified"),
    (dict(candidates=None), "no candidates.json"),
    (dict(candidates=None, status="find: failed: time limit\n"),
     "no candidates.json; find-status.txt: find: failed: time limit"),
    (dict(candidates="{"), "candidates.json does not parse"),
    (dict(candidates="{}"), "candidates.json is not a JSON list"),
    (dict(candidates="[1]"), "row 1 is not an object"),
    (dict(candidates=json.dumps([ROW, {"candidate": "C2", "path": "a", "line": 1}])),
     "row 2 lacks claim"),
    (dict(candidates=json.dumps([{"claim": "x"}])), "row 1 lacks candidate, path, line"),
])
def test_refused(tmp_path, kwargs, wrong):
    path = folder(tmp_path, **kwargs)
    code, out = run(path)
    assert code == 1
    assert out.startswith("run %s: " % path) and wrong in out
    assert len(out.splitlines()) == 1


def test_not_a_folder(tmp_path):
    code, out = run(tmp_path / "missing")
    assert code == 1 and out.strip().endswith(": not a folder")


@pytest.mark.parametrize("args", [[], ["a", "b"], [""]])
def test_usage(args):
    proc = subprocess.run([sys.executable, SCRIPT] + args, stdout=subprocess.PIPE,
                          universal_newlines=True)
    assert proc.returncode == 2 and proc.stdout.startswith("usage:")

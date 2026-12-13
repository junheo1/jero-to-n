"""Unit tests of skills/jreview-verify/bin/check_previous.py, run as a program the way the
skill runs it."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
SCRIPT = os.path.join(
    ROOT, "skills", "jreview-verify", "bin", "check_previous.py"
)
FINDING = {"id": "F1", "path": "pkg/a.py", "line": 3, "severity": "high",
           "claim": "Something is wrong.", "repro": None}
MISSING = "0123456789abcdef0123456789abcdef01234567"
DEFAULT = object()


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                          stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A repository with commits old -> new on main and side off old (not an ancestor of
    new); returns (repo, {name: sha})."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    shas = {}
    git(repo, "commit", "-q", "--allow-empty", "-m", "old")
    shas["old"] = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "side")
    git(repo, "commit", "-q", "--allow-empty", "-m", "side")
    shas["side"] = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "new")
    shas["new"] = git(repo, "rev-parse", "HEAD")
    return repo, shas


def meta(head, base="main"):
    return "base: %s\nmerge base: %s\nhead: %s\n" % (base, head, head)


def run(previous, current):
    proc = subprocess.run([sys.executable, SCRIPT, str(previous), str(current)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True)
    return proc.returncode, proc.stdout, proc.stderr


def folder(repo, name, meta_text, report=None, findings=None):
    """A run folder under <repo>/.jreview/; a value of None leaves that file out."""
    path = repo / ".jreview" / name
    (path / "packet").mkdir(parents=True)
    if meta_text is not None:
        (path / "packet" / "meta.txt").write_text(meta_text)
    if report is not None:
        (path / "report.md").write_text(report)
    if findings is not None:
        (path / "findings.json").write_text(
            findings if isinstance(findings, str) else json.dumps(findings))
    return path


def doc(*items):
    return {"schema": 1, "reviewer": {"label": "jreview"}, "findings": list(items)}


def pair(repo, shas, report="status: complete\nhead: x\n", findings=DEFAULT,
         prev_meta=DEFAULT, prev_head="old"):
    """(previous folder of round 1, run folder of this review at new); None leaves a file out."""
    if findings is DEFAULT:
        findings = doc(FINDING)
    if prev_meta is DEFAULT:
        prev_meta = meta(shas[prev_head])
    previous = folder(repo, "r1", prev_meta, report, findings)
    current = folder(repo, "r2", meta(shas["new"]))
    return previous, current


@pytest.mark.parametrize("report", [
    "status: complete\n",
    "status: incomplete\nhead: x\n",
    "status: complete\nround: 1\n",
    "status: complete\nRound : 1\n",
    "status: complete\n## Findings\nround: 2 appears in a claim\nprevious: in the body\n",
])
def test_accepted(repo, report):
    repo, shas = repo
    previous, current = pair(repo, shas, report=report)
    code, out, _ = run(previous, current)
    assert code == 0, out
    assert out.splitlines() == ["previous: %s" % previous,
                                "previous head: %s (ancestor)" % shas["old"],
                                "previous findings: 1"]


def test_accepted_with_no_findings(repo):
    repo, shas = repo
    previous, current = pair(repo, shas, findings=doc())
    code, out, _ = run(previous, current)
    assert code == 0 and out.splitlines()[-1] == "previous findings: 0"


def test_not_an_ancestor_is_reported_not_refused(repo):
    repo, shas = repo
    previous, current = pair(repo, shas, prev_head="side")
    code, out, _ = run(previous, current)
    assert code == 0, out
    assert out.splitlines()[1] == "previous head: %s (not an ancestor)" % shas["side"]


def test_relative_paths(repo, monkeypatch):
    repo, shas = repo
    previous, current = pair(repo, shas)
    monkeypatch.chdir(repo)
    code, out, _ = run(".jreview/r1", ".jreview/r2")
    assert code == 0, out
    assert out.splitlines()[0] == "previous: %s" % os.path.abspath(str(previous))


@pytest.mark.parametrize("kwargs, says", [
    ({"report": "status: failed\n"}, "did not finish or failed"),
    ({"report": "status: failed (not finished)\n"}, "did not finish or failed"),
    ({"report": "# a report\n"}, "did not finish or failed"),
    ({"report": None}, "no report.md"),
    ({"report": ""}, "no report.md"),
    ({"report": "status: complete\nround: 2\nprevious: /x\n"}, "at most 2 rounds"),
    ({"report": "status: incomplete\nround: 3\n"}, "at most 2 rounds"),
    ({"report": "status: complete\nround:2\n"}, "at most 2 rounds"),
    ({"report": "status: complete\nRound: 2\n"}, "at most 2 rounds"),
    ({"report": "status: complete\n- round: 2\n"}, "at most 2 rounds"),
    ({"report": "status: complete\r\nround: 2\r\n"}, "at most 2 rounds"),
    ({"report": "status: complete\nprevious: /x\n"}, "at most 2 rounds"),
    ({"report": "status: complete\nPrevious head: abc (ancestor)\n"}, "at most 2 rounds"),
    ({"findings": None}, "no findings.json"),
    ({"findings": "not json"}, "rejected by check_findings.py"),
    ({"findings": {"schema": 2, "reviewer": {"label": "j"}, "findings": []}},
     "rejected by check_findings.py"),
    ({"prev_meta": None}, "no packet/meta.txt"),
    ({"prev_meta": "base: main\n"}, "no packet/meta.txt"),
    ({"prev_meta": "base: main\nhead: not-a-sha\n"}, "no packet/meta.txt"),
    ({"prev_meta": "head: %s\n" % MISSING}, "no packet/meta.txt"),
    ({"prev_meta": "base: main\nhead: %s\nhead: %s\n" % (MISSING, MISSING)},
     "no packet/meta.txt"),
    ({"prev_meta": meta(MISSING)}, "is not a commit of this repository"),
    ({"prev_meta": "OLD-WITH-BASE develop"}, "is not this run's base"),
])
def test_refused(repo, kwargs, says):
    repo, shas = repo
    if kwargs.get("prev_meta") == "OLD-WITH-BASE develop":
        kwargs["prev_meta"] = meta(shas["old"], base="develop")
    previous, current = pair(repo, shas, **kwargs)
    code, out, _ = run(previous, current)
    assert code == 1, out
    assert len(out.splitlines()) == 1
    assert out.startswith("previous %s: " % previous) and says in out, out


def test_rechecked_json_makes_it_round_two(repo):
    repo, shas = repo
    previous, current = pair(repo, shas)
    (previous / "rechecked.json").write_text("[]")
    code, out, _ = run(previous, current)
    assert code == 1 and "at most 2 rounds" in out and "rechecked.json" in out


def test_run_folder_without_meta(repo):
    repo, shas = repo
    previous = folder(repo, "r1", meta(shas["old"]), "status: complete\n", doc(FINDING))
    current = folder(repo, "r2", None)
    code, out, _ = run(previous, current)
    assert code == 1 and "the run folder" in out


def test_not_a_folder(tmp_path):
    code, out, _ = run(tmp_path / "missing", tmp_path / "r2")
    assert code == 1 and "not a folder" in out


def test_a_file_is_not_a_folder(tmp_path):
    (tmp_path / "f").write_text("x")
    code, out, _ = run(tmp_path / "f", tmp_path / "r2")
    assert code == 1 and "not a folder" in out


def test_same_folder_as_the_run(repo):
    repo, shas = repo
    previous, _ = pair(repo, shas)
    code, out, _ = run(previous, str(previous) + "/")
    assert code == 1 and "run folder of this review itself" in out


def test_symlink_to_the_run_folder(repo):
    repo, shas = repo
    _, current = pair(repo, shas)
    link = repo / "link"
    link.symlink_to(current)
    code, out, _ = run(link, current)
    assert code == 1 and "run folder of this review itself" in out


def test_symlinked_previous_is_accepted(repo):
    repo, shas = repo
    previous, current = pair(repo, shas)
    link = repo / "link"
    link.symlink_to(previous)
    code, out, _ = run(link, current)
    assert code == 0, out


def test_usage():
    proc = subprocess.run([sys.executable, SCRIPT, "only-one"], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    assert proc.returncode == 2 and "usage:" in proc.stderr


def test_executable():
    assert os.access(SCRIPT, os.X_OK)

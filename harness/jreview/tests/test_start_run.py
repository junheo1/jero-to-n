"""Unit tests of bin/start_run.py, run as a program the way the skills run it, and a check
that the two copies (jreview-find, jreview-intent) are the same file."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
SKILLS = os.path.join(ROOT, "skills")
COPIES = [os.path.join(SKILLS, name, "bin", "start_run.py")
          for name in ("jreview-find", "jreview-intent")]
SCRIPT = COPIES[0]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                          stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()


def run(repo, *args):
    proc = subprocess.run([sys.executable, SCRIPT] + [str(a) for a in args], cwd=str(repo),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True)
    return proc.returncode, proc.stdout


def fields(stdout):
    lines = stdout.splitlines()
    run_dir = [l[len("run: "):] for l in lines if l.startswith("run: ")]
    head = [l[len("head: "):] for l in lines if l.startswith("head: ")]
    notes = [l[len("note: "):] for l in lines if l.startswith("note: ")]
    return (run_dir[0] if run_dir else None), (head[0] if head else None), notes


@pytest.fixture
def repo(tmp_path):
    """main: a.py; branch topic: a.py changed and checked out."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", "a.py")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "topic")
    (repo / "a.py").write_text("x = 2\n")
    git(repo, "commit", "-q", "-am", "change")
    return repo


def test_copies_are_the_same_file():
    texts = [open(p, "rb").read() for p in COPIES]
    assert texts[0] == texts[1]
    for p in COPIES:
        assert os.access(p, os.X_OK), p


def test_default_rules_live_in_the_script_only():
    # The SKILL.md files no longer carry the default rules; the script copies do.
    assert "Never run build, lint or tests to look for defects.\n" in open(SCRIPT).read()
    for name in ("jreview-find", "jreview-intent"):
        assert "Never run build, lint or tests" not in open(
            os.path.join(SKILLS, name, "SKILL.md")).read()


def test_new_run_folder(repo):
    code, stdout = run(repo, "find", "main")
    assert code == 0, stdout
    run_dir, head, notes = fields(stdout)
    assert head == git(repo, "rev-parse", "HEAD")
    assert notes == []
    short = git(repo, "rev-parse", "--short", "HEAD")
    assert os.path.dirname(run_dir) == git(repo, "rev-parse", "--show-toplevel") + "/.jreview"
    assert os.path.basename(run_dir).endswith("-" + short)
    assert os.path.isdir(os.path.join(run_dir, "candidates"))
    mb = git(repo, "merge-base", "main", "HEAD")
    assert open(os.path.join(run_dir, "packet", "meta.txt")).read() == \
        "base: main\nmerge base: %s\nhead: %s\n" % (mb, head)
    diff = open(os.path.join(run_dir, "packet", "diff.patch")).read()
    assert diff == git(repo, "diff", mb, head) + "\n"
    rules = open(os.path.join(run_dir, "packet", "rules.md")).read()
    assert rules.startswith("Look for behaviour and security defects")
    exclude = open(git(repo, "rev-parse", "--absolute-git-dir") + "/info/exclude").read()
    assert exclude.splitlines().count(".jreview/") == 1
    # A second run does not add the exclude line again and leaves no uncommitted note.
    code, stdout = run(repo, "find", "main")
    assert code == 0 and fields(stdout)[2] == []
    exclude = open(git(repo, "rev-parse", "--absolute-git-dir") + "/info/exclude").read()
    assert exclude.splitlines().count(".jreview/") == 1


def test_rules_from_base_branch_not_working_tree(repo):
    git(repo, "checkout", "-q", "main")
    (repo / "REVIEW.md").write_text("base rules\n")
    git(repo, "add", "REVIEW.md")
    git(repo, "commit", "-q", "-m", "rules")
    git(repo, "checkout", "-q", "topic")
    git(repo, "rebase", "-q", "main")
    (repo / "REVIEW.md").write_text("edited in the branch\n")
    git(repo, "commit", "-q", "-am", "edit rules")
    code, stdout = run(repo, "find", "main")
    assert code == 0, stdout
    run_dir = fields(stdout)[0]
    assert open(os.path.join(run_dir, "packet", "rules.md")).read() == "base rules\n"


def test_uncommitted_note(repo):
    (repo / "a.py").write_text("x = 3\n")
    code, stdout = run(repo, "intent", "main")
    assert code == 0
    short = git(repo, "rev-parse", "--short", "HEAD")
    assert fields(stdout)[2] == [
        "uncommitted changes are not reviewed (only commits up to %s)" % short]


def test_empty_diff_writes_nothing(repo):
    git(repo, "checkout", "-q", "main")
    code, stdout = run(repo, "find", "main")
    assert code == 1
    assert stdout.strip() == "nothing to review: no committed change"
    assert not (repo / ".jreview").exists()


def test_no_merge_base(repo):
    code, stdout = run(repo, "find", "no-such-branch")
    assert code == 1 and "no merge base" in stdout
    assert not (repo / ".jreview").exists()


def test_existing_run_folder(repo):
    code, stdout = run(repo, "find", "main")
    run_dir, head, _ = fields(stdout)
    (open(os.path.join(run_dir, "packet", "rules.md"), "w")).write("kept\n")
    os.remove(os.path.join(run_dir, "packet", "diff.patch"))
    (repo / "a.py").write_text("x = 4\n")
    git(repo, "commit", "-q", "-am", "later")
    code, stdout = run(repo, "intent", "other-base-ignored", run_dir)
    assert code == 0, stdout
    again, head2, notes = fields(stdout)
    assert again == run_dir and head2 == head
    assert notes == ["the run reviews %s, not the checkout" % head[:12]]
    assert open(os.path.join(run_dir, "packet", "rules.md")).read() == "kept\n"
    mb = git(repo, "merge-base", "main", head)
    assert open(os.path.join(run_dir, "packet", "diff.patch")).read() == \
        git(repo, "diff", mb, head) + "\n"


def test_run_folder_without_meta(repo, tmp_path):
    bad = tmp_path / "bad"
    (bad / "packet").mkdir(parents=True)
    (bad / "packet" / "meta.txt").write_text("base: main\nhead: abc\n")
    code, stdout = run(repo, "find", "main", bad)
    assert code == 1 and "no packet/meta.txt" in stdout
    assert sorted(os.listdir(str(bad / "packet"))) == ["meta.txt"]


def test_run_folder_empty_diff_writes_status(repo, tmp_path):
    head = git(repo, "rev-parse", "HEAD")
    folder = tmp_path / "run"
    (folder / "packet").mkdir(parents=True)
    (folder / "packet" / "meta.txt").write_text(
        "base: main\nmerge base: %s\nhead: %s\n" % (head, head))
    for stage in ("find", "intent"):
        code, stdout = run(repo, stage, "main", folder)
        assert code == 1 and stdout.strip() == "nothing to review: no committed change"
        assert (folder / ("%s-status.txt" % stage)).read_text() == \
            "%s: skipped: empty diff\n" % stage
    assert not (folder / "packet" / "diff.patch").exists()


@pytest.mark.parametrize("name, text, message", [
    ("report.md", "status: complete\n", "already verified: start a new run"),
    ("intent-status.txt", "intent: ok, 0 candidates (1 criteria)\n", "intent already checked"),
])
def test_intent_refuses_finished_folder(repo, name, text, message):
    code, stdout = run(repo, "find", "main")
    run_dir = fields(stdout)[0]
    with open(os.path.join(run_dir, name), "w") as f:
        f.write(text)
    code, stdout = run(repo, "intent", "main", run_dir)
    assert code == 1 and stdout.strip() == message
    # find does not refuse such a folder.
    code, stdout = run(repo, "find", "main", run_dir)
    assert code == 0, stdout


def test_intent_accepts_failed_intent_status(repo):
    code, stdout = run(repo, "find", "main")
    run_dir = fields(stdout)[0]
    with open(os.path.join(run_dir, "intent-status.txt"), "w") as f:
        f.write("intent: failed: time limit\n")
    code, stdout = run(repo, "intent", "main", run_dir)
    assert code == 0, stdout


@pytest.mark.parametrize("args", [[], ["find"], ["review", "main"], ["find", "main", "a", "b"]])
def test_usage(repo, args):
    code, stdout = run(repo, *args)
    assert code == 2 and stdout.startswith("usage:")


def test_outside_a_repository(tmp_path):
    code, stdout = run(tmp_path, "find", "main")
    assert code == 1 and stdout.strip() == "not inside a git repository"

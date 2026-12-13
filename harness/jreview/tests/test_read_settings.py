"""Unit tests of bin/read_settings.py, run as a program the way the skills run it, and a check
that the copies (jreview-find, jreview-intent, jreview-sources, jreview-verify) are the same
file."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # the repository
SKILLS = os.path.join(ROOT, "skills")
COPIES = [os.path.join(SKILLS, name, "bin", "read_settings.py")
          for name in ("jreview-find", "jreview-intent", "jreview-sources", "jreview-verify")]
READER = COPIES[0]


def run(path, stage="find"):
    proc = subprocess.run([sys.executable, READER, str(path), stage], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr


def settings(tmp_path, text):
    path = tmp_path / "settings.yaml"
    path.write_text(text)
    return path


def test_copies_are_the_same_file():
    texts = [open(p, "rb").read() for p in COPIES]
    assert texts[0] == texts[1] == texts[2] == texts[3]
    for p in COPIES:
        assert os.access(p, os.X_OK), p


@pytest.mark.parametrize("text, stage, want", [
    ("roles:\n  review: {model: haiku, effort: low}\n", "find", "find: model haiku, effort low"),
    ("roles:\n  review: {model: opus}\n", "verify", "verify: model opus, effort default"),
    ("format: 1\nroles:\n  review: { engine: claude, model: sonnet, effort: max }\n", "intent",
     "intent: model sonnet, effort max"),
    ("roles:\n  review:\n    model: fable\n    effort: xhigh\n", "find", "find: model fable, effort xhigh"),
    ("# comment\nroles:\n  review: {model: \"haiku\", effort: 'medium'}  # trailing\n", "find",
     "find: model haiku, effort medium"),
    # per-stage line: its keys win, the rest come from review
    ("roles:\n  review: {model: sonnet, effort: high}\n  verify: {model: opus}\n", "verify",
     "verify: model opus, effort high"),
    ("roles:\n  review: {model: sonnet, effort: high}\n  verify: {model: opus}\n", "find",
     "find: model sonnet, effort high"),
    ("roles:\n  review: {model: sonnet}\n  find: {effort: low}\n", "find", "find: model sonnet, effort low"),
    # other top-level keys and other roles (a jflow engines file) are ignored
    ("format: 1\nother:\n  x: y\nroles:\n  impl: {engine: codex, model: gpt}\n"
     "  review: {model: haiku}\n", "find", "find: model haiku, effort default"),
    # a sources: section does not change the stage line
    ("roles:\n  review: {model: haiku}\nsources: {code-review: on, codex: off}\n", "sources",
     "sources: model haiku, effort default"),
    ("sources:\n  security-review: off\n  codex: on\nroles:\n  review: {model: haiku}\n", "find",
     "find: model haiku, effort default"),
])
def test_valid(tmp_path, text, stage, want):
    rc, out, _ = run(settings(tmp_path, text), stage)
    assert (rc, out) == (0, want)


@pytest.mark.parametrize("text, stage, says", [
    ("roles:\n  review: {model: gpt-5, effort: low}\n", "find", "model gpt-5 is not one of"),
    ("roles:\n  review: {model: claude-opus-5-5}\n", "find", "model claude-opus-5-5 is not one of"),
    ("roles:\n  review: {model: haiku, effort: extreme}\n", "find", "effort extreme is not one of"),
    ("roles:\n  review: {effort: low}\n", "find", "no model"),
    ("roles:\n  review: {model: haiku, efort: low}\n", "find", "unknown key efort"),
    ("roles:\n  review: {engine: codex, model: haiku}\n", "find", "engine codex is not supported"),
    ("format: 2\nroles:\n  review: {model: haiku}\n", "find", "format 2 is not supported"),
    ("model: haiku\n", "find", "no roles: section"),
    ("roles:\n  impl: {model: haiku}\n", "verify", "no roles.review line"),
    ("roles:\n  verify: {model: haiku}\n", "find", "no roles.review line"),
    ("roles:\n  find: {model: haiku}\n", "find", "no roles.review line"),
    ("roles:\n  review: {effort: low}\n  find: {model: haiku}\n", "find", "no model in roles.review"),
    # every stage line present is checked, whatever stage is asked
    ("roles:\n  review: {model: sonnet}\n  verify: {model: gpt-5}\n", "find",
     "roles.verify: model gpt-5 is not one of"),
    ("roles:\n  review: {model: sonnet}\n  verify: {modle: opus}\n", "find",
     "roles.verify: unknown key modle"),
    ("roles:\n  review: {model: sonnet}\n  intent: {effort: extreme}\n", "verify",
     "roles.intent: effort extreme is not one of"),
    ("roles:\n  review: {model: sonnet}\n  find: {engine: codex}\n", "intent",
     "roles.find: engine codex is not supported"),
    ("roles:\n  review: {model: haiku, effort: default}\n", "find", "effort default is not one of"),
    ("roles:\n  review: {model: haiku\n", "find", "expected {key: value"),
    ("roles:\n  review: {model haiku}\n", "find", "is not key: value"),
    ("roles:\n  review: [haiku]\n", "find", "expected {key: value"),
    ("roles: {review: {model: haiku}}\n", "find", "must be followed by indented"),
    ("roles:\n\treview: {model: haiku}\n", "find", "tab character"),
    ("roles:\n  review: {model: haiku}\n  review: {model: opus}\n", "find", "role review given twice"),
    ("roles:\n  review: {model: haiku, model: opus}\n", "find", "key model given twice"),
    ("roles:\n  review:\n    model: haiku\n      effort: low\n", "find", "unexpected indentation"),
    ("roles:\n  review: {model: haiku}\n    effort: low\n", "find", "unexpected indentation"),
    ("just text\n", "find", "not key: value"),
    # the sources: section is checked whatever stage is asked
    ("roles:\n  review: {model: haiku}\nsources: {codex-review: on}\n", "find",
     "sources: unknown source codex-review (sources: code-review, security-review, codex)"),
    ("roles:\n  review: {model: haiku}\nsources:\n  codex: yes\n", "verify",
     "sources.codex: yes is not on or off"),
    ("roles:\n  review: {model: haiku}\nsources: {codex: on, codex: off}\n", "find",
     "key codex given twice"),
    ("roles:\n  review: {model: haiku}\nsources:\n  codex: on\n    code-review: on\n", "find",
     "unexpected indentation"),
    ("roles:\n  review: {model: haiku}\nsources: {codex: on}\nsources: {codex: on}\n", "find",
     "sources given twice"),
    ("", "find", "no roles: section"),
])
def test_invalid(tmp_path, text, stage, says):
    rc, out, _ = run(settings(tmp_path, text), stage)
    assert rc == 1
    assert out.startswith("settings %s: " % (tmp_path / "settings.yaml"))
    assert says in out
    assert len(out.splitlines()) == 1


def test_missing_file(tmp_path):
    rc, out, _ = run(tmp_path / "no-such.yaml")
    assert rc == 1
    assert "cannot read" in out


def test_usage():
    proc = subprocess.run([sys.executable, READER, "x.yaml", "review"], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    assert proc.returncode == 2
    assert "usage" in proc.stderr


def test_scratch_engines_file_shape(tmp_path):
    # The shape tests/make_scratch.sh writes as engines.yaml.
    path = settings(tmp_path, "format: 1\nroles:\n  review: { engine: claude, model: sonnet, effort: low }\n")
    assert run(path, "verify")[:2] == (0, "verify: model sonnet, effort low")


def call(*args):
    proc = subprocess.run([sys.executable, READER] + [str(a) for a in args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr


def run_folder(tmp_path, settings_text=None):
    run = tmp_path / "run"
    (run / "packet").mkdir(parents=True)
    if settings_text is not None:
        (run / "packet" / "settings.txt").write_text(settings_text)
    return run


@pytest.mark.parametrize("stage", ["find", "intent", "sources", "verify"])
def test_dash_means_no_settings(stage):
    assert call("-", stage)[:2] == (0, "%s: model session, effort session" % stage)


def test_record_adds_the_line(tmp_path):
    run = run_folder(tmp_path)
    rc, out, _ = call("--record", run, "-", "verify")
    assert (rc, out) == (0, "verify: model session, effort session")
    assert (run / "packet" / "settings.txt").read_text() == "verify: model session, effort session\n"
    assert not (run / "packet" / "settings.txt.tmp").exists()


def test_record_appends_after_other_stages(tmp_path):
    run = run_folder(tmp_path, "find: model haiku, effort low\n")
    path = settings(tmp_path, "roles:\n  review: {model: haiku, effort: low}\n  verify: {model: opus}\n")
    rc, out, _ = call("--record", run, path, "verify")
    assert (rc, out) == (0, "verify: model opus, effort low")
    assert (run / "packet" / "settings.txt").read_text() == (
        "find: model haiku, effort low\nverify: model opus, effort low\n")


def test_record_replaces_the_line_in_place_and_drops_repeats(tmp_path):
    run = run_folder(tmp_path, "find: model haiku, effort low\nverify: model opus, effort high\n"
                               "intent: model sonnet, effort default\nverify: model old\n")
    assert call("--record", run, "-", "verify")[0] == 0
    assert (run / "packet" / "settings.txt").read_text() == (
        "find: model haiku, effort low\nverify: model session, effort session\n"
        "intent: model sonnet, effort default\n")
    # a second call changes nothing
    assert call("--record", run, "-", "verify")[0] == 0
    assert (run / "packet" / "settings.txt").read_text().count("verify:") == 1


def test_record_without_final_newline(tmp_path):
    run = run_folder(tmp_path, "find: model session, effort session")
    assert call("--record", run, "-", "intent")[0] == 0
    assert (run / "packet" / "settings.txt").read_text() == (
        "find: model session, effort session\nintent: model session, effort session\n")


def test_record_writes_nothing_when_the_settings_are_wrong(tmp_path):
    run = run_folder(tmp_path, "find: model haiku, effort low\n")
    path = settings(tmp_path, "roles:\n  review: {model: gpt-5}\n")
    rc, out, _ = call("--record", run, path, "verify")
    assert rc == 1
    assert out.startswith("settings %s: " % path)
    assert (run / "packet" / "settings.txt").read_text() == "find: model haiku, effort low\n"


def test_record_needs_a_packet_folder(tmp_path):
    rc, out, _ = call("--record", tmp_path / "missing", "-", "verify")
    assert rc == 1
    assert out == "run folder %s: no packet/ folder" % (tmp_path / "missing")
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize("args", [
    ["--record", "-", "verify"],
    ["--record", "", "-", "verify"],
    ["-", "verify", "--record", "x"],
    ["--recorded", "x", "-", "verify"],
    ["--record", "x", "-", "review"],
    ["-"],
])
def test_record_usage(args):
    rc, _, err = call(*args)
    assert rc == 2
    assert "usage" in err


def switches(text):
    sys.path.insert(0, os.path.dirname(READER))
    try:
        import read_settings
    finally:
        sys.path.pop(0)
    return read_settings.switches(text)


@pytest.mark.parametrize("text, want", [
    ("roles:\n  review: {model: haiku}\n",
     {"code-review": True, "security-review": True, "codex": True}),
    ("roles:\n  review: {model: haiku}\nsources: {security-review: off, codex: on}\n",
     {"code-review": True, "security-review": False, "codex": True}),
    ("roles:\n  review: {model: haiku}\nsources:\n  code-review: off  # no\n  codex: off\n",
     {"code-review": False, "security-review": True, "codex": False}),
])
def test_switches(text, want):
    assert switches(text) == want

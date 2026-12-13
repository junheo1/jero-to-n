"""Changing files of a written tree, and running gremlins on its changed lines.

gremlins finds the changed lines with `git diff`, so a tree gets a throwaway git
repository of its own: one commit with the changed Go code as the base has it, then one
with the tree as written. Nothing is read from or written to the user's repository."""
import json
import os
import re
import shlex
import shutil
import signal
import subprocess

from tree import TreeError

TEST_FUNC = re.compile(r"^func\s+((?:Test|Fuzz)\w*)\s*\(", re.M)
TEST_METHOD = re.compile(r"^func\s*\(\s*(?:\w+\s+)?\*?\s*(\w+)[^)]*\)\s*(Test\w*)\s*\(", re.M)
INSTALL = "go install github.com/go-gremlins/gremlins/cmd/gremlins@v0.7.0"
# Every mutator of gremlins 0.7.0; five are on by default.
MUTATORS = ("arithmetic-base", "conditionals-boundary", "conditionals-negation",
            "increment-decrement", "invert-assignments", "invert-bitwise", "invert-bwassign",
            "invert-logical", "invert-loopctrl", "invert-negatives", "remove-self-assignments")
STATUS = {"KILLED": "killed", "LIVED": "lived", "NOT COVERED": "not-covered",
          "TIMED OUT": "timed-out", "NOT VIABLE": "not-viable", "SKIPPED": "skipped",
          "RUNNABLE": "skipped"}
KILLED = ("killed", "timed-out")        # a mutant that ran out of time counts as killed
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "jverify",
           "GIT_AUTHOR_EMAIL": "jverify@localhost", "GIT_COMMITTER_NAME": "jverify",
           "GIT_COMMITTER_EMAIL": "jverify@localhost", "GIT_TERMINAL_PROMPT": "0"}
# gremlins 0.7.0 counts every exit 1 of go test as KILLED, and go test exits 1 when the
# mutant does not build: this go in front of the real one turns that into exit 2 (NOT
# VIABLE), and adds -run when JVERIFY_RUN names the tests to run.
GO_SHIM = """#!/bin/sh
o=$(mktemp "${TMPDIR:-/tmp}/jverify-go.XXXXXX") || exit 3
if [ "$1" = test ] && [ -n "$JVERIFY_RUN" ]; then shift; set -- test -run "$JVERIFY_RUN" "$@"; fi
%s "$@" >"$o" 2>&1
c=$?
cat "$o"
if [ "$1" = test ] && [ "$c" = 1 ] && grep -qE '^FAIL[[:space:]].*\\[(build|setup) failed\\]' "$o"; then c=2; fi
rm -f "$o"
exit "$c"
"""


def clean_env():
    """os.environ without the GIT_ variables a hook sets (GIT_DIR, GIT_INDEX_FILE, ...): with
    them, git in a written tree would work on the caller's repository."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _inside(root, path):
    """Refuse a path whose folders under root are links or not folders."""
    parts = path.split("/")
    if not path or any(p in ("", ".", "..") for p in parts):
        raise TreeError(f"{path}: not a plain path")
    here = root
    for part in parts[:-1]:
        here = os.path.join(here, part)
        if os.path.islink(here) or (os.path.lexists(here) and not os.path.isdir(here)):
            raise TreeError(f"{path}: its folder leads outside the tree")
    return os.path.join(root, *parts)


def put(root, path, data):
    """Make path in the tree at root hold data (bytes), or remove it (None). Refuses links,
    folders and anything outside root."""
    target = _inside(root, path)
    if data is not None:
        os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.lexists(target):
        if os.path.islink(target) or not os.path.isfile(target):
            raise TreeError(f"{path}: not a plain file in the written tree")
        os.unlink(target)
    if data is not None:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)


def read(root, path):
    try:
        target = _inside(root, path)
    except TreeError:
        return None
    if os.path.islink(target) or not os.path.isfile(target):
        return None
    with open(target, "rb") as f:
        return f.read()


def listdir(root, folder):
    """Names in folder of the tree at root; none when it is reached through a link."""
    try:
        path = _inside(root, f"{folder}/x") if folder != "." else os.path.join(root, "x")
    except TreeError:
        return []
    path = os.path.dirname(path)
    return sorted(os.listdir(path)) if os.path.isdir(path) and not os.path.islink(path) else []


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, env={**clean_env(), **GIT_ENV}, check=True,
                   capture_output=True)


def make_repo(root, before):
    """A git repository in root whose diff from the returned commit is the change: before
    is {path: the base's bytes or None} of the changed Go code."""
    now = {path: read(root, path) for path in before}
    _git(root, "init", "-q", "--template=")
    for path, data in before.items():
        put(root, path, data)
    _git(root, "add", "-A", "--force")
    _git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", "base")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, env={**clean_env(), **GIT_ENV},
                         check=True, capture_output=True, text=True).stdout.strip()
    for path, data in now.items():
        put(root, path, data)
    _git(root, "add", "-A", "--force")
    _git(root, "commit", "-q", "--allow-empty", "--no-verify", "-m", "head")
    return sha


def available():
    return shutil.which("gremlins") is not None


def _shim(tmpdir):
    """A folder holding the go of GO_SHIM, in front of the real go."""
    folder = os.path.join(tmpdir, "go-shim")
    if not os.path.isdir(folder):
        real = shutil.which("go")
        if real is None:
            raise TreeError("go is not on PATH")
        os.mkdir(folder)
        fd = os.open(os.path.join(folder, "go"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o755)
        with os.fdopen(fd, "w") as f:
            f.write(GO_SHIM % shlex.quote(os.path.realpath(real)))
    return folder


def run(module_dir, base_sha, out, log, *, tmpdir, wall_s, every=False, prefix="", tests=None):
    """[mutant] of one gremlins run in module_dir, or None when it gives no report (it gives
    none when a test fails before any mutant runs) or runs past wall_s. tests is a go test
    -run pattern to run only those tests."""
    config = os.path.join(tmpdir, "gremlins-empty.yaml")   # neither the host's nor the repo's
    open(config, "w", encoding="utf-8").close()
    if os.path.exists(out):
        os.unlink(out)
    argv = ["gremlins", "unleash", "--diff", base_sha, "--output", out, "--config", config,
            "--coverpkg", "./...", "--integration"]
    argv += [f"--{m}=true" for m in MUTATORS] if every else []
    env = {k: v for k, v in clean_env().items() if k not in ("GOFLAGS", "GOWORK", "JVERIFY_RUN")}
    env.update(GOTOOLCHAIN="local", TMPDIR=tmpdir, PATH=_shim(tmpdir) + os.pathsep + env.get("PATH", ""),
               **GIT_ENV, **({"JVERIFY_RUN": tests} if tests else {}))
    proc = subprocess.Popen(argv, cwd=module_dir, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    try:
        text, _ = proc.communicate(timeout=wall_s)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)   # the group this command started, nothing else
        text, _ = proc.communicate()
        code = None
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"$ (cd {module_dir} && {' '.join(argv)})\n{text.decode('utf-8', 'replace')}\n[exit {code}]\n")
    if code is None or not os.path.isfile(out):
        return None
    with open(out, encoding="utf-8", errors="replace") as f:
        return parse(f.read(), prefix)


def parse(text, prefix=""):
    """[{file, line, column, type, status}] of a gremlins report, or None when the text is
    not one. Mutants outside the diff (skipped) are left out; prefix is the module folder."""
    try:
        out = []
        for entry in json.loads(text)["files"]:
            for m in entry.get("mutations") or []:
                status = STATUS.get(str(m["status"]).upper().replace("_", " "))
                if status is None:
                    return None
                if status != "skipped":
                    path = str(entry["file_name"])
                    out.append({"file": f"{prefix}/{path}" if prefix else path, "line": int(m["line"]),
                                "column": int(m["column"]), "type": str(m["type"]), "status": status})
        return out
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def key(m):
    return f"{m['file']}:{m['line']}:{m['column']} {m['type']}"


def killed(mutants):
    return {key(m) for m in mutants if m["status"] in KILLED}


def new_tests(changes, root):
    """({folder:Test: path} of the top-level tests the head's changed test files add,
    [folder:Type.Test] of the test methods they add)."""
    out, methods = {}, []
    for f in changes:
        if not f.path.endswith("_test.go") or f.status == "deleted" or f.after is None:
            continue
        folder = os.path.dirname(f.path) or "."
        old, old_methods = set(), set()
        for name in listdir(root, folder):
            text = read(root, f"{folder}/{name}" if folder != "." else name)
            if name.endswith("_test.go") and text is not None:
                old.update(TEST_FUNC.findall(text.decode("utf-8", "replace")))
                old_methods.update(TEST_METHOD.findall(text.decode("utf-8", "replace")))
        out.update({f"{folder}:{name}": f.path for name in TEST_FUNC.findall(f.after) if name not in old})
        methods += [f"{folder}:{t}.{name}" for t, name in TEST_METHOD.findall(f.after) if (t, name) not in old_methods]
    return out, sorted(set(methods))

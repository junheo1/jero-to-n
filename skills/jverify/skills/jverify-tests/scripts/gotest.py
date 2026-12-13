"""Running `go test -json` and reading what it prints.

Test ids are `<import path>:<TestName>[/subtest]`; the top-level id drops the subtests."""
import json
import os
import re
import signal
import subprocess


class GoMissing(Exception):
    pass


class Run:
    """What one `go test -json` command printed."""

    def __init__(self):
        self.results = {}          # test id -> pass | fail | skip (the last result)
        self.packages = {}         # import path -> pass | fail | skip
        self.build_failed = set()  # import paths whose tests did not build
        self.counts = {}           # top-level test id -> [runs that passed or failed, failed]
        self.events = 0
        self.output = []           # non-JSON lines and package output, for the log


def top(test_id):
    pkg, _, name = test_id.partition(":")
    return f"{pkg}:{name.split('/', 1)[0]}"


def parse(text):
    """A Run from the output of `go test -json`."""
    run, open_tests = Run(), {}
    for raw in text.splitlines():
        raw = raw.strip()
        try:
            ev = json.loads(raw) if raw.startswith("{") else None
        except json.JSONDecodeError:
            ev = None
        if not isinstance(ev, dict):
            if raw:
                run.output.append(raw)
            continue
        action = ev.get("Action")
        if action in ("build-output", "build-fail"):
            run.events += 1
            if action == "build-fail" and ev.get("ImportPath"):
                run.build_failed.add(ev["ImportPath"].split(" ")[0])
            run.output.append(ev.get("Output", "").rstrip("\n"))
            continue
        pkg = (ev.get("Package") or "").split(" ")[0]
        if not pkg:
            continue
        run.events += 1
        test = ev.get("Test")
        if action == "output":
            if test is None:
                run.output.append(ev.get("Output", "").rstrip("\n"))
            continue
        if test is not None:
            tid = f"{pkg}:{test}"
            if action == "run":
                open_tests[tid] = pkg
            elif action in ("pass", "fail", "skip"):
                run.results[tid] = action
                open_tests.pop(tid, None)
                if "/" not in test and action != "skip":     # a skip is not a run
                    c = run.counts.setdefault(tid, [0, 0])
                    c[0] += 1
                    c[1] += action == "fail"
        elif action in ("pass", "fail", "skip"):
            run.packages[pkg] = action
            if ev.get("FailedBuild"):
                run.build_failed.add(pkg)
            # A test that started and never finished died with its package.
            for tid in [t for t, p in open_tests.items() if p == pkg]:
                _died(run, tid)
                del open_tests[tid]
    for tid in open_tests:
        _died(run, tid)
    return run


def _died(run, tid):
    run.results[tid] = "fail"
    if "/" not in tid.partition(":")[2]:
        c = run.counts.setdefault(tid, [0, 0])
        c[0] += 1
        c[1] += 1


def go_test(module_dir, packages, log, *, tmpdir, count=1, run_regex=None, timeout_s=120,
            race=False, wall_s=3600):
    """Run `go test -json` in module_dir and return (Run, exit code; None when stopped at
    wall_s). `packages` are patterns such as ./internal/cache. TMPDIR is tmpdir, so what
    the tests leave there stays with this side's runs. The output is appended to log."""
    argv = ["go", "test", "-json", f"-count={count}", f"-timeout={timeout_s}s"]
    if race:
        argv.append("-race")
    if run_regex:
        argv.append(f"-run={run_regex}")
    argv += packages
    # GOTOOLCHAIN=local: never download another Go. GOFLAGS and GOWORK of the caller would
    # change what runs (-run, -tags, another workspace), so they are left out; so are the
    # GIT_ variables a git hook sets, which would point git in a test at the caller's repo.
    env = {k: v for k, v in os.environ.items() if k not in ("GOFLAGS", "GOWORK") and not k.startswith("GIT_")}
    env.update(GOTOOLCHAIN="local", TMPDIR=tmpdir)
    try:
        proc = subprocess.Popen(argv, cwd=module_dir, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, start_new_session=True)
    except FileNotFoundError as e:
        raise GoMissing("go is not on PATH") from e
    try:
        out, _ = proc.communicate(timeout=wall_s)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)   # the group this command started, nothing else
        out, _ = proc.communicate()
        code = None
    text = out.decode("utf-8", errors="replace")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"$ (cd {module_dir} && {' '.join(argv)})\n{text}\n[exit {code}]\n")
    return parse(text), code


def run_regex(names):
    """A -run pattern that matches exactly these top-level test names."""
    return "^(?:" + "|".join(re.escape(n) for n in sorted(names)) + ")$"

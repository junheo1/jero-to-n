#!/usr/bin/env python3
"""jverify-review: reproduces the findings of a jreview run on the change (layer 7).
Python 3.9 or newer.

usage: review.py [--repo DIR] [--base REF] [--head REF] [--run DIR] [--timeout SECONDS]
                 [--out DIR]

It does not review: it reads a jreview run folder (--run, or else the newest one in
<repo>/.jreview/ made for this head and merge base), and runs the repro of each finding.
A finding's repro is its `repro` in findings.json, else <run>/repros/<id>.json. Only Go
test repros run: the test file is added to the head written out of git (tree.py) and, if
it fails there, to the base too. A command repro is never run. Exit codes: 0 pass, 1 fail,
2 unknown, 3 usage or git error.

Checks:
  R-0  a finished jreview run for this head and merge base: none, not complete, or
       findings.json missing or not valid                                      -> unknown
  R-1  a finding whose repro test fails on the head and not on the base, where the
       base's package builds without it                                          -> fail
       not reproduced, no repro, a repro that does not build or is a command,
       or one that fails on the base too                                         -> person
       go test could not run a repro (time limit, no Go), or the base cannot be
       tested without it                                                         -> unknown
"""
import argparse
import json
import os
import re
import shutil
import stat
import sys
import tempfile

from gitread import Blobs, GitError, git
from gotest import GoMissing, go_test, run_regex
from tree import Tree, TreeError

SKILL = "jverify-review"
MAX_BYTES = 8 * 1024 * 1024
MAX_CODE = 256 * 1024
MAX_FINDINGS = 30
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
TEST_RE = re.compile(r"^([A-Za-z0-9_./-]+):(Test(?:[A-Z0-9_][A-Za-z0-9_]*)?)$")   # names go test runs
SEVERITIES = ("high", "medium", "low")
PERSON = {"not-reproduced": "its repro test passes on the head: the claim is not shown",
          "on-base-too": "its repro test fails on the base too: not added by this change",
          "broken": "its repro test does not build or did not run on the head",
          "no-repro": "no repro: a person checks the claim",
          "not-run": "its repro is not run",
          "error": "go test could not run its repro (time limit or no Go; see review.log)",
          "base-error": "its repro fails on the head, but the base cannot be tested to compare"}
TIMED_OUT = '"Output":"panic: test timed out'


class Invalid(Exception):
    pass


def check(cid, status, why, evidence=()):
    return {"id": cid, "status": status, "why": why, "evidence": list(evidence)}


# --- the jreview run ----------------------------------------------------------------

def read_meta(run):
    """{base, merge base, head} of <run>/packet/meta.txt, or None."""
    try:
        with open(os.path.join(run, "packet", "meta.txt"), encoding="utf-8") as f:
            pairs = [line.partition(": ") for line in f.read().splitlines()]
    except (OSError, UnicodeDecodeError):
        return None
    meta = {k: v.strip() for k, _, v in pairs}
    return meta if meta.get("head") and meta.get("merge base") else None


def find_run(repo, head, base):
    """The newest run folder in <repo>/.jreview/ for head and merge base, or None."""
    root = os.path.join(repo, ".jreview")
    if not os.path.isdir(root) or os.path.islink(root):
        return None
    for name in sorted(os.listdir(root), reverse=True):
        run = os.path.join(root, name)
        meta = read_meta(run) if os.path.isdir(run) and not os.path.islink(run) else None
        if meta and meta["head"] == head and meta["merge base"] == base:
            return run
    return None


def run_status(run):
    """The word after `status:` on the first line of <run>/report.md, or None."""
    try:
        with open(os.path.join(run, "report.md"), encoding="utf-8") as f:
            first = f.readline().strip()
    except (OSError, UnicodeDecodeError):
        return None
    return first[len("status:"):].strip() or None if first.startswith("status:") else None


def load_json(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Invalid(f"{os.path.basename(path)} is larger than {MAX_BYTES} bytes")
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise Invalid(f"{os.path.basename(path)}: {e}") from e


def findings(run):
    """The findings of <run>/findings.json, each checked (the jreview layer-7 format)."""
    data = load_json(os.path.join(run, "findings.json"))
    need(isinstance(data, dict) and data.get("schema") == 1, "findings.json: schema must be 1")
    found = data.get("findings")
    need(isinstance(found, list), "findings.json: findings must be a list")
    need(len(found) <= MAX_FINDINGS, f"findings.json: more than {MAX_FINDINGS} findings")
    seen = set()
    for i, f in enumerate(found, 1):
        where = f"finding {i}"
        need(isinstance(f, dict) and isinstance(f.get("id"), str) and ID_RE.match(f["id"]), f"{where}: id")
        need(f["id"] not in seen, f"{where}: id {f['id']} is used twice")
        seen.add(f["id"])
        need(isinstance(f.get("path"), str) and f["path"].strip(), f"{where}: path")
        need(isinstance(f.get("line"), int) and not isinstance(f["line"], bool) and f["line"] >= 0, f"{where}: line")
        need(f.get("severity") in SEVERITIES, f"{where}: severity")
        need(isinstance(f.get("claim"), str) and f["claim"].strip(), f"{where}: claim")
        need(utf8(f["path"]) and utf8(f["claim"]), f"{where}: text that is not UTF-8")
        need("repro" in f, f"{where}: repro is missing (null when there is none)")
    return found


def utf8(text):
    return not any(0xD800 <= ord(c) <= 0xDFFF for c in text)    # no lone surrogate from JSON


def need(cond, why):
    if not cond:
        raise Invalid(why)


def repro_of(run, finding):
    """(repro, None) or (None, why it is not run); (None, None) when there is none."""
    repro = finding["repro"]
    if repro is None:
        path = os.path.join(run, "repros", finding["id"] + ".json")
        if not os.path.isfile(path) or os.path.islink(path):
            return None, None
        try:
            repro = load_json(path)
        except (Invalid, OSError) as e:
            return None, f"repros/{finding['id']}.json cannot be read: {e}"
    return check_repro(repro)


def check_repro(repro):
    """(the repro to run, None) or (None, why it is not run)."""
    if not isinstance(repro, dict):
        return None, "the repro is not an object"
    if repro.get("kind") == "cmd":
        return None, "a command repro is never run; a person runs it"
    if repro.get("kind") != "test":
        return None, f"repro kind {repro.get('kind')!r}"
    path, test, code = repro.get("file"), repro.get("test"), repro.get("code")
    m = TEST_RE.match(test) if isinstance(test, str) else None
    if not (isinstance(path, str) and path.endswith("_test.go") and plain(path)):
        return None, "repro.file must be a plain relative path of a _test.go file"
    if m is None or (os.path.dirname(path) or ".") != m.group(1):
        return None, "repro.test must be <folder of repro.file>:Test<Name>"
    if not (isinstance(code, str) and code and utf8(code) and len(code.encode("utf-8")) <= MAX_CODE):
        return None, "repro.code must be the test file's text"
    return {"file": path, "folder": m.group(1), "name": m.group(2), "code": code}, None


def plain(path):
    parts = path.split("/")
    return (not path.startswith("/") and "\\" not in path and "\0" not in path and
            all(p not in ("", ".", "..") for p in parts) and parts[0] not in (".git", ".jreview"))


# --- running a repro ----------------------------------------------------------------

def try_repro(tree, repro, log, timeout):
    """"fail", "pass", "broken" (does not build or did not run), "absent" (no such
    package), "exists" (the file is already there) or "error" (go test could not run, or
    the test ran past the time limit)."""
    folder, target = repro["folder"], os.path.join(tree.root, *repro["file"].split("/"))
    here = tree.root
    for part in repro["file"].split("/")[:-1]:
        here = os.path.join(here, part)
        if os.path.islink(here) or not os.path.isdir(here):
            return "absent"
    if folder not in tree.go_dirs or tree.pattern(folder) is None:
        return "absent"
    if os.path.lexists(target):
        return "exists"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(repro["code"])
    try:
        run, code, timed_out = go(tree, folder, log, run_regex([repro["name"]]), timeout)
    finally:
        os.unlink(target)
    if code is None or timed_out or (run.events == 0 and code != 0):
        return "error"
    if run.build_failed:
        return "broken"
    results = {tid.partition(":")[2]: r for tid, r in run.results.items()}
    return {"fail": "fail", "pass": "pass"}.get(results.get(repro["name"]), "broken")


def go(tree, folder, log, pattern, timeout):
    """(Run, exit code, whether a test ran past the time limit) of go test -run pattern."""
    start = os.path.getsize(log)
    mod, package = tree.pattern(folder)
    run, code = go_test(os.path.join(tree.root, mod), [package], log, tmpdir=tree.tmp,
                        run_regex=pattern, timeout_s=timeout)
    with open(log, encoding="utf-8", errors="replace") as f:
        f.seek(start)
        return run, code, TIMED_OUT in f.read()


def reproduce(rows, repros, make, log, timeout):
    """Set each row's status: reproduced, on-base-too, not-reproduced, broken, error or
    base-error. A repro that fails on the head counts only when the base's package builds
    and tests without it, and the repro there passes, does not build or has no package."""
    head = make("head")
    failing = []
    for row in rows:
        got = try_repro(head, repros[row["id"]], log, timeout)
        row["status"] = {"fail": "reproduced", "pass": "not-reproduced", "error": "error"}.get(got, "broken")
        if got == "fail":
            failing.append(row)
    base = make("base") if failing else None
    for row in failing:
        repro = repros[row["id"]]
        if repro["folder"] in base.go_dirs and base.pattern(repro["folder"]) is not None:
            run, code, timed_out = go(base, repro["folder"], log, "^$", timeout)   # the package alone
            if code != 0 or timed_out or run.build_failed:
                row["status"] = "base-error"
                continue
        got = try_repro(base, repro, log, timeout)
        if got == "fail":
            row["status"] = "on-base-too"
        elif got in ("error", "exists"):
            row["status"] = "base-error"


# --- one run ------------------------------------------------------------------------

def run(repo, base_ref, head_ref, run_dir, opts, folder):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    result = {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
              "base_tip": base_tip, "status": "pass", "run": None, "checks": [], "needs_person": [],
              "findings": [], "notes": []}
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        result["notes"].append("uncommitted or untracked files are not checked: commit them and run again")
    os.makedirs(folder, exist_ok=True)
    open(log := os.path.join(folder, "review.log"), "w", encoding="utf-8").close()
    run_dir = os.path.abspath(run_dir) if run_dir else find_run(repo, head, base)
    if run_dir is None:
        return unknown(result, f"no jreview run for head {head[:12]} and merge base {base[:12]} in "
                       f"{os.path.join(repo, '.jreview')} (a run against another base does not count): "
                       "run /jreview first")
    result["run"] = run_dir
    meta = read_meta(run_dir)
    if meta is None or (meta["head"], meta["merge base"]) != (head, base):
        return unknown(result, f"{run_dir} is not a jreview run of head {head[:12]} and merge base {base[:12]}")
    status = run_status(run_dir)
    try:
        found = findings(run_dir)
    except FileNotFoundError:
        return unknown(result, f"the jreview run has no findings.json (status {status})")
    except (Invalid, OSError) as e:
        return unknown(result, f"findings.json is not valid: {e}")
    checks, people = result["checks"], result["needs_person"]
    checks.append(check("R-0", "pass" if status == "complete" else "unknown",
                        f"jreview run {os.path.basename(run_dir)}: status {status}, {len(found)} findings"))
    rows, repros = result["findings"], {}
    for f in found:
        row = {k: f[k] for k in ("id", "path", "line", "severity", "claim")}
        repro, why = repro_of(run_dir, f)
        row["status"] = "no-repro" if repro is None and why is None else "not-run" if repro is None else None
        row["why"] = why
        rows.append(row)
        if repro:
            repros[f["id"]] = repro
    blobs, work = Blobs(repo), []

    def make(side):
        work.append(tempfile.mkdtemp(prefix="jverify-review-"))
        return Tree(repo, head if side == "head" else base, os.path.join(work[-1], "tree"), blobs)
    try:
        if repros:
            reproduce([r for r in rows if r["id"] in repros], repros, make, log, opts.timeout)
    except GoMissing as e:
        return unknown(result, str(e))
    except TreeError as e:
        return unknown(result, f"cannot write the commit out: {e}")
    finally:
        blobs.close()
        for path in work:
            _remove(path)
    shown = [f"{r['id']} {r['severity']} {r['path']}:{r['line']} {r['claim']}" for r in rows]
    bad = [s for s, r in zip(shown, rows) if r["status"] == "reproduced"]
    errors = [s for s, r in zip(shown, rows) if r["status"] in ("error", "base-error")]
    people += [{"rule": "R-1", "evidence": s, "why": r["why"] or PERSON[r["status"]]}
               for s, r in zip(shown, rows) if r["status"] in PERSON]
    if bad:
        checks.append(check("R-1", "fail", f"findings reproduced on the head ({len(bad)})", bad))
    elif errors:
        checks.append(check("R-1", "unknown", "a repro could not be run on the head or compared on the base "
                            "(see review.log)", errors))
    else:
        checks.append(check("R-1", "pass", f"no finding reproduced ({len(rows)} findings, {len(repros)} with a repro test)"))
    statuses = {c["status"] for c in checks}
    result["status"] = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    return result


def unknown(result, why):
    result["status"] = "unknown"
    result["checks"] = [check("R-0", "unknown", why)]
    return result


def _remove(path):
    """Remove a temporary folder this run made, also files the tests made read-only."""
    def retry(func, p, _exc):
        os.chmod(os.path.dirname(p), stat.S_IRWXU)
        if not os.path.islink(p):
            os.chmod(p, stat.S_IRWXU)
        func(p)
    if os.path.isdir(path) and os.path.basename(path).startswith("jverify-review-"):
        shutil.rmtree(path, onerror=retry)


# --- command line -------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref[len("refs/remotes/"):] if ref.startswith("refs/remotes/") else "main"


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    lines = [f"{SKILL}: {result['status']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']})"]
    for c in result["checks"]:
        lines.append(f"  {c['id']:5} {c['status']:7}  {c['why']}")
        lines += [f"        {e}" for e in c["evidence"][:10]]
    lines += [f"  person {p['rule']}: {p['evidence']}  ({p['why']})" for p in result["needs_person"][:20]]
    lines += [f"  note: {n}" for n in result["notes"]]
    if result["run"]:
        lines.append(f"  jreview run: {result['run']}")
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="review.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--run", help="the jreview run folder (default: the newest for this head)")
    ap.add_argument("--timeout", type=int, default=300, help="go test -timeout of a repro, in seconds")
    ap.add_argument("--out")
    try:
        opts = ap.parse_args(argv)
        if opts.timeout <= 0:
            ap.error("--timeout must be more than 0")
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(opts.repo, "rev-parse", "--show-toplevel").strip()
        head = git(repo, "rev-parse", "--verify", f"{opts.head}^{{commit}}").strip()
        folder = opts.out or out_dir(repo, head)
        result = run(repo, opts.base or default_base(repo), opts.head, opts.run, opts, folder)
        path = os.path.join(folder, "result.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:   # never a half-written result
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(path + ".tmp", path)
    except GitError as e:
        print(f"{SKILL}: {e}", file=sys.stderr)
        return 3
    except Exception as e:                    # never exit 1 ("fail") for a crash
        print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(summary(result, path))
    return {"pass": 0, "fail": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())

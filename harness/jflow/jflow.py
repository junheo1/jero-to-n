#!/usr/bin/env python3
"""jflow: the checks of the jflow work flow. It decides no next step and manages no session.

  jflow clone JOB --source SRC --base B --work-root DIR --ledger FILE [--fork URL] [--upstream URL]
      Make the working copy <work-root>/<JOB>/repo on branch jflow/<JOB>. origin becomes the fork;
      without a fork its push address is DISABLED. upstream is added to fetch from. Writes the marker
      .git/jflow.json (job, ledger, branch, base), a .claude/settings.json in the job folder that lets
      background sessions edit this copy, and prints one JSON line. Refuses a folder that
      exists and a branch name longer than max_branch_length of the policy (policy.json beside the
      ledger, else the one beside this file; 0: no limit). When git fails (a fork that cannot be
      fetched), the half-made folder stays for a look.
  jflow open JOB --work-root DIR --ledger FILE
      A job without a repository (the research flow): make <work-root>/<JOB>/out and the marker
      <work-root>/<JOB>/jflow.json. Its result is the one file out/result.md, pinned by its hash.
  jflow export DEST [--replace]
      The exit `file` of such a job: copy out/result.md to DEST when the ledger holds every receipt
      for the file as it is now. Appends `exported`. open and export are in jflow_folder.py.
  jflow submit --step test --cmd CMD FILE...
      The test session: record the hash of each test file and the command that runs them.
  jflow submit [--cmd CMD] [--timeout SECONDS]
      The work session: the submit gate. Checks the branch, a clean tree, one commit on the base and
      that the recorded test files are unchanged, then runs the verify command (the recorded one;
      --cmd only when no tests are recorded). On success appends `verified` and `submitted`.
  jflow check-exit [--repo DIR] [--commit SHA] [--exit pr|file]
      The exit check, called by the push hook: exit 0 when the ledger holds the plan approval, the
      verified record and the work review approval of the commit (default: the tip of the job's
      branch) and the job was registered with that exit; exit 1 and the list of what is missing
      otherwise. A folder that is no jflow working copy passes.
  jflow node [--timeout SECONDS] [NODE -- CMD...]
      Run a command of the job on another machine it may use; see jflow_node.py.
  jflow status [JOB] [--ledger FILE] [--stats]
      Step, review rounds, submit failures and the missing receipts of each job. --stats: the numbers
      of all jobs (reviews first), from jflow_stats.py.

submit and status find the job from the marker of the repository in the current folder or ./repo.
Exit codes of submit: 0 submitted, 1 a check failed, 2 usage, 3 refused after LIMIT failures in a
row (the chief decides what happens next), 4 the tests are not recorded yet.
"""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True

MARKER = "jflow.json"
LIMIT = 3  # failed work submits in a row before submit refuses


def die(message, code=2):
    print(f"jflow: {message}", file=sys.stderr)
    sys.exit(code)


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(folder, *args, check=True, text=True):
    """Run git in folder. Return stdout, or None when it fails and check is off."""
    result = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=text)
    if result.returncode != 0:
        if check:
            err = result.stderr if text else result.stderr.decode("utf-8", "replace")
            die(f"git {' '.join(args)} failed: {err.strip()}", 1)
        return None
    return result.stdout.strip() if text else result.stdout


# --- ledger ---------------------------------------------------------------------------------------

def read_ledger(path):
    """Return (lines as dicts, number of lines that could not be read)."""
    lines, bad = [], 0
    try:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                if not raw.strip():
                    continue
                try:
                    line = json.loads(raw)
                except ValueError:
                    bad += 1
                    continue
                if isinstance(line, dict) and "kind" in line and "job" in line:
                    lines.append(line)
                else:
                    bad += 1
    except FileNotFoundError:
        pass
    return lines, bad


def append(path, by, job, kind, **fields):
    line = {"t": now(), "by": by, "job": job, "kind": kind, **fields}
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")


def last(lines, kind, **match):
    for line in reversed(lines):
        if line["kind"] == kind and all(line.get(k) == v for k, v in match.items()):
            return line
    return None


def skipped_steps(lines):
    added = last(lines, "job.added") or {}
    skipped = set(added.get("skip") or [])
    if last(lines, "test.skipped"):
        skipped.add("test")
    return skipped


def failures(lines):
    """The failed work submits since the last successful submit or reset."""
    found = []
    for line in lines:
        if line["kind"] == "submit.reset" or (line["kind"] == "submitted" and line.get("step") == "work"):
            found = []
        elif line["kind"] == "submit.failed":
            found.append(line)
    return found


def receipts(lines, commit):
    """The receipts the exit needs for this commit that the ledger does not have."""
    missing = []
    if "plan" not in skipped_steps(lines):
        index = {id(line): n for n, line in enumerate(lines)}
        plan = last(lines, "submitted", step="plan")
        review = last(lines, "review.done", step="plan-review")
        if not review or review.get("verdict") != "approve" or (plan and index[id(review)] < index[id(plan)]):
            missing.append("plan approval")
    if not commit or not last(lines, "verified", commit=commit):
        missing.append("verified record")
    review = last(lines, "review.done", step="work-review", commit=commit) if commit else None
    if not review or review.get("verdict") != "approve":
        missing.append("work review approval")
    return missing


# --- the job of the current folder ----------------------------------------------------------------

def load_marker(folder):
    """Return (top folder, marker) of the jflow working copy that holds folder, or None."""
    top = git(folder, "rev-parse", "--show-toplevel", check=False) if os.path.isdir(folder) else None
    if not top:
        return None
    try:
        with open(os.path.join(git(top, "rev-parse", "--absolute-git-dir"), MARKER), encoding="utf-8") as handle:
            return top, json.load(handle)
    except (OSError, ValueError):
        return None


def job_lines(marker):
    return [line for line in read_ledger(marker["ledger"])[0] if line["job"] == marker["job"]]


def find_job():
    """Return (repo folder, out folder, marker) of the job the current folder belongs to."""
    for folder in (os.getcwd(), os.path.join(os.getcwd(), "repo")):
        found = load_marker(folder)
        if not found:
            continue
        top, marker = found
        out = os.path.join(os.path.dirname(top), "out")
        os.makedirs(out, exist_ok=True)
        return top, out, marker
    try:  # a job without a repository: the marker lies in the job folder
        with open(MARKER, encoding="utf-8") as handle:
            marker = json.load(handle)
        os.makedirs("out", exist_ok=True)
        return os.getcwd(), os.path.abspath("out"), marker
    except (OSError, ValueError):
        die("no jflow job here (run it in the job folder or in its repo)")


def pin(folder, marker):
    """The hash that stands for the result file of a job without a repository, or None."""
    try:
        with open(os.path.join(folder, marker["result"]), "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    return "sha256:" + hashlib.sha256(data).hexdigest() if data.strip() else None


def helper(args):  # open, export: jflow_folder.py; node: jflow_node.py (beside this file)
    module = __import__("jflow_node" if args.command == "node" else "jflow_folder")
    return getattr(module, {"open": "open_job"}.get(args.command, args.command))(args, sys.modules[__name__])


# --- clone ----------------------------------------------------------------------------------------

def policy(ledger):
    """The policy of the chief that owns this ledger: the file beside the ledger, else the default one."""
    home = os.path.dirname(os.path.abspath(os.path.expanduser(ledger)))
    for folder in (home, os.path.dirname(os.path.abspath(__file__))):
        try:
            with open(os.path.join(folder, "policy.json"), encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            die(f"cannot read the policy in {folder}: {error}")
    return {}


def clone(args):
    if not args.job or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in args.job):
        die(f"job name must be [a-z0-9-]: {args.job!r}")
    limit = policy(args.ledger).get("max_branch_length") or 0
    if limit and len(f"jflow/{args.job}") > limit:  # some hosts refuse a long branch at the push
        die(f"branch jflow/{args.job} is longer than {limit} characters (max_branch_length of the policy): "
            f"use a job name of at most {limit - 6}")
    folder = os.path.join(os.path.abspath(os.path.expanduser(args.work_root)), args.job, "repo")
    if os.path.lexists(folder):
        die(f"{folder} exists already")
    os.makedirs(os.path.dirname(folder), exist_ok=True)
    source = os.path.expanduser(args.source)
    result = subprocess.run(["git", "clone", "--quiet", source, folder], capture_output=True, text=True)
    if result.returncode != 0:
        die(f"git clone failed: {result.stderr.strip()}", 1)
    if args.fork:
        git(folder, "remote", "set-url", "origin", args.fork)
        git(folder, "fetch", "--quiet", "origin", args.base)
    else:
        git(folder, "remote", "set-url", "--push", "origin", "DISABLED")
    if args.upstream:
        git(folder, "remote", "add", "upstream", args.upstream)
        git(folder, "fetch", "--quiet", "upstream", args.base)
    base = f"upstream/{args.base}" if args.upstream else f"origin/{args.base}"
    branch = f"jflow/{args.job}"
    git(folder, "switch", "--quiet", "--no-track", "-c", branch, base)
    marker = {"job": args.job, "ledger": os.path.abspath(os.path.expanduser(args.ledger)),
              "branch": branch, "base": base}
    with open(os.path.join(git(folder, "rev-parse", "--absolute-git-dir"), MARKER), "w", encoding="utf-8") as handle:
        json.dump(marker, handle)
    # Claude Code refuses file edits of a background session in a shared checkout. This copy belongs to
    # one job, so the guard is switched off for sessions that start in the job folder, outside repo/.
    settings = os.path.join(os.path.dirname(folder), ".claude", "settings.json")
    if not os.path.exists(settings):
        os.makedirs(os.path.dirname(settings), exist_ok=True)
        with open(settings, "w", encoding="utf-8") as handle:
            json.dump({"worktree": {"bgIsolation": "none"}}, handle)
    print(json.dumps({**marker, "folder": folder, "start": git(folder, "rev-parse", "HEAD")}))
    return 0


# --- submit ---------------------------------------------------------------------------------------

def submit_tests(args, repo, marker):
    if not args.cmd or not args.files:
        die("submit --step test needs --cmd and the test files")
    hashes = {}
    for name in args.files:
        path = os.path.realpath(os.path.join(os.getcwd(), name))
        rel = os.path.relpath(path, os.path.realpath(repo))
        if rel.startswith(".."):
            die(f"{name} is outside the repository")
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError as error:
            die(f"cannot read {name}: {error}")
        if not data.strip():
            die(f"{name} is empty")
        hashes[rel] = hashlib.sha256(data).hexdigest()
    append(marker["ledger"], "test", marker["job"], "tests.locked", files=hashes, cmd=args.cmd)
    print(f"recorded {len(hashes)} test file(s)")
    return 0


def basic_checks(repo, marker, lock):
    """Return (name of the failed check, detail), or None when all pass."""
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch != marker["branch"]:
        return "branch", f"on {branch}, expected {marker['branch']}"
    dirty = git(repo, "status", "--porcelain")
    if dirty:
        return "clean tree", "uncommitted or untracked files:\n" + dirty
    count = git(repo, "rev-list", "--count", f"{marker['base']}..HEAD")
    if count != "1":
        return "one commit", f"{count} commits on {marker['base']}, expected 1"
    for name, digest in sorted((lock or {}).get("files", {}).items()):
        data = git(repo, "show", f"HEAD:{name}", check=False, text=False)
        if data is None:
            return "test files", f"{name} is not in the commit"
        if hashlib.sha256(data).hexdigest() != digest:
            return "test files", f"{name} differs from what the test session recorded"
    return None


def run_verify(cmd, repo, out, timeout):
    """Run the verify command. Return (passed, log path)."""
    log = os.path.join(out, "verify-" + now().replace(":", "") + ".log")
    with open(log, "w", encoding="utf-8") as handle:
        handle.write(f"$ {cmd}\n")
        handle.flush()
        try:
            code = subprocess.run(cmd, shell=True, cwd=repo, stdout=handle, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            code = f"timeout after {timeout}s"
        handle.write(f"\n[exit: {code}]\n")
    return code == 0, log


def tail(path, lines=40):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return "".join(handle.readlines()[-lines:])
    except OSError:
        return ""


def fail(marker, out, lines, check, detail, log=None):
    append(marker["ledger"], "work", marker["job"], "submit.failed", check=check, detail=detail, log=log)
    print(f"jflow: submit failed at check '{check}': {detail}", file=sys.stderr)
    if log:
        print(tail(log), file=sys.stderr)
    failed = failures(lines) + [{"t": now(), "check": check, "detail": detail, "log": log}]
    if len(failed) >= LIMIT:
        report = os.path.join(out, "submit-failures.md")
        with open(report, "w", encoding="utf-8") as handle:
            handle.write(f"# Submit failures of {marker['job']}\n\n")
            for n, line in enumerate(failed, 1):
                handle.write(f"{n}. {line.get('t')} check `{line.get('check')}`: {line.get('detail')}"
                             + (f" (log: {line['log']})" if line.get("log") else "") + "\n")
            if log:
                handle.write(f"\n## End of the last log\n\n```\n{tail(log)}```\n")
        append(marker["ledger"], "work", marker["job"], "submit.blocked", file=report, failures=len(failed))
        print(f"jflow: {len(failed)} failures in a row. Submit is closed: end your turn; the chief "
              f"reads {report}.", file=sys.stderr)
    return 1


def submit(args):
    repo, out, marker = find_job()
    if args.step == "test":
        return submit_tests(args, repo, marker)
    lines = job_lines(marker)
    if len(failures(lines)) >= LIMIT:
        die(f"submit is closed after {LIMIT} failures in a row; the chief decides what happens next", 3)
    lock = last(lines, "tests.locked")
    if "result" in marker:  # no repository: the result file must be there; its hash is the pin
        lock, commit = None, pin(repo, marker)
        problem = None if commit else ("result file", f"{marker['result']} is missing or empty")
    else:
        if not lock and "test" not in skipped_steps(lines):
            die("the test session has not recorded its tests yet; end your turn and wait for the chief", 4)
        problem = basic_checks(repo, marker, lock)
        commit = None if problem else git(repo, "rev-parse", "HEAD")
    if problem:
        return fail(marker, out, lines, *problem)
    cmd = lock["cmd"] if lock else args.cmd
    status, log = "skipped", None
    if cmd:
        passed, log = run_verify(cmd, repo, out, args.timeout)
        if not passed:
            return fail(marker, out, lines, "verify", f"`{cmd}` did not exit 0", log)
        status = "pass"
    append(marker["ledger"], "work", marker["job"], "verified", step="work", commit=commit, status=status,
           cmd=cmd, log=log)
    append(marker["ledger"], "work", marker["job"], "submitted", step="work", commit=commit)
    print(f"submitted {commit} (verify: {status})")
    return 0


# --- check-exit -----------------------------------------------------------------------------------

def check_exit(args):
    found = load_marker(os.path.abspath(args.repo))
    if not found:
        print("not a jflow working copy: nothing to check")
        return 0
    top, marker = found
    lines = job_lines(marker)
    commit = git(top, "rev-parse", "--verify", "--quiet", (args.commit or marker["branch"]) + "^{commit}",
                 check=False)
    missing = receipts(lines, commit)
    if args.exit and args.exit not in ((last(lines, "job.added") or {}).get("exit") or []):
        missing.append(f"exit '{args.exit}' registered for this job")
    if missing:
        print(f"jflow: job {marker['job']} may not leave yet; {(commit or 'no commit')[:12]} lacks: "
              + ", ".join(missing), file=sys.stderr)
        return 1
    print(f"{commit} of job {marker['job']} has every receipt")
    return 0


# --- status ---------------------------------------------------------------------------------------

def status(args):
    ledger = args.ledger or find_job()[2]["ledger"]
    lines, bad = read_ledger(os.path.expanduser(ledger))
    if args.stats:
        import jflow_stats  # beside this file; the numbers of all jobs
        return print(jflow_stats.report(lines, bad, args.job)) or 0
    jobs = []
    for line in lines:
        if line["kind"] == "job.added" and line["job"] not in jobs:  # a broken line makes no job
            jobs.append(line["job"])
    if args.job:
        jobs = [job for job in jobs if job == args.job] or die(f"no job {args.job} in {ledger}")
    for job in jobs:
        own = [line for line in lines if line["job"] == job]
        submitted = last(own, "submitted", step="work")
        commit = submitted["commit"] if submitted else None
        verified = last(own, "verified", commit=commit) if commit else None
        rounds = {}
        for line in own:
            if line["kind"] == "review.done":
                rounds.setdefault(line.get("step"), []).append(line.get("verdict"))
        closed = last(own, "job.closed")
        stopped = own[-1] if own[-1]["kind"] == "job.stopped" else None
        print(f"{job}: " + (f"closed ({closed.get('reason')})" if closed
                            else f"stopped ({stopped.get('reason')})" if stopped else f"last {own[-1]['kind']}"
                            + (f" {own[-1]['step']}" if own[-1].get("step") else "")))
        for step, verdicts in rounds.items():
            print(f"  {step}: {len(verdicts)} round(s): {', '.join(str(v) for v in verdicts)}")
        print(f"  submit failures: {sum(1 for line in own if line['kind'] == 'submit.failed')} in all, "
              f"{len(failures(own))} in a row (limit {LIMIT})")
        print(f"  commit: {commit or '-'}  verify: {verified['status'] if verified else '-'}")
        missing = receipts(own, commit)
        print("  missing receipts: " + (", ".join(missing) if missing else "none"))
        returned = last(own, "plan.returned")
        if returned:
            print(f"  returned to the plan: {returned.get('reason')}")
        waiting = [str(q.get("n")) for q in own if q["kind"] == "question" and q.get("to") == "user"
                   and not last(own, "answer", n=q.get("n"))]
        if waiting:
            print("  questions waiting for the user: " + ", ".join(waiting))
        opened = last(own, "pr.opened")
        if opened:
            pushed = last(own, "pr.updated") or opened
            ci = last(own, "ci", commit=pushed.get("commit"))
            print(f"  pr: {opened.get('url')}" + ("" if pushed.get("commit") == commit else "  (of an older commit)")
                  + f"  ci: {ci.get('result') if ci else '-'}")
    if bad:
        print(f"{bad} ledger line(s) could not be read")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jflow", description="The checks of the jflow work flow.")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("clone", help="make the working copy of a job")
    p.add_argument("job")
    p.add_argument("--source", required=True, help="repository to clone (a local one is only read)")
    p.add_argument("--base", required=True, help="base branch")
    p.add_argument("--work-root", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--fork")
    p.add_argument("--upstream")
    p.set_defaults(run=clone)
    p = commands.add_parser("open", help="make a job folder without a repository")
    p.add_argument("job")
    p.add_argument("--work-root", required=True)
    p.add_argument("--ledger", required=True)
    p.set_defaults(run=helper)
    p = commands.add_parser("export", help="the exit file")
    p.add_argument("dest")
    p.add_argument("--replace", action="store_true")
    p.set_defaults(run=helper)
    p = commands.add_parser("submit", help="the submit gate")
    p.add_argument("--step", choices=("work", "test"), default="work")
    p.add_argument("--cmd")
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("files", nargs="*")
    p.set_defaults(run=submit)
    p = commands.add_parser("check-exit", help="the exit check")
    p.add_argument("--repo", default=".")
    p.add_argument("--commit")
    p.add_argument("--exit", choices=("pr", "file"))
    p.set_defaults(run=check_exit)
    p = commands.add_parser("node", help="run a command on another machine")
    p.add_argument("node", nargs="?")
    p.add_argument("--timeout", type=int)
    p.add_argument("rest", nargs="*")  # anything before the `--`: refused
    p.set_defaults(run=helper, cmd=[])
    p = commands.add_parser("status", help="where each job stands")
    p.add_argument("job", nargs="?")
    p.add_argument("--ledger")
    p.add_argument("--stats", action="store_true")
    p.set_defaults(run=status)
    argv = sys.argv[1:] if argv is None else argv
    cut = argv.index("--") if argv[:1] == ["node"] and "--" in argv else len(argv)  # the rest is the node's
    args = parser.parse_args(argv[:cut])
    args.cmd = argv[cut:] if cut < len(argv) else getattr(args, "cmd", None)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())

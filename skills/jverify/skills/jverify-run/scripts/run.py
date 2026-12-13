#!/usr/bin/env python3
"""jverify-run: runs the jverify skills a change needs, in order, and gives one verdict.
Python 3.9 or newer.

usage: run.py [--repo DIR] [--base REF] [--head REF] [--skills-dir DIR] [--out DIR]
              [--skill-timeout SECONDS]

jverify-grade runs first; then each skill of its `recommended` list, in that order, on the
same head and base commits. A skill that fails does not stop the others. Each skill writes
its own result.json under the out folder (.git/jverify/<head>/ by default); this script
writes jverify-run/result.json next to them and reads nothing else.

Verdict:
  fail    a skill reports fail
  person  a skill is unknown, ends with an error, gives no valid result, or is not
          installed (or not written yet); or every skill passes and one lists needs_person
  pass    every recommended skill ran and passed, and nothing needs a person
Exit codes: 0 pass, 1 fail, 2 person, 3 usage or git error.
"""
import argparse
import json
import os
import signal
import subprocess
import sys

SKILL = "jverify-run"
FIRST = "jverify-grade"
STATUS = {0: "pass", 1: "fail", 2: "unknown"}
EXIT = {"pass": 0, "fail": 1, "person": 2}
SHOWN = 10


class GitError(Exception):
    pass


def git(repo, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode not in ok:
        raise GitError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="surrogateescape")


def default_base(repo):
    """The same default as every skill: origin's HEAD branch, else main."""
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref[len("refs/remotes/"):] if ref.startswith("refs/remotes/") else "main"


def script_of(skills_dir, skill):
    """The script of an installed skill (jverify-tests -> jverify-tests/scripts/tests.py), or
    None when it is not there."""
    path = os.path.join(skills_dir, skill, "scripts", skill[len("jverify-"):] + ".py")
    return path if os.path.isfile(path) else None


# --- one skill ----------------------------------------------------------------------

def run_skill(skills_dir, skill, repo, head, base_tip, out, log, timeout):
    """{skill, status, exit, why, result, checks, needs_person}. status is pass, fail,
    unknown, error (no valid result) or not-run (not installed)."""
    row = {"skill": skill, "status": "not-run", "exit": None, "why": "", "result": None,
           "checks": [], "needs_person": [], "recommended": None}
    script = script_of(skills_dir, skill)
    if script is None:
        row["why"] = f"not installed in {skills_dir}"
        return row
    folder = os.path.join(out, skill)
    path = os.path.join(folder, "result.json")
    os.makedirs(folder, exist_ok=True)
    if os.path.lexists(path):              # a result of an earlier run is never read as this one's
        os.unlink(path)
    argv = [sys.executable, script, "--repo", repo, "--base", base_tip, "--head", head, "--out", folder]
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"$ {' '.join(argv)}\n")
        f.flush()
        proc = subprocess.Popen(argv, cwd=repo, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)    # the group this run started, nothing else
            proc.wait()
            code = None
        except BaseException:                      # Ctrl-C: the skill does not run on alone
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        f.write(f"[exit {code}]\n\n")
    row["exit"] = code
    if code is None:
        row.update(status="error", why=f"ran past the time limit of {timeout} s and was stopped")
        return row
    result, why = read_result(path, skill, head)
    if result is None:
        row.update(status="error", why=why or f"exit {code}")
        return row
    if STATUS.get(code) != result["status"]:
        row.update(status="error", why=f"exit {code} does not match its result's status {result['status']}")
        return row
    row.update(status=result["status"], result=path, checks=result["checks"],
               needs_person=result["needs_person"], recommended=result.get("recommended"),
               why="; ".join(f"{c['id']} {c['status']}" for c in result["checks"]
                             if c.get("status") != "pass") or "every check passed")
    row["base"] = result["base"]
    return row


def read_result(path, skill, head):
    """(result, None) when path holds this skill's valid result for head, else (None, why)."""
    try:
        with open(path, encoding="utf-8") as f:
            result = json.load(f)
    except FileNotFoundError:
        return None, "no result.json was written"
    except (OSError, ValueError) as e:
        return None, f"result.json cannot be read: {e}"
    if not isinstance(result, dict):
        return None, "result.json is not an object"
    if result.get("schema") != 1 or result.get("skill") != skill:
        return None, "result.json is not this skill's (schema 1)"
    if result.get("head") != head:
        return None, f"result.json is for head {str(result.get('head'))[:12]}, not {head[:12]}"
    if result.get("status") not in ("pass", "fail", "unknown") or not isinstance(result.get("base"), str):
        return None, "result.json has no valid status or base"
    checks, people = result.get("checks"), result.get("needs_person")
    if not isinstance(checks, list) or not all(isinstance(c, dict) and isinstance(c.get("id"), str) and
                                               isinstance(c.get("status"), str) for c in checks):
        return None, "result.json has no list of checks with an id and a status"
    if not isinstance(people, list) or not all(isinstance(p, dict) for p in people):
        return None, "result.json has no needs_person list of entries"
    return result, None


# --- the verdict --------------------------------------------------------------------

def verdict(rows):
    """(verdict, [reason]) of the skill rows, grade first."""
    failed = [f"{r['skill']}: {r['why']}" for r in rows if r["status"] == "fail"]
    open_ = [f"{r['skill']}: {r['status']}: {r['why']}" for r in rows if r["status"] in ("unknown", "error", "not-run")]
    bases = {r["base"] for r in rows if r.get("base")}
    if len(bases) > 1:
        open_.append("the skills compared against different bases: " + ", ".join(sorted(b[:12] for b in bases)))
    if failed:
        return "fail", failed + open_
    if open_:
        return "person", open_
    people = sum(len(r["needs_person"]) for r in rows)
    if people:
        return "person", [f"{people} item(s) need a person"]
    return "pass", []


def run(repo, base_ref, head_ref, skills_dir, out, timeout):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    out = out or os.path.join(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip(),
                              "jverify", head)
    own = os.path.join(out, SKILL)
    os.makedirs(own, exist_ok=True)
    path = os.path.join(own, "result.json")
    if os.path.lexists(path):       # a run that ends with an error leaves no earlier verdict behind
        os.unlink(path)
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    log = os.path.join(own, "run.log")
    open(log, "w", encoding="utf-8").close()
    notes = []
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        notes.append("uncommitted or untracked files are not checked: commit them and run again")
    rows = [run_skill(skills_dir, FIRST, repo, head, base_tip, out, log, timeout)]
    recommended = rows[0]["recommended"]
    if rows[0]["status"] in ("pass", "fail") and isinstance(recommended, list):
        for skill in dict.fromkeys(map(str, recommended)):
            if not skill.startswith("jverify-") or "/" in skill or skill in (FIRST, SKILL, "jverify-"):
                notes.append(f"grade recommended {skill!r}, which is not a skill to run")
                continue
            rows.append(run_skill(skills_dir, skill, repo, head, base_tip, out, log, timeout))
    else:
        notes.append(f"{FIRST} gave no list of skills to run; nothing else ran")
    outcome, reasons = verdict(rows)
    status = {"pass": "pass", "fail": "fail"}.get(outcome, "unknown")   # exit 2 is unknown in the contract
    result = {
        "schema": 1, "skill": SKILL, "head": head, "base": base,
        "base_ref": base_ref, "base_tip": base_tip, "status": status, "verdict": outcome,
        "reasons": reasons,
        "checks": [{"id": r["skill"], "status": r["status"], "why": r["why"],
                    "evidence": [r["result"]] if r["result"] else []} for r in rows],
        "needs_person": [{**p, "rule": f"{r['skill']} {p.get('rule', '')}".strip()}
                         for r in rows for p in r["needs_person"]],
        "skills": [{k: r[k] for k in ("skill", "status", "exit", "result")} for r in rows],
        "notes": notes,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return result, path


def summary(result, path):
    lines = [f"{SKILL}: {result['verdict']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']})"]
    for c in result["checks"]:
        lines.append(f"  {c['id']:18} {c['status']:8} {c['why']}")
    lines += [f"  reason: {r}" for r in result["reasons"]]
    people = result["needs_person"]
    lines += [f"  person {p['rule']}: {p.get('evidence')}  ({p.get('why')})" for p in people[:SHOWN]]
    if len(people) > SHOWN:
        lines.append(f"  ... {len(people) - SHOWN} more in result.json")
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))     # not realpath: the installed skills
    ap = argparse.ArgumentParser(prog="run.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--skills-dir", default=os.path.dirname(os.path.dirname(here)),
                    help="the folder holding the jverify-* skills (default: the one this skill is in)")
    ap.add_argument("--out", help="folder for every skill's result (default .git/jverify/<head>)")
    ap.add_argument("--skill-timeout", type=int, default=14400,
                    help="seconds one skill may run before it is stopped (default 14400)")
    try:
        opts = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    if opts.skill_timeout <= 0:
        print(f"{SKILL}: --skill-timeout must be more than 0", file=sys.stderr)
        return 3
    try:
        repo = git(opts.repo, "rev-parse", "--show-toplevel").strip()
        out = os.path.abspath(opts.out) if opts.out else None
        result, path = run(repo, opts.base or default_base(repo), opts.head,
                           os.path.abspath(opts.skills_dir), out, opts.skill_timeout)
    except GitError as e:
        print(f"{SKILL}: {e}", file=sys.stderr)
        return 3
    except Exception as e:                    # never exit 1 ("fail") for a crash
        print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(summary(result, path))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())

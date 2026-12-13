#!/usr/bin/env python3
"""jverify-grade: the risk grade of a change (green, yellow or red) and the skills to run
next (layer 0). Reads git only; runs no code of the repository.

usage: grade.py [--repo DIR] [--base REF] [--head REF] [--min-grade GRADE] [--out DIR]

Compares HEAD (or --head) with its merge-base with the base branch (--base, default the
remote's default branch, else main). Writes result.json and prints a summary.
Exit codes: 0 graded, 2 unknown (the change is empty), 3 usage or git error.

The rules, in order:
  1. Harm: a changed file on a sensitive path, or an added line (comment-only lines left
     out) matching a sensitive content pattern                               -> red
  2. Size: green needs few changed lines, few files, one package, no config file and no
     test file changed; anything else gets the default grade (yellow)
  3. Spread: many files, many packages, or a Go package many others import  -> one step up
  4. An acceptance file the change adds (.jverify/acceptance/<id>.toml) is not a sensitive
     path: the grade is at least yellow and jverify-acceptance is added to the skills to
     run. Changing or deleting one of the base, or any other file under .jverify/, is red.
  5. --min-grade raises the grade; nothing lowers it.
The numbers and patterns are in rules.toml; the base's .jverify/config.toml may set them.
"""
import argparse
import json
import os
import re
import sys

REEXEC = "JVERIFY_REEXEC"           # set while a rerun under a newer Python starts
PYTHONS = ("python3.13", "python3.12", "python3.11")

try:
    import tomllib
    os.environ.pop(REEXEC, None)      # not passed on to what this run starts
except ModuleNotFoundError:           # Python older than 3.11: rerun under a newer one once
    import shutil
    import subprocess
    if REEXEC not in os.environ:
        os.environ[REEXEC] = sys.executable
        for _name in PYTHONS:
            _exe = shutil.which(_name)
            try:                      # a shim of an unselected version or an old Python: next
                if _exe and subprocess.run([_exe, "-c", "import tomllib"], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           timeout=60).returncode == 0:
                    os.execv(_exe, [_exe, os.path.abspath(__file__), *sys.argv[1:]])
            except (OSError, subprocess.TimeoutExpired):
                continue
    print("jverify-grade: needs Python 3.11 or newer; none of " + ", ".join(PYTHONS)
          + " on PATH runs it", file=sys.stderr)
    sys.exit(3)                       # an error, never "fail"
from pathlib import Path

from codemap import Unparsable, ini_sections, toml_tables
from gitread import Blobs, GitError, changed_files, git
from globs import matches

RULES = Path(__file__).resolve().parent / "rules.toml"
SKILL = "jverify-grade"
GRADES = ("green", "yellow", "red")
NOT_IN_LINES = ("test", "generated", "lock", "docs")
IMPORT_BLOCK = re.compile(r'^\s*import\s*\((.*?)\)', re.M | re.S)
IMPORT_ONE = re.compile(r'^\s*import\s+((?:[\w.]+\s+)?"[^"]+")', re.M)
IMPORT_SPEC = re.compile(r'(?:([\w.]+)\s+)?"([^"]+)"')
ACCEPTANCE = re.compile(r"\.jverify/acceptance/[^/]+\.toml")
MODULE = re.compile(r'^\s*module\s+"?([^\s"]+)"?', re.M)


def bump(grade):
    return GRADES[min(GRADES.index(grade) + 1, len(GRADES) - 1)]


def highest(*grades):
    return max((g for g in grades if g), key=GRADES.index)


def ev(path):
    """A path for the result; bytes that are not UTF-8 are shown as \\xNN."""
    return path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")


# --- settings -----------------------------------------------------------------------

def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _valid_sensitive(entry):
    """True for a [[sensitive]] entry of the right shape whose regexes compile."""
    if not (isinstance(entry, dict) and isinstance(entry.get("class"), str)
            and _strings(entry.get("paths", []))):
        return False
    for table in ("content", "imports"):
        value = entry.get(table, {})
        if not (isinstance(value, dict) and all(_strings(v) for v in value.values())):
            return False
    try:
        for regexes in entry.get("content", {}).values():
            for rx in regexes:
                re.compile(rx)
    except re.error:
        return False
    return True


def _table(value):
    return value if isinstance(value, dict) else {}


def load_rules(blobs, base):
    """rules.toml with the settings of the base's .jverify/config.toml applied. A setting
    of the wrong shape is left out and named in the notes."""
    with open(RULES, "rb") as f:
        rules = tomllib.load(f)
    notes, text = [], blobs.text(f"{base}:.jverify/config.toml")
    if text is None:
        return rules, notes
    try:
        extra = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return rules, [f".jverify/config.toml on the base is not TOML ({e}); built-in rules only"]

    def ignored(name):
        notes.append(f".jverify/config.toml: {name} ignored (wrong type or value)")

    grading = extra.get("grading", {})
    if not isinstance(grading, dict):
        ignored("grading")
        grading = {}
    if "default_grade" in grading:
        if grading["default_grade"] in GRADES:
            rules["grading"]["default_grade"] = grading["default_grade"]
        else:
            ignored("grading.default_grade")
    for table in ("green", "wide"):
        if not isinstance(grading.get(table, {}), dict):
            ignored(f"grading.{table}")
            continue
        for key, value in grading.get(table, {}).items():
            known = rules["grading"][table].get(key)
            if isinstance(known, int) and isinstance(value, int) and not isinstance(value, bool) \
                    and value >= 0:
                rules["grading"][table][key] = value
            elif isinstance(known, list) and _strings(value):
                rules["grading"][table][key] = known + value
            else:
                ignored(f"grading.{table}.{key}")
    tests = extra.get("tests", {})
    for key in ("patterns", "data"):
        value = _table(tests).get(key, [])
        if _strings(value):
            rules["kinds"]["test"] += value
        else:
            ignored(f"tests.{key}")
    if not isinstance(tests, dict):
        ignored("tests")
    sensitive = extra.get("sensitive", [])
    if not isinstance(sensitive, list):
        ignored("sensitive")
        sensitive = []
    for entry in sensitive:
        if _valid_sensitive(entry):
            rules["sensitive"].append(entry)
        else:
            ignored(f"a [[sensitive]] entry ({entry!r:.60})")
    return rules, notes


# --- facts --------------------------------------------------------------------------

def language(path, rules):
    ext = os.path.splitext(path)[1].lower()
    return next((n for n, exts in rules["languages"].items() if ext in exts), None)


def kind(f, rules):
    k = rules["kinds"]
    if matches(f.path, k["lock"]):
        return "lock"
    if matches(f.path, k["test"]):
        return "test"
    first = (f.before or "").split("\n", 1)[0]
    if matches(f.path, k["generated"]) or re.match(k["generated_marker"], first):
        return "generated"
    if matches(f.path, k["docs"]):
        return "docs"
    if matches(f.path, k["code"]):
        return "code"
    return "config"


def comment_only(line, style):
    """True when the whole line is a comment, so it says nothing about the code."""
    s = line.strip()
    if style == "hash":
        return s.startswith("#")
    if style == "c":
        if s.startswith("//"):
            return True
        if s.startswith("/*"):
            end = s.find("*/", 2)
            return end == -1 or not s[end + 2:].strip()
    return False


def go_imports(text):
    """[(name used in the code, import path)] of a Go text; the name is '.' or '_' for
    those imports."""
    specs = IMPORT_ONE.findall(text)
    specs += [spec for block in IMPORT_BLOCK.findall(text) for spec in block.splitlines()]
    out = []
    for spec in specs:
        for alias, path in IMPORT_SPEC.findall(spec):
            out.append((alias or path.rsplit("/", 1)[-1], path))
    return out


def _imports_hit(f, wanted, lines):
    """True when the change adds an import of a wanted package, or adds a line that uses
    a name under which the file imports one."""
    if not wanted:
        return False
    for name, path in go_imports(f.after or ""):
        if path not in wanted:
            continue
        if any(f'"{path}"' in line for line in lines) or (name in (".", "_") and lines):
            return True
        if any(re.search(rf"(?<![\w.]){re.escape(name)}\.", line) for line in lines):
            return True
    return False


def _checker_tables_changed(f, rules):
    """True when a checker's table in pyproject.toml, setup.cfg or tox.ini differs, or when
    one of those files does not parse."""
    t, name = rules["checker_tables"], os.path.basename(f.path)
    try:
        if name == "pyproject.toml":
            return toml_tables(f.before, t["pyproject_tools"]) != toml_tables(f.after, t["pyproject_tools"])
        if name in t["ini_files"]:
            return ini_sections(f.before, t["ini_sections"]) != ini_sections(f.after, t["ini_sections"])
    except Unparsable:
        return True
    return False


def file_facts(f, rules):
    lang = language(f.path, rules)
    style = rules["comments"].get(lang or "")
    lines = [re.sub(r"/\*.*?\*/", " ", t) if style == "c" else t
             for _n, t in f.added if t.strip() and not comment_only(t, style)]
    sensitive, content = [], []
    acceptance = f.status == "added" and ACCEPTANCE.fullmatch(f.path) is not None
    for entry in rules["sensitive"]:
        if not acceptance and matches(f.path, entry.get("paths", []), ignore_case=True) \
                and entry["class"] not in sensitive:
            sensitive.append(entry["class"])
        regexes = entry.get("content", {}).get(lang or "", [])
        hit = any(re.search(rx, line) for rx in regexes for line in lines) or \
            (lang == "go" and _imports_hit(f, entry.get("imports", {}).get("go", []), lines))
        if hit and entry["class"] not in content:
            content.append(entry["class"])
    if f.content_changed and _checker_tables_changed(f, rules) and "verification" not in sensitive:
        sensitive.append("verification")
    k = kind(f, rules)
    code_like = matches(f.path, rules["kinds"]["code"]) and k in ("code", "test", "generated")
    return {"path": ev(f.path), "kind": k, "language": lang, "added": len(f.added),
            "deleted": len(f.deleted), "sensitive": sensitive, "content": content,
            "package": os.path.dirname(f.path) if code_like else None, "acceptance": acceptance,
            "go": lang == "go" and code_like}


def go_fan_in(repo, head, blobs, packages):
    """{package folder: number of other folders whose non-test Go files import it}."""
    listing = git(repo, "ls-tree", "-r", "-z", "--full-tree", head).split("\0")
    entries = [(e.split("\t", 1)[0].split()[2], e.split("\t", 1)[1]) for e in listing if "\t" in e]
    modules = {}
    for sha, path in entries:
        if os.path.basename(path) == "go.mod":
            m = MODULE.search(blobs.text(sha) or "")
            if m:
                modules[os.path.dirname(path)] = m.group(1)
    targets = {}
    for pkg in packages:
        roots = [d for d in modules if d == "" or pkg == d or pkg.startswith(d + "/")]
        if roots:
            root = max(roots, key=len)
            rel = pkg[len(root):].lstrip("/")
            targets[modules[root] + ("/" + rel if rel else "")] = pkg
    importers = {pkg: set() for pkg in packages}
    if not targets:
        return {pkg: 0 for pkg in packages}
    for sha, path in entries:
        if not path.endswith(".go") or path.endswith("_test.go") or \
                matches(path, ["vendor/**", "**/testdata/**"]):
            continue
        text = blobs.text(sha) or ""
        found = {path for _name, path in go_imports(text)}
        folder = os.path.dirname(path)
        for imp in found & targets.keys():
            if folder != targets[imp]:
                importers[targets[imp]].add(folder)
    return {pkg: len(folders) for pkg, folders in importers.items()}


# --- the grade ----------------------------------------------------------------------

def decide(files, totals, rules):
    """(grade, steps). Each step: {step, result, rule, evidence}."""
    steps, harm = [], None
    for f in files:
        if f["sensitive"] or f["content"]:
            rule = f"sensitive.{f['sensitive'][0]}" if f["sensitive"] else f"content.{f['content'][0]}"
            harm = {"step": "harm", "result": "red", "rule": rule, "evidence": f["path"]}
            break
    steps.append(harm or {"step": "harm", "result": "none", "rule": None, "evidence": None})
    green, t = rules["grading"]["green"], totals
    too_big = next((rule for rule, hit in (
        ("changed-lines", t["changed_lines"] > green["max_changed_lines"]),
        ("files", t["files"] > green["max_files"]),
        ("packages", t["packages"] > green["max_packages"]),
        ("config-file", t["config_files"] > 0),
        ("tests-changed", t["tests_changed"]),
        ("lock-file", t["lock_files"] > 0),
        ("generated-file", t["generated_files"] > 0)) if hit), None)
    size = rules["grading"]["default_grade"] if too_big else "green"
    steps.append({"step": "size", "result": size, "rule": too_big, "evidence": None})
    wide = rules["grading"]["wide"]
    spread = next((rule for rule, hit in (
        ("files", t["files"] >= wide["min_files"]),
        ("packages", t["packages"] >= wide["min_packages"]),
        ("fan-in", t["max_fan_in"] >= wide["min_fan_in"])) if hit), None)
    steps.append({"step": "spread", "result": "wide" if spread else "not-wide", "rule": spread,
                  "evidence": None})
    if harm:
        return "red", steps
    return (bump(size) if spread else size), steps


def run(repo, base_ref, head_ref, min_grade=None):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    blobs = Blobs(repo)
    try:
        rules, notes = load_rules(blobs, base)
        changes = changed_files(repo, base, head, blobs)
        files = [file_facts(f, rules) for f in changes]
        packages = sorted({f["package"] for f in files if f["package"] is not None})
        go_packages = sorted({f["package"] for f in files if f["go"]})
        fan_in = go_fan_in(repo, head, blobs, go_packages) if go_packages else {}
    finally:
        blobs.close()
    allow = rules["grading"]["green"]["allow_config_paths"]
    totals = {
        "changed_lines": sum(f["added"] + f["deleted"] for f in files if f["kind"] not in NOT_IN_LINES),
        "files": len(files),
        "packages": len(packages),
        "max_fan_in": max(fan_in.values(), default=0),
        "config_files": sum(f["kind"] == "config" and not matches(f["path"], allow) for f in files),
        "tests_changed": any(f["kind"] == "test" for f in files),
        "lock_files": sum(f["kind"] == "lock" for f in files),
        "generated_files": sum(f["kind"] == "generated" for f in files),
    }
    status, grade, steps, recommended, person = "pass", None, [], [], []
    if not changes:
        status = "unknown"
        notes.append("the change is empty: head is on the base branch; check --base")
    else:
        individual, steps = decide(files, totals, rules)
        accepted = next((f["path"] for f in files if f["acceptance"]), None)
        if accepted and individual == "green":
            individual = "yellow"
            steps.append({"step": "acceptance", "result": "yellow", "rule": "acceptance-file-added",
                          "evidence": accepted})
        grade = highest(individual, min_grade)
        if grade != individual:
            steps.append({"step": "min-grade", "result": grade, "rule": "--min-grade", "evidence": None})
        recommended = list(rules["recommended"][grade])
        if accepted and "jverify-acceptance" not in recommended:
            recommended.append("jverify-acceptance")      # the other skills trust its [[replaces]]
        if grade == "red":
            why_red = next(st for st in steps if st["result"] in ("red", "wide", grade))
            person.append({"rule": "grade-red",
                           "evidence": why_red["evidence"] or f"{why_red['step']}: {why_red['rule']}",
                           "why": "a red change needs a person to look at it before it is merged"})
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        notes.append("uncommitted or untracked files are not graded: commit them and run again")
    why = "; ".join(f"{s['step']}: {s['result']}" + (f" ({s['rule']})" if s["rule"] else "") for s in steps)
    return {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
            "base_tip": base_tip, "status": status, "grade": grade, "min_grade": min_grade,
            "recommended": recommended, "steps": steps, "totals": totals,
            "packages": [{"path": ev(p), "fan_in": fan_in.get(p)} for p in packages],
            "files": [{k: f[k] for k in ("path", "kind", "added", "deleted", "sensitive", "content")}
                      for f in files],
            "checks": [{"id": "grade", "status": status, "why": why or "nothing to grade",
                        "evidence": [steps[0]["evidence"]] if steps and steps[0]["evidence"] else []}],
            "needs_person": person, "notes": notes}


# --- command line -------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref.removeprefix("refs/remotes/") if ref else "main"


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    t = result["totals"]
    lines = [f"{SKILL}: {result['grade'] or result['status']}  (head {result['head'][:12]}, "
             f"base {result['base'][:12]} from {result['base_ref']})",
             f"  {t['changed_lines']} changed lines, {t['files']} files, {t['packages']} packages, "
             f"max fan-in {t['max_fan_in']}, {t['config_files']} config files, "
             f"tests changed: {'yes' if t['tests_changed'] else 'no'}"]
    lines += [f"  {s['step']:9} {s['result']:8} {s['rule'] or ''}"
              + (f"  ({s['evidence']})" if s["evidence"] else "") for s in result["steps"]]
    if result["recommended"]:
        lines.append(f"  next: {' '.join(result['recommended'])}")
    lines += [f"  person {p['rule']}: {p['why']}" for p in result["needs_person"]]
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="grade.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--min-grade", choices=GRADES)
    ap.add_argument("--out")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        result = run(repo, args.base or default_base(repo), args.head, args.min_grade)
        folder = args.out or out_dir(repo, result["head"])
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "result.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
    except GitError as e:
        print(f"{SKILL}: {e}", file=sys.stderr)
        return 3
    except Exception as e:                    # never report a grade for a crash
        print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    print(summary(result, path))
    return 0 if result["status"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())

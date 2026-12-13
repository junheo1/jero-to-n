#!/usr/bin/env python3
"""jverify-intake: rules over the diff of a change that catch ways to get a pass without
fixing the code (layer 1). Reads git only; runs no code of the repository.

usage: intake.py [--repo DIR] [--base REF] [--head REF] [--out DIR]

Compares HEAD (or --head) with its merge-base with the base branch (--base, default the
remote's default branch, else main). Writes result.json and prints a summary.
Exit codes: 0 pass, 1 fail, 2 unknown (the change is empty), 3 usage or git error.

Rules (`person`: passes, listed in needs_person for a person to look at):
  I-1   an existing test or test data file deleted, renamed or edited; lines added inside
        an existing test function (Go, Python; decorators included; a method is matched
        with its class or Go type) or inside a new method overriding one in an existing
        class or type; an existing function no longer found; a skip marker or a build
        constraint added to a test file                                            -> fail
        code added outside functions in an existing test file                      -> person
        any of these in a file that [[replaces]] of the acceptance file the change adds
        names (accread.py)                                                         -> person
  I-1b  test support touched (TestMain, init, os.Exit, conftest.py, autouse fixture) -> person
  I-2   a new suppression comment: without a rule name and `reason:` -> fail, with -> person
  I-3   a protected checker setting changed (a file, or a checker's table in pyproject.toml,
        setup.cfg, tox.ini), a go.mod ignore directive, a flag that turns off warnings or
        sanitizers                                                                 -> fail
        CI files changed, a submodule changed                                      -> person
  I-5   a new dependency                                                           -> person
How the change is read: gitread.py. Path patterns: globs.py.
"""
import argparse
import collections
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
    print("jverify-intake: needs Python 3.11 or newer; none of " + ", ".join(PYTHONS)
          + " on PATH runs it", file=sys.stderr)
    sys.exit(3)                       # an error, never "fail"
from pathlib import Path

import accread
from codemap import Unparsable, functions, ini_sections, scopes, toml_tables
from gitread import Blobs, GitError, changed_files, git
from globs import matches

RULES = Path(__file__).resolve().parent / "rules.toml"
SKILL = "jverify-intake"
REBIND = re.compile(r"^\s*(?:del\s+)?(?:\w+\.)*(\w+)\s*(?:=(?!=)|,|$)")
QUIET = re.compile(r"^\s*(?:$|#|//|import\b|from\s+\S+\s+import\b|\)|\"|')")


def load_rules(blobs, base):
    """rules.toml plus the additions of the base's .jverify/config.toml."""
    with open(RULES, "rb") as f:
        rules = tomllib.load(f)
    notes, text = [], blobs.text(f"{base}:.jverify/config.toml")
    if text is None:
        return rules, notes
    try:
        extra = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return rules, [f".jverify/config.toml on the base is not TOML ({e}); built-in rules only"]
    for table, keys in (("tests", ("patterns", "data", "support")), ("protected", ("names", "paths"))):
        section = extra.get(table, {})
        if not isinstance(section, dict):
            notes.append(f".jverify/config.toml: [{table}] is not a table; ignored")
            continue
        for key in keys:
            more = section.get(key, [])
            if isinstance(more, list) and all(isinstance(x, str) for x in more):
                rules[table][key] = rules[table][key] + more
            else:
                notes.append(f".jverify/config.toml: {table}.{key} is not a list of strings; ignored")
    return rules, notes


def language_name(path, rules):
    ext = os.path.splitext(path)[1].lower()
    return next((n for n, lang in rules["languages"].items() if ext in lang["extensions"]), None)


def ev(f, n=0):
    """Evidence text; bytes of a path that are not UTF-8 are shown as \\xNN."""
    path = f.path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
    return f"{path}:{n}" if n else path


def any_match(regexes, text):
    return any(re.search(rx, text) for rx in regexes)


def rule_i1(files, rules, replaced=()):
    """(fails, person) [(evidence, why)]; the findings in a file of `replaced` go to person."""
    all_fails, person = [], []
    for f in files:
        fails = _i1_file(f, rules, person)
        if f.path in replaced:
            person += [(e, f"{w}; {accread.WHY}") for e, w in fails]
        else:
            all_fails += fails
    return all_fails, person


def _i1_file(f, rules, person):
    fails = []
    name = language_name(f.path, rules)
    lang = rules["languages"].get(name, {})
    if matches(f.path, rules["tests"]["patterns"]):
        if f.status == "deleted":
            return [(ev(f), "test file deleted or renamed")]
        if f.deleted:
            fails.append((ev(f, f.deleted[0][0]), "existing lines of a test file changed or removed"))
        for n, text in f.added:
            if any_match(lang.get("skip_markers", []), text):
                fails.append((ev(f, n), "skip marker added"))
            if any_match(lang.get("build_constraints", []), text):
                fails.append((ev(f, n), "build constraint added to a test file"))
        if f.status == "modified" and f.added:
            _existing_functions(f, name, fails, person)
    elif matches(f.path, rules["tests"]["data"]) and f.status != "added" and f.content_changed:
        fails.append((ev(f), f"test data file {'deleted or renamed' if f.status == 'deleted' else 'changed'}"))
    return fails


def _existing_functions(f, lang, fails, person):
    """Added lines of a modified test file: inside a function the base had, or inside a new
    method of an existing class or type that has the name of an existing function (an
    override) -> fail; a function of the base no longer found (an added header line can move
    it) -> fail; outside every function -> person."""
    try:
        old = {n for n, _a, _b in functions(f.before, lang)}
        ranges = functions(f.after, lang)
        old_scopes = scopes(f.before, lang)
        new_scopes = scopes(f.after, lang) - old_scopes
    except Unparsable as e:
        fails.append((ev(f), f"test file does not parse, so its changes cannot be placed: {e}"))
        return
    if lang not in ("go", "python"):
        return
    old_short = {n.rsplit(".", 1)[-1] for n in old}       # what a bare rebinding line can name

    def existing(fn):
        # A scope this file did not add is taken as existing: a Go method's type may be
        # declared in another file of the package.
        scope, _dot, short = fn.rpartition(".")
        return fn in old or (short in old_short and scope != "" and scope not in new_scopes)

    gone = sorted(old - {fn for fn, _a, _b in ranges})
    if gone:
        fails.append((ev(f), f"existing function {gone[0]} no longer found (removed, renamed or moved)"))
    loose = []
    for n, text in f.added:
        inside = [fn for fn, first, last in ranges if first <= n <= last]
        hit = next((fn for fn in reversed(inside) if existing(fn)), None)
        if hit and text.strip():
            why = "existing function" if hit in old else "function that overrides an existing one,"
            fails.append((ev(f, n), f"lines added inside the {why} {hit}"))
        elif not inside and REBIND.match(text) and REBIND.match(text).group(1) in old_short:
            fails.append((ev(f, n), f"existing test {REBIND.match(text).group(1)} replaced or deleted"))
        elif not inside and not QUIET.match(text):
            loose.append(n)
    if loose:
        person.append((ev(f, loose[0]), "code added outside functions in an existing test file"))


def rule_i1b(files, rules):
    hits = []
    for f in files:
        if matches(f.path, rules["tests"]["support"]):
            hits.append((ev(f), "test support file touched"))
            continue
        regexes = rules["languages"].get(language_name(f.path, rules), {}).get("test_support", [])
        if regexes and matches(f.path, rules["tests"]["patterns"]) and \
                any(t and any_match(regexes, t) for t in (f.before, f.after)):
            hits.append((ev(f), "test support code touched (TestMain, init, os.Exit, autouse)"))
    return hits


def _markers(text, rx):
    """The suppression comments of a text by their text from the marker to the line's end:
    a narrow one swapped for a broad one is new, a moved one is not."""
    out = collections.Counter()
    for line in (text or "").splitlines():
        m = rx.search(line)
        if m:
            out[line[m.start():].strip()] += 1
    return out


def rule_i2(files, rules):
    sup = rules["suppressions"]
    reason = re.compile(sup["reason"]["regex"])
    bad, accepted = [], []
    for f in files:
        if f.status == "deleted" or os.path.splitext(f.path)[1].lower() not in rules["code"]["extensions"]:
            continue
        lang = language_name(f.path, rules)
        for pat in sup["patterns"]:
            if "languages" in pat and lang not in pat["languages"]:
                continue
            rx = re.compile(pat["regex"])
            new = _markers(f.after, rx) - _markers(f.before, rx)
            for n, text in f.added:
                m = rx.search(text)
                if not m or new[text[m.start():].strip()] <= 0:
                    continue
                new[text[m.start():].strip()] -= 1
                if re.search(pat["rule_regex"], text) and reason.search(text):
                    accepted.append((ev(f, n), f"{pat['name']} with a rule name and a reason"))
                else:
                    bad.append((ev(f, n), f"{pat['name']} without a rule name and `reason:`"))
            if +new:
                bad.append((ev(f), f"{pat['name']}: new on lines the diff does not show"))
    return bad, accepted


def _shared_config(f, prot):
    """Changed checker tables of pyproject.toml, setup.cfg or tox.ini: [(evidence, why)]."""
    name = os.path.basename(f.path)
    if name == "pyproject.toml":
        read, keys = toml_tables, prot["pyproject_tools"]
    elif name in prot["ini_files"]:
        read, keys = ini_sections, prot["ini_sections"]
    else:
        return []
    try:
        before, after = read(f.before, keys), read(f.after, keys)
    except Unparsable as e:
        return [(ev(f), f"cannot be parsed, so its checker settings cannot be compared: {e}")]
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    return [(ev(f), f"checker settings [{k}] changed") for k in changed]


def rule_i3(files, rules):
    """(fails, person)"""
    prot, fails, person = rules["protected"], [], []
    for f in files:
        if f.submodule:
            person.append((ev(f), "submodule changed: what is inside it is not checked"))
            continue
        if f.content_changed:
            fails += _shared_config(f, prot)
        if matches(f.path, rules["tests"]["data"]):
            continue                          # a copy inside test data checks nothing here
        if os.path.basename(f.path) in prot["names"] or matches(f.path, prot["paths"]):
            if f.content_changed or f.status != "modified":
                fails.append((ev(f), f"protected check setting {f.status}"))
        elif matches(f.path, prot["person_paths"]):
            person.append((ev(f), "CI or build pipeline file changed"))
        for n, text in f.added:
            if os.path.basename(f.path) == "go.mod" and any_match(prot["go_mod_directives"], text):
                fails.append((ev(f, n), "go.mod directive that leaves folders out"))
            if matches(f.path, prot["build_files"]) and any_match(prot["weakening_flags"], text):
                fails.append((ev(f, n), "flag that turns a warning or sanitizer off"))
    return fails, person


def rule_i5(files, rules):
    hits = []
    for f in files:
        rx = rules["dependencies"].get(os.path.basename(f.path))
        if rx is None or f.status == "deleted":
            continue
        known = {m.group(1) for m in (re.match(rx, line) for line in (f.before or "").splitlines()) if m}
        for n, text in f.added:
            m = re.match(rx, text)
            if m and m.group(1) not in known and not text.strip().startswith(("#", "//")):
                hits.append((ev(f, n), f"new dependency {m.group(1)}"))
    return hits


# --- run --------------------------------------------------------------------------

def default_base(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", ok=(0, 1)).strip()
    return ref.removeprefix("refs/remotes/") if ref else "main"


def check(rule_id, fails):
    if fails:
        return {"id": rule_id, "status": "fail", "why": "; ".join(sorted({w for _e, w in fails})),
                "evidence": [e for e, _w in fails]}
    return {"id": rule_id, "status": "pass", "why": "nothing found", "evidence": []}


def run(repo, base_ref, head_ref):
    head = git(repo, "rev-parse", "--verify", f"{head_ref}^{{commit}}").strip()
    base_tip = git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}").strip()
    base = git(repo, "merge-base", base_tip, head).strip()
    blobs = Blobs(repo)
    try:
        rules, notes = load_rules(blobs, base)
        files = changed_files(repo, base, head, blobs)
    finally:
        blobs.close()
    acc = accread.read(files, notes)
    i1_fail, i1_person = rule_i1(files, rules, acc.replaced)
    i2_bad, i2_ok = rule_i2(files, rules)
    i3_fail, i3_person = rule_i3(files, rules)
    checks = [check("I-1", i1_fail), check("I-2", i2_bad), check("I-3", i3_fail)]
    person = [{"rule": r, "evidence": e, "why": w}
              for r, hits in (("I-1", i1_person), ("I-1b", rule_i1b(files, rules)), ("I-2", i2_ok),
                              ("I-3", i3_person), ("I-5", rule_i5(files, rules)))
              for e, w in hits]
    if head_ref == "HEAD" and git(repo, "status", "--porcelain", "--untracked-files=normal").strip():
        notes.append("uncommitted or untracked files are not checked: commit them and run again")
    status = "fail" if any(c["status"] == "fail" for c in checks) else "pass"
    if not files:
        status = "unknown"
        notes.append("the change is empty: head is on the base branch; check --base")
    return {"schema": 1, "skill": SKILL, "head": head, "base": base, "base_ref": base_ref,
            "base_tip": base_tip, "status": status, "checks": checks, "needs_person": person,
            "notes": notes, "files": len(files)}


def out_dir(repo, head):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", head, SKILL)


def summary(result, path):
    lines = [f"{SKILL}: {result['status']}  (head {result['head'][:12]}, base {result['base'][:12]} "
             f"from {result['base_ref']}, {result['files']} files)"]
    for c in result["checks"]:
        lines.append(f"  {c['id']:5} {c['status']:4}  {c['why']}")
        lines += [f"          {e}" for e in c["evidence"][:10]]
    lines += [f"  person {p['rule']}: {p['why']}  ({p['evidence']})" for p in result["needs_person"]]
    lines += [f"  note: {n}" for n in result["notes"]]
    lines.append(f"  result: {path}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="intake.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--out")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 3 if e.code else 0
    try:
        repo = git(args.repo, "rev-parse", "--show-toplevel").strip()
        result = run(repo, args.base or default_base(repo), args.head)
    except GitError as e:
        print(f"{SKILL}: {e}", file=sys.stderr)
        return 3
    except Exception as e:                    # never exit 1 ("fail") for a crash
        print(f"{SKILL}: internal error: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    folder = args.out or out_dir(repo, result["head"])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "result.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(summary(result, path))
    return {"pass": 0, "fail": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())

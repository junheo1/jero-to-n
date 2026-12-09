"""Acceptance files and their locks, for acceptance.py and lock.py. Python 3.11 or newer
(tomllib).

An acceptance file is .jverify/acceptance/<id>.toml (format: SKILL.md). Its acceptance-kind
files are the file itself and the acceptance tests it declares in [tests].acceptance. A
lock holds the hashes of those files, and of the files [[replaces]] names, at one commit:
<git common dir>/jverify/locks/<id>.json, outside the work tree. Writing a lock again keeps
the earlier entries as history."""
import fcntl
import hashlib
import json
import os
import re
import shlex
import tomllib

from gitread import git

DIR = ".jverify/acceptance/"
MAX_BYTES = 256 * 1024
TYPES = ("bugfix", "feature", "refactor", "port")
KINDS = ("behaviour", "property", "human")
CHECK_KINDS = ("test", "cmd", "suite", "differential")
ACTIONS = ("rewrite", "delete")
DECIDERS = ("test-side", "human")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
TEST_REF = re.compile(r"^(\.|[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*):[A-Za-z_][A-Za-z0-9_]*$")


class AcceptanceError(Exception):
    pass


# --- format ----------------------------------------------------------------------------

def _need(cond, text):
    if not cond:
        raise AcceptanceError(text)


def _str(value):
    return isinstance(value, str) and value.strip() != ""


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _rel_path(value):
    return (_str(value) and not value.startswith("/") and "\\" not in value
            and not any(ord(c) < 32 or ord(c) == 127 for c in value)
            and all(p not in ("", ".", "..") for p in value.split("/")))


def _check_entry(check, where):
    _need(isinstance(check, dict), f"{where}: a check must be a table")
    kinds = [k for k in CHECK_KINDS if k in check]
    _need(len(kinds) == 1, f"{where}: a check is exactly one of {', '.join(CHECK_KINDS)}")
    kind = kinds[0]
    extra = sorted(set(check) - {kind} - ({"expect_exit"} if kind == "cmd" else set()))
    _need(not extra, f"{where}: unknown keys {', '.join(extra)}")
    value = check[kind]
    _need(_str(value), f"{where}: {kind} must be a non-empty string")
    if kind == "test":
        _need(TEST_REF.match(value) is not None, f"{where}: test {value!r} is not <package>:<Test>")
    if kind == "cmd":
        _need(_int(check.get("expect_exit")), f"{where}: cmd needs expect_exit")
        try:
            _need(len(shlex.split(value)) > 0, f"{where}: empty cmd")
        except ValueError as e:
            raise AcceptanceError(f"{where}: cmd {value!r}: {e}") from e


def validate(data, path=None):
    """The data of an acceptance file, or AcceptanceError with what is wrong."""
    _need(isinstance(data, dict) and data.get("schema") == 1, "schema must be 1")
    change = data.get("change")
    _need(isinstance(change, dict), "[change] is missing")
    _need(isinstance(change.get("id"), str) and ID_RE.match(change["id"]), "[change].id is not an id")
    if path is not None:
        stem = os.path.splitext(os.path.basename(path))[0]
        _need(stem == change["id"], f"[change].id {change['id']!r} differs from the file name {stem!r}")
    if "task" in change:
        _need(isinstance(change["task"], str) and ID_RE.match(change["task"]), "[change].task is not an id")
    _need(_str(change.get("title")), "[change].title is missing")
    _need(change.get("type") in TYPES, f"[change].type must be one of {', '.join(TYPES)}")
    for table, key in (("scope", "paths"), ("interfaces", "public"), ("tests", "acceptance")):
        value = data.get(table, {})
        _need(isinstance(value, dict), f"[{table}] must be a table")
        listed = value.get(key, [])
        _need(isinstance(listed, list) and all(isinstance(x, str) for x in listed),
              f"[{table}].{key} must be a list of strings")
    for p in data.get("tests", {}).get("acceptance", []):
        _need(_rel_path(p), f"[tests].acceptance: {p!r} must be a path inside the repository")
        _need(not p.startswith(DIR), f"[tests].acceptance: {p!r} is in {DIR}")
    items = data.get("items")
    _need(isinstance(items, list) and items, "[[items]] is missing")
    seen = set()
    for i, item in enumerate(items, 1):
        where = f"[[items]] #{i}"
        _need(isinstance(item, dict), f"{where} must be a table")
        _need(_int(item.get("n")) and item["n"] >= 1, f"{where}: n must be a whole number from 1")
        _need(item["n"] not in seen, f"{where}: item {item['n']} is there twice")
        seen.add(item["n"])
        where = f"item {item['n']}"
        _need(_str(item.get("criterion")), f"{where}: criterion is missing")
        _need(item.get("kind") in KINDS, f"{where}: kind must be one of {', '.join(KINDS)}")
        _need(isinstance(item.get("checks", []), list), f"{where}: checks must be a list")
        for k, check in enumerate(item.get("checks", []), 1):
            _check_entry(check, f"{where} check {k}")
        if item["kind"] == "human":
            _need(_str(item.get("reason")), f"{where}: a human item needs a reason")
    _need(isinstance(data.get("replaces", []), list), "[[replaces]] must be a list of tables")
    for i, entry in enumerate(data.get("replaces", []), 1):
        where = f"[[replaces]] #{i}"
        _need(isinstance(entry, dict), f"{where} must be a table")
        _need(_rel_path(entry.get("file")), f"{where}: file must be a path inside the repository")
        if "test" in entry:
            _need(isinstance(entry["test"], str) and TEST_REF.match(entry["test"]),
                  f"{where}: test is not <package>:<Test>")
        _need(entry.get("action") in ACTIONS, f"{where}: action must be one of {', '.join(ACTIONS)}")
        _need(_str(entry.get("reason")), f"{where}: reason is missing")
    _need(isinstance(data.get("objections", []), list), "[[objections]] must be a list of tables")
    for i, entry in enumerate(data.get("objections", []), 1):
        where = f"[[objections]] #{i}"
        _need(isinstance(entry, dict) and _int(entry.get("item")), f"{where}: item is missing")
        _need(entry.get("by") in DECIDERS, f"{where}: by must be one of {', '.join(DECIDERS)}")
        _need(_str(entry.get("decision")), f"{where}: decision is missing")
        _need(entry.get("date") is not None, f"{where}: date is missing")
    return data


def parse(raw, path=None):
    """Bytes of an acceptance file to its validated data."""
    _need(raw is not None, "the file is not there")
    _need(len(raw) <= MAX_BYTES, f"larger than {MAX_BYTES} bytes")
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise AcceptanceError(f"not TOML: {e}") from e
    return validate(data, path)


def file_of(acc_id):
    return f"{DIR}{acc_id}.toml"


def is_acceptance_file(path):
    rest = path[len(DIR):] if path.startswith(DIR) else None
    return rest is not None and "/" not in rest and rest.endswith(".toml")


def kind_files(data, path):
    """The acceptance-kind files: the acceptance file and its acceptance tests."""
    return sorted({path} | set(data.get("tests", {}).get("acceptance", [])))


def lock_files(data, path):
    """What a lock hashes: the acceptance-kind files and the files of [[replaces]]."""
    return sorted(set(kind_files(data, path)) | {r["file"] for r in data.get("replaces", [])})


def hashes(blobs, rev, paths):
    """{path: sha256 of its content at rev, or None when it is not there}"""
    out = {}
    for p in sorted(paths):
        if not _rel_path(p):              # one line per name in cat-file --batch
            out[p] = "not a plain path"
            continue
        data = blobs.data(f"{rev}:{p}")
        out[p] = None if data is None else hashlib.sha256(data).hexdigest()
    return out


def branches_at(repo, sha):
    """Names of the local and remote branches whose tip is sha."""
    out = git(repo, "for-each-ref", "--points-at", sha, "--format=%(refname:short)",
              "refs/heads", "refs/remotes")
    return sorted(b for b in out.splitlines() if b and not b.endswith("/HEAD"))


# --- locks -----------------------------------------------------------------------------

def locks_dir(repo):
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.join(common, "jverify", "locks")


def _valid_lock(data):
    return (isinstance(data, dict) and data.get("schema") == 1 and isinstance(data.get("id"), str)
            and isinstance(data.get("history"), list) and data["history"]
            and all(isinstance(e, dict) and isinstance(e.get("files"), dict) for e in data["history"]))


def load_lock(file):
    """The lock in file, or None when there is none. A lock that cannot be read is one
    whose hashes match nothing: {"id", "history": [], "broken": why}."""
    stem = os.path.splitext(os.path.basename(file))[0]
    try:
        with open(file, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        return {"id": stem, "history": [], "broken": str(e)}
    if not _valid_lock(data) or data["id"] != stem:
        return {"id": stem, "history": [], "broken": "not a lock of this id"}
    return data


def current(lock):
    return lock["history"][-1] if lock.get("history") else {"files": {}, "branches": [], "task": None,
                                                            "commit": None}


def find(folder, acc_id, branches):
    """[(lock, how)] of the locks that concern a change: by the id of the acceptance file
    it adds ("id"), or by the branches whose tip is head ("branch"). A lock that cannot be
    read may concern it too ("broken"). Not by task: changes of one task run in parallel."""
    found = []
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    for name in names:
        if not name.endswith(".json"):
            continue
        lock = load_lock(os.path.join(folder, name))
        cur = current(lock)
        if acc_id and lock["id"] == acc_id:
            found.append((lock, "id"))
        elif lock.get("broken"):
            found.append((lock, "broken"))
        elif set(cur.get("branches") or []) & set(branches):
            found.append((lock, "branch"))
    return found


def differences(lock, head_hashes):
    """[(path, why)] where the head's files differ from the lock."""
    if lock.get("broken"):
        return [(file_of(lock["id"]), f"the lock cannot be read: {lock['broken']}")]
    locked = current(lock)["files"]
    out = []
    for p in sorted(set(locked) | set(head_hashes)):
        head = head_hashes.get(p)
        if p not in locked:
            if head is not None:
                out.append((p, "an acceptance-kind file the lock does not cover"))
        elif locked[p] != head:
            out.append((p, "differs from the lock" if head else "a locked file the head does not have"))
    return out


def append_lock(folder, acc_id, entry):
    """Add entry to the lock of acc_id; returns (file, number of entries). Never writes
    over a lock that cannot be read: its history would be lost."""
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f"{acc_id}.json")
    with open(target + ".guard", "a", encoding="utf-8") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        lock = load_lock(target)
        if lock is not None and lock.get("broken"):
            raise AcceptanceError(f"{target} cannot be read ({lock['broken']}); move it away first")
        lock = lock or {"schema": 1, "id": acc_id, "history": []}
        lock["history"].append(entry)
        with open(target + ".tmp", "w", encoding="utf-8") as f:
            json.dump(lock, f, indent=2)
            f.write("\n")
        os.replace(target + ".tmp", target)
    return target, len(lock["history"])


# --- objections ------------------------------------------------------------------------
# <git common dir>/jverify/objections/<id>.json: {"schema": 1, "id", "entries": [{item,
# reason, opened_at, by, head, closed_at, decision}]}; an entry with no closed_at is open.

def objections_dir(repo):
    return os.path.join(os.path.dirname(locks_dir(repo)), "objections")


def load_objections(file):
    """The objections in file, or None when there are none. One that cannot be read is
    {"id", "entries": [], "broken": why}."""
    stem = os.path.splitext(os.path.basename(file))[0]
    try:
        with open(file, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        return {"id": stem, "entries": [], "broken": str(e)}
    if not (isinstance(data, dict) and data.get("schema") == 1 and data.get("id") == stem
            and isinstance(data.get("entries"), list)
            and all(isinstance(e, dict) and _int(e.get("item")) and isinstance(e.get("reason"), str)
                    for e in data["entries"])):
        return {"id": stem, "entries": [], "broken": "not the objections of this id"}
    return data


def open_objections(data):
    """{item: reason} of the objections not closed yet."""
    return {e["item"]: e["reason"] for e in (data or {}).get("entries", []) if not e.get("closed_at")}


def change_objections(folder, acc_id, change):
    """Run change(entries) on the objections of acc_id and write them; returns the file.
    Never writes over a file that cannot be read."""
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f"{acc_id}.json")
    with open(target + ".guard", "a", encoding="utf-8") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        data = load_objections(target)
        if data is not None and data.get("broken"):
            raise AcceptanceError(f"{target} cannot be read ({data['broken']}); move it away first")
        data = data or {"schema": 1, "id": acc_id, "entries": []}
        change(data["entries"])
        with open(target + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(target + ".tmp", target)
    return target

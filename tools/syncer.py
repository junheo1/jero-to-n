#!/usr/bin/env python3
"""The work of scripts/receive.sh (A to B, through C) and scripts/offer.sh (B to A, upstream/).

Called by those scripts (see their usage text), not by hand:
  syncer.py receive --repo R --from C [--apply] [--take F | --keep F]
  syncer.py offer   --repo R F [--note FILE] [--dry-run]
  syncer.py clear   --repo R F [--dry-run]
  syncer.py check   --repo R

Formats (outbox.list, change note, BASES, tree hash): upstream/README.md and tools/outbox.py.
Every run plans the whole change first and writes only when nothing stops it. A stop prints
"stop: <reason>" and "next: <step>".
Exit codes: 0 done or nothing to do, 1 stop or --check failure, 2 usage.
"""
import argparse
import datetime
import difflib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import features
import outbox
import secretscan
import treehash

BASES_REL = "upstream/BASES"
BASES_HEAD = ("# upstream/BASES: last agreed tree per feature (format: upstream/README.md)\n"
              "# <kind>/<name>  <tree hash | deleted | seen-delete:<base>>  <YYYY-MM-DD>\n")
NOTE_FIELDS = ("from", "date", "source", "base", "tree")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


class Stops:
    def __init__(self):
        self.items = []

    def add(self, reason, nxt, extra=""):
        self.items.append((reason, nxt, extra))

    def report(self, prog):
        for reason, nxt, extra in self.items:
            print(f"stop: {reason}")
            print(f"next: {nxt}")
            if extra:
                print(extra.rstrip("\n"))
        if self.items:
            print(f"{prog}: nothing changed")
            return 1
        return 0


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def today():
    return datetime.date.today().isoformat()


# --- BASES --------------------------------------------------------------------------------
def read_bases(repo):
    p = Path(repo) / BASES_REL
    out = {}
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            cols = line.split()
            if len(cols) >= 2 and features.NAME_RE.match(cols[0]):
                out[cols[0]] = cols[1]
    return out


def write_bases(repo, updates):
    """updates: {name: value}; other lines (comments included) are kept."""
    p = Path(repo) / BASES_REL
    lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else BASES_HEAD.splitlines()
    done = set()
    out = []
    for line in lines:
        cols = line.split()
        if cols and not line.startswith("#") and cols[0] in updates:
            out.append(f"{cols[0]}  {updates[cols[0]]}  {today()}")
            done.add(cols[0])
        else:
            out.append(line)
    for name in sorted(set(updates) - done):
        out.append(f"{name}  {updates[name]}  {today()}")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def base_hash(value):
    return value if value and _HASH_RE.match(value) else None


# --- receive ------------------------------------------------------------------------------
def changes_sections(relay):
    p = Path(relay) / "CHANGES.md"
    out = {}
    if not p.is_file():
        return out
    cur = None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^## ((?:harness|skills)/\S+)\s*$", line)
        if m:
            cur = m.group(1)
            out[cur] = [line]
        elif cur:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def c_folder_files(relay, name, stops):
    """Files under C/name (relative), or None after a stop: no symlinks, ASCII names only."""
    folder = Path(relay) / name
    for p in [Path(relay) / name.split("/")[0], folder]:
        if p.is_symlink():
            stops.add(f"{p} is a symlink in C", "replace the link in C by a folder, or ask A to")
            return None
    if not folder.is_dir():
        return []
    out = []
    for dp, dns, fns in os.walk(folder):
        for n in dns + fns:
            p = os.path.join(dp, n)
            rel = Path(p).relative_to(folder).as_posix()
            if os.path.islink(p):
                stops.add(f"symlink in C: {name}/{rel}", "remove the link from C")
                return None
            try:
                outbox.check_rel(rel)
            except outbox.OutboxError:
                stops.add(f"unsafe name in C: {name}/{rel!r} (only printable ASCII names are taken)",
                          "rename it in A")
                return None
        for n in fns:
            rel = Path(os.path.join(dp, n)).relative_to(folder).as_posix()
            if not features.is_junk(rel):
                out.append(rel)
    return sorted(out)


def b_side_checks(repo, name, rels, stops):
    """A written path whose parent in B is a symlink, or that B's git ignores, stops."""
    ok = True
    for rel in rels:
        parts = (name + "/" + rel).split("/")
        p = Path(repo)
        for part in parts[:-1]:
            p = p / part
            if p.is_symlink():
                stops.add(f"{name}/{rel}: {p.relative_to(repo).as_posix()} is a symlink in B",
                          f"replace the link in B by a folder, or remove {name} from C")
                return False
            if not p.exists():
                break
        target = Path(repo) / name / rel
        if target.is_symlink() or (target.exists() and not target.is_file()):
            stops.add(f"{name}/{rel}: not a plain file in B", f"look at {target}")
            ok = False
    ign = subprocess.run(["git", "-C", str(repo), "check-ignore", "--no-index", "--stdin"],
                         input="".join(f"{name}/{r}\n" for r in rels), capture_output=True, text=True)
    for line in ign.stdout.splitlines():
        stops.add(f"{line}: ignored by git in B; a received file must be a source",
                  "remove it from A's feature, or change B's .gitignore")
        ok = False
    return ok


def uncommitted(repo, name):
    return git(repo, "status", "--porcelain", "--untracked-files=all", "--", name).stdout.strip()


def decide(e, b, eb, take, keep):
    """Return (action, reason) for one outbox entry. Actions: add, change, record, delete,
    nothing, keep, conflict."""
    name, c = e["name"], e.get("tree")
    if e["kind"] == "delete":
        db = e["base"]
        if keep == name:
            return "keep", f"seen-delete:{db}"
        if take == name:
            return ("delete", "taken") if b is not None else ("record", "deleted")
        if b is None:
            return ("nothing", "already gone") if eb == "deleted" else ("record", "deleted")
        if eb == f"seen-delete:{db}":
            return "nothing", "the delete was seen and kept (--keep)"
        if b == db or b == eb:
            return "delete", ""
        return "conflict", "changed in B since the base of A's delete"
    if keep == name:
        return "keep", c
    if take == name:
        return ("add" if b is None else "record" if b == c else "change"), "taken"
    if b is None:
        if eb is None or eb == "deleted":
            return "add", ""
        if eb == c:
            return "nothing", "deleted in B; C still holds the tree B received"
        return "conflict", "changed in A, deleted in B"
    if b == c:
        return ("nothing", "same as B") if eb == c else ("record", "same as B")
    if eb == c:
        return "nothing", "already received; changed in B since"
    if b == e["base"] or (eb is not None and b == eb):
        return "change", ""
    return "conflict", ""


def receive(a):
    repo, relay = Path(a.repo), Path(a.relay)
    stops = Stops()
    lp = relay / "outbox.list"
    if not relay.is_dir():
        print(f"receive: {relay}: no such folder", file=sys.stderr)
        return 2
    if lp.is_symlink() or not lp.is_file():
        stops.add(f"no outbox.list in {relay} (vault not fully synced?)", "wait for the vault sync, then run again")
        return stops.report("receive")
    try:
        entries = outbox.parse(lp.read_text(encoding="utf-8"))
    except (outbox.OutboxError, UnicodeDecodeError) as e:
        stops.add(f"{lp}: {e}", "wait for the vault sync to finish, or ask A to write the list again")
        return stops.report("receive")
    names = [e["name"] for e in entries]
    target = a.take or a.keep
    if target and target not in names:
        stops.add(f"{target} is not in {lp}", "name a feature that C holds")
    # C's folders against the list
    scan_paths = []
    for e in entries:
        if e["kind"] != "feature":
            continue
        have = c_folder_files(relay, e["name"], stops)
        if have is None:
            continue
        listed = e["files"]
        for rel in sorted(set(listed) - set(have)):
            stops.add(f"vault not fully synced: {e['name']}/{rel} is listed but missing in C",
                      "wait for the vault sync, then run again")
        for rel in sorted(set(have) - set(listed)):
            stops.add(f"vault not fully synced or stray file: not in outbox.list: {e['name']}/{rel}",
                      "wait for the vault sync, or remove the file from C")
        for rel in sorted(set(have) & set(listed)):
            if treehash.sha_file(relay / e["name"] / rel) != listed[rel]:
                stops.add(f"vault not fully synced: {e['name']}/{rel} has another hash than listed",
                          "wait for the vault sync, then run again")
        e["tree"] = treehash.tree_of_lines([f"{s}  {r}" for r, s in listed.items()])
        scan_paths += [str(relay / e["name"] / r) for r in sorted(listed) if r in have]
    for kind in features.KINDS:
        d = relay / kind
        if d.is_dir() and not d.is_symlink():
            for sub in sorted(d.iterdir()):
                if f"{kind}/{sub.name}" not in names and sub.name != ".DS_Store":
                    print(f"receive: warning: {sub} is not in outbox.list; ignored")
    try:
        for p, kinds in secretscan.scan(scan_paths):
            stops.add(f"secret in {p} ({', '.join(kinds)}); B is public",
                      "remove the secret in A, then sync again")
    except secretscan.ScanError as e:
        stops.add(str(e), "restore harness/core/hooks/secret_guard.py")
    if stops.items:
        return stops.report("receive")

    notes = changes_sections(relay)
    bases = read_bases(repo)
    plan = []  # (entry, action, reason, b)
    for e in entries:
        if target and e["name"] != target:
            continue
        if e["kind"] == "feature" and not b_side_checks(repo, e["name"], sorted(e["files"]), stops):
            continue
        try:
            b = treehash.tree_of_feature(repo, e["name"])
        except (treehash.TreeError, features.FeatureError, OSError) as err:
            stops.add(f"{e['name']} in B: {err}", f"fix {e['name']} in B")
            continue
        action, reason = decide(e, b, bases.get(e["name"]), a.take, a.keep)
        plan.append((e, action, reason, b))
        if e["kind"] == "feature" and e["name"] not in notes and action not in ("nothing", "record"):
            print(f"receive: warning: no section for {e['name']} in CHANGES.md")
    for e, action, reason, b in plan:
        name = e["name"]
        if action in ("add", "change", "delete", "conflict"):
            dirty = uncommitted(repo, name)
            if dirty:
                stops.add(f"uncommitted change in {name}: " + "; ".join(dirty.splitlines()[:5]),
                          f"commit or stash the change in {name} (git status -- {name}), then run again")
        if action == "conflict":
            extra = f"--- diff of B/{name} (source files only) and C/{name}\n"
            extra += source_diff(repo, relay, name, e["files"] if e["kind"] == "feature" else {})
            extra += f"--- CHANGES.md\n{notes.get(name, '(no section for ' + name + ')')}\n"
            why = f" ({reason})" if reason else ""
            stops.add(f"{name} changed on both sides since the recorded base{why}",
                      f"compare below, then scripts/receive.sh --apply --take {name}, or --keep {name}", extra)
    for e, action, reason, b in plan:
        name = e["name"]
        if action == "add":
            print(f"receive: add {name} ({len(e['files'])} file(s))")
        elif action == "change":
            tracked = tracked_files(repo, name)
            print(f"receive: change {name}" + (f" ({reason})" if reason else ""))
            for rel in sorted(set(e["files"]) | set(tracked)):
                if rel not in tracked:
                    print(f"  + {rel}")
                elif rel not in e["files"]:
                    print(f"  - {rel}")
                elif treehash.sha_file(repo / name / rel) != e["files"][rel]:
                    print(f"  ~ {rel}")
        elif action == "delete":
            print(f"receive: delete {name}")
        elif action == "record":
            print(f"receive: record {name} in BASES ({reason})")
        elif action == "keep":
            print(f"receive: keep B's {name}; BASES records C's version as seen")
        elif action == "nothing":
            print(f"receive: nothing for {name} ({reason})")
    if stops.items:
        return stops.report("receive")
    todo = [p for p in plan if p[1] in ("add", "change", "delete", "record", "keep")]
    if not a.apply:
        print("receive: dry run; nothing changed" if todo else "receive: nothing to do")
        return 0
    if not todo:
        print("receive: nothing to do")
        return 0
    updates = {}
    for e, action, reason, b in todo:
        name = e["name"]
        if action in ("add", "change"):
            write_feature(repo, relay, name, e["files"])
            updates[name] = e["tree"]
        elif action == "delete":
            delete_feature(repo, name)
            updates[name] = "deleted"
        elif action == "record":
            updates[name] = e["tree"] if e["kind"] == "feature" else "deleted"
        elif action == "keep":
            updates[name] = reason
    write_bases(repo, updates)
    print(f"receive: done ({len(todo)} feature(s)); nothing committed")
    print("next: review git diff; scripts/install.sh --apply")
    return 0


def _read_lines(p):
    try:
        return p.read_bytes().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def source_diff(repo, relay, name, c_files):
    """Unified diff of B's source files against C's listed files; ignored files never appear."""
    try:
        b_files = set(features.source_files(repo, name)) if (Path(repo) / name).is_dir() else set()
    except (features.FeatureError, OSError):
        b_files = set()
    out = []
    for rel in sorted(b_files | set(c_files)):
        old = _read_lines(Path(repo) / name / rel) if rel in b_files else []
        new = _read_lines(Path(relay) / name / rel) if rel in c_files else []
        out.extend(difflib.unified_diff(old, new, f"B/{name}/{rel}", f"C/{name}/{rel}", lineterm=""))
    return "\n".join(out) + ("\n" if out else "(no difference in source files)\n")


def tracked_files(repo, name):
    out = git(repo, "ls-files", "-z", "--", name).stdout.split("\0")
    prefix = name + "/"
    return [x[len(prefix):] for x in out if x.startswith(prefix) and not features.is_junk(x)]


def _prune_empty(folder, stop_at):
    folder = Path(folder)
    while folder != stop_at and folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def write_feature(repo, relay, name, files):
    dst = Path(repo) / name
    for rel in sorted(set(tracked_files(repo, name)) - set(files)):
        p = dst / rel
        if p.is_file() or p.is_symlink():
            p.unlink()
            _prune_empty(p.parent, Path(repo))
    for rel in sorted(files):
        src, p = Path(relay) / name / rel, dst / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        data = src.read_bytes()
        was_exec = p.is_file() and not p.is_symlink() and os.access(p, os.X_OK)
        tmp = p.with_name(p.name + ".receive-tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o755 if data.startswith(b"#!") or was_exec else 0o644)
        os.replace(tmp, p)


def delete_feature(repo, name):
    dst = Path(repo) / name
    for rel in tracked_files(repo, name):
        p = dst / rel
        if p.is_file() or p.is_symlink():
            p.unlink()
            _prune_empty(p.parent, Path(repo))
    if dst.exists():
        print(f"receive: ignored files kept in {name} (not sources; git cannot restore them)")


# --- offer --------------------------------------------------------------------------------
def note_path(repo, name):
    return Path(repo) / "upstream" / f"{name}.md"


def copy_path(repo, name):
    return Path(repo) / "upstream" / name


def parse_note(text):
    fields, body = {}, ""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("## "):
            body = "\n".join(lines[i:])
            break
        m = re.match(r"^(\w+): (.*)$", line)
        if m:
            fields[m.group(1)] = m.group(2).strip()
    return fields, body


def note_text(name, fields, body):
    head = [f"# {name}"] + [f"{k}: {fields[k]}" for k in NOTE_FIELDS]
    return "\n".join(head) + "\n" + body.rstrip("\n") + "\n"


DEFAULT_BODY = "## Change\nTODO: describe the change\n## Check\nTODO: how to see it works\n"


def offer(a):
    repo, name = Path(a.repo), a.feature
    stops = Stops()
    try:
        features.check_name(name)
    except features.FeatureError as e:
        print(f"offer: {e}", file=sys.stderr)
        return 2
    folder = repo / name
    if folder.is_symlink() or not folder.is_dir():
        stops.add(f"{name}: no such feature folder", "name a folder under harness/ or skills/")
        return stops.report("offer")
    untracked = [x for x in git(repo, "ls-files", "--others", "--exclude-standard", "--", name).stdout.splitlines() if x]
    for u in untracked:
        stops.add(f"untracked file in {name}: {u}", f"git add {u} (or remove it), then offer again")
    try:
        files = features.source_files(repo, name)
        lines = treehash.file_lines(folder, files)
    except (treehash.TreeError, features.FeatureError, OSError, RuntimeError) as e:
        stops.add(f"{name}: {e}", f"fix {name}")
        return stops.report("offer")
    scan = [str(folder / f) for f in files] + ([a.note] if a.note else [])
    if a.note and not Path(a.note).is_file():
        stops.add(f"--note {a.note}: no such file", "give the note body as a file")
    try:
        for p, kinds in secretscan.scan([p for p in scan if Path(p).is_file()]):
            stops.add(f"secret in {p} ({', '.join(kinds)}); upstream/ is public", "remove the secret first")
    except secretscan.ScanError as e:
        stops.add(str(e), "restore harness/core/hooks/secret_guard.py")
    cp, np = copy_path(repo, name), note_path(repo, name)
    for p in (repo / "upstream", cp.parent, cp):
        if p.is_symlink():
            stops.add(f"{p} is a symlink", "replace it by a folder")
    if stops.items:
        return stops.report("offer")
    tree = treehash.tree_of_lines(lines)
    head = git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    dirty = "-dirty" if git(repo, "status", "--porcelain", "--", name).stdout.strip() else ""
    base = base_hash(read_bases(repo).get(name)) or "none"
    body = DEFAULT_BODY
    if np.is_file():
        _, old_body = parse_note(np.read_text(encoding="utf-8"))
        body = old_body or body
    if a.note:
        body = Path(a.note).read_text(encoding="utf-8")
    fields = {"from": "B", "date": today(), "source": head + dirty, "base": base, "tree": tree}
    print(f"offer: {'update' if np.exists() else 'add'} upstream/{name}/ ({len(files)} file(s)) and upstream/{name}.md")
    print(f"offer: base {base}, tree {tree}")
    if a.dry_run:
        print("offer: dry run; nothing changed")
        return 0
    if cp.exists():
        shutil.rmtree(cp)
    for rel in files:
        d = cp / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / rel, d)
    np.write_text(note_text(name, fields, body), encoding="utf-8")
    if "TODO" in body:
        print(f"next: describe the change in upstream/{name}.md, then commit")
    else:
        print("next: commit upstream/")
    return 0


def clear(a):
    repo, name = Path(a.repo), a.feature
    try:
        features.check_name(name)
    except features.FeatureError as e:
        print(f"offer: {e}", file=sys.stderr)
        return 2
    cp, np = copy_path(repo, name), note_path(repo, name)
    if not cp.is_dir() or cp.is_symlink() or not np.is_file():
        print(f"stop: {name} is not offered (no upstream/{name}/ with upstream/{name}.md)")
        print("next: run scripts/offer.sh --check to see what is offered")
        return 1
    fields, _ = parse_note(np.read_text(encoding="utf-8"))
    note_base = base_hash(fields.get("base"))
    tree = base_hash(fields.get("tree"))
    cur = read_bases(repo).get(name)
    set_base = tree is not None and base_hash(cur) == note_base and (cur is None or base_hash(cur) is not None)
    print(f"offer: remove upstream/{name}/ and upstream/{name}.md")
    if set_base:
        print(f"offer: BASES {name} -> {tree} (the offered tree)")
    else:
        print(f"offer: BASES {name} kept ({cur}): something was received from A since the offer")
    if a.dry_run:
        print("offer: dry run; nothing changed")
        return 0
    shutil.rmtree(cp)
    np.unlink()
    _prune_empty(cp.parent, repo / "upstream")
    if set_base:
        write_bases(repo, {name: tree})
    return 0


def check(a):
    repo = Path(a.repo)
    up = repo / "upstream"
    probs, n = [], 0
    for kind in features.KINDS:
        d = up / kind
        if not d.is_dir():
            continue
        names = {p.name[:-3] for p in d.glob("*.md")} | {p.name for p in d.iterdir() if p.is_dir()}
        for short in sorted(names):
            name = f"{kind}/{short}"
            cp, np = copy_path(repo, name), note_path(repo, name)
            if not np.is_file():
                probs.append(f"{name}: copy without a note")
                continue
            if not cp.is_dir():
                probs.append(f"{name}: note without a copy")
                continue
            n += 1
            text = np.read_text(encoding="utf-8")
            fields, body = parse_note(text)
            if "TODO" in text:
                probs.append(f"{name}: the note still says TODO")
            try:
                copy_tree = treehash.tree_of_folder(cp)
                src_tree = treehash.tree_of_feature(repo, name)
            except (treehash.TreeError, OSError) as e:
                probs.append(f"{name}: {e}")
                continue
            if copy_tree != fields.get("tree"):
                probs.append(f"{name}: the copy does not match the note's tree (changed by hand?)")
            if src_tree != copy_tree:
                probs.append(f"{name}: the source changed since the offer; run scripts/offer.sh {name} again")
    for p in probs:
        print(f"offer --check: {p}")
    if probs:
        return 1
    print(f"offer --check: ok ({n} offered)")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(prog="syncer.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("receive")
    r.add_argument("--repo", required=True)
    r.add_argument("--from", dest="relay", required=True)
    r.add_argument("--apply", action="store_true")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--take")
    g.add_argument("--keep")
    for cmd in ("offer", "clear"):
        o = sub.add_parser(cmd)
        o.add_argument("--repo", required=True)
        o.add_argument("--dry-run", action="store_true")
        o.add_argument("feature")
        if cmd == "offer":
            o.add_argument("--note")
    c = sub.add_parser("check")
    c.add_argument("--repo", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "receive":
        for f in (a.take, a.keep):
            if f and not features.NAME_RE.match(f):
                print(f"receive: {f} is not a feature name", file=sys.stderr)
                return 2
        return receive(a)
    return {"offer": offer, "clear": clear, "check": check}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

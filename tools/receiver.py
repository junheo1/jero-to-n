#!/usr/bin/env python3
"""The work of scripts/receive.sh: add to this repository (B) what the vault folder has and
B does not. Called by that script: receiver.py --repo R --from V [--apply]

The vault folder V holds the copy A publishes, in A's layout:
  skills/<name>/                         a skill (a folder with SKILL.md)
  harness/AGENTS.md
  harness/claude/{agents,hooks,rules}/<item>
  harness/claude/<file>                  a file of the Claude config folder
  harness/claude/<folder>/               the files of one harness feature
  harness/claude/settings.json           never received
  scripts/                               A's deploy scripts; DEPLOYED (commit, time) is
                                         written last by A's publish

Where an item goes in B, and when B "has" it (then B's is kept, also when it differs):
  skills/<name>                skills/<name>                    skills/<name> or skills/*/skills/<name>
  .../agents|hooks|rules/<i>   harness/<owner>/<kind>/<i>       harness/*/<kind>/<i>
  .../claude/<file>            harness/core/files/<file>        harness/*/files/<file>
  .../claude/<folder>/         harness/<folder>/files/<folder>  harness/*/files/<folder>
  harness/AGENTS.md            harness/core/AGENTS.md           that file
<owner> is the feature whose name starts the item's name (jflow3-chief.md, jflow3_guard.py:
jflow3) when B has harness/<owner> or the vault has claude/<owner>/; otherwise core.
A feature folder that is new gets a feature.toml; a new skill's "requires" are the skill
features its SKILL.md names in backticks. The vault sync keeps no file modes, so a copied file
is executable when it starts with #!.

Everything is planned first; a stop prints "stop: <reason>" and "next: <step>" and nothing is
written. Exit codes: 0 done or nothing to do, 1 stop, 2 usage.
"""
import argparse
import filecmp
import os
import re
import shutil
import sys
from pathlib import Path

import features
import secretscan

KINDS = ("agents", "hooks", "rules")
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
OWNER = re.compile(r"^([a-z0-9]+)[-_]")
SHOWN = 5


class Stop(Exception):
    def __init__(self, reason, nxt):
        super().__init__(reason)
        self.reason, self.nxt = reason, nxt


def files_of(path, strict=True):
    """Paths relative to path of its files, junk left out; a file is ['']. A symlink stops
    the run (strict: what would be copied) or is left out (what is only compared)."""
    if path.is_symlink() and strict:
        raise Stop(f"{path} is a symlink", "replace it by a real file or folder in A")
    if path.is_file():
        return [""]
    out = []
    for root, dirs, names in os.walk(path):
        links = [n for n in dirs + names if (Path(root) / n).is_symlink()]
        if links and strict:
            raise Stop(f"{Path(root) / links[0]} is a symlink", "replace it by a real file or folder in A")
        names = [n for n in names if n not in links]
        dirs[:] = sorted(d for d in dirs if d not in features.JUNK_DIRS and d not in links)
        for n in sorted(names):
            rel = str((Path(root) / n).relative_to(path))
            if not features.is_junk(rel):
                out.append(rel)
    return out


def differing(src, dst):
    """Files that are in one of the two and not the other, or differ; feature.toml is B's own."""
    if src.is_file() or dst.is_file():
        same = src.is_file() and dst.is_file() and filecmp.cmp(src, dst, shallow=False)
        return [] if same else [src.name]
    a, b = set(files_of(src, strict=False)), set(files_of(dst, strict=False)) - {"feature.toml"}
    return sorted((a ^ b) | {r for r in a & b if not filecmp.cmp(src / r, dst / r, shallow=False)})


def deployed(vault):
    p = vault / "scripts" / "DEPLOYED"
    if not p.is_file():
        raise Stop(f"no scripts/DEPLOYED in {vault} (A writes it last: vault not fully synced?)",
                   "wait for the vault sync, then run again")
    fields = dict(line.split(": ", 1) for line in p.read_text(encoding="utf-8").splitlines() if ": " in line)
    return fields.get("commit", "?")[:12], fields.get("time", "?")


def first_match(repo, pattern):
    return next(iter(sorted(repo.glob(pattern))), None)


def skill_description(folder, name):
    """One line for feature.toml from the description of SKILL.md's front matter."""
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^description:\s*(.+)$", text.split("\n---", 1)[0], re.M)
    line = re.sub(r'["\\\x00-\x1f\x7f]', "", m.group(1)).strip() if m else ""
    line = line.split(". ")[0].rstrip(".").strip()
    if len(line) > 120:  # cut at a word, not inside one
        line = line[:121].rsplit(" ", 1)[0].rstrip(" ,;:")
    return line or f"The skill {name} (received from the vault)"


def plan(repo, vault):
    """(adds [(source, destination relative to repo)], differs, same, left out [(what, why)])"""
    adds, differs, same, left = [], [], 0, []

    def place(src, dst, has):
        nonlocal same
        if has is None and not os.path.lexists(repo / dst):
            adds.append((src, dst))
            return
        other = has or repo / dst
        changed = differing(src, other)
        if changed:
            differs.append((str(other.relative_to(repo)), changed))
        else:
            same += 1

    skills = vault / "skills"
    for p in sorted(skills.iterdir()) if skills.is_dir() else []:
        if p.name in features.JUNK_NAMES:
            continue
        if not p.is_dir() or p.is_symlink() or not (p / "SKILL.md").is_file():
            left.append((f"skills/{p.name}", "not a folder with SKILL.md"))
        elif not NAME.match(p.name):
            left.append((f"skills/{p.name}", "not a skill name (lower case, digits, -)"))
        else:
            place(p, f"skills/{p.name}", first_match(repo, f"skills/{p.name}")
                  or first_match(repo, f"skills/*/skills/{p.name}"))
    harness = vault / "harness"
    claude = harness / "claude"
    for p in sorted(harness.iterdir()) if harness.is_dir() else []:
        if p.name == "AGENTS.md":
            place(p, "harness/core/AGENTS.md", None)
        elif p.name != "claude" and p.name not in features.JUNK_NAMES:
            left.append((f"harness/{p.name}", "no place in B is known for it"))
    for p in sorted(claude.iterdir()) if claude.is_dir() else []:
        if p.name in features.JUNK_NAMES or p.name in features.JUNK_DIRS:
            continue
        if p.name == "settings.json":
            left.append(("harness/claude/settings.json", "B keeps a settings.json fragment per feature"))
        elif p.name in KINDS and p.is_dir() and not p.is_symlink():
            for item in sorted(q for q in p.iterdir() if not features.is_junk(q.name)):
                m = OWNER.match(item.name)
                owner = m.group(1) if m and ((repo / "harness" / m.group(1)).is_dir()
                                             or (claude / m.group(1)).is_dir()) else "core"
                place(item, f"harness/{owner}/{p.name}/{item.name}",
                      first_match(repo, f"harness/*/{p.name}/{item.name}"))
        elif p.is_dir() and not p.is_symlink() and NAME.match(p.name):
            place(p, f"harness/{p.name}/files/{p.name}", first_match(repo, f"harness/*/files/{p.name}"))
        elif p.is_file() and not p.is_symlink():
            place(p, f"harness/core/files/{p.name}", first_match(repo, f"harness/*/files/{p.name}"))
        else:
            left.append((f"harness/claude/{p.name}", "no place in B is known for it"))
    if (vault / "scripts").is_dir():
        left.append(("scripts/", "A's deploy scripts; B has scripts/ and tools/ of its own"))
    return adds, differs, same, left


def skill_requires(repo, folder, name, coming):
    """The other skill features that SKILL.md names in backticks: in B already or coming."""
    text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    found = {f"skills/{n}" for n in re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)*)`", text)}
    return sorted(f for f in found - {name}
                  if f in coming or (repo / f / "feature.toml").is_file())


def new_features(repo, adds):
    """{feature folder: feature.toml text} of the feature folders the adds create."""
    out = {}
    coming = {dst for _src, dst in adds if dst.startswith("skills/")}
    for src, dst in adds:
        name = "/".join(dst.split("/")[:2])
        if (repo / name).exists() or name in out:
            continue
        if name.startswith("skills/"):
            needs = ", ".join(f'"{r}"' for r in skill_requires(repo, src, name, coming))
            out[name] = f'description = "{skill_description(src, name)}"\nrequires = [{needs}]\n'
        else:
            out[name] = (f'description = "TODO: describe {name} (received from the vault)"\n'
                         'requires = ["harness/core"]\n')
        features.parse_feature_toml(out[name])
    return out


def receive(a):
    repo, vault = Path(a.repo), Path(a.vault)
    if not vault.is_dir() or not ((vault / "skills").is_dir() or (vault / "harness").is_dir()):
        raise Stop(f"{vault} has neither skills/ nor harness/", "pass the vault folder with --from")
    commit, when = deployed(vault)
    print(f"receive: vault copy of commit {commit}, published {when}")
    adds, differs, same, left = plan(repo, vault)
    copies = [(src / rel if rel else src, f"{dst}/{rel}" if rel else dst)
              for src, dst in adds for rel in files_of(src)]
    try:
        for path, kinds in secretscan.scan([str(s) for s, _d in copies]):
            raise Stop(f"secret in {path} ({', '.join(kinds)}); B is public", "remove the secret in A, then publish again")
    except secretscan.ScanError as e:
        raise Stop(str(e), "restore harness/core/hooks/secret_guard.py")
    tomls = new_features(repo, adds)
    for src, dst in adds:
        n = len(files_of(src))
        print(f"add: {dst}" + (f" ({n} files)" if src.is_dir() else "") + f"  <- {src.relative_to(vault)}")
    for name in sorted(tomls):
        print(f"add: {name}/feature.toml (new feature)")
    for name, changed in differs:
        more = f", +{len(changed) - SHOWN} more" if len(changed) > SHOWN else ""
        print(f"differs: {name} (B is kept): {', '.join(changed[:SHOWN])}{more}")
    print(f"same: {same} item(s)")
    for what, why in left:
        print(f"not received: {what} ({why})")
    if not adds:
        print("receive: nothing to add")
        return 0
    if not a.apply:
        print(f"receive: dry run; nothing changed. --apply adds {len(adds)} item(s)")
        return 0
    for src, dst in copies:
        target = repo / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        with open(src, "rb") as f:  # the vault sync drops modes: a script is one that starts with #!
            script = f.read(2) == b"#!"
        os.chmod(target, 0o755 if script else 0o644)
    for name, text in tomls.items():
        (repo / name / "feature.toml").write_text(text, encoding="utf-8")
    print(f"receive: added {len(adds)} item(s); nothing is committed")
    print("next: read git status; give a new hook its command in a settings.json fragment, fill a "
          "TODO in a new feature.toml, add new features to features.list, then commit")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(prog="receiver.py")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--from", dest="vault", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    try:
        return receive(a)
    except Stop as e:
        print(f"stop: {e.reason}\nnext: {e.nxt}\nreceive: nothing changed")
        return 1
    except (OSError, features.FeatureError) as e:
        print(f"stop: {e}\nnext: fix that, then run again\nreceive: nothing changed")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

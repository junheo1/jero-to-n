#!/usr/bin/env python3
"""PreToolUse hook: skip deletes outside the project and temporary folders, without asking.

Shell commands (Bash): finds the paths that rm, rmdir, unlink, find, xargs, git clean and
rsync --delete would remove, also inside bash -c, eval, trap and the shell scripts a command runs.
  - inside the current project or a temporary folder: runs
  - a path listed in protected-paths/, any other place, or a path that cannot be worked out: skipped
File edits (Write, Edit, apply_patch): refuses new recursive deletes in shell, Python and make
files, except for a folder the script made with mktemp.

A skip exits 2 with the reason on stderr and is recorded for report_skipped.py. The command is only
read, never run. Not covered: deletes inside make, npm, compiled programs and Python files.
"""
import fnmatch
import glob
import itertools
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_common import (GLOB_RE, NOT_KNOWN, SHELLS, TO_GLOB, UNKNOWN, WRAPPERS, ConfigError,  # noqa: E402
                         Reader, State, main, project_of)

LISTS = Path(__file__).resolve().parent / "protected-paths"
MAC = sys.platform == "darwin"
LEVELS = ("protect-all", "protect-folder", "allow-inside")
DELETERS = {"rm", "rmdir", "unlink", "grm"}

PYTHON_RM = re.compile(r"(?:system|popen|run|call|Popen|check_\w+)\(\s*(?:f?['\"]\s*(?:sudo\s+)?rm\s+-\w*[rR]"
                       r"|\[\s*['\"]rm['\"]\s*,\s*['\"]-\w*[rR])")
PYTHON_DELETE = re.compile(r"\brmtree\(|" + PYTHON_RM.pattern)
SHELL_DELETE = re.compile(r"(?<!git )\brm\s+(?:[^\s;&|]+\s+)*?(?:-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)(?=\s|$)"
                          r"|\bfind\b.*\s-delete\b|\bfind\b.*-exec\w*\s+(?:\S*/)?rm\b")


# --- protected paths ---------------------------------------------------------------------------

def split(path):
    """The parts of a path, in lower case on macOS, where file names ignore case."""
    return [p.lower() if MAC else p for p in path.split("/") if p]


class Rules:
    def __init__(self, folder=LISTS, home=None):
        self.home = os.path.normpath(home or os.path.expanduser("~"))
        self.homes = [split(self.home), split(os.path.realpath(self.home))]
        self.rules, self.names = [], []
        for name in ("common.txt", "mac.txt" if MAC else "linux.txt", "company.txt"):
            try:
                lines = (folder / name).read_text(encoding="utf-8").splitlines()
            except (OSError, ValueError) as e:
                raise ConfigError(f"protected-paths: cannot read {name}: {e}")
            for number, line in enumerate(lines, 1):
                words = line.split("#")[0].split()
                if not words:
                    continue
                if len(words) != 2 or words[0] not in LEVELS:
                    raise ConfigError(f"protected-paths: {name} line {number} is not \"<level> <path>\"")
                self.add(words[0], words[1], f"{name} line {number}")
            if name != "company.txt" and not self.rules:
                raise ConfigError(f"protected-paths: {name} has no paths")

    def add(self, level, path, where):
        if "/" not in path and path != "~" and not path.startswith("$"):
            if level != "protect-all":
                raise ConfigError(f"protected-paths: {where}: a name without / must be protect-all")
            self.names.append(split(path)[0])
            return
        if path.startswith("$"):
            name, _, rest = path[1:].partition("/")
            value = os.environ.get(name)
            if not value:
                return
            path = os.path.join(value, rest)
        elif path == "~" or path.startswith("~/"):
            path = self.home + path[1:]
        if not path.startswith("/"):
            raise ConfigError(f"protected-paths: {where}: not an absolute path")
        fixed, star, rest = path.partition("*")
        real = os.path.realpath(fixed) + ("/" + star + rest if star else "")
        for parts in (split(path), split(real)):
            # A temporary folder that is the home folder or above it would switch the guard off.
            if level == "allow-inside" and any(h[:len(parts)] == parts for h in self.homes):
                continue
            if (level, parts) not in self.rules:
                self.rules.append((level, parts))

    @staticmethod
    def same(rule, part):
        if rule == "*":
            return True
        if not GLOB_RE.search(part):
            return rule == part
        if rule.startswith(".") and not part.startswith("."):
            return False
        return fnmatch.fnmatchcase(rule, part.translate(TO_GLOB))

    def named(self, parts):
        return any(self.same(n, p) for n in self.names for p in parts)

    def decide(self, parts, mode):
        """Return the level that applies to a path, or None.

        mode: "self" deletes the path, "empty" everything in it, "some" a part of what is in it.
        """
        best, level = (-1, -1, False), None
        for rule_level, rule in self.rules:
            n = len(rule)
            if not all(self.same(r, p) for r, p in zip(rule, parts)):
                continue
            if n > len(parts):
                if rule_level != "allow-inside" and mode != "some" and "*" not in rule:
                    return "protect-all"   # the target contains a protected path
                continue
            if rule_level == "protect-all" and "*" in rule and any(parts[:n] == h[:n] for h in self.homes):
                continue   # /home/* is about other people
            if rule_level == "protect-folder" and (n != len(parts) or mode == "some"):
                continue
            if rule_level == "allow-inside" and n == len(parts) and mode == "self":
                continue
            key = (n, n - rule.count("*"), rule_level != "allow-inside")
            if key > best:
                best, level = key, rule_level
        return level


# --- the check ---------------------------------------------------------------------------------

class Checker(Reader):
    COMMANDS = DELETERS | {"find", "xargs", "git", "rsync", "ssh", "cat", "tee"}
    RISKY = re.compile(r"\b(rm|rmdir|unlink|rmtree)\b|-delete\b")

    def __init__(self, cwd, home=None, lists=LISTS):
        super().__init__(cwd, home)
        self.lists = lists
        self._rules = None
        self.project = project_of(self.cwd, self.home)

    @property
    def rules(self):
        if self._rules is None:
            self._rules = Rules(self.lists, self.home)
        return self._rules

    # -- paths --

    def target(self, command, word, mode, st):
        """Check one path that a command deletes."""
        if not word:
            return
        label = f"{command} {word}"
        if UNKNOWN in word:
            self.skip(label, NOT_KNOWN)
            return
        for cwd in (st.cwds if not word.startswith("/") else ["/"]):
            if cwd is None:
                self.skip(label, "the folder it runs in is not known")
                continue
            why = self.judge(os.path.join(cwd, word), mode)
            if why:
                self.skip(label, why)

    def judge(self, path, mode):
        """Why this path may not be deleted, or None."""
        parts = path.split("/")
        first = next((i for i, p in enumerate(parts) if GLOB_RE.search(p)), None)
        if first is None:
            if mode != "self" or parts[-1] in ("", ".", ".."):
                real = os.path.realpath(path)
            else:   # deleting a link leaves what it points to
                real = os.path.join(os.path.realpath(os.path.dirname(path)), parts[-1])
            checks = [(os.path.normpath(path), real, mode)]
        else:
            rest = [p for p in parts[first:] if p not in ("", ".")]
            if ".." in rest:
                return NOT_KNOWN
            base = "/".join(parts[:first]) or "/"
            real = os.path.realpath(base)
            tail = "/".join(rest)
            checks = [(os.path.normpath(base) + "/" + tail, real.rstrip("/") + "/" + tail, mode)]
            if len(rest) == 1 and not rest[0].translate(TO_GLOB).strip("*?[].!^"):
                checks.append((os.path.normpath(base), real, "empty"))
        for literal, real, how in checks:
            why = self.judge_one(literal, real, how)
            if why:
                return why
        return None

    def judge_one(self, literal, real, mode):
        parts = split(real)
        levels = [self.rules.decide(split(literal), mode), self.rules.decide(parts, mode)]
        if any(level and level != "allow-inside" for level in levels):
            return "protected folder"
        if levels[1] == "allow-inside":
            return None
        if self.rules.named(parts):
            return "protected folder"
        project = split(self.project) if self.project else None
        if project is None or parts[:len(project)] != project:
            return "outside the project and temporary folders"
        if parts == project and mode != "some":
            return "the whole project folder"
        if mode == "self":
            found = [real]
            if GLOB_RE.search(real):
                pattern = "".join(x.translate(TO_GLOB) if GLOB_RE.match(x) else glob.escape(x) for x in real)
                found = itertools.islice(glob.iglob(pattern), 1000)
            if any(os.path.lexists(os.path.join(f, ".git")) and not os.path.islink(f) for f in found):
                return "contains a git repository"
        return None

    # -- commands --

    def handle(self, name, args, redirects, pipeline, st):
        if name in DELETERS:
            self.delete(name, args, st)
        elif name == "find":
            self.find(args, st)
        elif name == "xargs":
            self.xargs(args, pipeline, st)
        elif name == "git":
            self.git(args, st)
        elif name == "rsync":
            self.rsync(args, st)
        elif name == "ssh":
            self.ssh(args)
        else:   # cat, tee
            bodies = [r[1] for r in redirects if r[0] == "<<"]
            files = [w for op, a in redirects if op in (">", ">>", ">|") for w in self.expand(a, st)]
            files += [a for a in args if not a.startswith("-")] if name == "tee" else []
            for path in files:
                for body in bodies:
                    self.written(path, body.splitlines(), body)

    def delete(self, name, args, st, extra=()):
        """Check rm and its relatives. extra holds (path, mode) pairs from find or xargs."""
        options = True
        for a in args:
            if options and a == "--":
                options = False
            elif options and a == "--no-preserve-root":
                self.skip(f"{name} {a}", "this option switches off the protection of /")
            elif not (options and a.startswith("-") and a != "-"):
                self.target(name, a, "self", st)
        for path, mode in extra:
            self.target(name, path, mode, st)

    @staticmethod
    def find_targets(args):
        """The (path, mode) pairs a find command selects."""
        while args and args[0] in ("-H", "-L", "-P", "-E"):
            args = args[1:]
        end = next((i for i, a in enumerate(args) if a[:1] in ("-", "(", "!")), len(args))
        paths, tests = args[:end] or ["."], args[end:]
        names = [tests[i + 1].translate(TO_GLOB) for i, t in enumerate(tests[:-1])
                 if t in ("-name", "-iname", "-path", "-ipath") and (not i or tests[i - 1] not in ("!", "-not"))]
        if any(UNKNOWN in n for n in names):
            return [(UNKNOWN, "self")]
        names = [n for n in names if re.sub(r"[*.?/]", "", n)]
        if any(fnmatch.fnmatchcase(".git", part) for n in names for part in n.split("/") if part.strip("*")):
            return [(p.rstrip("/") + "/.git", "self") for p in paths]
        if names or {"-regex", "-iregex", "-empty"} & set(tests):
            return [(p, "some") for p in paths]
        return [(p, mode) for p in paths for mode in ("self", "empty")]

    def find(self, args, st):
        targets = self.find_targets(args)
        if "-delete" in args:
            for path, mode in targets:
                self.target("find -delete", path, mode, st)
        for i, a in enumerate(args):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                rest = args[i + 1:]
                end = next((j for j, x in enumerate(rest) if x in (";", "+")), len(rest))
                self.per_item(rest[:end], targets, st)

    def per_item(self, argv, targets, st):
        """Check a command that find or xargs runs for each item."""
        while argv and os.path.basename(argv[0]) in WRAPPERS:
            argv = argv[1:]
        if not argv:
            return
        name = os.path.basename(argv[0])
        if name in DELETERS:
            self.delete(name, [a for a in argv[1:] if "{}" not in a], st, targets)
        elif name in SHELLS:
            inner = st.copy()
            self.shell([a.replace("{}", UNKNOWN) for a in argv[1:]], [], [], inner)

    def xargs(self, args, pipeline, st):
        start = next((i for i, a in enumerate(args) if os.path.basename(a) in DELETERS | SHELLS | WRAPPERS), None)
        if start is None:
            return
        targets = [(UNKNOWN, "self")]
        if len(pipeline) > 1:
            name, source = pipeline[0]
            paths = [a for a in source if not a.startswith("-")]
            if name == "find":
                targets = self.find_targets(source)
            elif name == "echo":
                targets = [(a, "self") for a in paths]
            elif name == "git" and source[:1] == ["ls-files"]:
                targets = [(".", "some")]
            elif name == "ls":
                targets = [(a, "empty") for a in paths or ["."]]
        rest = args[start:]
        for i, a in enumerate(args[:start]):
            mark = args[i + 1] if a == "-I" else a[2:] if a.startswith("-I") else ""
            if mark:
                rest = [x.replace(mark, "{}") for x in rest]
        self.per_item(rest, targets, st)

    def git(self, args, st):
        st = st.copy()
        while args and args[0].startswith("-"):
            if args[0] == "-C" and len(args) > 1:
                self.cd([args[1]], st)
            args = args[2:] if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else args[1:]
        if not args or args[0] != "clean":
            return
        short = "".join(a[1:] for a in args[1:] if re.match(r"-[a-zA-Z]+$", a))
        deletes = set("fi") & set(short) or {"--force", "--interactive"} & set(args)
        if "n" in short or "--dry-run" in args or not deletes:
            return
        for cwd in st.cwds:
            if cwd is None or self.rules.decide(split(os.path.realpath(cwd)), "some") != "allow-inside":
                self.skip("git clean", "deletes files that git cannot bring back")

    def rsync(self, args, st):
        mirror = any(a.startswith("--del") for a in args)
        move = "--remove-source-files" in args
        if "--dry-run" in args or any(re.match(r"-[a-zA-Z]*n[a-zA-Z]*$", a) for a in args):
            return
        paths = [a for a in args if not a.startswith("-")]
        for path in (paths[:-1] if move else []) + (paths[-1:] if mirror else []):
            if re.match(r"[^/]+:", path):
                self.skip(f"rsync {path}", "deletes on another computer")
            else:
                self.target("rsync --delete", path, "empty", st)

    def ssh(self, args):
        start = next((i for i, a in enumerate(args) if re.search(r"\b(rm|rmdir|unlink|find|rsync|clean)\b", a)), None)
        if start is None:
            return
        probe = Checker("/", self.home, self.lists)
        probe.nested(" ".join(args[start:]), State([None]))
        if probe.skips:
            self.skip("ssh: " + probe.skips[0][0], "deletes on another computer")

    def python(self, text, st):
        """Check Python code given on the command line."""
        for m in re.finditer(r"\brmtree\(\s*(?:(['\"])(.*?)\1\s*[,)])?", text):
            self.target("rmtree", UNKNOWN if m.group(2) is None else m.group(2), "self", st)
        if PYTHON_RM.search(text):
            self.skip("rm from Python code", NOT_KNOWN)

    # -- new script text --

    def written(self, path, added, full):
        """Refuse new recursive deletes in a script."""
        name = os.path.basename(path)
        existing = ""
        try:
            with open(os.path.join(self.cwd, path), encoding="utf-8") as f:
                existing = f.read(1_000_000)
        except (OSError, ValueError):
            pass
        first = (full if full.startswith("#!") else existing).split("\n", 1)[0]
        python = name.endswith(".py") or (first.startswith("#!") and "python" in first)
        shell = name.endswith((".sh", ".bash", ".zsh", ".ksh", ".mk")) or \
            name.lower() in ("makefile", "gnumakefile", "justfile") or \
            bool(re.match(r"#!.*\b(ba|z|da|k)?sh\b", first))
        if not (python or shell):
            return
        old = set(existing.splitlines())
        for line in added:
            if line in old or line.lstrip().startswith("#"):
                continue
            found = PYTHON_DELETE.search(line) if python else SHELL_DELETE.search(line)
            if found and not self.own_temporary(line, existing + "\n" + full, python):
                self.skip(f"{name}: {line.strip()[:120]}", "recursive delete in a script; delete named files instead")

    @staticmethod
    def own_temporary(line, text, python):
        """Whether the line deletes only folders that the same script made with mktemp."""
        if python:
            m = re.search(r"rmtree\(\s*([A-Za-z_][\w.]*)\s*[,)]", line)
            return bool(m and re.search(re.escape(m.group(1)) + r"\s*=\s*(tempfile\.)?mkdtemp\(", text))
        m = re.search(r"\brm\s+(?:-\S+\s+)+((?:\"?\$\{?\w+\}?\"?\s*)+)(?:['\"]|$|[;&|}])", line)
        names = re.findall(r"\$\{?(\w+)", m.group(1)) if m else []
        return bool(names) and all(re.search(rf"\b{n}=\"?(\$\(|`)\s*mktemp\b", text) for n in names)


# --- hook --------------------------------------------------------------------------------------

def patches(text):
    """Yield (action, path, added lines) for each file of an apply_patch text."""
    current = None
    for line in text.splitlines():
        m = re.match(r"\*\*\* (Add|Update|Delete) File: (.+)", line)
        if m:
            if current:
                yield current
            current = (m.group(1), m.group(2).strip(), [])
        elif current and line.startswith("+"):
            current[2].append(line[1:])
    if current:
        yield current


def check(tool, data, checker):
    """Fill checker.skips for one tool call."""
    if tool == "Bash":
        checker.check_shell(data.get("command"))
    elif tool == "apply_patch":
        for action, path, added in patches(data.get("command") or ""):
            if action == "Delete":
                checker.target("delete", path, "self", State([checker.cwd]))
            else:
                checker.written(path, added, "\n".join(added))
    elif tool in ("Write", "Edit", "MultiEdit"):
        edits = data.get("edits") or [data]
        new = "\n".join(str(e.get("new_string") or e.get("content") or "") for e in edits)
        old = set("\n".join(str(e.get("old_string") or "") for e in edits).splitlines())
        checker.written(data.get("file_path") or "", [x for x in new.splitlines() if x not in old], new)


def check_call(tool, data, cwd):
    checker = Checker(cwd)
    check(tool, data, checker)
    return checker.skips


if __name__ == "__main__":
    sys.exit(main("guard_rm", check_call))

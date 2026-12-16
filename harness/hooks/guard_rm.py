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
import json
import os
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path

LISTS = Path(__file__).resolve().parent / "protected-paths"
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "harness/skipped"
MAC = sys.platform == "darwin"
LEVELS = ("protect-all", "protect-folder", "allow-inside")
MAX_SCRIPT_DEPTH = 2
MAX_VALUES = 64

# Private-use characters inside an expanded word: an unknown part, and unquoted glob characters.
UNKNOWN = chr(0xE000)
GLOBS = {"*": chr(0xE001), "?": chr(0xE002), "[": chr(0xE003)}
GLOB_RE = re.compile("[" + "".join(GLOBS.values()) + "]")
TO_GLOB = {ord(v): k for k, v in GLOBS.items()}

SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
WRAPPERS = {"sudo", "doas", "env", "nice", "nohup", "command", "builtin", "exec", "time", "ionice",
            "timeout", "gtimeout", "stdbuf", "setsid", "caffeinate", "busybox"}
DELETERS = {"rm", "rmdir", "unlink", "grm"}
KNOWN = DELETERS | SHELLS | {"find", "xargs", "git", "rsync", "ssh", "eval", "source", ".", "python", "python3"}
OPEN = {"if", "while", "until", "case", "for", "select"}
CLOSE = {"fi", "done", "esac"}
KEYWORDS = OPEN | CLOSE | {"then", "else", "elif", "do", "!", "{", "}"}
REDIRECT = re.compile(r"&>>|&>|<<<|<<-|<<|<>|<&|>&|>>|>\||<|>")
OPERATOR = re.compile(r"&&|\|\||\|&|;;|[;&|()\n]")
ASSIGN = re.compile(r"([A-Za-z_]\w*)(\+?)=")
HAS_DELETE = re.compile(r"\b(rm|rmdir|unlink|rmtree)\b|-delete\b")

PYTHON_RM = re.compile(r"(?:system|popen|run|call|Popen|check_\w+)\(\s*(?:f?['\"]\s*(?:sudo\s+)?rm\s+-\w*[rR]"
                       r"|\[\s*['\"]rm['\"]\s*,\s*['\"]-\w*[rR])")
PYTHON_DELETE = re.compile(r"\brmtree\(|" + PYTHON_RM.pattern)
SHELL_DELETE = re.compile(r"(?<!git )\brm\s+(?:[^\s;&|]+\s+)*?(?:-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)(?=\s|$)"
                          r"|\bfind\b.*\s-delete\b|\bfind\b.*-exec\w*\s+(?:\S*/)?rm\b")

NOT_KNOWN = "the path is only known when the command runs"


class ListError(Exception):
    """A protected-paths file is missing or broken."""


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
                raise ListError(f"cannot read {name}: {e}")
            for number, line in enumerate(lines, 1):
                words = line.split("#")[0].split()
                if not words:
                    continue
                if len(words) != 2 or words[0] not in LEVELS:
                    raise ListError(f"{name} line {number} is not \"<level> <path>\"")
                self.add(words[0], words[1], f"{name} line {number}")
            if name != "company.txt" and not self.rules:
                raise ListError(f"{name} has no paths")

    def add(self, level, path, where):
        if "/" not in path and path != "~" and not path.startswith("$"):
            if level != "protect-all":
                raise ListError(f"{where}: a name without / must be protect-all")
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
            raise ListError(f"{where}: not an absolute path")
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


# --- shell text --------------------------------------------------------------------------------

def closing(text, i):
    """Index of the ) that closes a ( before position i."""
    depth = 1
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
        elif c == "'":
            i = text.index("'", i + 1)
        elif c == '"':
            i += 1
            while text[i] != '"':
                if text[i] == "\\":
                    i += 1
                elif text.startswith("$(", i):
                    i = closing(text, i + 2)
                i += 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    raise ValueError("missing )")


def dollar(text, i, quoted):
    """Read the $ or ` expansion at i. Return (atom, next index)."""
    if text[i] == "`":
        end = i + 1
        while text[end] != "`":
            end += 2 if text[end] == "\\" else 1
        return ("sub", text[i + 1:end].replace("\\`", "`"), quoted), end + 1
    if text.startswith("$((", i):
        return ("char", "0", False), closing(text, i + 2) + 1
    if text.startswith("$(", i):
        end = closing(text, i + 2)
        return ("sub", text[i + 2:end], quoted), end + 1
    if text.startswith("${", i):
        end, depth = i + 2, 1
        while depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        return ("var", text[i + 2:end - 1], quoted), end
    m = re.compile(r"\$([A-Za-z_]\w*|[0-9@*#?$!-])").match(text, i)
    if m:
        return ("var", m.group(1), quoted), m.end()
    return ("char", "$", False), i + 1


def lex(text):
    """Split shell text into ("op", s), ("word", atoms) and ["redir", op, atoms or text] tokens.

    Raises ValueError or IndexError when the text does not parse.
    """
    tokens, word, pending, redirect = [], None, [], None
    i, n = 0, len(text)

    def finish():
        nonlocal word, redirect
        if word is None:
            return
        if redirect is None:
            tokens.append(("word", word))
        elif redirect in ("<<", "<<-"):
            token = ["redir", "<<", ""]
            tokens.append(token)
            pending.append((token, "".join(a[1] for a in word), redirect == "<<-"))
        else:
            tokens.append(["redir", redirect, word])
        word = redirect = None

    while i < n:
        c = text[i]
        if c == "\\":
            if text[i + 1] != "\n":
                word = (word or []) + [("char", text[i + 1], False)]
            i += 2
        elif c == "'" or text.startswith("$'", i):
            start = text.index("'", i) + 1
            end = text.index("'", start)
            word = (word or []) + [("char", x, False) for x in text[start:end]]
            i = end + 1
        elif c == '"':
            word, i = word or [], i + 1
            while text[i] != '"':
                if text[i] == "\\" and text[i + 1] in '$`"\\\n':
                    if text[i + 1] != "\n":
                        word.append(("char", text[i + 1], False))
                    i += 2
                elif text[i] in "$`":
                    atom, i = dollar(text, i, True)
                    word.append(atom)
                else:
                    word.append(("char", text[i], False))
                    i += 1
            i += 1
        elif c in "$`":
            atom, i = dollar(text, i, False)
            word = (word or []) + [atom]
        elif c in " \t\r":
            finish()
            i += 1
        elif c == "#" and word is None:
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith(("<(", ">("), i):
            end = closing(text, i + 2)
            word = (word or []) + [("sub", text[i + 2:end], True)]
            i = end + 1
        elif c in "<>" or text.startswith("&>", i):
            if word and all(a[0] == "char" and a[1].isdigit() for a in word):
                word = None
            finish()
            m = REDIRECT.match(text, i)
            redirect, i = m.group(), m.end()
        elif c in ";&|()\n":
            finish()
            m = OPERATOR.match(text, i)
            tokens.append(("op", m.group()))
            i = m.end()
            if c == "\n":
                for token, end_word, tabs in pending:
                    lines = []
                    while i < n:
                        stop = text.find("\n", i)
                        stop = n if stop < 0 else stop
                        line, i = text[i:stop], stop + 1
                        if (line.lstrip("\t") if tabs else line) == end_word:
                            break
                        lines.append(line)
                    token[2] = "\n".join(lines)
                pending = []
        else:
            word = (word or []) + [("char", c, True)]
            i += 1
    finish()
    return tokens


def plain(atoms):
    """The text of a word without expansions, or None."""
    return "".join(a[1] for a in atoms) if all(a[0] == "char" for a in atoms) else None


def braces(atoms):
    """Expand {a,b} into several words."""
    depth, start, cuts = 0, None, []
    for i, atom in enumerate(atoms):
        if atom[0] != "char" or not atom[2]:
            continue
        if atom[1] == "{":
            if not depth:
                start, cuts = i, []
            depth += 1
        elif atom[1] == "," and depth == 1:
            cuts.append(i)
        elif atom[1] == "}" and depth:
            depth -= 1
            if not depth:
                if cuts:
                    edges = [start] + cuts + [i]
                    return [w for a, b in zip(edges, edges[1:])
                            for w in braces(atoms[:start] + atoms[a + 1:b] + atoms[i + 1:])]
                if ".." in "".join(a[1] for a in atoms[start:i] if a[0] == "char"):
                    return braces(atoms[:start] + [("char", "*", True)] + atoms[i + 1:])
    return [atoms]


class State:
    """What is known about the shell at one point of a command."""

    def __init__(self, cwds, env=None):
        self.cwds = cwds          # possible working folders; None is an unknown one
        self.env = env or {}      # name -> possible values
        self.old_cwds = None      # still possible if a cd did not run or failed
        self.conditional = 0
        self.errexit = False
        self.scripts = 0

    def copy(self):
        new = State(list(self.cwds), dict(self.env))
        new.old_cwds, new.conditional = self.old_cwds, self.conditional
        new.errexit, new.scripts = self.errexit, self.scripts
        return new


# --- the check ---------------------------------------------------------------------------------

class Checker:
    def __init__(self, cwd, home=None, lists=LISTS):
        self.cwd = cwd
        self.lists = lists
        self.home = os.path.normpath(home or os.path.expanduser("~"))
        self.skips = []
        self._rules = None
        self.project = self.find_project()

    @property
    def rules(self):
        if self._rules is None:
            self._rules = Rules(self.lists, self.home)
        return self._rules

    def find_project(self):
        """The git folder around cwd, else cwd. None for the home folder and anything above it."""
        cwd = os.path.realpath(self.cwd)
        home = os.path.realpath(self.home)

        def usable(path):
            return path != "/" and not (home + "/").startswith(path + "/")
        path = cwd
        while usable(path):
            if os.path.lexists(os.path.join(path, ".git")):
                return path
            path = os.path.dirname(path)
        return cwd if usable(cwd) else None

    def skip(self, what, why):
        item = (what.translate(TO_GLOB).replace(UNKNOWN, "<unknown>"), why)
        if item not in self.skips:
            self.skips.append(item)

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

    # -- expansion --

    def value(self, text, st):
        """Possible values of $text or ${text}."""
        m = re.match(r"([A-Za-z_]\w*|[0-9@*#?$!-])(\[[^\]]*\])?(.*)$", text, re.S)
        if not m:
            return [UNKNOWN]
        name, index, rest = m.groups()
        if name == "BASH_SOURCE":
            name, index = "0", None
        if index:
            return [UNKNOWN]
        if name in "#?$!-" or name in ("RANDOM", "UID", "EUID", "PPID", "SECONDS"):
            return ["0"]
        if name in st.env:
            values = st.env[name]
        elif name == "PWD":
            values = [UNKNOWN if c is None else c for c in st.cwds]
        elif name == "HOME":
            values = [self.home]
        elif name in os.environ:
            values = [os.environ[name]]
        else:
            values = None
        if rest[:2] in (":-", ":=") or rest[:1] in ("-", "="):
            default = lex(rest.lstrip(":")[1:])
            other = self.expand(default[0][1], st) if len(default) == 1 and default[0][0] == "word" else \
                [UNKNOWN if default else ""]
            return other if values is None else [v or o for v in values for o in other]
        if values is None:
            return [UNKNOWN]
        if not rest or rest[:2] == ":?" or rest[:1] == "?":
            return values
        m = re.match(r"(%%?|##?)([^*?\[$`\"'\\]+)$", rest)
        if m:
            cut = m.group(2)
            if m.group(1)[0] == "%":
                return [v[:-len(cut)] if v.endswith(cut) else v for v in values]
            return [v[len(cut):] if v.startswith(cut) else v for v in values]
        return [UNKNOWN]

    def expand(self, atoms, st):
        """Every text a word can become."""
        out = []
        for word in braces(atoms):
            lone = len(word) == 1 and word[0][0] != "char" and not word[0][2]
            values = [""]
            if word and word[0] == ("char", "~", True):
                end = next((i for i, a in enumerate(word) if a[:2] == ("char", "/")), len(word))
                user = plain(word[1:end])
                values = [self.home if user == "" else os.path.expanduser("~" + user) if user else UNKNOWN]
                word = word[end:]
            for atom in word:
                if atom[0] == "char":
                    more = [GLOBS.get(atom[1], atom[1]) if atom[2] else atom[1]]
                elif atom[0] == "var":
                    more = self.value(atom[1], st)
                else:
                    more = self.output(atom[1], st)
                if atom[0] != "char" and not atom[2]:
                    more = ["".join(GLOBS.get(c, c) for c in v) for v in more]
                values = [a + b for a in values for b in more]
                if len(values) > MAX_VALUES:
                    values = [UNKNOWN]
            out += [w for v in values for w in v.split()] if lone else values
        return out

    def output(self, text, st):
        """Possible outputs of $(text), for a few commands that print paths."""
        st = st.copy()
        result = [UNKNOWN]
        for words, _, before in self.commands(lex(text)):
            if before in ("|", "|&"):
                return [UNKNOWN]
            argv = [w for a in words for w in self.expand(a, st)] if isinstance(words, list) else []
            if not argv:
                continue
            name, args = argv[0], argv[1:]
            paths = [a for a in args if not a.startswith("-")]
            result = [UNKNOWN]
            if name == "cd":
                self.cd(args, st)
            elif name == "pwd":
                result = [UNKNOWN if c is None else c for c in st.cwds]
            elif name == "mktemp":
                result = self.mktemp(args, st)
            elif name == "echo":
                result = [" ".join(args)]
            elif name == "git" and args == ["rev-parse", "--show-toplevel"]:
                result = [c and Checker(c, self.home).project or UNKNOWN for c in st.cwds]
            elif any(UNKNOWN in p for p in paths):
                pass
            elif name == "dirname" and paths:
                result = [os.path.dirname(p) or "." for p in paths]
            elif name == "basename" and len(paths) == 1:
                result = [os.path.basename(paths[0])]
            elif name in ("realpath", "readlink") and len(paths) == 1:
                result = [UNKNOWN if c is None else os.path.realpath(os.path.join(c, paths[0])) for c in st.cwds]
        return result

    @staticmethod
    def mktemp(args, st):
        folder, template = None, None
        args = iter(args)
        for a in args:
            if a == "-p":
                folder = next(args, None)
            elif a.startswith("--tmpdir="):
                folder = a[9:]
            elif a == "-t":
                next(args, None)
            elif not a.startswith("-"):
                template = a
        if folder:
            return [os.path.join(folder, template or "tmp.0")]
        if template and "/" not in template:
            return [UNKNOWN if c is None else os.path.join(c, template) for c in st.cwds]
        return [template or os.path.join(tempfile.gettempdir(), "tmp.0")]

    # -- commands --

    @staticmethod
    def commands(tokens):
        """Yield (words, redirects, operator before); words is "(" or ")" at the edge of a subshell."""
        words, redirects, before = [], [], "\n"
        for token in tokens + [("op", "\n")]:
            if token[0] == "word":
                words.append(token[1])
            elif token[0] == "redir":
                redirects.append((token[1], token[2]))
            else:
                op = token[1]
                if words or redirects:
                    yield words, redirects, before
                words, redirects = [], []
                if op in ("(", ")"):
                    yield op, [], before
                    op = "\n"
                before = op

    def run(self, text, st):
        """Check every command of a shell text. Changes st the way the text would."""
        stack, pipeline = [], []
        for words, redirects, before in self.commands(lex(text)):
            if words == "(":
                stack.append(st.copy())
                continue
            if words == ")":
                if stack:
                    st.__dict__.update(stack.pop().__dict__)
                continue
            if before not in ("|", "|&"):
                pipeline = []
            if st.old_cwds is not None and before != "&&":
                st.cwds = st.cwds + [c for c in st.old_cwds if c not in st.cwds]
                st.old_cwds = None
            for atoms in words + [r[1] for r in redirects if isinstance(r[1], list)]:
                for atom in atoms:
                    if atom[0] == "sub":
                        self.run(atom[1], st.copy())
            self.simple(words, redirects, before, pipeline, st)

    def simple(self, words, redirects, before, pipeline, st):
        while words and plain(words[0]) in KEYWORDS:
            key = plain(words[0])
            words = words[1:]
            if key in OPEN:
                st.conditional += 1
            elif key in CLOSE:
                st.conditional = max(0, st.conditional - 1)
            if key == "case":
                return
            if key in ("for", "select"):
                name = plain(words[0]) if words else None
                if name:
                    values = [v for w in words[2:] for v in self.expand(w, st)]
                    st.env[name] = values if 0 < len(values) <= MAX_VALUES else [UNKNOWN]
                return
        if words and plain(words[0]) == "function":
            return
        unsure = bool(st.conditional) or before in ("&&", "||")
        while words and self.assign(words[0], st, unsure):
            words = words[1:]
        argv = [w for a in words for w in self.expand(a, st)]
        if not argv:
            return
        name, args = os.path.basename(argv[0]) or argv[0], argv[1:]
        if name in ("export", "local", "declare", "readonly", "typeset"):
            for word in words[1:]:
                self.assign(word, st, unsure)
            return
        pipeline.append((name, args))
        self.command(argv[0], args, redirects, unsure, pipeline, st)

    def assign(self, atoms, st, unsure):
        head = "".join(a[1] if a[0] == "char" and a[2] else "\0" for a in atoms)
        m = ASSIGN.match(head)
        if not m:
            return False
        # An assignment does not split words.
        rest = [a if a[0] == "char" else (a[0], a[1], True) for a in atoms[m.end():]]
        values = [UNKNOWN] if m.group(2) else self.expand(rest, st)
        if unsure and m.group(1) in st.env:
            values = values + [v for v in st.env[m.group(1)] if v not in values]
        st.env[m.group(1)] = values
        return True

    def command(self, program, args, redirects, unsure, pipeline, st):
        name = os.path.basename(program) or program
        if name in WRAPPERS:
            for i, a in enumerate(args):
                if os.path.basename(a) in KNOWN or ("/" in a and not a.startswith("-") and self.script_path(a, st)):
                    self.command(a, args[i + 1:], redirects, unsure, pipeline, st)
                    return
            return
        bodies = [r[1] for r in redirects if r[0] == "<<"]
        if name in ("cd", "pushd"):
            old = st.cwds
            found = self.cd(args, st)
            if unsure or not (found or st.errexit):
                st.old_cwds = old
        elif name == "popd":
            st.cwds = [None]
        elif name == "set":
            st.errexit = st.errexit or "errexit" in args or any(re.match(r"-[a-z]*e", a) for a in args)
            if "--" in args:
                self.positional(args[args.index("--") + 1:], st)
        elif name in ("read", "mapfile", "readarray"):
            for a in args:
                st.env[a] = [UNKNOWN]
        elif name in DELETERS:
            self.delete(name, args, st)
        elif name == "find":
            self.find(args, st)
        elif name == "xargs":
            self.xargs(args, pipeline, st)
        elif name == "git":
            self.git(args, st)
        elif name == "rsync":
            self.rsync(args, st)
        elif name == "eval":
            self.nested(" ".join(args), st)
        elif name == "trap" and args:
            self.nested(args[0], st.copy())
        elif name == "ssh":
            self.ssh(args)
        elif name in SHELLS:
            self.shell(args, bodies, pipeline, st)
        elif name in ("source", ".") and args:
            self.script(args[0], args[1:], st, shell=True, sourced=True)
        elif re.match(r"python[\d.]*$", name):
            if "-c" in args[:-1]:
                bodies = [args[args.index("-c") + 1]]
            elif args and args[0] != "-":
                bodies = []
            for body in bodies:
                self.python(body, st)
        elif name in ("cat", "tee") and bodies:
            files = [w for op, a in redirects if op in (">", ">>", ">|") for w in self.expand(a, st)]
            files += [a for a in args if not a.startswith("-")] if name == "tee" else []
            for path in files:
                for body in bodies:
                    self.written(path, body.splitlines(), body)
        elif "/" in program:
            self.script(program, args, st)

    def cd(self, args, st):
        """Move to the folder; return whether it exists."""
        names = [a for a in args if not re.match(r"-[LPe@]+$|--$", a)] or [self.home]
        moved = []
        for word in names:
            for cwd in st.cwds:
                if word == "-" or UNKNOWN in word or GLOB_RE.search(word) or (cwd is None and word[:1] != "/"):
                    path = None
                else:
                    path = os.path.normpath(os.path.join(cwd or "/", word))
                if path not in moved:
                    moved.append(path)
        st.cwds = moved
        return all(p is None or os.path.isdir(p) for p in moved)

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
        if "n" in short or "--dry-run" in args or not (set("fi") & set(short) or {"--force", "--interactive"} & set(args)):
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

    def nested(self, text, st):
        """Check shell text given as an argument. Unknown parts stay unknown."""
        self.run(text.translate(TO_GLOB), st)

    @staticmethod
    def positional(args, st):
        for key in [k for k in st.env if k.isdigit() and k != "0"]:
            del st.env[key]
        for i, a in enumerate(args, 1):
            st.env[str(i)] = [a]
        st.env["@"] = st.env["*"] = args or [""]

    def shell(self, args, bodies, pipeline, st):
        st = st.copy()
        i = 0
        while i < len(args) and args[i][:1] in ("-", "+") and len(args[i]) > 1:
            option = args[i]
            if re.match(r"-[a-zA-Z]*c$", option):
                if i + 1 < len(args):
                    self.positional(args[i + 3:], st)
                    self.nested(args[i + 1], st)
                return
            st.errexit = st.errexit or bool(re.match(r"-[a-zA-Z]*e", option))
            i += 2 if option in ("-o", "+o", "-O", "--rcfile", "--init-file") else 1
        if i < len(args) and args[i] != "-":
            self.script(args[i], args[i + 1:], st, shell=True)
            return
        for body in bodies:
            self.run(body, st)
        if not bodies and len(pipeline) > 1 and pipeline[-2][0] in ("echo", "printf"):
            self.nested(" ".join(pipeline[-2][1]), st)

    @staticmethod
    def script_path(word, st):
        for cwd in st.cwds:
            path = os.path.join(cwd or "/", word)
            if UNKNOWN not in path and not GLOB_RE.search(path) and os.path.isfile(path):
                return path
        return None

    def script(self, word, args, st, shell=False, sourced=False):
        """Check a shell script that a command runs."""
        path = self.script_path(word, st)
        if not path or st.scripts >= MAX_SCRIPT_DEPTH or os.path.getsize(path) > 1_000_000:
            return
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return   # not a text file
        first = text.split("\n", 1)[0]
        if first.startswith("#!"):
            if not re.search(r"\b(ba|z|da|k)?sh\b", first):
                return
        elif not (shell or path.endswith((".sh", ".bash", ".zsh"))):
            return
        inner = st if sourced else st.copy()
        inner.scripts += 1
        if not sourced:
            inner.conditional, inner.old_cwds = 0, None
            inner.errexit = bool(re.search(r"^#!.*\s-\w*e", first))
            inner.env["0"] = [path]
            self.positional(args, inner)
        before = len(self.skips)
        try:
            self.run(text, inner)
        except (ValueError, IndexError, RecursionError):
            if HAS_DELETE.search(text):
                self.skip("script", "it has a delete and cannot be read")
        self.skips[before:] = [(f"{word}: {what}", why) for what, why in self.skips[before:]]
        inner.scripts -= 1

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
        command = data.get("command") or ""
        if isinstance(command, list):
            command = " ".join(shlex.quote(str(c)) for c in command)
        try:
            checker.run(command, State([checker.cwd]))
        except (ValueError, IndexError, RecursionError):
            if HAS_DELETE.search(command):
                checker.skip("command", "it has a delete and cannot be read")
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


def record(session, cwd, skips):
    """Keep the skips for report_skipped.py. A failure here must not let the command run."""
    try:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = re.sub(r"[^\w-]", "_", str(session or "unknown"))
        fd = os.open(STATE / f"{name}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            for what, why in skips:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "cwd": cwd,
                                    "what": what[:300], "why": why}, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"guard_rm: could not record the skip: {e}", file=sys.stderr)


def main():
    try:
        data = json.loads(sys.stdin.read())
        tool, inputs = data.get("tool_name"), data.get("tool_input") or {}
        cwd = data.get("cwd") or os.getcwd()
    except (ValueError, AttributeError):
        print("guard_rm: cannot read the hook input", file=sys.stderr)
        return 2
    checker = Checker(cwd)
    try:
        check(tool, inputs, checker)
    except ListError as e:
        checker.skips = [("every delete", f"protected-paths is broken: {e}")]
    except Exception as e:   # a bug here must not let a delete through
        checker.skips = [(str(tool), f"guard_rm failed: {type(e).__name__}: {e}")]
    if not checker.skips:
        return 0
    record(data.get("session_id"), cwd, checker.skips)
    print("guard_rm skipped this, nothing was run or written:", file=sys.stderr)
    for what, why in checker.skips:
        print(f"- {what}: {why}", file=sys.stderr)
    print("Do not delete it another way and do not ask the user now. Go on with the rest of the work "
          "and list this skip in your final message.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

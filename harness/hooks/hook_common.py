"""Shared by the guard hooks: reads shell commands without running them and records what was skipped.

This is not a hook. A guard subclasses Reader, names its commands in COMMANDS and checks them in
handle(); Reader follows cd, variables, subshells, bash -c, eval, trap and the scripts a command runs.
"""
import json
import os
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "harness/skipped"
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
BUILTINS = {"eval", "source", ".", "python", "python3"}
OPEN = {"if", "while", "until", "case", "for", "select"}
CLOSE = {"fi", "done", "esac"}
KEYWORDS = OPEN | CLOSE | {"then", "else", "elif", "do", "!", "{", "}"}
REDIRECT = re.compile(r"&>>|&>|<<<|<<-|<<|<>|<&|>&|>>|>\||<|>")
OPERATOR = re.compile(r"&&|\|\||\|&|;;|[;&|()\n]")
ASSIGN = re.compile(r"([A-Za-z_]\w*)(\+?)=")

NOT_KNOWN = "the path is only known when the command runs"
CANNOT_READ = "it has a command to check and cannot be read"


class ConfigError(Exception):
    """A file that a guard needs is missing or broken."""


def project_of(cwd, home):
    """The git folder around cwd, else cwd. None for the home folder and anything above it."""
    cwd = os.path.realpath(cwd)
    home = os.path.realpath(home)

    def usable(path):
        return path != "/" and not (home + "/").startswith(path + "/")
    path = cwd
    while usable(path):
        if os.path.lexists(os.path.join(path, ".git")):
            return path
        path = os.path.dirname(path)
    return cwd if usable(cwd) else None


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


# --- reading a command -------------------------------------------------------------------------

class Reader:
    COMMANDS = frozenset()     # command names that handle() checks
    RISKY = re.compile(r"$^")  # text that must not run when it cannot be read

    def __init__(self, cwd, home=None):
        self.cwd = cwd
        self.home = os.path.normpath(home or os.path.expanduser("~"))
        self.skips = []

    def skip(self, what, why):
        what = re.sub(r"//[^/@\s]*@", "//", what.translate(TO_GLOB).replace(UNKNOWN, "<unknown>"))
        if (what, why) not in self.skips:
            self.skips.append((what, why))

    def check_shell(self, command):
        """Check the command of a Bash tool call."""
        if isinstance(command, list):
            command = " ".join(shlex.quote(str(c)) for c in command)
        try:
            self.run(command or "", State([self.cwd]))
        except (ValueError, IndexError, RecursionError):
            if self.RISKY.search(command):
                self.skip("command", CANNOT_READ)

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
                result = [c and project_of(c, self.home) or UNKNOWN for c in st.cwds]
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
                if os.path.basename(a) in SHELLS | BUILTINS | self.COMMANDS or \
                        ("/" in a and not a.startswith("-") and self.script_path(a, st)):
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
        elif name == "eval":
            self.nested(" ".join(args), st)
        elif name == "trap" and args:
            self.nested(args[0], st.copy())
        elif name in SHELLS:
            self.shell(args, bodies, pipeline, st)
        elif name in ("source", ".") and args:
            self.script(args[0], args[1:], st, shell=True, sourced=True)
        elif name == "jflow.py":
            self.jflow_node(args, redirects, pipeline, st)
            if "/" in program:
                self.script(program, args, st)
        elif re.match(r"python[\d.]*$", name) and self.jflow_args(args) is not None:
            self.jflow_node(self.jflow_args(args), redirects, pipeline, st)
        elif re.match(r"python[\d.]*$", name):
            if "-c" in args[:-1]:
                bodies = [args[args.index("-c") + 1]]
            elif args and args[0] != "-":
                bodies = []
            for body in bodies:
                self.python(body, st)
        elif name in self.COMMANDS:
            self.handle(name, args, redirects, pipeline, st)
        elif "/" in program:
            self.script(program, args, st)

    @staticmethod
    def jflow_args(args):
        """The arguments after jflow.py when python runs it (`python3 -u x/jflow.py ...`,
        `python3 -m jflow ...`), else None."""
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-m":
                return args[i + 2:] if args[i + 1:i + 2] == ["jflow"] else None
            if a in ("-c", "-") or not a.startswith("-"):
                return args[i + 1:] if os.path.basename(a) == "jflow.py" else None
            i += 2 if a in ("-W", "-X", "-Q") else 1
        return None

    def jflow_node(self, args, redirects, pipeline, st):
        """`jflow.py node [--timeout N] NODE -- CMD` runs CMD on another machine: check it as
        `ssh NODE CMD`. Every word after NODE but a first `--` counts, whatever jflow makes of it."""
        if args[:1] != ["node"] or "ssh" not in self.COMMANDS:
            return
        rest = args[1:]
        while rest and rest[0].startswith("--timeout"):
            rest = rest[1:] if "=" in rest[0] else rest[2:]
        if len(rest) < 2:
            return
        words = rest[2:] if rest[1] == "--" else rest[1:]
        self.handle("ssh", [rest[0], *words], redirects, pipeline, st)

    def handle(self, name, args, redirects, pipeline, st):
        """Check one of COMMANDS."""
        raise NotImplementedError

    def python(self, text, st):
        """Check Python code given on the command line."""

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
            if self.RISKY.search(text):
                self.skip("script", CANNOT_READ)
        self.skips[before:] = [(f"{word}: {what}", why) for what, why in self.skips[before:]]
        inner.scripts -= 1


# --- hook --------------------------------------------------------------------------------------

def record(guard, session, cwd, skips):
    """Keep the skips for report_skipped.py. A failure here must not let the command run."""
    try:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = re.sub(r"[^\w-]", "_", str(session or "unknown"))
        fd = os.open(STATE / f"{name}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            for what, why in skips:
                f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "guard": guard,
                                    "cwd": cwd, "what": what[:300], "why": why}, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"{guard}: could not record the skip: {e}", file=sys.stderr)


def main(guard, check):
    """Run a PreToolUse guard. check(tool, tool_input, cwd) returns the (what, why) pairs to skip."""
    try:
        data = json.loads(sys.stdin.read())
        tool, inputs = data.get("tool_name"), data.get("tool_input") or {}
        cwd = data.get("cwd") or os.getcwd()
    except (ValueError, AttributeError):
        print(f"{guard}: cannot read the hook input", file=sys.stderr)
        return 2
    try:
        skips = check(tool, inputs, cwd)
    except ConfigError as e:
        skips = [("every command it checks", str(e))]
    except Exception as e:   # a bug in a guard must not let the command through
        skips = [(str(tool), f"{guard} failed: {type(e).__name__}: {e}")]
    if not skips:
        return 0
    record(guard, data.get("session_id"), cwd, skips)
    print(f"{guard} skipped this, nothing was run or written:", file=sys.stderr)
    for what, why in skips:
        print(f"- {what}: {why}", file=sys.stderr)
    print("Do not do it another way and do not ask the user now. Go on with the rest of the work "
          "and list this skip in your final message.", file=sys.stderr)
    return 2

#!/usr/bin/env python3
"""PreToolUse hook (matcher Bash): refuse deletes aimed at the file system's top or a home folder.

Settings ask for every recursive delete; this hook refuses outright, without asking, a delete of
  - `/`, a top-level folder (`/home`, `/work`, `/etc`, `/tmp`, ...) or a glob over one (`/*`,
    `/work/*`);
  - the home folder ($HOME), any folder above it, a folder directly under /home, or a glob
    over one of these (`~/*`, `$HOME/*`);
  - anything with --no-preserve-root.
Commands checked: rm, rmdir, and find with -delete (its start paths), also after sudo, doas,
env, nice, command, xargs-free prefixes and VAR=value words, and in every part of a command
joined by ; && || | or newlines. Paths are read as the shell would: ~ and $HOME / ${HOME} are
expanded; another $VAR takes its value from an assignment earlier in the same command, else
from this hook's environment, else counts as empty, and $(...) counts as empty (so
`rm -rf "$DIR/"` with an unset DIR is refused); relative paths are taken from the hook input's cwd, `.` and `..` are resolved.

Input: the hook JSON on stdin. A refusal exits 2 with the reason on stderr. Anything the hook
cannot read (bad JSON, a command shlex cannot split) passes: the settings ask still applies.
"""
import json
import os
import re
import shlex
import sys

PREFIXES = {"sudo", "doas", "env", "nice", "nohup", "command", "builtin", "exec", "time", "ionice"}
SEPARATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", "|&"}
VAR = re.compile(r"\$(\{[^}]*\}|\([^)]*\)|[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?$!-])")
GLOB = re.compile(r"[*?\[]")


def expand(word, home, env):
    if word == "~" or word.startswith("~/"):
        word = home + word[1:]

    def sub(m):
        name = m.group(1).strip("{}")
        if name == "HOME":
            return home
        if name.startswith("(") or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            return ""
        return env.get(name, "")
    return VAR.sub(sub, word)


def protected(path, home):
    """Why deleting this normalized absolute path is refused, or None."""
    if path == "/":
        return "the root folder"
    if os.path.dirname(path) == "/":
        return f"the top-level folder {path}"
    if home and (path == home or home.startswith(path.rstrip("/") + "/")):
        return f"the home folder or a folder above it ({path})"
    if os.path.dirname(path) == "/home":
        return f"a home folder ({path})"
    return None


def check_target(word, cwd, home, env):
    raw = expand(word, home, env)
    if not raw:
        return f"an empty path (from {word!r})"
    if not raw.startswith("/"):
        raw = os.path.join(cwd or "/", raw)
    m = GLOB.search(raw)
    if m:
        # A glob deletes what is inside the folder before it: check that folder.
        base = os.path.normpath(raw[:m.start()].rsplit("/", 1)[0] or "/")
        why = protected(base, home)
        return f"everything in {why}" if why else None
    return protected(os.path.normpath(raw), home)


def commands(text):
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    cur = []
    for tok in lex:
        if tok in SEPARATORS or set(tok) <= set(";&|()\n"):
            if cur:
                yield cur
            cur = []
        else:
            cur.append(tok)
    if cur:
        yield cur


def strip_prefix(words):
    i = 0
    while i < len(words):
        w = words[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):
            i += 1
        elif os.path.basename(w) in PREFIXES:
            i += 1
            while i < len(words) and words[i].startswith("-"):   # sudo -u root, env -i
                i += 2 if words[i] in ("-u", "-g", "-n") else 1
        else:
            break
    return words[i:]


def targets(words):
    """The path words a delete command acts on, or [] when it is not a delete."""
    if not words:
        return []
    name = os.path.basename(words[0])
    args = words[1:]
    if name in ("rm", "rmdir"):
        out, opts = [], True
        for a in args:
            if opts and a == "--":
                opts = False
            elif opts and a.startswith("-") and a != "-":
                continue
            else:
                out.append(a)
        return out
    if name == "find" and "-delete" in args:
        out = []
        for a in args:
            if a.startswith("-") or a in ("(", "!"):
                break
            out.append(a)
        return out or ["."]
    return []


def reasons(command, cwd, home):
    out = []
    env = dict(os.environ)
    # Command substitutions count as empty; drop them before splitting (their parentheses
    # would otherwise split the word).
    command = re.sub(r"\$\([^()]*\)|`[^`]*`", "", command)
    for words in commands(command):
        for w in words:
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", w, re.S)
            if not m:
                break
            env[m.group(1)] = expand(m.group(2), home, env)
        words = strip_prefix(words)
        if words and os.path.basename(words[0]) == "rm" and "--no-preserve-root" in words:
            out.append("rm --no-preserve-root")
        for t in targets(words):
            why = check_target(t, cwd, home, env)
            if why:
                out.append(f"{' '.join(words[:1])} {t}: {why}")
    return out


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    if data.get("tool_name") != "Bash":
        return 0
    command = (data.get("tool_input") or {}).get("command") or ""
    if not re.search(r"\brm\b|\brmdir\b|-delete\b", command):
        return 0
    home = os.path.normpath(os.environ.get("HOME") or os.path.expanduser("~"))
    try:
        found = reasons(command, data.get("cwd") or os.getcwd(), home)
    except ValueError:
        return 0
    if found:
        print("rm_guard: refused, this deletes a protected folder: " + "; ".join(found)
              + ". Delete the specific files or subfolders instead.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

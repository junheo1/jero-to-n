#!/usr/bin/env python3
"""Check, record and parse the extra reviewers of a jreview run folder, and run Codex.

Usage:
    sources.py check <run folder> [--settings <file>] [--skip <name>[,<name>...]]
    sources.py add <run folder> <name> <reply file>
    sources.py codex <run folder> [--deadline <unix seconds>] [--timeout <seconds>]
    sources.py not-run <run folder> <name> <reason...>

<name> is code-review, security-review or codex. Run from the repository under review. Each
mode writes `<run>/sources-status.txt`, one line per reviewer (`<name>: ok, ...`, `<name>:
skipped (off)` or `<name>: not run: <reason>`), in the order code-review, security-review,
codex; a mode replaces only its reviewer's line.

check: the run folder must hold packet/meta.txt (merge base:, head:) and no report.md (not
verified yet). A reviewer is off when the `sources:` section of the --settings file (read by
read_settings.py beside this file) says off or --skip names it; an unknown name in either is
refused before anything is written. Prints `merge base: <sha>`, `head: <sha>`, then per
reviewer `<name>: ready`, `<name>: skipped (off)` or `<name>: not run: <reason>`, and starts
sources-status.txt with the skipped and not-run lines only. Every reviewer reads the
checked-out files, so each needs HEAD at the run's head. security-review takes no arguments
and diffs `origin/HEAD...` (the merge base of origin/HEAD and HEAD), so it also needs
origin/HEAD whose merge base with HEAD is the run's merge base.

codex: runs `codex exec review --base <merge base>` from the repository top with a read-only
sandbox, approval `never`, `--ephemeral` and `--json` (no prompt, nothing else passed), for at
most --timeout seconds (default 300) and never past --deadline. Writes the JSONL events to
`candidates/codex-events.jsonl`, the review text (the last agent message) to
`candidates/codex.txt`, then adds it as `add` does. The command is `codex` on PATH, or
$JREVIEW_CODEX when set (the tests point it at tests/fake-codex/codex). Not installed, not logged in (`codex login
status` fails), the time limit, a non-zero exit, no review text, an interrupted review or
output it cannot parse: `codex: not run: <reason>`, exit 1.

add: turns the reviewer's reply into candidates appended to candidates.json (made as [] when
missing), ids going on from the highest `C<n>`, each row exactly `candidate`, `source`,
`path`, `line`, `order_severity`, `claim`, `evidence`, `outcome: null`. code-review lines
`path:line — severity — text` (or a JSON list of {file, line, summary, severity}; a path
with a leading `/`, as code-review writes it, or inside the repository is made relative):
important -> medium, nit -> low, pre_existing -> not added (counted), other or none ->
medium. security-review blocks `# Vuln <n>: <title>: \\`path:line\\`` with `* Severity:`
High / Medium / Low -> high / medium / low (other: medium). codex items `- [P<n>] <title> —
<path>:<start>-<end>` under a `Review comment:` or `Full review comments:` heading, the body
indented below (or a JSON object with a `findings` list, Codex's review output shape): P0, P1
-> high, P2 -> medium, P3 -> low, none -> medium; claim = title and the body's first sentence,
evidence = the body; no item and no heading = 0 candidates, a heading without a readable item
= not run. Codex marks nothing pre-existing. Refuses (exit 1, the reviewer marked not run) an
empty or unparsable reply, or a reviewer already in candidates.json. Prints the status line,
then one line per new candidate: `<id> <path>:<line> <claim>`.

not-run: writes `<name>: not run: <reason>` and prints it.

Exit 0 done, 1 refused (one line saying why), 2 usage error.

Python 3.9, standard library only.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

import read_settings

NAMES = ("code-review", "security-review", "codex")
STATUS = "sources-status.txt"
CODE_SEVERITY = {"important": "medium", "nit": "low"}
SECURITY_SEVERITY = {"high": "high", "medium": "medium", "low": "low"}
DASH = r"(?:—|–|--|-)"
# `path:line — severity — text`, maybe as a list item, with the path in backticks.
CODE_LINE = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?`?([^\s`:][^`:]*?):(\d+)(?:-\d+)?`?\s+"
                       + DASH + r"\s+`?([A-Za-z_-]+)`?\s+" + DASH + r"\s+(.+?)\s*$")
VULN = re.compile(r"^#+\s*Vuln\s+\d+\s*:\s*(.*?)\s*:?\s*`([^`:]+):(\d+)(?:-\d+)?`\s*$", re.I)
BULLET = re.compile(r"^\s*[-*]\s+\**([A-Za-z ]+?)\**\s*:\s*\**\s*(.*)$")
# Codex: `- [P1] title — /abs/path:20-20`, the body indented below it.
CODEX_ITEM = re.compile(r"^-\s+(?:\[[ xX]\]\s+)?(.+)\s+(?:—|–|--)\s+(\S.*?):(\d+)(?:-\d+)?\s*$")
CODEX_HEADING = re.compile(r"^\s*(?:Full review comments|Review comments?)\s*:\s*$", re.I)
PRIORITY = re.compile(r"^\[P([0-3])\]\s*")
CODEX_SEVERITY = {0: "high", 1: "high", 2: "medium", 3: "low"}
CODEX_TIMEOUT = 300


class Refused(Exception):
    pass


def git(*args):
    proc = subprocess.run(["git"] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    return proc.returncode, proc.stdout.strip()


def read_meta(run):
    values = {}
    try:
        with open(os.path.join(run, "packet", "meta.txt"), encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.rstrip("\r\n").partition(": ")
                if sep and key in ("merge base", "head") and value.strip():
                    values[key] = value.strip()
    except (OSError, UnicodeDecodeError):
        pass
    if len(values) != 2:
        raise Refused("no packet/meta.txt with merge base: and head: lines")
    return values["merge base"], values["head"]


def write_status(run, name, text, fresh=False):
    """Set the line of `name` in sources-status.txt (fresh: drop every other line first)."""
    path = os.path.join(run, STATUS)
    lines = {}
    if not fresh and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                key = line.partition(":")[0]
                if key in NAMES:
                    lines[key] = line.rstrip("\r\n")
    if name:
        lines[name] = "%s: %s" % (name, text)
    with open(path, "w", encoding="utf-8") as f:
        for key in NAMES:
            if key in lines:
                f.write(lines[key] + "\n")
    return "%s: %s" % (name, text) if name else ""


def switched_off(settings, skip):
    """The names switched off by the settings file's sources: section and by --skip."""
    off = set()
    if settings and settings != "-":
        try:
            with open(settings, encoding="utf-8") as f:
                values = read_settings.switches(f.read())
        except (OSError, UnicodeDecodeError) as e:
            raise Refused("settings %s: cannot read: %s" % (settings, getattr(e, "strerror", None) or e))
        except read_settings.SettingsError as e:
            raise Refused("settings %s: %s" % (settings, e))
        off = {n for n, on in values.items() if not on}
    for name in (skip or "").split(","):
        name = name.strip()
        if not name:
            continue
        if name not in NAMES:
            raise Refused("--skip: unknown source %s (sources: %s)" % (name, ", ".join(NAMES)))
        off.add(name)
    return off


def check(run, settings=None, skip=None):
    off = switched_off(settings, skip)
    if not os.path.isdir(run):
        raise Refused("not a folder")
    merge_base, head = read_meta(run)
    if os.path.exists(os.path.join(run, "report.md")):
        raise Refused("already verified (report.md is there); start a new run")
    rc, now = git("rev-parse", "HEAD")
    reasons = {}
    if rc != 0 or now != head:
        why = "HEAD is %s, not the run's head %s (the reviewer reads the checked-out files)" % (
            now[:12] or "unknown", head[:12])
        reasons = {n: why for n in NAMES}
    else:
        rc, origin = git("rev-parse", "--verify", "-q", "origin/HEAD")
        if rc != 0:
            reasons["security-review"] = ("no origin/HEAD (it takes no base and always diffs "
                                          "against origin/HEAD)")
        else:
            rc, mb = git("merge-base", "origin/HEAD", "HEAD")
            if rc != 0 or mb != merge_base:
                _, name = git("rev-parse", "--abbrev-ref", "origin/HEAD")
                reasons["security-review"] = (
                    "it diffs against origin/HEAD (%s), whose merge base with the head is %s, "
                    "not the run's %s" % (name or origin[:12], mb[:12] or "none", merge_base[:12]))
    state = {}
    for name in NAMES:
        state[name] = ("skipped (off)" if name in off else
                       "not run: " + reasons[name] if name in reasons else "ready")
    write_status(run, None, None, fresh=True)
    for name in NAMES:
        if state[name] != "ready":
            write_status(run, name, state[name])
    out = ["merge base: " + merge_base, "head: " + head]
    out += ["%s: %s" % (n, state[n]) for n in NAMES]
    return out


def one_line(text):
    return re.sub(r"\s+", " ", text).strip()


def clean_path(path, root=None):
    """A path relative to the repository: code-review writes repo-rooted paths such as
    `/mathlib/x.py`; an absolute path inside the repository is made relative."""
    path = path.strip().strip("`").strip()
    if root and path.startswith("/"):
        real = os.path.realpath(path)
        if real.startswith(root.rstrip("/") + "/"):
            path = real
    if root and path.startswith(root.rstrip("/") + "/"):
        path = path[len(root.rstrip("/")) + 1:]
    path = path.lstrip("/")
    while path.startswith("./"):
        path = path[2:]
    return path


def split_fix(text):
    """The claim (before ` Fix:`) and the whole text."""
    text = one_line(text)
    claim = re.split(r"\s+Fix:\s", text, maxsplit=1)[0].strip()
    return claim or text, text


def parse_code_review(reply, root=None):
    """Return (items, pre-existing count); each item (path, line, order severity, claim, evidence)."""
    items, pre = [], 0
    rows = None
    for block in re.findall(r"```(?:json)?\s*\n(.*?)```", reply, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        if isinstance(data, list):
            rows = data
            break
    if rows is None:
        stripped = reply.strip()
        if stripped.startswith("["):
            try:
                data = json.loads(stripped)
                rows = data if isinstance(data, list) else None
            except ValueError:
                rows = None
    if rows is not None:
        for r in rows:
            if not isinstance(r, dict):
                continue
            sev = str(r.get("severity") or "").strip().lower()
            path = clean_path(str(r.get("file") or r.get("path") or ""), root)
            line = r.get("line")
            text = str(r.get("summary") or r.get("short_summary") or "")
            if sev == "pre_existing":
                pre += 1
                continue
            if not path or type(line) is not int or line < 1 or not text.strip():
                continue
            claim, whole = split_fix(text)
            scenario = one_line(str(r.get("failure_scenario") or ""))
            items.append((path, line, CODE_SEVERITY.get(sev, "medium"), claim,
                          whole + (" Failure scenario: " + scenario if scenario else "")))
        return items, pre
    for raw in reply.splitlines():
        m = CODE_LINE.match(raw)
        if not m:
            continue
        path, line, sev, text = (clean_path(m.group(1), root), int(m.group(2)),
                                 m.group(3).lower(), m.group(4))
        if sev == "pre_existing":
            pre += 1
            continue
        if line < 1 or not path:
            continue
        claim, whole = split_fix(text)
        items.append((path, line, CODE_SEVERITY.get(sev, "medium"), claim, whole))
    return items, pre


def parse_security_review(reply, root=None):
    items = []
    cur = None
    blocks = []
    for raw in reply.splitlines():
        m = VULN.match(raw.strip())
        if m:
            cur = {"title": one_line(m.group(1)), "path": clean_path(m.group(2), root),
                   "line": int(m.group(3)), "fields": {}, "last": None}
            blocks.append(cur)
            continue
        if cur is None:
            continue
        if raw.lstrip().startswith("#"):
            cur = None
            continue
        b = BULLET.match(raw)
        if b:
            key = b.group(1).strip().lower()
            cur["fields"][key] = b.group(2).strip()
            cur["last"] = key
        elif raw.strip() and cur["last"]:
            cur["fields"][cur["last"]] += " " + raw.strip()
    for b in blocks:
        if b["line"] < 1 or not b["path"]:
            continue
        f = b["fields"]
        sev = SECURITY_SEVERITY.get(f.get("severity", "").strip("* ").split(" ")[0].lower(),
                                    "medium")
        desc = one_line(f.get("description", ""))
        claim = "%s: %s" % (b["title"], desc) if desc else b["title"]
        parts = [("Exploit scenario", f.get("exploit scenario")),
                 ("Recommendation", f.get("recommendation"))]
        evidence = " ".join("%s: %s" % (k, one_line(v)) for k, v in parts if v)
        items.append((b["path"], b["line"], sev, claim, evidence or claim))
    return items, 0


def codex_item(title, path, line, body, priority, root):
    """One candidate tuple from a Codex finding, or None when it has no place."""
    title = one_line(title)
    mo = PRIORITY.match(title)
    if mo:
        priority = int(mo.group(1))
        title = title[mo.end():].strip()
    path = clean_path(path, root)
    if not path or type(line) is not int or line < 1 or not title:
        return None
    body = one_line(body)
    first = re.split(r"(?<=[.!?])\s+", body, maxsplit=1)[0] if body else ""
    claim = "%s: %s" % (title, first) if first else title
    return (path, line, CODEX_SEVERITY.get(priority, "medium"), claim, body or title)


def parse_codex(reply, root=None):
    """Codex's review text (or its JSON review output); Unparsable when it has a findings
    heading or list but no readable item."""
    items = []
    stripped = reply.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("findings"), list):
            for f in data["findings"]:
                if not isinstance(f, dict):
                    continue
                loc = f.get("code_location") if isinstance(f.get("code_location"), dict) else {}
                rng = loc.get("line_range") if isinstance(loc.get("line_range"), dict) else {}
                pr = f.get("priority")
                item = codex_item(str(f.get("title") or ""), str(loc.get("absolute_file_path") or ""),
                                  rng.get("start"), str(f.get("body") or ""),
                                  pr if type(pr) is int else None, root)
                if item:
                    items.append(item)
            if data["findings"] and not items:
                raise Unparsable("findings without a readable path, line or title")
            return items, 0
    heading, cur, found = False, None, []
    for raw in reply.splitlines():
        if CODEX_HEADING.match(raw):
            heading, cur = True, None
            continue
        mo = CODEX_ITEM.match(raw)
        if mo:
            cur = [mo.group(1), mo.group(2), int(mo.group(3)), []]
            found.append(cur)
        elif cur is not None and raw[:1] in (" ", "\t") and raw.strip():
            cur[3].append(raw.strip())
        elif raw.strip():
            cur = None
    for title, path, line, body in found:
        item = codex_item(title, path, line, " ".join(body), None, root)
        if item:
            items.append(item)
    if (heading or found) and not items:
        raise Unparsable("a findings heading but no item `- [P<n>] <title> — <path>:<line>`")
    return items, 0


class Unparsable(Exception):
    pass


def add(run, name, reply_path):
    if not os.path.isdir(run):
        raise Refused("not a folder")
    try:
        with open(reply_path, encoding="utf-8", errors="replace") as f:
            reply = f.read()
    except OSError as e:
        print(write_status(run, name, "not run: reply not readable (%s)" % e.strerror))
        raise Refused(None)
    if not reply.strip():
        print(write_status(run, name, "not run: empty reply"))
        raise Refused(None)
    path = os.path.join(run, "candidates.json")
    rows = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, ValueError) as e:
            raise Refused("candidates.json does not parse: %s" % e)
        if not isinstance(rows, list):
            raise Refused("candidates.json is not a JSON list")
    if any(isinstance(r, dict) and r.get("source") == name for r in rows):
        raise Refused("candidates.json already has %s rows; start a new run" % name)
    parse = {"code-review": parse_code_review, "security-review": parse_security_review,
             "codex": parse_codex}[name]
    rc, root = git("rev-parse", "--show-toplevel")
    try:
        items, pre = parse(reply, os.path.realpath(root) if rc == 0 and root else None)
    except Unparsable as e:
        print(write_status(run, name, "not run: unparsable output (%s)" % e))
        raise Refused(None)
    n = max([int(r["candidate"][1:]) for r in rows if isinstance(r, dict)
             and re.fullmatch(r"C[0-9]+", str(r.get("candidate")))] + [0])
    new = []
    for p, line, sev, claim, evidence in items:
        n += 1
        new.append({"candidate": "C%d" % n, "source": name, "path": p, "line": line,
                    "order_severity": sev, "claim": claim, "evidence": evidence,
                    "outcome": None})
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows + new, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)
    text = "ok, %d candidate%s" % (len(new), "" if len(new) == 1 else "s")
    if name == "code-review":
        text += " (%d pre-existing dropped)" % pre
    out = [write_status(run, name, text)]
    out += ["%s %s:%d %s" % (r["candidate"], r["path"], r["line"], r["claim"]) for r in new]
    return out


def error_text(message):
    """The readable part of a Codex error message (often a JSON body)."""
    text = str(message or "")
    for _ in range(3):
        try:
            data = json.loads(text)
        except ValueError:
            break
        if isinstance(data, dict):
            inner = data.get("error", data.get("message"))
            if isinstance(inner, dict):
                inner = inner.get("message", inner)
            text = inner if isinstance(inner, str) else json.dumps(inner)
        else:
            break
    text = one_line(text)
    return text[:200] + ("..." if len(text) > 200 else "")


def read_events(path):
    """(agent messages, error messages) of a Codex --json event file."""
    messages, errors = [], []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for raw in f:
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(ev, dict):
                    continue
                item = ev.get("item") if isinstance(ev.get("item"), dict) else {}
                if ev.get("type") == "item.completed" and item.get("type") == "agent_message":
                    messages.append(str(item.get("text") or ""))
                elif ev.get("type") == "error":
                    errors.append(error_text(ev.get("message")))
                elif ev.get("type") == "turn.failed":
                    err = ev.get("error") if isinstance(ev.get("error"), dict) else {}
                    errors.append(error_text(err.get("message")))
    except OSError:
        pass
    return messages, [e for e in errors if e]


def codex(run, deadline=None, limit=CODEX_TIMEOUT):
    if not os.path.isdir(run):
        raise Refused("not a folder")
    merge_base, head = read_meta(run)

    def not_run(reason):
        print(write_status(run, "codex", "not run: " + reason))
        raise Refused(None)

    rc, now = git("rev-parse", "HEAD")
    if rc != 0 or now != head:
        not_run("HEAD is %s, not the run's head %s (the reviewer reads the checked-out files)"
                % (now[:12] or "unknown", head[:12]))
    exe = shutil.which(os.environ.get("JREVIEW_CODEX") or "codex")
    if not exe:
        not_run("codex not installed (npm install -g @openai/codex, then codex login)")
    if deadline is not None:
        left = int(deadline - time.time())
        if left < 60:
            not_run("time limit")
        limit = min(limit, left)
    try:
        login = subprocess.run([exe, "login", "status"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        if login.returncode != 0:
            not_run("not logged in (codex login)")
    except (OSError, subprocess.TimeoutExpired):
        not_run("codex login status did not answer")
    rc, root = git("rev-parse", "--show-toplevel")
    if rc != 0 or not root:
        not_run("not in a git repository")
    folder = os.path.join(run, "candidates")
    os.makedirs(folder, exist_ok=True)
    events = os.path.join(folder, "codex-events.jsonl")
    cmd = [exe, "exec", "review", "--base", merge_base, "-c", 'sandbox_mode="read-only"',
           "-c", 'approval_policy="never"', "--ephemeral", "--json"]
    with open(events, "w", encoding="utf-8") as out, \
            open(os.path.join(folder, "codex-stderr.txt"), "w", encoding="utf-8") as err:
        try:
            proc = subprocess.Popen(cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=err, start_new_session=True)
        except OSError as e:
            not_run("codex did not start: %s" % (e.strerror or e))
        try:
            code = proc.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except OSError:
                    pass
                try:
                    proc.wait(timeout=5)
                    break
                except subprocess.TimeoutExpired:
                    continue
            not_run("timed out after %d s" % limit)
    messages, errors = read_events(events)
    if code != 0:
        not_run("codex exited %d%s" % (code, ": " + errors[-1] if errors else ""))
    if not messages or not messages[-1].strip():
        not_run("no review in the output%s" % (": " + errors[-1] if errors else ""))
    reply = messages[-1]
    if re.search(r"\breview was interrupted\b", reply, re.I):
        not_run("review interrupted%s" % (": " + errors[-1] if errors else ""))
    path = os.path.join(folder, "codex.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(reply if reply.endswith("\n") else reply + "\n")
    return add(run, "codex", path)


def options(args, allowed):
    """{--name: value} of `--name value` pairs; None on anything else."""
    out = {}
    if len(args) % 2:
        return None
    for key, value in zip(args[::2], args[1::2]):
        if key not in allowed or key in out or not value.strip():
            return None
        out[key] = value
    return out


def main(argv):
    mode = argv[1] if len(argv) > 1 else ""
    usage = ("usage: sources.py check <run> [--settings <file>] [--skip <names>] | "
             "add <run> <name> <reply file> | codex <run> [--deadline <unix s>] "
             "[--timeout <s>] | not-run <run> <name> <reason...>")
    opts = {}
    if mode == "check" and len(argv) >= 3:
        opts = options(argv[3:], ("--settings", "--skip"))
    elif mode == "codex" and len(argv) >= 3:
        opts = options(argv[3:], ("--deadline", "--timeout"))
        if opts is not None and not all(re.fullmatch(r"[0-9]+", v) for v in opts.values()):
            opts = None
    if opts is None:
        print(usage)
        return 2
    if mode in ("check", "codex") and len(argv) >= 3:
        pass
    elif mode == "add" and len(argv) == 5 and argv[3] in NAMES:
        pass
    elif mode == "not-run" and len(argv) >= 5 and argv[3] in NAMES and " ".join(argv[4:]).strip():
        pass
    else:
        print(usage)
        return 2
    run = os.path.abspath(argv[2])
    try:
        if mode == "check":
            print("\n".join(check(run, opts.get("--settings"), opts.get("--skip"))))
        elif mode == "codex":
            deadline = int(opts["--deadline"]) if "--deadline" in opts else None
            print("\n".join(codex(run, deadline, int(opts.get("--timeout", CODEX_TIMEOUT)))))
        elif mode == "add":
            print("\n".join(add(run, argv[3], argv[4])))
        else:
            if not os.path.isdir(run):
                raise Refused("not a folder")
            print(write_status(run, argv[3], "not run: " + one_line(" ".join(argv[4:]))))
    except Refused as e:
        if e.args[0]:
            print("run %s: %s" % (run, e.args[0]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

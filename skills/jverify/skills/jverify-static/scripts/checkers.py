"""Running the checkers, and reading what they print into Findings.

A Finding's key leaves out the line number and uses the text of the line instead, so a
finding that only moved is the same finding on the base and on the head."""
import collections
import json
import os
import re
import signal
import subprocess

POSITION = re.compile(r":\d+(?::\d+)?")


class ToolMissing(Exception):
    pass


class Finding:
    def __init__(self, tool, rule, file, line, message, text="", blocks=True):
        self.tool, self.rule, self.file, self.line = tool, rule, file, line
        self.message, self.text, self.blocks = message, text, blocks

    def key(self):
        return (self.tool, self.rule, self.file, POSITION.sub("", self.message), self.text.strip())

    def show(self):
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"{where}: {self.tool} {self.rule}: {self.message}"


def split_new(head, base):
    """(new findings, findings the base has too), matched by key and counted, so a second
    copy of a finding is new."""
    left = collections.Counter(f.key() for f in base)
    new, old = [], []
    for f in head:
        if left[f.key()] > 0:
            left[f.key()] -= 1
            old.append(f)
        else:
            new.append(f)
    return new, old


def go_env(tmpdir, workspace):
    """The caller's environment without its GOFLAGS and GOWORK, with GOTOOLCHAIN=local
    (never download another Go). Without a workspace GOWORK=off, so no go.work file is
    read; with one, go finds the go.work in the tree (the base's copy, see static.py)."""
    env = {k: v for k, v in os.environ.items() if k not in ("GOFLAGS", "GOWORK")}
    env.update(GOTOOLCHAIN="local", TMPDIR=tmpdir)
    if not workspace:
        env["GOWORK"] = "off"
    return env


def run(argv, cwd, log, env, timeout_s=900):
    """(exit code or None when stopped at timeout_s, stdout, stderr). The command and its
    output are appended to log. Raises ToolMissing when argv[0] is not installed."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)
    except FileNotFoundError as e:
        raise ToolMissing(argv[0]) from e
    try:
        out, err = proc.communicate(timeout=timeout_s)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)   # the group this command started, nothing else
        out, err = proc.communicate()
        code = None
    out, err = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"$ (cd {cwd} && {' '.join(argv)})\n{out}{err}\n[exit {code}]\n")
    return code, out, err


def json_objects(text):
    """Every top-level JSON object in text, skipping anything that is not JSON."""
    decoder, i, out = json.JSONDecoder(), 0, []
    while True:
        i = text.find("{", i)
        if i < 0:
            return out
        try:
            obj, end = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
            continue
        out.append(obj)
        i = end


def rel(path, root):
    path = str(path)
    root = os.path.realpath(root)
    real = os.path.realpath(path) if os.path.isabs(path) else path
    return os.path.relpath(real, root) if real.startswith(root + os.sep) else path


def line_text(root, file, line):
    try:
        with open(os.path.join(root, file), encoding="utf-8", errors="replace") as f:
            for n, text in enumerate(f, 1):
                if n == line:
                    return text.rstrip("\n")
    except OSError:
        pass
    return ""


def _posn(posn):
    m = re.match(r"^(.*?):(\d+)(?::\d+)?$", str(posn))
    return (m.group(1), int(m.group(2))) if m else (str(posn), 0)


VET_TYPE_ERROR = re.compile(r"^vet: (.+?):(\d+):\d+: (.*)$", re.M)


def parse_vet(text, root, cwd=None):
    """Findings from `go vet -json` (it writes to stderr). Code that does not type-check
    (often a test file) is reported as plain `vet: file:line:col: message` lines, relative
    to cwd: each is a "typecheck" finding."""
    out = []
    for m in VET_TYPE_ERROR.finditer(text):
        file = m.group(1)
        if cwd and not os.path.isabs(file):
            file = os.path.join(cwd, file)
        file, line = rel(os.path.normpath(file), root), int(m.group(2))
        out.append(Finding("vet", "typecheck", file, line, m.group(3), line_text(root, file, line)))
    for obj in json_objects(text):
        for analyzers in obj.values():
            if not isinstance(analyzers, dict):
                continue
            for analyzer, items in analyzers.items():
                if isinstance(items, dict):           # {"error": "..."} for a package
                    items = [{"posn": "", "message": items.get("error", "")}]
                for item in items if isinstance(items, list) else []:
                    file, line = _posn(item.get("posn", ""))
                    file = rel(file, root)
                    out.append(Finding("vet", analyzer, file, line, str(item.get("message", "")),
                                       line_text(root, file, line)))
    return out


def parse_staticcheck(text, root):
    """Findings from `staticcheck -f json`: one object per line."""
    out = []
    for obj in json_objects(text):
        if "code" not in obj or not isinstance(obj.get("location"), dict):
            continue
        file = rel(obj["location"].get("file", ""), root)
        line = int(obj["location"].get("line", 0) or 0)
        out.append(Finding("staticcheck", str(obj["code"]), file, line, str(obj.get("message", "")),
                           line_text(root, file, line)))
    return out


def parse_govulncheck(text):
    """Findings from `govulncheck -json`. Only a vulnerable function the code calls blocks;
    an imported package or a required module is listed."""
    out = {}
    for obj in json_objects(text):
        finding = obj.get("finding")
        if not isinstance(finding, dict):
            continue
        trace = finding.get("trace") or [{}]
        top = trace[0] if isinstance(trace[0], dict) else {}
        symbol = top.get("function") or ""
        if top.get("receiver"):
            symbol = f"{top['receiver']}.{symbol}"
        where = top.get("package") or top.get("module") or ""
        f = Finding("govulncheck", str(finding.get("osv", "")), where, 0,
                    symbol or "(imported or required, not called)", "", blocks=bool(symbol))
        # One entry per vulnerability and place, the most serious kind first.
        k = (f.rule, where)
        if k not in out or (f.blocks and not out[k].blocks):
            out[k] = f
    return list(out.values())


def parse_gitleaks(text):
    """Findings from a gitleaks JSON report (secrets redacted)."""
    try:
        items = json.loads(text or "[]")
    except json.JSONDecodeError:
        return None
    return [Finding("gitleaks", str(i.get("RuleID", "")), str(i.get("File", "")), int(i.get("StartLine", 0) or 0),
                    str(i.get("Description", "")), "") for i in items if isinstance(i, dict)]

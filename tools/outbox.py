#!/usr/bin/env python3
"""The outbox list in C (C/outbox.list): what A offers to B, with a hash per file.

    # jero-to-n outbox v1
    feature harness/jflow base <tree hash|none>
    <sha256>  harness/jflow/hooks/jflow_guard.py
    delete skills/old-skill base <tree hash>
    # digest sha256:<sha256 of every line above, each ending in a newline>

File lines belong to the feature line above them. A missing or wrong digest line means a
half-synced list. parse() stops on: a bad header or digest, a line not understood, a
feature named twice, a path that is absolute, holds "." or ".." or an empty part, is not
under its feature, has a non-ASCII or control character, or equals another path
case-folded.
"""
import hashlib
import re

import features

HEADER = "# jero-to-n outbox v1"
DIGEST_PREFIX = "# digest sha256:"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_FEATURE_RE = re.compile(r"^(feature|delete) (\S+) base (\S+)$")
_FILE_RE = re.compile(r"^([0-9a-f]{64})  (.+)$")


class OutboxError(Exception):
    pass


def digest_line(lines):
    return DIGEST_PREFIX + hashlib.sha256("".join(x + "\n" for x in lines).encode("utf-8")).hexdigest()


def check_rel(path):
    """A path inside a feature: relative, plain parts, printable ASCII."""
    if not path or path.startswith("/") or "\\" in path:
        raise OutboxError(f"unsafe path {path!r}")
    if any(ord(c) < 0x21 and c != " " or ord(c) > 0x7e for c in path):
        raise OutboxError(f"unsafe path {path!r}: only printable ASCII names are taken")
    if any(p in ("", ".", "..") for p in path.split("/")):
        raise OutboxError(f"unsafe path {path!r}")
    return path


def render(feats, deletes=()):
    """feats: [(name, base or None, [(sha, path in feature)])]; deletes: [(name, base)]."""
    lines = [HEADER]
    for name, base, files in feats:
        features.check_name(name)
        lines.append(f"feature {name} base {base or 'none'}")
        for sha, rel in sorted(files, key=lambda x: x[1]):
            check_rel(rel)
            lines.append(f"{sha}  {name}/{rel}")
    for name, base in deletes:
        features.check_name(name)
        if not _SHA_RE.match(base or ""):
            raise OutboxError(f"delete {name}: base must be a tree hash")
        lines.append(f"delete {name} base {base}")
    return "\n".join(lines) + "\n" + digest_line(lines) + "\n"


def parse(text):
    """Return [{"kind", "name", "base", "files": {path in feature: sha}}] in list order."""
    if not text.endswith("\n"):
        raise OutboxError("outbox.list does not end with a newline (not fully synced?)")
    lines = text[:-1].split("\n")
    if not lines or lines[0] != HEADER:
        raise OutboxError(f"outbox.list: first line is not {HEADER!r}")
    if not lines[-1].startswith(DIGEST_PREFIX):
        raise OutboxError("outbox.list: digest line missing (not fully synced?)")
    if lines[-1] != digest_line(lines[:-1]):
        raise OutboxError("outbox.list: digest does not match (not fully synced, or edited)")
    entries, names, folded = [], set(), {}
    cur = None
    for i, line in enumerate(lines[1:-1], 2):
        m = _FEATURE_RE.match(line)
        if m:
            kind, name, base = m.groups()
            try:
                features.check_name(name, f"outbox.list line {i}")
            except features.FeatureError as e:
                raise OutboxError(str(e))
            if name in names:
                raise OutboxError(f"outbox.list line {i}: {name} named twice")
            names.add(name)
            if base == "none":
                if kind == "delete":
                    raise OutboxError(f"outbox.list line {i}: a delete needs a base tree hash")
                base = None
            elif not _SHA_RE.match(base):
                raise OutboxError(f"outbox.list line {i}: base is not a tree hash")
            cur = {"kind": kind, "name": name, "base": base, "files": {}}
            entries.append(cur)
            continue
        m = _FILE_RE.match(line)
        if m:
            sha, path = m.groups()
            if cur is None or cur["kind"] != "feature":
                raise OutboxError(f"outbox.list line {i}: file line without a feature line above")
            prefix = cur["name"] + "/"
            check_rel(path)
            if not path.startswith(prefix):
                raise OutboxError(f"unsafe path {path!r}: not under {prefix}")
            rel = path[len(prefix):]
            key = path.casefold()
            if key in folded:
                raise OutboxError(f"outbox.list: {path} and {folded[key]} differ only in case")
            folded[key] = path
            cur["files"][rel] = sha
            continue
        raise OutboxError(f"outbox.list line {i}: not understood: {line[:80]!r}")
    return entries

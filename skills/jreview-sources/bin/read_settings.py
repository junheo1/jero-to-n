#!/usr/bin/env python3
"""Read the model and effort of one jreview stage from a settings file.

Usage: read_settings.py [--record <run folder>] <settings file | -> <find | intent | sources | verify>

The file is a small YAML subset (the shape of the jflow engines file):

    format: 1                      # optional; when present it must be 1
    roles:
      review: {model: sonnet, effort: high}
      verify: {model: opus}        # optional per-stage line; missing keys come from review

Each role line is a flow mapping `{key: value, ...}` or a block of deeper `key: value`
lines. `roles.review` is required; the stage lines (find, intent, sources, verify) are
optional, and every one present is checked whatever stage is asked. Keys: `model` (required
in review: opus, sonnet, haiku, fable), `effort` (optional: low, medium, high, xhigh, max;
absent = the engine's default, nothing is passed), `engine` (optional; only `claude`). Other top-level
keys and other roles are ignored.

An optional top-level `sources:` switches the extra reviewers of jreview-sources on or off,
as a flow mapping or a block of deeper lines (missing names are on):

    sources: {code-review: on, security-review: off, codex: on}

Names: code-review, security-review, codex; values: on, off. It is checked whatever stage is
asked, so a wrong name stops the review before anything starts.

`-` in place of the file means no settings: the line is `<stage>: model session, effort
session` (the subagents get the session's model and effort).

Exit 0 and one line `<stage>: model <model>, effort <effort | default | session>`.
Exit 1 and one line `settings <file>: <what is wrong>` when the file is missing, unreadable,
not in this shape, or holds a value a subagent does not accept.
Exit 2 on a usage error.

`--record <run folder>`: also write that line to `<run folder>/packet/settings.txt`, replacing
the line that starts `<stage>:` (and any repeat of it) or adding it at the end; the other
lines stay as they are. Nothing is written when the settings are wrong; exit 1 and one line
`run folder <folder>: <what is wrong>` when `<run folder>/packet/` is not a folder or the file
cannot be written. A skill makes this one call instead of editing the file itself, so the line
is written the same way by every stage and every time.

`switches(text)` (imported by jreview-sources' sources.py) returns {name: True | False} for
every source name.

This file is copied byte for byte into each skill that starts subagents (jreview-find,
jreview-intent, jreview-sources, jreview-verify), since a skill reads nothing outside its own
folder; tests/test_read_settings.py checks that the copies are the same.

Python 3.9, standard library only.
"""
import os
import re
import sys

STAGES = ("find", "intent", "sources", "verify")
MODELS = ("opus", "sonnet", "haiku", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
ROLE_KEYS = ("engine", "model", "effort")
SOURCE_NAMES = ("code-review", "security-review", "codex")
SWITCH = {"on": True, "off": False}
KEY_VALUE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s+(.*))?$")


class SettingsError(Exception):
    pass


def scalar(text, where):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    if not text or any(c in text for c in "{}[],:"):
        raise SettingsError("%s: %r is not a plain value" % (where, text))
    return text


def strip_comment(line):
    if line.lstrip().startswith("#"):
        return ""
    return re.sub(r"\s+#.*$", "", line).rstrip()


def flow_mapping(text, where):
    body = text.strip()
    if not (body.startswith("{") and body.endswith("}")):
        raise SettingsError("%s: expected {key: value, ...}" % where)
    out = {}
    inner = body[1:-1].strip()
    for part in inner.split(",") if inner else []:
        key, sep, value = part.partition(":")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", key):
            raise SettingsError("%s: %r is not key: value" % (where, part.strip()))
        if key in out:
            raise SettingsError("%s: key %s given twice" % (where, key))
        out[key] = scalar(value, "%s %s" % (where, key))
    return out


def parse(text):
    """Return (format value or None, {role name: {key: value}} or None,
    {source name: value} or None)."""
    fmt, roles, sources = None, None, None
    in_roles, role, role_indent, key_indent = False, None, None, None
    in_sources, source_indent = False, None
    for number, raw in enumerate(text.splitlines(), 1):
        where = "line %d" % number
        if "\t" in raw:
            raise SettingsError("%s: tab character (use spaces)" % where)
        line = strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        mo = KEY_VALUE.match(line.strip())
        if not mo:
            raise SettingsError("%s: not key: value: %r" % (where, line.strip()))
        key, value = mo.group(1), (mo.group(2) or "").strip()
        if indent == 0:
            in_roles, role, in_sources = False, None, False
            if key == "sources":
                if sources is not None:
                    raise SettingsError("%s: sources given twice" % where)
                if value:
                    sources = flow_mapping(value, "%s sources" % where)
                else:
                    sources, in_sources, source_indent = {}, True, None
            elif key == "roles":
                if roles is not None:
                    raise SettingsError("%s: roles given twice" % where)
                if value:
                    raise SettingsError("%s: roles: must be followed by indented role lines" % where)
                roles, in_roles, role_indent = {}, True, None
            elif key == "format":
                fmt = value
            continue
        if in_sources:
            if source_indent is None:
                source_indent = indent
            if indent != source_indent:
                raise SettingsError("%s: unexpected indentation" % where)
            if key in sources:
                raise SettingsError("%s: key %s given twice in sources" % (where, key))
            sources[key] = scalar(value, "%s sources.%s" % (where, key))
            continue
        if not in_roles:
            continue  # inside another top-level key: not ours
        if role_indent is None:
            role_indent = indent
        if indent == role_indent:
            if key in roles:
                raise SettingsError("%s: role %s given twice" % (where, key))
            if value:
                roles[key] = flow_mapping(value, "%s roles.%s" % (where, key))
                role = None
            else:
                roles[key], role, key_indent = {}, key, None
            continue
        if indent < role_indent or role is None:
            raise SettingsError("%s: unexpected indentation" % where)
        if key_indent is None:
            key_indent = indent
        if indent != key_indent:
            raise SettingsError("%s: unexpected indentation" % where)
        if key in roles[role]:
            raise SettingsError("%s: key %s given twice in roles.%s" % (where, key, role))
        roles[role][key] = scalar(value, "%s roles.%s.%s" % (where, role, key))
    return fmt, roles, sources


def check_sources(sources):
    """{name: True | False} for every source name; missing names are on."""
    out = {name: True for name in SOURCE_NAMES}
    for name, value in (sources or {}).items():
        if name not in SOURCE_NAMES:
            raise SettingsError("sources: unknown source %s (sources: %s)"
                                % (name, ", ".join(SOURCE_NAMES)))
        if value not in SWITCH:
            raise SettingsError("sources.%s: %s is not on or off" % (name, value))
        out[name] = SWITCH[value]
    return out


def switches(text):
    """The on/off value of every source in a settings text (the whole file is checked)."""
    resolve(text, "sources")
    return check_sources(parse(text)[2])


def check_line(name, line):
    for key in line:
        if key not in ROLE_KEYS:
            raise SettingsError("roles.%s: unknown key %s (keys: %s)" % (name, key, ", ".join(ROLE_KEYS)))
    engine = line.get("engine", "claude")
    if engine != "claude":
        raise SettingsError("roles.%s: engine %s is not supported (only claude)" % (name, engine))
    if "model" in line and line["model"] not in MODELS:
        raise SettingsError("roles.%s: model %s is not one of %s" % (name, line["model"], ", ".join(MODELS)))
    if "effort" in line and line["effort"] not in EFFORTS:
        raise SettingsError("roles.%s: effort %s is not one of %s" % (name, line["effort"], ", ".join(EFFORTS)))


def resolve(text, stage):
    """Check the review line and every stage line present (so a file that passes for one stage
    passes for all), then return (model, effort) of the stage."""
    fmt, roles, sources = parse(text)
    if fmt is not None and fmt != "1":
        raise SettingsError("format %s is not supported (only 1)" % fmt)
    if roles is None:
        raise SettingsError("no roles: section")
    if "review" not in roles:
        raise SettingsError("no roles.review line")
    if "model" not in roles["review"]:
        raise SettingsError("no model in roles.review")
    check_sources(sources)
    merged = {}
    for name in ("review",) + STAGES:
        if name in roles:
            check_line(name, roles[name])
    for name in ("review", stage):
        merged.update(roles.get(name, {}))
    return merged["model"], merged.get("effort", "default")


def record(run, stage, line):
    """Replace or add the line of `stage` in <run>/packet/settings.txt; keep the others."""
    packet = os.path.join(run, "packet")
    if not os.path.isdir(packet):
        raise SettingsError("no packet/ folder")
    target = os.path.join(packet, "settings.txt")
    try:
        with open(target, encoding="utf-8") as handle:
            old = handle.read().splitlines()
    except FileNotFoundError:
        old = []
    except (OSError, UnicodeDecodeError) as error:
        raise SettingsError("cannot read packet/settings.txt: %s"
                            % (getattr(error, "strerror", None) or error))
    lines, placed = [], False
    for item in old:
        if item.startswith(stage + ":"):
            if not placed:
                lines.append(line)
                placed = True
        elif item.strip():
            lines.append(item)
    if not placed:
        lines.append(line)
    temp = target + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        os.replace(temp, target)
    except OSError as error:
        raise SettingsError("cannot write packet/settings.txt: %s" % (error.strerror or error))


def main(argv):
    args, run = argv[1:], None
    if len(args) == 4 and args[0] == "--record":
        run, args = args[1], args[2:]
    if len(args) != 2 or args[1] not in STAGES or (run is not None and not run):
        sys.stderr.write("usage: read_settings.py [--record <run folder>] <settings file | -> <%s>\n"
                         % " | ".join(STAGES))
        return 2
    path, stage = args
    if path == "-":
        model, effort = "session", "session"
    else:
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            model, effort = resolve(text, stage)
        except (OSError, UnicodeDecodeError) as error:
            print("settings %s: cannot read: %s" % (path, getattr(error, "strerror", None) or error))
            return 1
        except SettingsError as error:
            print("settings %s: %s" % (path, error))
            return 1
    line = "%s: model %s, effort %s" % (stage, model, effort)
    if run is not None:
        try:
            record(run, stage, line)
        except SettingsError as error:
            print("run folder %s: %s" % (run, error))
            return 1
    print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

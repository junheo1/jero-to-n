#!/usr/bin/env python3
"""Put the values of harness/codex.toml into a Codex config.toml and leave the rest as it is.

Codex writes its own entries into config.toml (trusted projects, plugins), so the file is not
committed; only the values we chose are kept in harness/codex.toml. Without --out only
harness/codex.toml is checked; with --dry-run the result is checked but not written. Works without a TOML library, so both files may hold these values only as
`key = value` on one line, at the top or under a `[table]` header.
"""
import argparse
import re
import sys
from pathlib import Path

HEADER = re.compile(r"^\[(?!\[)(.+?)\]\s*(#.*)?$")
ARRAY_HEADER = re.compile(r"^\[\[.*\]\]\s*(#.*)?$")
PAIR = re.compile(r"^([A-Za-z0-9_-]+)\s*=\s*(.+)$")
ANY_KEY = re.compile(r"^([A-Za-z0-9_.\"'-]+)\s*=")


class MergeError(Exception):
    pass


def depth(text):
    """How many brackets a line leaves open, strings and comments left out."""
    plain = re.sub(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'', "", text).split("#")[0]
    return plain.count("[") + plain.count("{") - plain.count("]") - plain.count("}")


def one_line(value):
    """True if a value ends on its own line."""
    return '"""' not in value and "'''" not in value and depth(value) == 0


def read_values(text):
    """Return {table: {key: value}} of harness/codex.toml; "" is the top of the file."""
    values, table = {}, ""
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        header, pair = HEADER.match(line), PAIR.match(line)
        if header:
            table = header.group(1)
        elif pair and one_line(pair.group(2)):
            values.setdefault(table, {})[pair.group(1)] = pair.group(2).strip()
        else:
            raise MergeError(f"harness/codex.toml line {number}: only [table] and one-line key = value")
    return values


def sections(lines):
    """Return [(table, first line, line after the last)]; the first one is the top of the file."""
    found, table, start, still_open, quote = [], "", 0, 0, None
    for i, raw in enumerate(lines):
        line = raw.strip()
        # Lines inside a value that spans several lines are not headers.
        if quote:
            quote = None if quote in line else quote
            continue
        if still_open:
            still_open += depth(line)
            continue
        pair = ANY_KEY.match(line)
        if pair and not line.startswith("["):
            value = line[pair.end():]
            quote = next((q for q in ('"""', "'''") if value.count(q) == 1), None)
            still_open = 0 if quote else max(depth(value), 0)
            continue
        header = HEADER.match(line)
        if header or ARRAY_HEADER.match(line):
            found.append((table, start, i))
            table, start = (header.group(1) if header else None), i + 1
    found.append((table, start, len(lines)))
    return found


def merge(target, values):
    """Return the target text with the values set. Raise MergeError if it cannot be done safely."""
    lines = target.splitlines()
    for table, pairs in values.items():
        owned = [s for s in sections(lines) if s[0] == table]
        if len(owned) > 1:
            raise MergeError(f"config.toml has [{table}] more than once")
        if table:
            # The same values written another way would be set twice.
            top = sections(lines)[0]
            for raw in lines[top[1]:top[2]]:
                key = ANY_KEY.match(raw.strip())
                if key and (key.group(1) == table or key.group(1).startswith(table + ".")):
                    raise MergeError(f"config.toml sets {key.group(1)} outside [{table}]; move it there")
        if not owned:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(f"[{table}]")
            owned = [(table, len(lines), len(lines))]
        _, start, end = owned[0]
        for key, value in pairs.items():
            at = [i for i in range(start, end) if (PAIR.match(lines[i].strip()) or [None, None])[1] == key]
            if len(at) > 1:
                raise MergeError(f"config.toml sets {key} more than once")
            if at:
                if not one_line(PAIR.match(lines[at[0]].strip()).group(2)):
                    raise MergeError(f"config.toml: {key} spans several lines; make it one line")
                lines[at[0]] = f"{key} = {value}"
                continue
            # After the last key of the section, so top-level keys stay above the first table.
            last = max((i for i in range(start, end) if lines[i].strip()), default=start - 1)
            lines.insert(last + 1, f"{key} = {value}")
            end += 1
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="the config.toml to change")
    parser.add_argument("--dry-run", action="store_true", help="check --out, write nothing")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent.parent / "harness/codex.toml"
    try:
        values = read_values(source.read_text(encoding="utf-8")) if source.is_file() else {}
        count = sum(len(pairs) for pairs in values.values())
        if args.out:
            old = args.out.read_text(encoding="utf-8") if args.out.is_file() else ""
            new = merge(old, values)
    except (MergeError, OSError, UnicodeDecodeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        print("Nothing was changed in the Codex config.", file=sys.stderr)
        return 1
    print(f"codex config: {count} values")
    if args.out:
        if new == old:
            print(f"ok      {args.out}")
        elif args.dry_run:
            print(f"merge   {args.out}")
        else:
            args.out.write_text(new, encoding="utf-8")
            print(f"wrote   {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

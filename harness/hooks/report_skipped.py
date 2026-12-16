#!/usr/bin/env python3
"""Stop hook: show the user the deletes that guard_rm.py skipped since the last report."""
import json
import os
import re
import sys
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "harness/skipped"
SHOWN = 20


def main():
    try:
        session = json.loads(sys.stdin.read()).get("session_id")
        name = re.sub(r"[^\w-]", "_", str(session or "unknown"))
        lines = (STATE / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError, AttributeError):
        return 0
    done = STATE / f"{name}.reported"
    try:
        seen = int(done.read_text())
    except (OSError, ValueError):
        seen = 0
    new = []
    for line in lines[seen:]:
        try:
            item = json.loads(line)
            text = f"- {item['what']} ({item['why']}, in {item['cwd']})"
        except (ValueError, KeyError, TypeError):
            continue
        if text not in new:
            new.append(text)
    if not new:
        return 0
    try:
        done.write_text(str(len(lines)))
    except OSError:
        pass
    more = [f"- and {len(new) - SHOWN} more in {STATE / (name + '.jsonl')}"] if len(new) > SHOWN else []
    message = "\n".join([f"Deletes skipped: {len(new)}"] + new[:SHOWN] + more)
    print(json.dumps({"systemMessage": message}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

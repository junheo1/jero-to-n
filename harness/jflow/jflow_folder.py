"""jflow open and jflow export: the job without a repository (the research flow).

Called by jflow.py, which hands over itself as `j` for the ledger and marker helpers.
"""
import json
import os
import sys

sys.dont_write_bytecode = True


def open_job(args, j):
    folder = os.path.join(os.path.abspath(os.path.expanduser(args.work_root)), args.job)
    if os.path.lexists(os.path.join(folder, j.MARKER)) or os.path.lexists(os.path.join(folder, "repo")):
        j.die(f"{folder} holds a job already")
    os.makedirs(os.path.join(folder, "out"), exist_ok=True)
    marker = {"job": args.job, "ledger": os.path.abspath(os.path.expanduser(args.ledger)),
              "result": "out/result.md"}
    with open(os.path.join(folder, j.MARKER), "w", encoding="utf-8") as handle:
        json.dump(marker, handle)
    print(json.dumps({**marker, "folder": folder}))
    return 0


def export(args, j):
    folder, _, marker = j.find_job()
    lines = j.job_lines(marker)
    commit = j.pin(folder, marker) if "result" in marker else j.die("export is for a job without a repository")
    missing = j.receipts(lines, commit)
    if "file" not in ((j.last(lines, "job.added") or {}).get("exit") or []):
        missing.append("exit 'file' registered for this job")
    dest = os.path.abspath(os.path.expanduser(args.dest))
    if os.path.lexists(dest) and not args.replace:
        missing.append(f"a free destination ({dest} exists; --replace overwrites it)")
    if missing:
        print(f"jflow: job {marker['job']} may not leave yet; the result lacks: " + ", ".join(missing),
              file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(os.path.join(folder, marker["result"]), "rb") as source, open(dest, "wb") as target:
        target.write(source.read())
    j.append(marker["ledger"], "work", marker["job"], "exported", dest=dest, commit=commit)
    print(f"exported to {dest}")
    return 0

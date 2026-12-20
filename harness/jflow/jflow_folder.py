"""jflow open and jflow export: the job without a repository (the research flow).

  jflow export DEST [--replace]
      The exit `file`: copy out/result.md to DEST when the ledger holds every receipt for the file
      as it is now and the job was registered with that exit. Appends `exported`.
  jflow export --vault PATH [--replace]
      The exit `vault`: the same checks, then copy the file to PATH inside the vault, commit it
      there alone and run the vault's publish command. The path may not pass through a symbolic
      link, be a folder, or be ignored by git. The vault is vault.json beside the ledger,
      a file that stays on the machine: {"repo": "<working copy>", "branch": "<branch>",
      "publish": "<shell command run in the working copy after the commit, or empty>"}. Refuses a
      vault that is not on its branch or has changed tracked files. A failed commit is taken back
      (the file unstaged and restored), so the vault stays as it was. Pushing is left to the
      session, so that the push hook sees it; it appends `vault.pushed` after the push. Appends
      `exported` with the vault commit and how publish went; exit 1 when publish failed (the
      commit stays, and is not to be pushed).

Called by jflow.py, which hands over itself as `j` for the ledger and marker helpers.
"""
import json
import os
import shlex
import subprocess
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
    exit_name = "vault" if args.vault else "file"
    if exit_name not in ((j.last(lines, "job.added") or {}).get("exit") or []):
        missing.append(f"exit '{exit_name}' registered for this job")
    vault = load_vault(marker["ledger"], j) if args.vault else None
    if vault:
        dest = os.path.normpath(os.path.join(vault["repo"], args.dest))
        real = os.path.join(os.path.realpath(os.path.dirname(dest)), os.path.basename(dest))
        if os.path.isabs(args.dest) or not dest.startswith(vault["repo"] + os.sep) or real != dest or \
                os.path.islink(dest) or os.path.relpath(dest, vault["repo"]).split(os.sep)[0] == ".git":
            j.die(f"{args.dest}: give a path inside the vault {vault['repo']}, through no symbolic link")
        if os.path.isdir(dest):
            j.die(f"{args.dest} is a folder in the vault; give a file path")
        missing += vault_problems(vault, j)
        if j.git(vault["repo"], "check-ignore", "-q", "--", dest, check=False) is not None:
            missing.append(f"a path git does not ignore in the vault ({args.dest} is ignored)")
    else:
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
    if not vault:
        j.append(marker["ledger"], "work", marker["job"], "exported", dest=dest, commit=commit)
        print(f"exported to {dest}")
        return 0
    repo, path = vault["repo"], os.path.relpath(dest, vault["repo"])
    tracked = j.git(repo, "ls-files", "--error-unmatch", "--", path, check=False) is not None
    done = j.git(repo, "add", "--", path, check=False) is not None
    if done and j.git(repo, "diff", "--cached", "--quiet", "--", path, check=False) is not None:  # no change
        print(f"jflow: {path} in the vault is already this file; nothing to commit")
    elif done:
        done = j.git(repo, "commit", "--quiet", "-m", f"{marker['job']}: add {path}", "--", path,
                     check=False) is not None
    if not done:  # take it back, so the vault stays as it was and a retry can run
        j.git(repo, "reset", "--quiet", "--", path, check=False)
        if tracked:
            j.git(repo, "checkout", "--quiet", "--", path, check=False)
        else:
            os.unlink(dest)
        print(f"jflow: committing {path} in the vault failed (a git hook or signing?); the vault is as it was",
              file=sys.stderr)
        return 1
    vault_commit = j.git(repo, "rev-parse", "HEAD")
    published = "none"
    if vault.get("publish"):
        code = subprocess.run(vault["publish"], shell=True, cwd=repo, stdin=subprocess.DEVNULL).returncode
        published = "pass" if code == 0 else f"fail (exit {code})"
    j.append(marker["ledger"], "work", marker["job"], "exported", dest=dest, commit=commit, vault=repo,
             vault_commit=vault_commit, published=published)
    if published not in ("none", "pass"):
        print(f"committed {vault_commit[:12]} in {repo}; publish failed: {published}. Do not push it.",
              file=sys.stderr)
        return 1
    remote = j.git(repo, "config", f"branch.{vault['branch']}.remote", check=False) or "origin"
    print(f"committed {vault_commit[:12]} in {repo}; publish: {published}. Push it: "
          f"git -C {shlex.quote(repo)} push {shlex.quote(remote)} {shlex.quote(vault['branch'])}")
    return 0


def load_vault(ledger, j):
    path = os.path.join(os.path.dirname(ledger), "vault.json")
    try:
        with open(path, encoding="utf-8") as handle:
            vault = json.load(handle)
    except (OSError, ValueError) as error:
        j.die(f"the exit vault needs {path}: {error}")
    if not isinstance(vault, dict) or not vault.get("repo") or not vault.get("branch"):
        j.die(f'{path} must hold "repo" and "branch"')
    return {**vault, "repo": os.path.realpath(os.path.expanduser(vault["repo"]))}


def vault_problems(vault, j):
    repo = vault["repo"]
    top = j.git(repo, "rev-parse", "--show-toplevel", check=False)
    if not top or os.path.realpath(top) != repo:
        return [f"a vault working copy at {repo}"]
    problems = []
    branch = j.git(repo, "branch", "--show-current", check=False)
    if branch != vault["branch"]:
        problems.append(f"the vault on its branch {vault['branch']} (it is on {branch or 'no branch'})")
    if j.git(repo, "status", "--porcelain", "--untracked-files=no", check=False):
        problems.append("a vault without changes of its own (commit or put them away first)")
    return problems

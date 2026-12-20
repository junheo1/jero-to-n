"""jflow node: run a command of a job on another machine (a node) over ssh.

  jflow node
      List the nodes this job may use, with sudo allowed or not.
  jflow node [--timeout SECONDS] NODE -- CMD...
      Copy the job's working tree (the files git tracks and the untracked ones it does not ignore)
      to <root>/<job>/tree on NODE and run CMD there; exit with its exit code (255: ssh failed,
      124: timeout). The `--` is required. CMD given as one word is a shell command as it is;
      several words are quoted one by one. A job without a repository copies nothing and runs CMD
      in <root>/<job>. Submodules and nested repositories are not copied.

The nodes are in nodes.json beside the ledger, a file that stays on the machine:
  {"<name>": {"ssh": "<ssh destination>", "root": "<folder on the node>", "about": "<what it has>"}}
root defaults to /tmp/jflow-work. A job may use a node only when its `job.added` line or a later
`nodes.allowed` line names it. A command that names sudo, su, doas or pkexec is refused unless
the last of those lines says sudo: true; this catches mistakes, not a session that hides the word
(the auto mode rule and the node's own sudo settings are the real limit). ssh runs with
BatchMode, so it never waits for a password.

It never deletes anything on the node. A file it copied before and no longer copies stays there;
it lists those files (it keeps what it copied in out/node-<NODE>-files.txt).

Called by jflow.py, which hands over itself as `j`.
"""
import json
import os
import re
import shlex
import subprocess
import sys

sys.dont_write_bytecode = True

DEFAULT_ROOT = "/tmp/jflow-work"
SSH = ["ssh", "-o", "BatchMode=yes"]


def allowed(lines):
    """Return (node names, sudo) the job's ledger lines allow."""
    names, sudo = [], False
    for line in lines:
        if line["kind"] in ("job.added", "nodes.allowed"):
            for name in line.get("nodes") or []:
                if name not in names:
                    names.append(name)
            if "sudo" in line:
                sudo = line["sudo"] is True
    return names, sudo


def load_nodes(ledger, j):
    path = os.path.join(os.path.dirname(ledger), "nodes.json")
    try:
        with open(path, encoding="utf-8") as handle:
            nodes = json.load(handle)
    except FileNotFoundError:
        return path, {}
    except (OSError, ValueError) as error:
        j.die(f"cannot read {path}: {error}")
    if not isinstance(nodes, dict) or not all(isinstance(v, dict) and v.get("ssh") for v in nodes.values()):
        j.die(f"{path} must map each node name to an object with \"ssh\"")
    return path, nodes


def files_of(repo):
    listed = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            capture_output=True, check=True).stdout
    names = [os.fsdecode(name) for name in listed.split(b"\0") if name]
    # A submodule or a nested repository is one entry: copy it only as it is listed, not its inside.
    return sorted(name for name in dict.fromkeys(names)
                  if os.path.lexists(os.path.join(repo, name)) and not name.endswith("/")
                  and not os.path.isdir(os.path.join(repo, name)))


def copy(repo, files, ssh, tree):
    """Send the files to tree on the node with tar over ssh. Return the exit code."""
    pack = subprocess.Popen(["tar", "--null", "--no-recursion", "-T", "-", "-cf", "-"], cwd=repo,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    unpack = subprocess.Popen(SSH + [ssh, f"mkdir -p {shlex.quote(tree)} && tar -xmf - -C {shlex.quote(tree)}"],
                              stdin=pack.stdout, stdout=sys.stderr)
    pack.stdout.close()
    pack.communicate(b"".join(os.fsencode(name) + b"\0" for name in files))
    unpack.wait()
    return unpack.returncode or pack.returncode  # ssh first: a failed ssh kills tar by SIGPIPE


def node(args, j):
    repo, out, marker = j.find_job()
    lines = j.job_lines(marker)
    names, sudo = allowed(lines)
    path, nodes = load_nodes(marker["ledger"], j)
    if not args.node:
        if not names:
            print("this job may use no node")
        for name in names:
            about = nodes.get(name, {}).get("about") or ("not in " + path if name not in nodes else "")
            print(f"{name}: {about}")
        print(f"sudo: {'allowed' if sudo else 'not allowed'}")
        return 0
    if args.node not in names:
        j.die(f"job {marker['job']} may not use node {args.node} (allowed: {', '.join(names) or 'none'}); "
              "ask the user through chief")
    if args.node not in nodes:
        j.die(f"node {args.node} is not in {path}")
    if args.rest or args.cmd[:1] != ["--"] or len(args.cmd) < 2:
        j.die("give the command after -- (jflow node [--timeout SECONDS] NODE -- CMD)")
    words = args.cmd[1:]
    cmd = words[0] if len(words) == 1 else shlex.join(words)
    if re.search(r"(^|[^\w-])(sudo|su|doas|pkexec)([^\w-]|$)", cmd) and not sudo:
        j.die(f"job {marker['job']} may not use sudo; ask the user through chief")
    spec = nodes[args.node]
    folder = f"{spec.get('root') or DEFAULT_ROOT}/{marker['job']}"
    where = folder
    if "result" not in marker:  # a job with a repository: copy its working tree
        where = folder + "/tree"
        files = files_of(repo)
        record = os.path.join(out, f"node-{args.node}-files.txt")
        try:
            with open(record, encoding="utf-8", errors="surrogateescape") as handle:
                before = set(handle.read().split("\0")) - {""}
        except FileNotFoundError:
            before = set()
        code = copy(repo, files, spec["ssh"], where)
        if code:
            print(f"jflow: copying to {args.node} failed (exit {code})", file=sys.stderr)
            return 255 if code in (255, -13) else 1
        with open(record, "w", encoding="utf-8", errors="surrogateescape") as handle:
            handle.write("".join(name + "\0" for name in files))
        stale = sorted(before - set(files))
        if stale:
            print(f"jflow: {len(stale)} file(s) copied before are still in {where} on {args.node} "
                  f"(jflow deletes nothing there): " + ", ".join(stale[:20]), file=sys.stderr)
    try:
        code = subprocess.run(SSH + [spec["ssh"], f"mkdir -p {shlex.quote(where)} && cd {shlex.quote(where)} || exit 255\n{cmd}"],
                              stdin=subprocess.DEVNULL, timeout=args.timeout).returncode
    except subprocess.TimeoutExpired:
        print(f"jflow: timeout after {args.timeout}s; the command may still run on {args.node}", file=sys.stderr)
        return 124
    if code == 255:
        print(f"jflow: ssh to {args.node} failed or the command exited 255", file=sys.stderr)
    return code

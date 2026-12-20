#!/usr/bin/env python3
"""PreToolUse hook (Bash): skip pushes and GitHub changes that are hard to take back, without asking.

A remote is mine when the owner in its push address is in my-accounts.txt; the remote's name does not
matter. Any other remote, or one whose address cannot be read, is upstream.
  - mine: pushes run, also forced ones; skipped are a forced push to main, master or release/*,
    deleting a branch or tag, --mirror and --prune
  - upstream: every push is skipped; fetch and pull are not checked
  - gh: reading, `gh pr create` and `gh run rerun` run; everything else that changes GitHub is skipped
  - the host does not matter: github.com and a GitHub server of one's own (https://<host>/api/v3) are
    treated alike, and whose a repository is depends only on the owner in its address
  - a jflow working copy (it has .git/jflow.json): a push or `gh pr create` runs only when
    `jflow check-exit` finds the receipts of the job's commit in the ledger
Pushes inside bash -c, eval and the shell scripts a command runs are checked too. Not covered: pushes
inside make, npm, compiled programs and Python files.
"""
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_common import SHELLS, UNKNOWN, WRAPPERS, ConfigError, Reader, main  # noqa: E402

ACCOUNTS = Path(__file__).resolve().parent / "my-accounts.txt"
JFLOW = Path(__file__).resolve().parent.parent / "jflow/jflow.py"
PROTECTED = re.compile(r"(main|master|release/.+)$")

GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--exec-path"}
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
# Common commands that cannot be an alias, so git does not have to be asked about them.
GIT_COMMANDS = {"add", "am", "apply", "bisect", "blame", "branch", "cat-file", "cherry-pick", "clean", "clone",
                "commit", "describe", "diff", "fetch", "grep", "init", "log", "ls-files", "ls-remote", "merge", "mv",
                "pull", "rebase", "reflog", "reset", "restore", "rev-list", "rev-parse", "rm", "show", "stash",
                "status", "submodule", "tag", "worktree"}

# gh commands that only read or only change this computer. None allows every subcommand.
GH_ALLOWED = {
    "pr": {"list", "view", "diff", "checks", "status", "checkout", "create", "new"},
    "issue": {"list", "view", "status"},
    "repo": {"list", "view", "clone", "set-default"},
    # rerun starts a finished CI run again and changes nothing else.
    "run": {"list", "view", "watch", "download", "rerun"},
    "workflow": {"list", "view"},
    "release": {"list", "view", "download", "verify", "verify-asset"},
    "gist": {"list", "view", "clone"},
    "label": {"list"}, "cache": {"list"}, "secret": {"list"}, "variable": {"list", "get"},
    "project": {"list", "view", "field-list", "item-list"}, "ruleset": {"list", "view", "check"},
    "org": {"list"}, "ssh-key": {"list"}, "gpg-key": {"list"}, "extension": {"list", "search"},
    "auth": {"status", "setup-git", "token"}, "alias": {"list"}, "config": None, "search": None,
    "status": None, "browse": None, "completion": None, "help": None, "version": None, "attestation": None,
}

UPSTREAM = "not my remote; only fetch, pull and opening a pull request are allowed there"
UNREADABLE = "the remote's address cannot be read, so it counts as upstream"
DELETION = "deletes a branch or tag on the remote; clean up later"
PYTHON_PUSH = re.compile(r"(?:system|popen|run|call|Popen|check_\w+)\(.{0,40}?\bgit\b.{0,80}?\bpush\b"
                         r"|(?:system|popen|run|call|Popen|check_\w+)\([\[\s'\"]{0,4}gh\b", re.S)
# The REST and GraphQL API of github.com, and of a GitHub server on any other host.
GITHUB_API = re.compile(r"\bapi\.github\.com\b|(?:^|[/@])[^/\s]+/api/(?:v3|graphql)(?:[/?#]|$)")


def accounts(path=ACCOUNTS):
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as e:
        raise ConfigError(f"cannot read my-accounts.txt: {e}")
    names = {line.split("#")[0].strip().lower() for line in lines} - {""}
    if not names:
        raise ConfigError("my-accounts.txt has no accounts")
    return names


def owner(url):
    """The account in a git address such as git@host:owner/repo or https://host/owner/repo, or None."""
    m = re.match(r"(?:https?|ssh|git)://[^/]+/(.+)$", url) or re.match(r"[^/:]+:(?!/)(.+)$", url)
    parts = m.group(1).strip("/").split("/") if m else []
    return parts[0].lower() if len(parts) == 2 else None


def gh_owner(name):
    """The account in a repository as gh takes it: [HOST/]OWNER/REPO or a full address, or None."""
    if "://" in name or "@" in name:
        return owner(name)
    parts = name.strip("/").split("/")
    return parts[-2].lower() if len(parts) in (2, 3) and all(parts) else None


class Checker(Reader):
    COMMANDS = frozenset({"git", "gh", "hub", "find", "xargs", "ssh", "curl"})
    RISKY = re.compile(r"\bgit\b.*\bpush\b|\bgh\b", re.S)

    def __init__(self, cwd, home=None, mine=None):
        super().__init__(cwd, home)
        self._mine = mine
        self.urls = {}         # remotes added or changed earlier in the same command
        self.branch = None     # branch switched to earlier in the same command
        self.changed = False   # git settings changed earlier in the same command

    def mine(self):
        if self._mine is None:
            self._mine = accounts()
        return self._mine

    def is_mine(self, url):
        return owner(url) in self.mine()

    def handle(self, name, args, redirects, pipeline, st):
        if name == "git":
            self.git(args, st)
        elif name == "gh":
            self.gh(args, st)
        elif name == "hub":
            self.skip("hub " + " ".join(args[:3]), "use git or gh")
        elif name == "find":
            for i, a in enumerate(args):
                if a in ("-exec", "-execdir", "-ok", "-okdir"):
                    rest = args[i + 1:]
                    end = next((j for j, x in enumerate(rest) if x in (";", "+")), len(rest))
                    self.per_item([x.replace("{}", UNKNOWN) for x in rest[:end]], st)
        elif name == "xargs":
            start = next((i for i, a in enumerate(args)
                          if os.path.basename(a) in {"git", "gh"} | SHELLS | WRAPPERS), None)
            if start is not None:
                self.per_item(args[start:] + [UNKNOWN], st)
        elif name == "ssh":
            text = " ".join(args)
            if self.RISKY.search(text):
                start = next(i for i, a in enumerate(args) if re.search(r"\b(git|gh)\b", a))
                probe = Checker("/", self.home, self._mine)
                probe.check_shell(" ".join(args[start:]))
                if probe.skips:
                    self.skip("ssh: " + probe.skips[0][0], "runs on another computer")
        else:
            self.curl(args)

    def per_item(self, argv, st):
        if argv:
            self.command(argv[0], argv[1:], [], True, [], st.copy())

    def python(self, text, st):
        if PYTHON_PUSH.search(text):
            self.skip("git push or gh from Python code", "run it as a shell command so it can be checked")

    # -- git --

    def git(self, args, st, depth=0):
        st = st.copy()
        options = []
        while args and args[0].startswith("-"):
            option, value = args[0], args[1] if len(args) > 1 else ""
            if option == "-C":
                self.cd([value], st)
            elif option.startswith("--git-dir="):
                options.append(option)
            elif option == "--git-dir":
                options.append(f"--git-dir={value}")
            elif option in ("-c", "--config-env") and re.match(r"(remote|url|alias|branch|push)\.", value, re.I):
                self.changed = True
            args = args[2:] if option in GIT_VALUE_OPTIONS else args[1:]
        if not args:
            return
        command, args = args[0], args[1:]
        if command == "push":
            for cwd in st.cwds:
                self.push(args, cwd, options)
        elif command in ("send-pack", "http-push"):
            self.skip(f"git {command}", "use git push")
        elif command == "subtree" and args[:1] == ["push"]:
            names = [a for a in args[1:] if not a.startswith("-")]
            for cwd in st.cwds:
                self.push(names[-2:], cwd, options)
        elif command == "remote":
            self.remote(args)
        elif command == "config":
            if not any(a.startswith(("--get", "--list")) or a in ("-l", "get", "list") for a in args):
                self.changed = self.changed or any(
                    re.match(r"(remote|url|alias|branch|push)\.", a, re.I) and i + 1 < len(args)
                    for i, a in enumerate(args))
        elif command in ("checkout", "switch"):
            for cwd in st.cwds:
                self.checkout(command, args, cwd, options)
        elif command == UNKNOWN or command not in GIT_COMMANDS:
            for cwd in st.cwds:
                alias = self.ask(cwd, options, "config", "--get", f"alias.{command}")
                if not alias or depth > 3:
                    continue
                if alias.startswith("!"):
                    self.nested(alias[1:] + " " + " ".join(shlex.quote(a) for a in args), st.copy())
                else:
                    self.git(shlex.split(alias) + args, st, depth + 1)

    @staticmethod
    def ask(cwd, options, *args):
        """The output of a git command that only reads, or None."""
        if cwd is None:
            return None
        try:
            run = subprocess.run(["git", "-C", cwd, *options, *args], capture_output=True, text=True, timeout=3,
                                 stdin=subprocess.DEVNULL)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        return run.stdout.strip() if run.returncode == 0 else None

    def remote(self, args):
        names = [a for a in args if not a.startswith("-")]
        if names[:1] == ["add"] and len(names) >= 3:
            self.urls[names[-2]] = names[-1]
        elif names[:1] == ["set-url"] and len(names) >= 3:
            self.urls[names[1]] = names[2]
        elif names[:1] == ["rename"]:
            self.changed = True

    def checkout(self, command, args, cwd, options):
        """Remember the branch this switches to; "" when it cannot be told. Restoring files changes nothing."""
        names = [a for a in args if not a.startswith("-") or a == "-"]
        if not names or "--" in args:
            return
        if names[0] == "-" or names[0].startswith("@{") or UNKNOWN in names[0]:
            self.branch = ""
        elif {"-t", "--track"} & set(args) and not {"-b", "-B", "-c", "-C"} & set(args):
            self.branch = names[0].split("/", 1)[-1]
        elif command == "switch" or {"-b", "-B", "--orphan"} & set(args):
            self.branch = names[0]
        elif len(names) == 1 and self.ask(cwd, options, "for-each-ref", f"refs/heads/{names[0]}",
                                          f"refs/remotes/*/{names[0]}"):
            self.branch = names[0]

    def push(self, args, cwd, options):
        """Check one git push."""
        label = "git push " + " ".join(args)
        flags, words, repo, i = [], [], None, 0
        while i < len(args):
            a = args[i]
            if a == "--":
                words += args[i + 1:]
                break
            if a in PUSH_VALUE_OPTIONS:
                repo = args[i + 1] if a == "--repo" and i + 1 < len(args) else repo
                i += 2
                continue
            if a.startswith("--repo="):
                repo = a[7:]
            elif a.startswith("--"):
                flags.append(a)
            elif a.startswith("-") and len(a) > 1:
                flags += ["-" + c for c in a[1:].split("o")[0]]   # -fu is -f -u; the rest of -oX is a value
            else:
                words.append(a)
            i += 1
        if {"-n", "--dry-run"} & set(flags):
            return
        remote, specs = (words[0], words[1:]) if words else (repo, [])

        settings = {}
        for line in (self.ask(cwd, options, "config", "--list", "-z") or "").split("\0"):
            key, _, value = line.partition("\n")
            settings.setdefault(key, []).append(value)
        branch = self.branch
        if branch is None:
            branch = self.ask(cwd, options, "symbolic-ref", "--short", "-q", "HEAD")
        if remote is None:
            known = {k[7:-4] for k in settings if k.startswith("remote.") and k.endswith(".url")} | set(self.urls)
            for key in (f"branch.{branch}.pushremote", "remote.pushdefault", f"branch.{branch}.remote"):
                if key in settings:
                    remote = settings[key][-1]
                    break
            else:
                remote = known.pop() if len(known) == 1 else "origin"

        why = self.remote_problem(remote, cwd, options) or self.exit_problem(cwd)
        if why:
            self.skip(label, why)
            return

        def has(*names):
            return any(f == n or f.startswith(n + "=") for f in flags for n in names)
        if has("--mirror", "--prune") or settings.get(f"remote.{remote}.mirror", [""])[-1].lower() == "true":
            self.skip(label, "can delete every remote branch that is not on this computer")
            return
        if has("--recurse-submodules") and not {"--recurse-submodules=no", "--recurse-submodules=check"} & set(flags):
            self.skip(label, "also pushes the submodules; push them one by one")
            return
        if has("-d", "--delete") or any(re.match(r"\+?:.", s) for s in specs):
            self.skip(label, DELETION)
            return
        if any(UNKNOWN in s for s in specs):
            self.skip(label, "the branch is only known when the command runs")
            return
        forced = has("-f", "--force", "--force-with-lease")
        if not specs:
            specs = settings.get(f"remote.{remote}.push", [])
        if not specs:
            mode = settings.get("push.default", ["simple"])[-1]
            if has("--all", "--branches") or mode == "matching":
                specs = [":"]
            elif mode in ("upstream", "tracking"):
                specs = [f"HEAD:{x}" for x in settings.get(f"branch.{branch}.merge", [branch or ""])]
            elif not has("--tags"):
                specs = ["HEAD"]
        for spec in specs:
            if not (forced or spec.startswith("+")):
                continue
            target = spec.lstrip("+").split(":")[-1]
            if target in ("HEAD", "@"):
                target = branch or ""
            target = re.sub(r"^refs/heads/", "", target)
            if not target or "*" in target or PROTECTED.match(target):
                self.skip(label, "forced push to main, master or release/*" if target and "*" not in target
                          else "forced push that can reach main, master or release/*")
                return

    def remote_problem(self, remote, cwd, options):
        """Why nothing may be pushed to this remote, or None when it is mine."""
        if UNKNOWN in remote or self.changed:
            return UNREADABLE
        if remote in self.urls:
            urls = [self.urls[remote]]
        elif re.search(r"[:/]", remote):
            urls = (self.ask(cwd, options, "ls-remote", "--get-url", remote) or "").splitlines()
        else:
            urls = (self.ask(cwd, options, "remote", "get-url", "--push", "--all", remote) or "").splitlines()
        if not urls:
            return UNREADABLE
        return None if all(self.is_mine(u) for u in urls) else UPSTREAM

    def exit_problem(self, cwd):
        """Why a jflow working copy may not send its work out yet, or None."""
        git_dir = self.ask(cwd, [], "rev-parse", "--absolute-git-dir")
        if not git_dir or not os.path.isfile(os.path.join(git_dir, "jflow.json")):
            return None
        try:
            run = subprocess.run([sys.executable, str(JFLOW), "check-exit", "--exit", "pr", "--repo", cwd],
                                 capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return "jflow: the exit check could not run"
        return None if run.returncode == 0 else (run.stderr.strip() or "jflow: the exit check failed")

    # -- GitHub --

    def gh(self, args, st):
        words, options, i = [], [], 0
        while i < len(args):   # -R owner/repo can stand before the command
            if args[i] in ("-R", "--repo") and len(words) < 2:
                i += 2
                continue
            (options if args[i].startswith("-") else words).append(args[i])
            i += 1
        if not words or {"--help", "-h", "--version"} & set(options):
            return
        command, sub = words[0], words[1] if len(words) > 1 else None
        label = "gh " + " ".join(words[:3])
        if command == "pr" and sub in ("create", "new"):
            for why in filter(None, map(self.exit_problem, st.cwds)):
                self.skip(label, why)
        elif command == "api":
            self.gh_api(args[args.index("api") + 1:])
        elif command == "repo" and sub == "sync":
            if "--force" in options or not all(gh_owner(w) in self.mine() for w in words[2:3]):
                self.skip(label, "only my own fork, without --force")
        elif command not in GH_ALLOWED or (GH_ALLOWED[command] is not None and sub and sub not in GH_ALLOWED[command]):
            self.skip(label, "changes GitHub; only reading and gh pr create are allowed")

    def gh_api(self, args):
        method, fields, path = None, [], None
        i = 0
        while i < len(args):
            a = args[i]
            value = args[i + 1] if i + 1 < len(args) else ""
            if a in ("-X", "--method"):
                method = value
                i += 1
            elif a.startswith("--method=") or re.match(r"-X.", a):
                method = a.split("=", 1)[1] if "=" in a else a[2:]
            elif a in ("-f", "-F", "--field", "--raw-field", "--input"):
                fields.append(value)
                i += 1
            elif a.startswith(("--field=", "--raw-field=", "--input=")) or re.match(r"-[fF].", a):
                fields.append(a)
            elif a in ("-H", "--header", "-q", "--jq", "-t", "--template", "-p", "--preview", "--hostname", "--cache"):
                i += 1
            elif not a.startswith("-") and path is None:
                path = a
            i += 1
        if path == "graphql":
            text = " ".join(fields)
            reads = bool(fields) and not re.search(r"\bmutation\b|=@|" + UNKNOWN, text) and "query=" in text
        else:
            reads = (method or ("POST" if fields else "GET")).upper() in ("GET", "HEAD")
        if not reads:
            self.skip(f"gh api {path or ''}", "changes GitHub; only reading and gh pr create are allowed")

    def curl(self, args):
        if not any(GITHUB_API.search(a) for a in args):
            return
        text = " ".join(args)
        method = re.search(r"(?:^|\s)(?:-[a-zA-Z]*X\s*|--request[ =])(\w+)", text)
        data = any(re.match(r"--(data|form|json|upload-file)|-[a-zA-Z]*[dFT]", a) for a in args)
        if (method.group(1).upper() not in ("GET", "HEAD") if method else data):
            self.skip("curl to the GitHub API", "changes GitHub; only reading and gh pr create are allowed")


def check(tool, data, cwd, home=None, mine=None):
    if tool != "Bash":
        return []
    checker = Checker(cwd, home, mine)
    checker.check_shell(data.get("command"))
    return checker.skips


if __name__ == "__main__":
    sys.exit(main("guard_git_push", check))

"""Reading a change from git so that the repository cannot change what is read.

Paths and blob ids come from `git diff --raw -z`; file contents come from one
`git cat-file --batch` process; added and deleted lines are computed here with difflib.
So no diff driver, textconv command, attribute, prefix or quoting setting of the
repository is used, and paths that are not UTF-8 are kept as they are."""
import difflib
import subprocess

NULL = "0" * 40
SUBMODULE = "160000"


class GitError(Exception):
    pass


def git(repo, *args, ok=(0,)):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode not in ok:
        raise GitError(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="surrogateescape")


class Blobs:
    """Object contents by id or `<rev>:<path>`, through one `git cat-file --batch`."""

    def __init__(self, repo):
        self.proc = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.cache = {}

    def data(self, name):
        """The blob's bytes, not kept in the cache; None when there is no such object or
        it is not a blob."""
        if name is None or name == NULL:
            return None
        self.proc.stdin.write(name.encode("utf-8", errors="surrogateescape") + b"\n")
        self.proc.stdin.flush()
        header = self.proc.stdout.readline().decode(errors="replace").split()
        if len(header) != 3:
            return None                       # "<name> missing" and the like
        body = self.proc.stdout.read(int(header[2]))
        self.proc.stdout.read(1)              # the newline after the contents
        return body if header[1] == "blob" else None

    def text(self, name):
        """The object's text, or None when there is no such object or it is not a blob."""
        if name is None or name == NULL:
            return None
        if name not in self.cache:
            body = self.data(name)
            self.cache[name] = None if body is None else body.decode("utf-8", errors="replace")
        return self.cache[name]

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc.wait()


class FileChange:
    def __init__(self, path, status, old_mode, new_mode, old_blob, new_blob):
        self.path, self.status = path, status
        self.old_mode, self.new_mode = old_mode, new_mode
        self.old_blob, self.new_blob = old_blob, new_blob
        self.content_changed = old_blob != new_blob
        self.submodule = SUBMODULE in (old_mode, new_mode)
        self.before = self.after = None       # texts, None when absent
        self.added, self.deleted = [], []     # [(line number from 1, text)]


def line_changes(before, after):
    """([(n, text)] added in after, [(n, text)] deleted from before)."""
    a, b = (before or "").splitlines(), (after or "").splitlines()
    added, deleted = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ("replace", "delete"):
            deleted += [(i + 1, a[i]) for i in range(i1, i2)]
        if op in ("replace", "insert"):
            added += [(j + 1, b[j]) for j in range(j1, j2)]
    return added, deleted


def changed_files(repo, base, head, blobs):
    """FileChange of every path the change touches, with texts and line changes."""
    raw = git(repo, "diff", "--raw", "-z", "--no-renames", "--no-abbrev", "--no-relative",
              "--no-ext-diff", "--ignore-submodules=none", base, head)
    parts, files = raw.split("\0"), []
    for meta, path in zip(parts[0::2], parts[1::2]):
        if not meta.startswith(":"):
            continue
        old_mode, new_mode, old_blob, new_blob, letter = meta[1:].split()
        status = {"A": "added", "D": "deleted"}.get(letter[0], "modified")
        f = FileChange(path, status, old_mode, new_mode, old_blob, new_blob)
        if f.content_changed and not f.submodule:
            f.before, f.after = blobs.text(old_blob), blobs.text(new_blob)
            f.added, f.deleted = line_changes(f.before, f.after)
        elif not f.submodule:
            f.before = f.after = blobs.text(new_blob)
        files.append(f)
    return files

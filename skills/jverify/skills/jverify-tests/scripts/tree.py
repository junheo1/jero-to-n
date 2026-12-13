"""Writing one commit out of git objects into a folder, and finding its Go modules.

No checkout and no `git archive`: no .gitattributes, filters or hooks of the repository
apply. Files are created with O_EXCL and O_NOFOLLOW, and symbolic links are made last, so
nothing is written outside the folder; names that the file system cannot hold side by
side (on macOS, names that differ only in case) stop the run."""
import os

from gitread import git


class TreeError(Exception):
    pass


def module_path(go_mod):
    """The module path a go.mod text declares, or None. Go also takes the block form
    `module (` with the path on a later line."""
    lines = [line.split("//", 1)[0].strip() for line in go_mod.splitlines()]
    for i, line in enumerate(lines):
        if line[:6] != "module" or (line[6:7] and line[6] not in " \t("):
            continue
        rest = line[6:].strip()
        if rest.startswith("("):
            rest = rest[1:].strip() or next((n for n in lines[i + 1:] if n), "")
        words = rest.rstrip(")").split()
        return words[0].strip('"`') if words else None
    return None


def in_scope(folder):
    """Whether a folder can be a package of this module: not test data or vendored code."""
    parts = folder.split("/")
    return "testdata" not in parts and "vendor" not in parts


class Tree:
    def __init__(self, repo, sha, dest, blobs):
        self.root, self.go_dirs, self.modules, self.skipped = dest, set(), {}, []
        self.tmp = dest + "-tmp"
        os.makedirs(dest)
        os.makedirs(self.tmp)
        real_root = os.path.realpath(dest)
        links = []
        for entry in filter(None, git(repo, "ls-tree", "-r", "-z", "--full-tree", sha).split("\0")):
            meta, path = entry.split("\t", 1)
            mode, kind, obj = meta.split()
            parts = path.split("/")
            if kind != "blob" or any(p in ("", ".", "..", ".git") for p in parts):
                self.skipped.append(path)     # submodules, and names git itself refuses
                continue
            data = blobs.data(obj)
            if data is None:
                raise TreeError(f"git has no contents for {path} ({obj}); is the clone partial?")
            folder = os.path.join(dest, *parts[:-1])
            os.makedirs(folder, exist_ok=True)
            if not (os.path.realpath(folder) + os.sep).startswith(real_root + os.sep):
                raise TreeError(f"{path}: its folder leads outside the tree")
            if mode == "120000":
                links.append((os.path.join(folder, parts[-1]), os.fsdecode(data)))
            else:
                self._write(os.path.join(folder, parts[-1]), data, mode == "100755", path)
            if path.endswith(".go"):
                self.go_dirs.add(os.path.dirname(path) or ".")
            if parts[-1] == "go.mod":
                mod = module_path(data.decode("utf-8", "replace"))
                if mod:
                    self.modules[os.path.dirname(path) or "."] = mod
        for target, points_to in links:
            try:
                os.symlink(points_to, target)
            except FileExistsError as e:
                raise TreeError(f"{target}: the file system cannot hold two names that differ "
                                "only in case") from e

    @staticmethod
    def _write(target, data, executable, path):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(target, flags, 0o755 if executable else 0o644)
        except FileExistsError as e:
            raise TreeError(f"{path}: the file system cannot hold two names that differ only "
                            "in case") from e
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def module_of(self, folder):
        """The folder of the nearest go.mod at or above folder, or None."""
        roots = [m for m in self.modules
                 if m == "." or folder == m or folder.startswith(m + "/")]
        return max(roots, key=len) if roots else None

    def pattern(self, folder):
        """(module folder, package pattern) to test the package in folder, or None."""
        mod = self.module_of(folder)
        if mod is None:
            return None
        rel = folder if mod == "." else folder[len(mod):].lstrip("/")
        return mod, ("." if rel in ("", ".") else "./" + rel)

    def folder_of(self, mod, import_path):
        """The package folder of an import path reported by go test run in module mod."""
        base = self.modules[mod]
        if import_path == base:
            return mod
        if import_path.startswith(base + "/"):
            rel = import_path[len(base) + 1:]
            return rel if mod == "." else f"{mod}/{rel}"
        return import_path


def owner(path, tree):
    """The package folder a changed file belongs to in tree, or None: its own folder or the
    nearest one above it that holds Go files (for test data and embedded files)."""
    folder = os.path.dirname(path) or "."
    while True:
        if folder in tree.go_dirs and in_scope(folder):
            return folder
        if folder == ".":
            return None
        folder = os.path.dirname(folder) or "."

"""A clone of a fixture's remote for the skills' tests: each change is a new branch."""
import importlib.util
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("jverify_testkit_build", HERE / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)
GIT_ENV = {"GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.test", "GIT_COMMITTER_NAME": "T",
           "GIT_COMMITTER_EMAIL": "t@example.test", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1"}


def cases():
    """The seeded cases: case.toml plus `patch`, the text of change.patch."""
    out = []
    for folder in sorted(p for p in (HERE / "cases").iterdir() if p.is_dir()):
        with open(folder / "case.toml", "rb") as f:
            meta = tomllib.load(f)
        meta["patch"] = (folder / "change.patch").read_text(encoding="utf-8")
        out.append(meta)
    return out


class ClassCleanup:
    """Lets one Repo live for a whole test class: Repo(ClassCleanup(cls))."""

    def __init__(self, cls):
        self.addCleanup = cls.addClassCleanup


class Repo:
    def __init__(self, case, fixture="sessiond"):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        root = Path(os.path.realpath(tmp.name))
        self.shas = build.build(fixture, root / "remote")
        self.path = str(root / "work")
        self.out = root / "out"
        subprocess.run(["git", "clone", "-q", str(root / "remote" / "remote.git"), self.path],
                       check=True, env={**os.environ, **GIT_ENV})
        self.base = self.shas["01-base"]
        self.n = 0

    def git(self, *args, **kw):
        return subprocess.run(["git", "-C", self.path, *args], check=True, capture_output=True, text=True,
                              env={**os.environ, **GIT_ENV}, **kw).stdout.strip()

    def change(self, files=None, patch=None, parent=None):
        """Commit `files` ({path: text, or None to delete}) and `patch` on a new branch."""
        self.n += 1
        self.git("checkout", "-q", "-B", f"c{self.n}", parent or self.base)
        for rel, text in (files or {}).items():
            p = Path(self.path) / rel
            if text is None:
                p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
        if patch:
            self.git("apply", "--whitespace=nowarn", "-", input=patch)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", f"change {self.n}")
        return self.git("rev-parse", "HEAD")

    def read(self, rel, rev=None):
        return self.git("show", f"{rev or self.base}:{rel}") + "\n"

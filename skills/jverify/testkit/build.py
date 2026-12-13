#!/usr/bin/env python3
"""Build a fixture's git history in a folder, with the same commit SHAs every time.

Usage: build.py --fixture sessiond --out DIR
Writes DIR/remote.git (a bare repository) and prints one "<commit-name> <sha>" line per
commit. DIR must not exist or be empty. No git repository is kept inside this repository.

A fixture is testkit/fixtures/<name>/commits/<NN-name>/: the files that commit adds or
replaces, plus COMMIT.toml (branch, parent commit name, message, optional delete list).
Commits are applied in name order. To extend a fixture add a later commit; never edit an
earlier one, because SHAS.json and the seeded cases point at these SHAs.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATE = "2026-01-02T03:04:05+00:00"
ENV = {
    "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.test",
    "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.test",
    "GIT_AUTHOR_DATE": DATE, "GIT_COMMITTER_DATE": DATE,
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
    "LC_ALL": "C", "TZ": "UTC",
}


class BuildError(Exception):
    pass


def _git(cwd, *args):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **ENV}
    r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
                        "-c", "core.fileMode=false", *args],
                       cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise BuildError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def expected_shas(fixture):
    """The SHAs written down in SHAS.json: {commit name: sha}."""
    return json.loads((HERE / "fixtures" / fixture / "SHAS.json").read_text(encoding="utf-8"))


def build(fixture, out):
    """Create out/remote.git and return {commit name: sha} in commit order."""
    src = HERE / "fixtures" / fixture / "commits"
    if not src.is_dir():
        raise BuildError(f"no fixture {fixture}")
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise BuildError(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    work = out / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    shas = {}
    for cdir in sorted(p for p in src.iterdir() if p.is_dir()):
        with open(cdir / "COMMIT.toml", "rb") as f:
            meta = tomllib.load(f)
        branch, parent = meta["branch"], meta.get("parent", "")
        if parent:
            if parent not in shas:
                raise BuildError(f"{cdir.name}: parent {parent} comes later or is missing")
            _git(work, "checkout", "-q", "-B", branch, shas[parent])
        for rel in meta.get("delete", []):
            _git(work, "rm", "-q", "--", rel)
        for f in sorted(cdir.rglob("*")):
            if f.is_file() and f.name not in ("COMMIT.toml", ".DS_Store"):
                dest = work / f.relative_to(cdir)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dest)
                os.chmod(dest, 0o644)
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", meta["message"])
        shas[cdir.name] = _git(work, "rev-parse", "HEAD")
    remote = out / "remote.git"
    _git(out, "clone", "-q", "--bare", str(work), str(remote))
    for branch in sorted(set(_git(work, "branch", "--format=%(refname:short)").split())):
        _git(work, "push", "-q", str(remote), f"{branch}:{branch}")
    _git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    shutil.rmtree(work)
    return shas


def build_goproxy(out):
    """Write a GOPROXY file tree (file://<out>) from testkit/fixtures/goproxy-src/.

    goproxy-src/<module path>@<version>/ holds one module version's files. The fixture's
    external dependencies come only from here, so no network is needed.
    """
    import zipfile
    src = HERE / "fixtures" / "goproxy-src"
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise BuildError(f"{out} is not empty")
    versions = {}
    for gomod in sorted(src.rglob("go.mod")):
        mdir = gomod.parent
        rel = mdir.relative_to(src).as_posix()
        module, _, version = rel.rpartition("@")
        if not module or not version or module != module.lower():
            raise BuildError(f"goproxy-src/{rel}: want <lowercase module path>@<version>")
        vdir = out / module / "@v"
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / f"{version}.info").write_text(
            json.dumps({"Version": version, "Time": "2026-01-02T03:04:05Z"}), encoding="utf-8")
        shutil.copyfile(gomod, vdir / f"{version}.mod")
        with zipfile.ZipFile(vdir / f"{version}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(p for p in mdir.rglob("*") if p.is_file() and p.name != ".DS_Store"):
                info = zipfile.ZipInfo(f"{module}@{version}/{f.relative_to(mdir).as_posix()}",
                                       date_time=(2026, 1, 2, 3, 4, 4))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, f.read_bytes())
        versions.setdefault(module, []).append(version)
    for module, vs in versions.items():
        (out / module / "@v" / "list").write_text("\n".join(sorted(vs)) + "\n", encoding="utf-8")
    return versions


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        shas = build(args.fixture, args.out)
    except BuildError as e:
        sys.stderr.write(f"build: {e}\n")
        return 1
    for name, sha in shas.items():
        print(name, sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())

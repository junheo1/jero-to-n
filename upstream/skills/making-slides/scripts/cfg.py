#!/usr/bin/env python3
"""Print one making-slides setting, or check what a run needs.

Usage: cfg.py <key>            e.g. cfg.py tools.soffice, cfg.py python
       cfg.py --check [keys]   list missing settings with install hints (exit 1 if any)
       cfg.py --show           every setting and where it was found
       cfg.py --save key=value [key=value ...]   write answers to config.yaml in the user config folder
Lookup order and keys: slidekit/config.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from slidekit import config  # noqa: E402

ALL = ["python", "slides_root", "profile", "ref_dir", "official_pptx_glob"] + \
      [f"tools.{t}" for t in list(config.TOOLS) + ["lo_profile", "puppeteer_cache"]]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        sys.exit(__doc__)
    if argv[0] == "--check":
        keys = argv[1:] or ["tools.soffice", "tools.drawio"]
        miss = config.check(keys)
        print(config.missing_message(miss) if miss else "ok: " + ", ".join(keys))
        for k in config.defaulted(keys):
            print(f"default only: {k} = {config.get(k)} (nobody set it; confirm with the user)")
        print(f"user config folder: {config.config_dir()}")
        sys.exit(1 if miss else 0)
    if argv[0] == "--save":
        pairs = [a.split("=", 1) for a in argv[1:]]
        if not pairs or any(len(p) != 2 or not p[0] for p in pairs):
            sys.exit("usage: cfg.py --save key=value [key=value ...]")
        print(f"saved to {config.save(dict(pairs))}")
        return
    if argv[0] == "--show":
        for k in ALL:
            print(f"{k}: {config.get(k, required=False)}")
        print(f"(user config dir: {config.config_dir()})")
        return
    try:
        print(config.get(argv[0]))
    except config.MissingConfig as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])

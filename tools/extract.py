#!/usr/bin/env python3
"""Dump the embedded NW.js app zip from hlm2comics.exe (development helper).

    python tools/extract.py --game "<dir>" --out _work/orig_app
    python tools/extract.py --game "<dir>" --pages-only --out _work/pages
"""
from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

from apply import EXE_NAME, ZIP_PREFIX, find_game_dir


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", help="comic app folder (auto-detected by default)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages-only", action="store_true")
    args = ap.parse_args(argv)

    game = find_game_dir(args.game)
    data = (game / EXE_NAME).read_bytes()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        picked = [n for n in names if n.startswith(ZIP_PREFIX)] if args.pages_only else names
        for name in picked:
            if name.endswith("/"):
                continue
            target = out / Path(name).name if args.pages_only else out / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
        print(f"extracted {len(picked)} file(s) to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

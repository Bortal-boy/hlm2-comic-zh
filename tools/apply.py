#!/usr/bin/env python3
"""Install the Simplified-Chinese localization into the Steam comic app.

The app is an NW.js bundle: an NW.js executable followed by an appended zip
that holds the whole web app (src/issues/*.png pages, index.html, ...).
This tool extracts the original pages from the user's own exe, renders the
localized pages from the translation data, rebuilds the appended zip and
writes the patched exe back (with a backup for --restore).

Usage:
    python tools/apply.py                      # auto-detect the game folder
    python tools/apply.py --game "<dir>"       # explicit game folder
    python tools/apply.py --restore            # restore the original exe
    python tools/apply.py --check              # report current state
    python tools/apply.py --pages-only <dir>   # only write localized pages
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import render as render_mod  # noqa: E402

APP_ID = "341190"
EXE_NAME = "hlm2comics.exe"
ZIP_PREFIX = "src/issues/"
PAGE_SIZE = (973, 1440)
UI_REPLACEMENTS = [
    (">music<", ">音乐<"),
    (">exit<", ">退出<"),
    (">Previous<", ">上一页<"),
    (">Next<", ">下一页<"),
    (">Close<", ">关闭<"),
]


def app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "hlm2-comic-zh"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_zip_base(exe: bytes) -> int:
    eocd = exe.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise RuntimeError("not an NW.js bundle: zip end record not found")
    cd_size = int.from_bytes(exe[eocd + 12:eocd + 16], "little")
    cd_offset = int.from_bytes(exe[eocd + 16:eocd + 20], "little")
    base = eocd - cd_size - cd_offset
    if base <= 0 or exe[base:base + 4] != b"PK\x03\x04":
        raise RuntimeError("could not locate the appended app zip")
    return base


def rebuild_exe(original: bytes, replacements: dict[str, bytes]) -> bytes:
    base = find_zip_base(original)
    src = zipfile.ZipFile(io.BytesIO(original))
    out = io.BytesIO()
    seen = set()
    with zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            name = info.filename
            data = replacements.get(name)
            if data is None:
                data = src.read(name)
            else:
                seen.add(name)
            zi = zipfile.ZipInfo(name, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zi.internal_attr = info.internal_attr
            zi.create_system = info.create_system
            zi.flag_bits = info.flag_bits & ~0x08
            dst.writestr(zi, data, compress_type=info.compress_type)
    missing = set(replacements) - seen
    if missing:
        raise RuntimeError(f"zip entries missing in exe: {sorted(missing)}")
    return original[:base] + out.getvalue()


def patch_ui(html: str) -> str:
    html = html.replace('<html lang="en"', '<html lang="zh-CN"')
    for old, new in UI_REPLACEMENTS:
        html = html.replace(old, new)
    return html


def load_page_data() -> dict[str, dict]:
    data_dir = ROOT / "data" / "pages"
    pages = {}
    for p in sorted(data_dir.glob("*.json")):
        page = json.loads(p.read_text(encoding="utf-8"))
        pages[page["page"]] = page
    return pages


def _steam_libraries() -> list[Path]:
    libs: list[Path] = []
    roots: list[Path] = []
    try:
        import winreg  # type: ignore

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        roots.append(steam)
    except Exception:
        for cand in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
            if Path(cand).exists():
                roots.append(Path(cand))
    for steam in roots:
        libs.append(steam)
        vdf = steam / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            text = vdf.read_text(encoding="utf-8", errors="replace")
            import re

            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                p = Path(m.group(1).replace("\\\\", "\\"))
                if p not in libs:
                    libs.append(p)
    return libs


def find_game_dir(explicit: str | None = None) -> Path:
    if explicit:
        d = Path(explicit)
        if not (d / EXE_NAME).exists():
            raise SystemExit(f"no {EXE_NAME} in {d}")
        return d
    for lib in _steam_libraries():
        acf = lib / "steamapps" / f"appmanifest_{APP_ID}.acf"
        if acf.exists():
            text = acf.read_text(encoding="utf-8", errors="replace")
            import re

            m = re.search(r'"installdir"\s+"([^"]+)"', text)
            if m:
                d = lib / "steamapps" / "common" / m.group(1)
                if (d / EXE_NAME).exists():
                    return d
        d = lib / "steamapps" / "common" / "Hotline Miami 2 Wrong Number Digital Comic"
        if (d / EXE_NAME).exists():
            return d
    raise SystemExit("could not locate the comic app; pass --game <dir>")


def render_pages(pages: dict[str, dict], out_dir: Path) -> dict[str, bytes]:
    """Render every page whose data is in the repo; returns zip-relative name -> png."""
    font_override = os.environ.get("HLM2_FONT")
    rendered: dict[str, bytes] = {}
    data_dir = ROOT / "data" / "pages"
    for pid in sorted(pages):
        page = pages[pid]
        src = out_dir / "orig" / f"{pid}.png"
        if not src.exists():
            raise SystemExit(f"missing original page in exe zip: {pid}")
        dst = out_dir / "localized" / f"{pid}.png"
        render_mod.render_page(src, page, dst, Path(font_override) if font_override else None)
        rendered[f"{ZIP_PREFIX}{pid}.png"] = dst.read_bytes()
    return rendered


def cmd_apply(args) -> int:
    game = find_game_dir(args.game)
    exe_path = game / EXE_NAME
    original = exe_path.read_bytes()
    pages = load_page_data()
    app_dir = app_data_dir()
    backup_dir = app_dir / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / EXE_NAME

    with tempfile.TemporaryDirectory(prefix="hlm2-l10n-") as td:
        work = Path(td)
        (work / "orig").mkdir()
        with zipfile.ZipFile(io.BytesIO(original)) as z:
            for pid in pages:
                name = f"{ZIP_PREFIX}{pid}.png"
                try:
                    data = z.read(name)
                except KeyError:
                    raise SystemExit(f"exe zip has no page {name}")
                (work / "orig" / f"{pid}.png").write_bytes(data)
            html = z.read("src/index.html").decode("utf-8")

        localized = render_pages(pages, work)
        replacements = dict(localized)
        replacements["src/index.html"] = patch_ui(html).encode("utf-8")
        patched = rebuild_exe(original, replacements)

    # keep the first pristine backup; report when the backup differs
    if not backup.exists():
        backup.write_bytes(original)
    manifest = {
        "appid": APP_ID,
        "exe": EXE_NAME,
        "pages": sorted(pages),
        "sha256_original": sha256(original),
        "sha256_patched": sha256(patched),
        "backup": str(backup),
        "backup_sha256": sha256(backup.read_bytes()),
    }
    (app_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.dry_run:
        print(f"dry run: rendered {len(localized)} pages, exe would be {len(patched)} bytes")
        return 0
    tmp = exe_path.with_suffix(".exe.tmp")
    tmp.write_bytes(patched)
    tmp.replace(exe_path)
    print(f"patched {exe_path}")
    print(f"backup  {backup}")
    print(f"sha256  {manifest['sha256_patched']}")
    return 0


def cmd_restore(args) -> int:
    game = find_game_dir(args.game)
    exe_path = game / EXE_NAME
    backup = app_data_dir() / "backup" / EXE_NAME
    if not backup.exists():
        raise SystemExit(f"no backup found at {backup}")
    shutil.copyfile(backup, exe_path)
    print(f"restored {exe_path} from {backup}")
    return 0


def cmd_check(args) -> int:
    game = find_game_dir(args.game)
    exe_path = game / EXE_NAME
    current = exe_path.read_bytes()
    pages = load_page_data()
    backup = app_data_dir() / "backup" / EXE_NAME
    report = {
        "game": str(game),
        "pages_in_repo": len(pages),
        "sha256_current": sha256(current),
    }
    if backup.exists():
        report["sha256_backup"] = sha256(backup.read_bytes())
        report["is_original"] = report["sha256_current"] == report["sha256_backup"]
    try:
        with zipfile.ZipFile(io.BytesIO(current)) as z:
            names = set(z.namelist())
            report["zip_entries"] = len(names)
            report["pages_present"] = sum(
                1 for p in pages if f"{ZIP_PREFIX}{p}.png" in names)
    except zipfile.BadZipFile:
        report["zip_entries"] = None
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def cmd_pages(args) -> int:
    game = find_game_dir(args.game)
    original = (game / EXE_NAME).read_bytes()
    pages = load_page_data()
    out = Path(args.pages_only)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hlm2-l10n-") as td:
        work = Path(td)
        (work / "orig").mkdir()
        with zipfile.ZipFile(io.BytesIO(original)) as z:
            for pid in pages:
                (work / "orig" / f"{pid}.png").write_bytes(z.read(f"{ZIP_PREFIX}{pid}.png"))
        localized = render_pages(pages, work)
        for name, data in localized.items():
            (out / Path(name).name).write_bytes(data)
    print(f"wrote {len(localized)} localized pages to {out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", help="comic app folder (auto-detected by default)")
    ap.add_argument("--restore", action="store_true", help="restore the original exe")
    ap.add_argument("--check", action="store_true", help="show install state")
    ap.add_argument("--dry-run", action="store_true", help="render only, do not write the exe")
    ap.add_argument("--pages-only", metavar="DIR", help="only write localized page PNGs")
    args = ap.parse_args(argv)
    if args.restore:
        return cmd_restore(args)
    if args.check:
        return cmd_check(args)
    if args.pages_only:
        return cmd_pages(args)
    return cmd_apply(args)


if __name__ == "__main__":
    raise SystemExit(main())

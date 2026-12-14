"""Command-line interface for migrating Comet bookmarks to Chrome."""

import argparse
import sys
from pathlib import Path

from . import __version__
from .bookmarks import (
    ROOT_NAMES,
    ROOT_ORDER,
    count_bookmarks,
    load_bookmarks,
    merge_comet_into_chrome,
    new_chrome_bookmarks,
    write_bookmarks,
)
from .html_export import export_html, urls_in_html
from .paths import (
    bookmarks_path,
    find_chrome_user_data,
    find_comet_user_data,
    list_chrome_profiles,
    list_profiles,
    resolve_named_profile,
    resolve_profile_dir,
)
from .processes import close_browser_apps


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="comet-to-chrome",
        description="Migrate all bookmarks from Perplexity Comet into a Google Chrome profile.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    src = p.add_argument_group("source (Comet)")
    src.add_argument("--comet-bookmarks", type=Path, default=None,
                     help="Path to Comet's Bookmarks file directly.")
    src.add_argument("--comet-profile", default=None,
                     help="Comet profile to migrate from: a profile name ('Default', 'Profile 1', ...) "
                          "under the auto-detected Comet User Data, or a path to a profile/User Data dir.")

    dst = p.add_argument_group("destination (Chrome)")
    dst.add_argument("--chrome-bookmarks", type=Path, default=None,
                     help="Path to the target Chrome Bookmarks file directly.")
    dst.add_argument("--chrome-user-data", type=Path, default=None,
                     help="Chrome User Data dir (auto-detected if omitted).")
    dst.add_argument("--chrome-profile", default="Default",
                     help="Chrome profile dir name, e.g. 'Default' or 'Profile 1' for a new account (default: Default).")
    dst.add_argument("--target", choices=ROOT_ORDER, default="bookmark_bar",
                     help="Where to put the bookmarks in Chrome (default: bookmark_bar).")

    out = p.add_argument_group("output")
    out.add_argument("--export-html", type=Path, default=None,
                     help="Also export bookmarks as a Netscape HTML file Chrome can import via chrome://bookmarks.")
    out.add_argument("--dry-run", action="store_true",
                     help="Show what would be migrated without writing anything.")
    out.add_argument("--no-dedupe", action="store_true",
                     help="Import duplicates instead of skipping URLs already in the target root.")
    out.add_argument("--close-all", action="store_true",
                     help="Quit Comet and Chrome before writing so they cannot overwrite the Bookmarks file.")
    out.add_argument("--list-profiles", action="store_true",
                     help="List detected Comet and Chrome profiles and exit.")
    return p


def _resolve_comet_bookmarks(args) -> Path:
    if args.comet_bookmarks:
        path = args.comet_bookmarks
    else:
        user_data = find_comet_user_data()
        if args.comet_profile:
            candidate = Path(args.comet_profile)
            if candidate.exists():
                # Explicit path to a profile dir or User Data dir.
                path = resolve_profile_dir(candidate) / "Bookmarks"
            else:
                # Profile name ('Default', 'Profile 1', ...) inside the detected User Data.
                if user_data is None:
                    raise SystemExit(
                        "Could not auto-detect Comet's User Data directory. "
                        "Pass --comet-profile as a full path instead."
                    )
                try:
                    path = resolve_named_profile(user_data, args.comet_profile) / "Bookmarks"
                except FileNotFoundError as e:
                    raise SystemExit(str(e))
        else:
            if user_data is None:
                raise SystemExit(
                    "Could not find a Comet profile. Pass --comet-profile or --comet-bookmarks."
                )
            path = resolve_profile_dir(user_data) / "Bookmarks"
    if not path.is_file():
        raise SystemExit(f"Comet bookmarks file not found: {path}")
    return path


def _resolve_chrome_bookmarks(args) -> Path:
    if args.chrome_bookmarks:
        return args.chrome_bookmarks
    user_data = args.chrome_user_data or find_chrome_user_data()
    if user_data is None:
        raise SystemExit(
            "Could not find Chrome's User Data directory. Pass --chrome-user-data or --chrome-bookmarks."
        )
    return bookmarks_path(Path(user_data), args.chrome_profile)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_profiles:
        comet_ud = find_comet_user_data()
        if comet_ud is not None:
            print(f"Comet User Data: {comet_ud}")
            for prof in list_profiles(comet_ud):
                mark = "bookmarks present" if prof["has_bookmarks"] else "no Bookmarks file yet"
                print(f"  {prof['dir']:<12} {prof['name']} ({mark})")
        else:
            print("Comet User Data directory not found.")
        user_data = args.chrome_user_data or find_chrome_user_data()
        if user_data is None:
            print("Chrome User Data directory not found.", file=sys.stderr)
            return 1
        print(f"Chrome User Data: {user_data}")
        for prof in list_chrome_profiles(Path(user_data)):
            mark = "bookmarks present" if prof["has_bookmarks"] else "no Bookmarks file yet"
            print(f"  {prof['dir']:<12} {prof['name']} ({mark})")
        return 0

    comet_path = _resolve_comet_bookmarks(args)
    chrome_path = _resolve_chrome_bookmarks(args)

    comet_data = load_bookmarks(comet_path)
    total = count_bookmarks(comet_data)
    print(f"Comet bookmarks: {comet_path} ({total} bookmarks)")

    if args.export_html:
        out = export_html(comet_data, args.export_html)
        print(f"Exported {urls_in_html(comet_data)} bookmarks to HTML: {out}")
        print("Import it in Chrome via chrome://bookmarks -> three-dot menu -> Import bookmarks.")

    if chrome_path.is_file():
        chrome_data = load_bookmarks(chrome_path)
        existing = count_bookmarks(chrome_data)
    else:
        chrome_data = new_chrome_bookmarks()
        existing = 0
    print(f"Chrome target:  {chrome_path} ({existing} bookmarks, root: {ROOT_NAMES[args.target]})")

    merged, stats = merge_comet_into_chrome(
        chrome_data, comet_data, target_root=args.target, dedupe=not args.no_dedupe
    )

    print(f"Would add {stats['added']} bookmark(s), skip {stats['skipped']} duplicate(s), "
          f"create {stats['folders']} new folder(s).")

    if args.dry_run:
        print("Dry run: nothing written.")
        return 0

    if args.close_all:
        status = close_browser_apps()
        for app, result in status.items():
            print(f"{app}: {result}")
    else:
        print("IMPORTANT: close Chrome before writing so it does not overwrite the file on exit (or pass --close-all).")

    if not chrome_path.is_file():
        print("Note: target profile has no Bookmarks file yet; a new one will be created.")
    backup = write_bookmarks(chrome_path, merged)
    if backup:
        print(f"Backed up existing file to: {backup}")
    print(f"Wrote merged bookmarks to: {chrome_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

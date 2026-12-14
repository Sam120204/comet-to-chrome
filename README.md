# comet-to-chrome

Migrate **all your bookmarks from Perplexity Comet into a (new) Google Chrome account**.

Comet is Chromium-based, so its bookmarks live in the same JSON format Chrome uses. This tool
reads Comet's `Bookmarks` file and merges every bookmark — preserving your folder structure —
into the `Bookmarks` file of any Chrome profile (e.g. the `Profile 1` directory of your new
Chrome account). Pure Python 3.8+, standard library only, no dependencies.

## Quick start

```bash
# 1. Close Chrome (and Comet) completely.
# 2. See what would happen:
python3 migrate.py --dry-run

# 3. Migrate into your new Chrome account's profile:
python3 migrate.py --chrome-profile "Profile 1"

# 4. Start Chrome and sign in — your bookmarks are there.
```

If Chrome created your new account as a different profile directory, list them first:

```bash
python3 migrate.py --list-profiles
```

## Where the files live

| Browser | macOS | Windows | Linux |
|---|---|---|---|
| Comet | `~/Library/Application Support/Comet/<profile>/Bookmarks` | `%LOCALAPPDATA%\Comet\User Data\<profile>\Bookmarks` | `~/.config/comet/<profile>/Bookmarks` |
| Chrome | `~/Library/Application Support/Google/Chrome/<profile>/Bookmarks` | `%LOCALAPPDATA%\Google\Chrome\User Data\<profile>\Bookmarks` | `~/.config/google-chrome/<profile>/Bookmarks` |

`<profile>` is `Default` for the first profile and `Profile 1`, `Profile 2`, ... for additional
accounts. Paths are auto-detected; override them with flags if needed.

## Options

```
python3 migrate.py --help
```

- `--comet-profile PATH` / `--comet-bookmarks PATH` — explicit Comet profile or Bookmarks file.
- `--chrome-user-data PATH` / `--chrome-bookmarks PATH` — explicit Chrome location.
- `--chrome-profile NAME` — target Chrome profile (default `Default`); use `Profile 1` etc. for a new account.
- `--target {bookmark_bar,other,synced}` — destination root in Chrome (default `bookmark_bar`).
- `--dry-run` — report what would be added/skipped without writing anything.
- `--no-dedupe` — import duplicates instead of skipping URLs already in the target root.
- `--export-html PATH` — also export a Netscape HTML file you can import via
  `chrome://bookmarks` → ⋮ → **Import bookmarks** (works while Chrome is running).
- `--list-profiles` — list detected Chrome profiles and exit.

## How it works / safety

- Comet's bookmark bar, other bookmarks, and mobile bookmarks are merged into the chosen
  Chrome root. Folders with matching names are merged recursively; new folders are copied whole.
- URLs already present in the target root are skipped (disable with `--no-dedupe`).
- Fresh ids/GUIDs are assigned so the file stays valid; the stale `checksum` field is dropped
  (Chrome recomputes it on load).
- The existing Chrome `Bookmarks` file is backed up to `Bookmarks.bak-<timestamp>` before
  writing.
- **Close Chrome before running** (without `--export-html`): Chrome rewrites its Bookmarks file
  on exit and would overwrite the migration.

## Development

```bash
python3 -m unittest discover -s tests -v
```

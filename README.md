# comet-to-chrome

Migrate **all your bookmarks from Perplexity Comet into a (new) Google Chrome account**.

Comet is Chromium-based, so its bookmarks live in the same JSON format Chrome uses. This tool
reads Comet's `Bookmarks` file and merges every bookmark — preserving your folder structure —
into the `Bookmarks` file of any Chrome profile (e.g. the `Profile 1` directory of your new
Chrome account). Pure Python 3.8+, standard library only, no dependencies.

## Migrating from multiple devices / Comet accounts

You can run this **repeatedly and safely**: every run merges the current device's Comet
account(s) into the same Chrome account. The migration is **idempotent**:

- **Duplicate bookmarks collapse to one.** A URL already in the Chrome target is skipped.
  Comparison is normalized, so `https://Example.com/`, `https://example.com` and
  `http://example.com:80` all count as the same site (the original URL text is kept).
- **Duplicate folders merge into one.** Folder names match case-insensitively at every
  level, so `Dev` on your laptop and `dev` on your desktop become a single folder —
  never two copies.

```bash
# On each device, with Chrome closed or --close-all:
python3 migrate.py --comet-profile Default --chrome-profile "Profile 1" --close-all
# Run again after browsing more in Comet — only new bookmarks are added.
```

## Quick start

```bash
# 1. See what would happen:
python3 migrate.py --dry-run

# 2. Migrate into your new Chrome account's profile, closing Comet + Chrome for you:
python3 migrate.py --comet-profile Default --chrome-profile "Profile 1" --close-all

# 3. Start Chrome and sign in — your bookmarks are there.
```

Both browsers support multiple profiles (`Default`, `Profile 1`, ...). List them to pick:

```bash
python3 migrate.py --list-profiles
```

Then select by name — `--comet-profile` and `--chrome-profile` each accept a profile
name or a full path.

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

- `--comet-profile NAME_OR_PATH` / `--comet-bookmarks PATH` — Comet profile to migrate from:
  a profile name (`Default`, `Profile 1`, ...) under the auto-detected Comet User Data,
  or a path to a profile/User Data dir.
- `--chrome-user-data PATH` / `--chrome-bookmarks PATH` — explicit Chrome location.
- `--chrome-profile NAME` — target Chrome profile (default `Default`); use `Profile 1` etc. for a new account.
- `--target {bookmark_bar,other,synced}` — destination root in Chrome (default `bookmark_bar`).
- `--dry-run` — report what would be added/skipped without writing anything.
- `--no-dedupe` — import duplicates instead of skipping URLs already in the target root.
- `--close-all` — quit Comet and Chrome before writing (graceful quit on macOS/Windows,
  exact-name `pkill` on Linux), so they cannot overwrite the Bookmarks file on exit.
- `--export-html PATH` — also export a Netscape HTML file you can import via
  `chrome://bookmarks` → ⋮ → **Import bookmarks** (works while Chrome is running).
- `--list-profiles` — list detected Comet and Chrome profiles and exit.

## How it works / safety

- Comet's bookmark bar, other bookmarks, and mobile bookmarks are merged into the chosen
  Chrome root. Folders with matching names (case-insensitive) are merged recursively into a
  single folder; duplicate URLs are skipped everywhere, including inside new folders.
- URL duplicate detection normalizes scheme/host case, default ports, and a trailing slash
  on the root path — so re-running on another device never creates copies.
- URLs already present in the target root are skipped (disable with `--no-dedupe`).
- Fresh ids/GUIDs are assigned so the file stays valid; the stale `checksum` field is dropped
  (Chrome recomputes it on load).
- The existing Chrome `Bookmarks` file is backed up to `Bookmarks.bak-<timestamp>` before
  writing.
- **Close Chrome before running** (without `--export-html`): Chrome rewrites its Bookmarks file
  on exit and would overwrite the migration. Pass `--close-all` to quit Comet and Chrome for you.

## Development

```bash
python3 -m unittest discover -s tests -v
```

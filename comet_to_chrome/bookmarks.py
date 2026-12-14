"""Parse, merge, and write Chromium-format Bookmarks files.

Both Comet (Chromium-based) and Chrome store bookmarks in the same JSON
schema under <profile>/Bookmarks with a "roots" object containing
bookmark_bar, other, and synced folders.
"""

import json
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

CHROMIUM_EPOCH_OFFSET = 11644473600  # seconds between 1601-01-01 and 1970-01-01

ROOT_ORDER = ("bookmark_bar", "other", "synced")
ROOT_NAMES = {
    "bookmark_bar": "Bookmarks bar",
    "other": "Other bookmarks",
    "synced": "Mobile bookmarks",
}


def now_chromium_time() -> str:
    return str(int((time.time() + CHROMIUM_EPOCH_OFFSET) * 1_000_000))


def new_guid() -> str:
    return str(uuid.uuid4()).upper()


def load_bookmarks(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def new_chrome_bookmarks() -> dict:
    t = now_chromium_time()

    def folder(name: str, id_: str) -> dict:
        return {
            "children": [],
            "date_added": t,
            "date_modified": t,
            "guid": new_guid(),
            "id": id_,
            "name": name,
            "type": "folder",
        }

    return {
        "roots": {
            "bookmark_bar": folder(ROOT_NAMES["bookmark_bar"], "1"),
            "other": folder(ROOT_NAMES["other"], "2"),
            "synced": folder(ROOT_NAMES["synced"], "3"),
        },
        "version": 1,
    }


def iter_urls(node: dict, trail: tuple[str, ...] = ()):
    """Yield (folder_trail, url_node) for every bookmark under node."""
    if node.get("type") == "folder":
        name = node.get("name", "")
        for child in node.get("children", []):
            yield from iter_urls(child, trail + (name,))
    elif node.get("type") == "url":
        yield trail, node


def collect_urls(data: dict, root_key: str) -> set[str]:
    root = data.get("roots", {}).get(root_key)
    if not root:
        return set()
    return {node.get("url", "") for _, node in iter_urls(root) if node.get("url")}


def normalize_url(url: str) -> str:
    """Canonical form used only for duplicate comparison.

    Lowercases scheme and host, drops default ports, and treats a bare
    root path with/without trailing slash as equal. The original URL is
    always kept in the output; this is never written anywhere.
    """
    if not url:
        return url
    try:
        parts = urlsplit(url.strip())
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        try:
            port = parts.port
        except ValueError:
            port = None
        netloc = host
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            netloc = f"{host}:{port}"
        path = parts.path
        if path == "/":
            path = ""
        return urlunsplit((scheme, netloc, path, parts.query, parts.fragment))
    except ValueError:
        return url.strip()


def count_bookmarks(data: dict) -> int:
    total = 0
    for key in ROOT_ORDER:
        root = data.get("roots", {}).get(key)
        if root:
            total += sum(1 for _ in iter_urls(root))
    return total


def _max_id(data: dict) -> int:
    max_id = 0

    def rec(node: dict) -> None:
        nonlocal max_id
        try:
            max_id = max(max_id, int(node.get("id", 0)))
        except (TypeError, ValueError):
            pass
        for child in node.get("children", []):
            rec(child)

    for root in data.get("roots", {}).values():
        if isinstance(root, dict):
            rec(root)
    return max_id


class _IdAllocator:
    def __init__(self, start: int):
        self.next = start

    def take(self) -> str:
        self.next += 1
        return str(self.next)


def _clone_node(node: dict, alloc: _IdAllocator) -> dict:
    """Deep-copy a Comet node, assigning fresh ids/guids, keeping timestamps."""
    if node.get("type") == "url":
        return {
            "date_added": node.get("date_added") or now_chromium_time(),
            "guid": new_guid(),
            "id": alloc.take(),
            "name": node.get("name", ""),
            "type": "url",
            "url": node.get("url", ""),
        }
    children = [_clone_node(c, alloc) for c in node.get("children", [])]
    return {
        "children": children,
        "date_added": node.get("date_added") or now_chromium_time(),
        "date_modified": node.get("date_modified") or now_chromium_time(),
        "guid": new_guid(),
        "id": alloc.take(),
        "name": node.get("name", ""),
        "type": "folder",
    }


def _merge_children(src_children: list[dict], dst_folder: dict, existing_urls: set[str],
                    alloc: _IdAllocator, dedupe: bool, stats: dict) -> None:
    # Folder names match case-insensitively so "Dev" and "dev" merge into one folder.
    dst_by_name = {c.get("name", "").lower(): c for c in dst_folder.get("children", [])
                   if c.get("type") == "folder"}
    for src in src_children:
        if src.get("type") == "url":
            url = src.get("url", "")
            key = normalize_url(url)
            if dedupe and key in existing_urls:
                stats["skipped"] += 1
                continue
            dst_folder.setdefault("children", []).append(_clone_node(src, alloc))
            if key:
                existing_urls.add(key)
            stats["added"] += 1
        elif src.get("type") == "folder":
            name = src.get("name", "")
            dst = dst_by_name.get(name.lower())
            if dst is None:
                # Create the folder empty, then merge into it recursively so
                # duplicate URLs inside a brand-new folder are skipped too.
                dst = {
                    "children": [],
                    "date_added": src.get("date_added") or now_chromium_time(),
                    "date_modified": src.get("date_modified") or now_chromium_time(),
                    "guid": new_guid(),
                    "id": alloc.take(),
                    "name": name,
                    "type": "folder",
                }
                dst_folder.setdefault("children", []).append(dst)
                dst_by_name[name.lower()] = dst
                stats["folders"] += 1
            _merge_children(src.get("children", []), dst, existing_urls, alloc, dedupe, stats)


def merge_comet_into_chrome(chrome_data: dict, comet_data: dict,
                           target_root: str = "bookmark_bar",
                           dedupe: bool = True) -> dict:
    """Return a new Chrome bookmarks dict with Comet's bookmarks merged in.

    Comet's bookmark_bar, other, and synced roots are imported (in that
    order) into the chosen Chrome root. Folders with matching names
    (case-insensitive) are merged into a single folder, recursively.
    URLs already present in the target root are skipped when dedupe is
    enabled; comparison uses normalize_url, so e.g. "https://Example.com/"
    and "https://example.com" count as the same bookmark. Re-running the
    migration is therefore idempotent.
    """
    if target_root not in ROOT_ORDER:
        raise ValueError(f"target_root must be one of {ROOT_ORDER}")

    merged = json.loads(json.dumps(chrome_data))  # deep copy
    roots = merged.setdefault("roots", {})
    dst_root = roots.setdefault(target_root, new_chrome_bookmarks()["roots"][target_root])

    existing_urls = {normalize_url(u) for u in collect_urls(merged, target_root)}
    existing_urls.discard("")
    alloc = _IdAllocator(_max_id(merged))
    stats = {"added": 0, "skipped": 0, "folders": 0}

    for key in ROOT_ORDER:
        src_root = comet_data.get("roots", {}).get(key)
        if src_root:
            _merge_children(src_root.get("children", []), dst_root, existing_urls, alloc, dedupe, stats)

    merged["version"] = 1
    merged.pop("checksum", None)  # Chrome recomputes the checksum on load.
    return merged, stats


def write_bookmarks(path: Path, data: dict, backup: bool = True) -> Path | None:
    """Write bookmarks JSON, backing up any existing file first."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup_path = None
    if backup and path.is_file():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, backup_path)
    # Chrome tolerates a missing checksum and recalculates it, so none is written.
    data = dict(data)
    data.pop("checksum", None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
    return backup_path

"""Export Chromium bookmarks to the Netscape HTML format Chrome can import."""

import html
from pathlib import Path

from .bookmarks import ROOT_NAMES, ROOT_ORDER, iter_urls


def _add_date(node: dict) -> str:
    """Convert a Chromium timestamp (microseconds since 1601) to unix seconds."""
    try:
        return str(int(node.get("date_added", 0)) // 1_000_000 - 11644473600)
    except (TypeError, ValueError):
        return "0"


def _render_children(children: list[dict], depth: int) -> list[str]:
    lines: list[str] = []
    pad = "    " * depth
    for child in children:
        if child.get("type") == "url":
            name = html.escape(child.get("name", ""), quote=True)
            url = html.escape(child.get("url", ""), quote=True)
            lines.append(f'{pad}<DT><A HREF="{url}" ADD_DATE="{_add_date(child)}">{name}</A>')
        elif child.get("type") == "folder":
            name = html.escape(child.get("name", ""), quote=True)
            lines.append(f'{pad}<DT><H3 ADD_DATE="{_add_date(child)}">{name}</H3>')
            lines.append(f"{pad}<DL><p>")
            lines.extend(_render_children(child.get("children", []), depth + 1))
            lines.append(f"{pad}</DL><p>")
    return lines


def to_netscape_html(data: dict) -> str:
    lines = [
        "<!DOCTYPE NETSCAPE-Bookmark-file-1>",
        '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
        "<TITLE>Bookmarks</TITLE>",
        "<H1>Bookmarks</H1>",
        "<DL><p>",
    ]
    for key in ROOT_ORDER:
        root = data.get("roots", {}).get(key)
        if not root:
            continue
        children = root.get("children", [])
        if not children:
            continue
        lines.append(f'    <DT><H3>{html.escape(ROOT_NAMES.get(key, key))}</H3>')
        lines.append("    <DL><p>")
        lines.extend(_render_children(children, 2))
        lines.append("    </DL><p>")
    lines.append("</DL><p>")
    return "\n".join(lines) + "\n"


def export_html(data: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_netscape_html(data), encoding="utf-8")
    return path


def urls_in_html(data: dict) -> int:
    return sum(1 for key in ROOT_ORDER for _ in iter_urls(data.get("roots", {}).get(key) or {}))

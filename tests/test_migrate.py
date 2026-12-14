"""Tests for the Comet-to-Chrome bookmark migration."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from comet_to_chrome.bookmarks import (
    collect_urls,
    count_bookmarks,
    load_bookmarks,
    merge_comet_into_chrome,
    new_chrome_bookmarks,
    write_bookmarks,
)
from comet_to_chrome.cli import main
from comet_to_chrome.html_export import to_netscape_html, urls_in_html
from comet_to_chrome.bookmarks import normalize_url
from comet_to_chrome.paths import list_profiles, resolve_named_profile
from comet_to_chrome.processes import close_browser_apps


def comet_fixture() -> dict:
    t = "13390000000000000"
    return {
        "checksum": "abc",
        "roots": {
            "bookmark_bar": {
                "children": [
                    {"type": "url", "name": "News", "url": "https://news.example.com", "id": "10", "guid": "G1", "date_added": t},
                    {"type": "folder", "name": "Dev", "id": "11", "guid": "G2", "date_added": t, "children": [
                        {"type": "url", "name": "Docs", "url": "https://docs.example.com", "id": "12", "guid": "G3", "date_added": t},
                        {"type": "url", "name": "StackOverflow", "url": "https://stackoverflow.com", "id": "13", "guid": "G4", "date_added": t},
                    ]},
                ],
                "type": "folder", "name": "Bookmarks bar", "id": "1", "guid": "G0", "date_added": t,
            },
            "other": {
                "children": [
                    {"type": "url", "name": "Read later", "url": "https://pocket.example.com", "id": "20", "guid": "G5", "date_added": t},
                ],
                "type": "folder", "name": "Other bookmarks", "id": "2", "guid": "G6", "date_added": t,
            },
            "synced": {"children": [], "type": "folder", "name": "Mobile bookmarks", "id": "3", "guid": "G7", "date_added": t},
        },
        "version": 1,
    }


def chrome_fixture() -> dict:
    data = new_chrome_bookmarks()
    bar = data["roots"]["bookmark_bar"]
    bar["children"].append({
        "type": "url", "name": "News", "url": "https://news.example.com",
        "id": "5", "guid": "C1", "date_added": "13390000000000001",
    })
    return data


class MergeTests(unittest.TestCase):
    def test_merge_adds_and_dedupes(self):
        merged, stats = merge_comet_into_chrome(chrome_fixture(), comet_fixture())
        self.assertEqual(stats["added"], 3)  # docs, stackoverflow, pocket
        self.assertEqual(stats["skipped"], 1)  # news.example.com already present
        urls = collect_urls(merged, "bookmark_bar")
        self.assertIn("https://docs.example.com", urls)
        self.assertIn("https://pocket.example.com", urls)
        self.assertEqual(len(urls), len(set(urls)))

    def test_merge_preserves_folder_structure(self):
        merged, _ = merge_comet_into_chrome(chrome_fixture(), comet_fixture())
        bar = merged["roots"]["bookmark_bar"]
        folders = {c["name"]: c for c in bar["children"] if c["type"] == "folder"}
        self.assertIn("Dev", folders)
        dev_urls = {c["url"] for c in folders["Dev"]["children"]}
        self.assertEqual(dev_urls, {"https://docs.example.com", "https://stackoverflow.com"})

    def test_merge_into_empty_profile(self):
        merged, stats = merge_comet_into_chrome(new_chrome_bookmarks(), comet_fixture())
        self.assertEqual(stats["added"], 4)
        self.assertEqual(stats["skipped"], 0)
        self.assertEqual(count_bookmarks(merged), 4)

    def test_ids_are_unique_and_checksum_dropped(self):
        merged, _ = merge_comet_into_chrome(chrome_fixture(), comet_fixture())
        ids = []

        def rec(node):
            ids.append(node["id"])
            for c in node.get("children", []):
                rec(c)

        for root in merged["roots"].values():
            rec(root)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn("checksum", merged)

    def test_no_dedupe_imports_duplicates(self):
        merged, stats = merge_comet_into_chrome(chrome_fixture(), comet_fixture(), dedupe=False)
        self.assertEqual(stats["added"], 4)
        self.assertEqual(stats["skipped"], 0)

    def test_folder_name_collision_merges_recursively(self):
        chrome = chrome_fixture()
        dev = {"type": "folder", "name": "Dev", "id": "9", "guid": "C9",
               "date_added": "1", "children": [
                   {"type": "url", "name": "GitHub", "url": "https://github.com", "id": "8", "guid": "C8", "date_added": "1"}]}
        chrome["roots"]["bookmark_bar"]["children"].append(dev)
        merged, stats = merge_comet_into_chrome(chrome, comet_fixture())
        folders = {c["name"]: c for c in merged["roots"]["bookmark_bar"]["children"] if c["type"] == "folder"}
        self.assertEqual(len(folders["Dev"]["children"]), 3)  # github + 2 from comet
        self.assertEqual(stats["added"], 3)


class WriteTests(unittest.TestCase):
    def test_write_creates_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Default" / "Bookmarks"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(chrome_fixture()), encoding="utf-8")
            merged, _ = merge_comet_into_chrome(chrome_fixture(), comet_fixture())
            backup = write_bookmarks(path, merged)
            self.assertIsNotNone(backup)
            self.assertTrue(Path(backup).is_file())
            loaded = load_bookmarks(path)
            self.assertEqual(count_bookmarks(loaded), 4)

    def test_write_creates_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Profile 1" / "Bookmarks"
            merged, _ = merge_comet_into_chrome(new_chrome_bookmarks(), comet_fixture())
            backup = write_bookmarks(path, merged)
            self.assertIsNone(backup)
            self.assertTrue(path.is_file())


class HtmlTests(unittest.TestCase):
    def test_netscape_html_contains_all_urls(self):
        html_text = to_netscape_html(comet_fixture())
        self.assertIn("<!DOCTYPE NETSCAPE-Bookmark-file-1>", html_text)
        for url in ("https://news.example.com", "https://docs.example.com",
                    "https://stackoverflow.com", "https://pocket.example.com"):
            self.assertIn(url, html_text)
        self.assertEqual(urls_in_html(comet_fixture()), 4)


class CliTests(unittest.TestCase):
    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            comet = Path(tmp) / "comet" / "Bookmarks"
            chrome = Path(tmp) / "chrome" / "Default" / "Bookmarks"
            comet.parent.mkdir(parents=True)
            chrome.parent.mkdir(parents=True)
            comet.write_text(json.dumps(comet_fixture()), encoding="utf-8")
            chrome.write_text(json.dumps(chrome_fixture()), encoding="utf-8")
            before = chrome.read_bytes()
            rc = main(["--comet-bookmarks", str(comet), "--chrome-bookmarks", str(chrome), "--dry-run"])
            self.assertEqual(rc, 0)
            self.assertEqual(chrome.read_bytes(), before)

    def test_full_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            comet = Path(tmp) / "comet" / "Bookmarks"
            chrome = Path(tmp) / "chrome" / "Default" / "Bookmarks"
            html_out = Path(tmp) / "out" / "bookmarks.html"
            comet.parent.mkdir(parents=True)
            chrome.parent.mkdir(parents=True)
            comet.write_text(json.dumps(comet_fixture()), encoding="utf-8")
            chrome.write_text(json.dumps(chrome_fixture()), encoding="utf-8")
            rc = main(["--comet-bookmarks", str(comet), "--chrome-bookmarks", str(chrome),
                       "--export-html", str(html_out)])
            self.assertEqual(rc, 0)
            merged = load_bookmarks(chrome)
            self.assertEqual(count_bookmarks(merged), 4)
            self.assertTrue(html_out.is_file())
            self.assertIn("https://stackoverflow.com", html_out.read_text(encoding="utf-8"))


class IdempotentMergeTests(unittest.TestCase):
    def test_repeated_migration_adds_nothing(self):
        chrome = chrome_fixture()
        merged1, stats1 = merge_comet_into_chrome(chrome, comet_fixture())
        self.assertEqual(stats1["added"], 3)
        merged2, stats2 = merge_comet_into_chrome(merged1, comet_fixture())
        self.assertEqual(stats2["added"], 0)
        self.assertEqual(stats2["skipped"], 4)
        self.assertEqual(stats2["folders"], 0)
        self.assertEqual(count_bookmarks(merged2), count_bookmarks(merged1))

    def test_url_normalization_dedupes(self):
        self.assertEqual(normalize_url("https://Example.COM/"), normalize_url("https://example.com"))
        self.assertEqual(normalize_url("http://example.com:80/a"), normalize_url("http://example.com/a"))
        self.assertNotEqual(normalize_url("https://example.com/a"), normalize_url("https://example.com/b"))
        chrome = new_chrome_bookmarks()
        chrome["roots"]["bookmark_bar"]["children"].append({
            "type": "url", "name": "News", "url": "https://NEWS.example.com/",
            "id": "5", "guid": "C1", "date_added": "1"})
        _, stats = merge_comet_into_chrome(chrome, comet_fixture())
        # Comet's "https://news.example.com" dedupes against Chrome's "https://NEWS.example.com/".
        self.assertEqual(stats["skipped"], 1)
        self.assertEqual(stats["added"], 3)

    def test_case_insensitive_folder_merge(self):
        chrome = new_chrome_bookmarks()
        chrome["roots"]["bookmark_bar"]["children"].append({
            "type": "folder", "name": "dev", "id": "9", "guid": "C9", "date_added": "1", "children": [
                {"type": "url", "name": "GitHub", "url": "https://github.com", "id": "8", "guid": "C8", "date_added": "1"}]})
        merged, stats = merge_comet_into_chrome(chrome, comet_fixture())
        folders = [c for c in merged["roots"]["bookmark_bar"]["children"] if c["type"] == "folder"]
        self.assertEqual(len(folders), 1)  # "dev" and "Dev" merged into one
        self.assertEqual(folders[0]["name"], "dev")
        self.assertEqual(len(folders[0]["children"]), 3)  # github + docs + stackoverflow
        self.assertEqual(stats["added"], 4)  # news + docs + stackoverflow + pocket

    def test_duplicates_inside_new_folder_are_skipped(self):
        chrome = new_chrome_bookmarks()
        chrome["roots"]["bookmark_bar"]["children"].append({
            "type": "url", "name": "Docs", "url": "https://docs.example.com",
            "id": "5", "guid": "C1", "date_added": "1"})
        merged, stats = merge_comet_into_chrome(chrome, comet_fixture())
        self.assertEqual(stats["added"], 3)  # news + stackoverflow + pocket; docs skipped
        self.assertEqual(stats["skipped"], 1)

    def test_two_comet_accounts_merge_into_one_chrome(self):
        # Simulate a second device's Comet profile with overlapping content.
        other_device = comet_fixture()
        other_device["roots"]["bookmark_bar"]["children"].append({
            "type": "url", "name": "Blog", "url": "https://blog.example.com",
            "id": "30", "guid": "G30", "date_added": "1"})
        chrome = new_chrome_bookmarks()
        merged1, _ = merge_comet_into_chrome(chrome, comet_fixture())
        merged2, stats2 = merge_comet_into_chrome(merged1, other_device)
        self.assertEqual(stats2["added"], 1)  # only the new blog bookmark
        self.assertEqual(stats2["skipped"], 4)
        self.assertEqual(count_bookmarks(merged2), 5)


def merged_result(chrome, comet):
    merged, _ = merge_comet_into_chrome(chrome, comet)
    return merged


def iter_urls_from(data):
    from comet_to_chrome.bookmarks import iter_urls
    for key in ("bookmark_bar", "other", "synced"):
        root = data.get("roots", {}).get(key)
        if root:
            yield from iter_urls(root)


class ProfileSelectionTests(unittest.TestCase):
    def test_list_profiles_finds_default_and_numbered(self):
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp)
            (ud / "Default").mkdir()
            (ud / "Default" / "Bookmarks").write_text("{}", encoding="utf-8")
            (ud / "Profile 1").mkdir()
            (ud / "NotAProfile").mkdir()
            profiles = list_profiles(ud)
            dirs = [p["dir"] for p in profiles]
            self.assertEqual(dirs, ["Default", "Profile 1"])
            self.assertTrue(profiles[0]["has_bookmarks"])
            self.assertFalse(profiles[1]["has_bookmarks"])

    def test_resolve_named_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp)
            (ud / "Profile 2").mkdir()
            self.assertEqual(resolve_named_profile(ud, "Profile 2"), ud / "Profile 2")
            with self.assertRaises(FileNotFoundError):
                resolve_named_profile(ud, "Profile 9")

    def test_cli_accepts_comet_profile_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            comet_ud = Path(tmp) / "comet"
            chrome_ud = Path(tmp) / "chrome"
            (comet_ud / "Profile 1").mkdir(parents=True)
            (chrome_ud / "Profile 1").mkdir(parents=True)
            (comet_ud / "Profile 1" / "Bookmarks").write_text(json.dumps(comet_fixture()), encoding="utf-8")
            (chrome_ud / "Profile 1" / "Bookmarks").write_text(json.dumps(chrome_fixture()), encoding="utf-8")
            import comet_to_chrome.cli as cli
            orig_comet = cli.find_comet_user_data
            orig_chrome = cli.find_chrome_user_data
            cli.find_comet_user_data = lambda: comet_ud
            cli.find_chrome_user_data = lambda: chrome_ud
            try:
                rc = main(["--comet-profile", "Profile 1", "--chrome-profile", "Profile 1", "--dry-run"])
            finally:
                cli.find_comet_user_data = orig_comet
                cli.find_chrome_user_data = orig_chrome
            self.assertEqual(rc, 0)


class CloseAllTests(unittest.TestCase):
    def test_close_browser_apps_uses_graceful_commands(self):
        calls = []

        class Result:
            returncode = 0

        def fake_runner(cmd, **kwargs):
            calls.append(cmd)
            return Result()

        status = close_browser_apps(runner=fake_runner, wait_seconds=0)
        self.assertEqual(status, {"comet": "closed", "chrome": "closed"})
        self.assertEqual(len(calls), 2)
        joined = " ".join(" ".join(c) for c in calls)
        self.assertIn("comet", joined.lower())
        self.assertIn("chrome", joined.lower())

    def test_close_browser_apps_reports_not_running(self):
        class Result:
            returncode = 1

        def fake_runner(cmd, **kwargs):
            return Result()

        status = close_browser_apps(runner=fake_runner, wait_seconds=0)
        self.assertEqual(status, {"comet": "not-running", "chrome": "not-running"})

    def test_close_all_flag_invokes_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            comet = Path(tmp) / "comet" / "Bookmarks"
            chrome = Path(tmp) / "chrome" / "Default" / "Bookmarks"
            comet.parent.mkdir(parents=True)
            chrome.parent.mkdir(parents=True)
            comet.write_text(json.dumps(comet_fixture()), encoding="utf-8")
            chrome.write_text(json.dumps(chrome_fixture()), encoding="utf-8")
            import comet_to_chrome.cli as cli
            calls = []
            orig = cli.close_browser_apps
            cli.close_browser_apps = lambda: calls.append(1) or {"comet": "closed", "chrome": "closed"}
            try:
                rc = main(["--comet-bookmarks", str(comet), "--chrome-bookmarks", str(chrome), "--close-all"])
            finally:
                cli.close_browser_apps = orig
            self.assertEqual(rc, 0)
            self.assertEqual(calls, [1])
            self.assertEqual(count_bookmarks(load_bookmarks(chrome)), 4)


if __name__ == "__main__":
    unittest.main()

"""Quit running Comet/Chrome processes so they don't overwrite Bookmarks on exit."""

import subprocess
import sys
import time

# Known process/app identifiers per platform for Comet and Chrome.
_APP_IDS = {
    "comet": {
        "darwin": ["osascript", "-e", 'tell application "Comet" to quit'],
        "win32": ["taskkill", "/IM", "comet.exe"],
        "linux": ["pkill", "-x", "comet"],
    },
    "chrome": {
        "darwin": ["osascript", "-e", 'tell application "Google Chrome" to quit'],
        "win32": ["taskkill", "/IM", "chrome.exe"],
        "linux": ["pkill", "-x", "chrome"],
    },
}

# Exact process-name matches only: never use pkill -f here, it can hit
# unrelated processes whose command line merely contains the app name.
_FALLBACK_IDS = {
    "comet": {
        "darwin": ["pkill", "-x", "Comet"],
        "win32": ["taskkill", "/F", "/IM", "comet.exe"],
        "linux": ["pkill", "-x", "Comet"],
    },
    "chrome": {
        "darwin": ["pkill", "-x", "Google Chrome"],
        "win32": ["taskkill", "/F", "/IM", "chrome.exe"],
        "linux": ["pkill", "-x", "google-chrome"],
    },
}


def _platform_key() -> str:
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform == "win32":
        return "win32"
    return "linux"


def _run(cmd: list[str], runner) -> bool:
    try:
        result = runner(cmd, capture_output=True, text=True, timeout=15)
        return result.returncode == 0
    except Exception:
        return False


def close_browser_apps(apps=("comet", "chrome"), runner=subprocess.run, wait_seconds: float = 2.0) -> dict:
    """Gracefully quit the given browser apps. Returns {app: 'closed'|'not-running'|'failed'}."""
    platform = _platform_key()
    status: dict[str, str] = {}
    for app in apps:
        graceful = _APP_IDS.get(app, {}).get(platform)
        if graceful and _run(graceful, runner):
            status[app] = "closed"
            continue
        # Graceful quit failed or unknown app: try the fallback, then report.
        fallback = _FALLBACK_IDS.get(app, {}).get(platform)
        if fallback and _run(fallback, runner):
            status[app] = "closed"
        else:
            status[app] = "not-running"
    if wait_seconds:
        time.sleep(wait_seconds)
    return status

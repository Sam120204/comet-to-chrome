"""Locate Comet and Chrome profile directories across operating systems."""

import json
import os
import sys
from pathlib import Path


def _home() -> Path:
    return Path.home()


def comet_user_data_candidates() -> list[Path]:
    """Candidate Comet 'User Data' directories (Chromium layout)."""
    home = _home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support"
        names = ["Comet", "Perplexity Comet", "comet"]
        return [base / n for n in names]
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local"))
        names = ["Comet", "Perplexity Comet"]
        return [Path(local) / n / "User Data" for n in names]
    # Linux and others
    config = home / ".config"
    return [
        config / "comet",
        config / "Comet",
        config / "perplexity-comet",
        home / "snap" / "comet" / "current" / ".config" / "comet",
    ]


def chrome_user_data_candidates() -> list[Path]:
    """Candidate Chrome 'User Data' directories."""
    home = _home()
    if sys.platform == "darwin":
        return [home / "Library" / "Application Support" / "Google" / "Chrome"]
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local"))
        return [Path(local) / "Google" / "Chrome" / "User Data"]
    config = home / ".config"
    return [
        config / "google-chrome",
        home / ".var" / "app" / "com.google.Chrome" / "config" / "google-chrome",
    ]


def first_existing(candidates: list[Path]) -> Path | None:
    for c in candidates:
        if c.is_dir():
            return c
    return None


def find_comet_user_data() -> Path | None:
    return first_existing(comet_user_data_candidates())


def find_chrome_user_data() -> Path | None:
    return first_existing(chrome_user_data_candidates())


def bookmarks_path(user_data: Path, profile: str = "Default") -> Path:
    return Path(user_data) / profile / "Bookmarks"


def resolve_profile_dir(path: Path) -> Path:
    """Accept either a User Data dir or a profile dir; return the profile dir."""
    path = Path(path)
    if (path / "Bookmarks").is_file():
        return path
    default = path / "Default" / "Bookmarks"
    if default.is_file():
        return path / "Default"
    # Otherwise treat as User Data and pick the first profile with a Bookmarks file.
    if path.is_dir():
        for child in sorted(path.iterdir()):
            if child.is_dir() and (child / "Bookmarks").is_file():
                return child
    return path / "Default"


def list_profiles(user_data: Path, local_state_names: bool = False) -> list[dict]:
    """List profile directories (Default, Profile N, ...) under a User Data dir.

    With local_state_names=True, display names are read from Local State (Chrome).
    """
    user_data = Path(user_data)
    names: dict[str, str] = {}
    if local_state_names:
        local_state = user_data / "Local State"
        if local_state.is_file():
            try:
                with open(local_state, encoding="utf-8") as f:
                    data = json.load(f)
                names = {
                    k: v.get("name", k)
                    for k, v in data.get("profile", {}).get("info_cache", {}).items()
                }
            except (json.JSONDecodeError, OSError):
                pass
    profiles: list[dict] = []
    if user_data.is_dir():
        for child in sorted(user_data.iterdir()):
            if child.is_dir() and (child.name == "Default" or child.name.startswith("Profile ")):
                profiles.append({
                    "dir": child.name,
                    "name": names.get(child.name, child.name),
                    "has_bookmarks": (child / "Bookmarks").is_file(),
                })
    return profiles


def list_chrome_profiles(user_data: Path) -> list[dict]:
    """List Chrome profiles, using Local State display names when available."""
    return list_profiles(user_data, local_state_names=True)


def resolve_named_profile(user_data: Path, name: str) -> Path:
    """Resolve a profile by dir name ('Default', 'Profile 1') under a User Data dir."""
    user_data = Path(user_data)
    candidate = user_data / name
    if candidate.is_dir():
        return candidate
    raise FileNotFoundError(f"Profile '{name}' not found under {user_data}")

import re
from typing import Optional
from urllib.parse import urlparse

import requests

from . import VERSION

RELEASES_API_URL = "https://api.github.com/repos/AleBenUni/SteamAutoCracker/releases/latest"
_VERSION_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)\s*$", re.I)


def parse_version(version_str: str) -> Optional[tuple]:
    if not isinstance(version_str, str):
        return None
    match = _VERSION_RE.match(version_str)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer_version(latest: str, current: str) -> bool:
    latest_t = parse_version(latest)
    current_t = parse_version(current)
    if latest_t is None or current_t is None:
        return False
    max_len = max(len(latest_t), len(current_t))
    latest_pad = latest_t + (0,) * (max_len - len(latest_t))
    current_pad = current_t + (0,) * (max_len - len(current_t))
    return latest_pad > current_pad


def is_valid_release_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    if any(ch.isspace() for ch in url):
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.port is not None:
        return False
    if (parsed.hostname or "").lower() != "github.com":
        return False
    if not parsed.path or parsed.path == "/":
        return False
    return True


def parse_latest_release(payload: object, current_version: str = VERSION) -> Optional[dict]:
    if not isinstance(payload, dict):
        return None
    if payload.get("draft") or payload.get("prerelease"):
        return None
    tag_name = payload.get("tag_name")
    html_url = payload.get("html_url")
    if not isinstance(tag_name, str) or not isinstance(html_url, str):
        return None
    if not is_newer_version(tag_name, current_version):
        return None
    if not is_valid_release_url(html_url):
        return None
    clean_ver = tag_name.strip().lstrip("vV")
    return {
        "version": clean_ver,
        "tag": tag_name.strip(),
        "url": html_url,
    }


def check_for_app_update(current_version: str = VERSION, timeout: float = 4.0) -> Optional[dict]:
    try:
        resp = requests.get(
            RELEASES_API_URL,
            headers={
                "User-Agent": f"SteamAutoCracker-GUI/{current_version}",
                "Accept": "application/vnd.github+json",
            },
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        return parse_latest_release(resp.json(), current_version=current_version)
    except Exception:
        return None

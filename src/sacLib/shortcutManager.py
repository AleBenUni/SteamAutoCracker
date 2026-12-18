import os
import re
import subprocess
import winreg
from sacLib.steamHelpers import is_ignored_exe


def get_steam_start_menu_dir() -> str:
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return ""
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Steam")


def get_desktop_dir() -> str:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as k:
            raw, _ = winreg.QueryValueEx(k, "Desktop")
            expanded = os.path.expandvars(str(raw))
            if expanded and os.path.isdir(expanded):
                return os.path.normpath(expanded)
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def sanitize_shortcut_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', " ", str(name or "")).strip().rstrip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def _parse_url_file(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
    except OSError:
        return {}
    m_url = re.search(r"^\s*URL\s*=\s*steam://rungameid/(\d+)\s*$", txt, re.I | re.M)
    if not m_url:
        return {}
    m_ico = re.search(r"^\s*IconFile\s*=\s*(.+?)\s*$", txt, re.I | re.M)
    m_idx = re.search(r"^\s*IconIndex\s*=\s*(-?\d+)\s*$", txt, re.I | re.M)
    return {
        "appid": int(m_url.group(1)),
        "path": path,
        "name": os.path.splitext(os.path.basename(path))[0],
        "icon_file": m_ico.group(1).strip() if m_ico else "",
        "icon_index": int(m_idx.group(1)) if m_idx else 0,
    }


def find_steam_url_shortcuts(appid: int) -> list:
    """Find Steam .url shortcuts matching steam://rungameid/<appid> in Start Menu and Desktop."""
    if not appid or int(appid) <= 0:
        return []
    target_id = int(appid)
    results = []
    locations = [
        ("start_menu", get_steam_start_menu_dir()),
        ("desktop", get_desktop_dir()),
    ]
    for loc_key, directory in locations:
        if not directory or not os.path.isdir(directory):
            continue
        try:
            entries = os.listdir(directory)
        except OSError:
            continue
        for fn in entries:
            if not fn.lower().endswith(".url"):
                continue
            full_path = os.path.join(directory, fn)
            if not os.path.isfile(full_path):
                continue
            info = _parse_url_file(full_path)
            if info and info["appid"] == target_id:
                info["location"] = loc_key
                results.append(info)
    return results


def find_game_executables(game_dir: str, preferred_exes: list = None) -> list:
    """Discover and rank candidate game executables inside game_dir."""
    if not game_dir or not os.path.isdir(game_dir):
        return []
    pref_set = {os.path.normcase(os.path.normpath(p)) for p in (preferred_exes or []) if p}
    folder_stem = os.path.basename(os.path.normpath(game_dir)).lower()
    candidates = []

    for root_d, _, files in os.walk(game_dir):
        for fn in files:
            low = fn.lower()
            if not low.endswith(".exe") or low.endswith(".unpacked.exe") or is_ignored_exe(fn):
                continue
            full_p = os.path.normpath(os.path.join(root_d, fn))
            rel_p = os.path.relpath(full_p, game_dir)
            try:
                sz = os.path.getsize(full_p)
            except OSError:
                sz = 0
            depth = rel_p.count(os.sep)
            norm_p = os.path.normcase(full_p)

            score = 0
            if norm_p in pref_set:
                score += 1000
            if "shipping.exe" in low:
                score += 400
            if depth == 0:
                score += 200
            if folder_stem and folder_stem in low:
                score += 150
            if any(bad in low for bad in ("crash", "report", "setup", "install", "unins", "redist", "helper", "launcher", "updater", "config")):
                score -= 250
            if "engine\\binaries" in rel_p.lower():
                score -= 200

            candidates.append({
                "abs": full_p,
                "rel": rel_p,
                "size": sz,
                "score": score,
            })

    candidates.sort(key=lambda c: (-c["score"], -c["size"], c["rel"].lower()))
    return candidates


def create_windows_lnk(lnk_path: str, target_exe: str, work_dir: str = "", icon_path: str = "", icon_index: int = 0):
    """Create a Windows .lnk shortcut using built-in PowerShell WScript.Shell (zero external deps)."""
    os.makedirs(os.path.dirname(os.path.abspath(lnk_path)), exist_ok=True)
    work_dir = work_dir or os.path.dirname(os.path.abspath(target_exe))
    if icon_path and os.path.isfile(icon_path):
        icon_loc = f"{os.path.abspath(icon_path)},{int(icon_index)}"
    else:
        icon_loc = f"{os.path.abspath(target_exe)},0"

    env = os.environ.copy()
    env["SAC_LNK_PATH"] = os.path.abspath(lnk_path)
    env["SAC_LNK_TARGET"] = os.path.abspath(target_exe)
    env["SAC_LNK_WORKDIR"] = os.path.abspath(work_dir)
    env["SAC_LNK_ICON"] = icon_loc

    ps_script = (
        "$sh = New-Object -ComObject WScript.Shell; "
        "$sc = $sh.CreateShortcut($env:SAC_LNK_PATH); "
        "$sc.TargetPath = $env:SAC_LNK_TARGET; "
        "$sc.WorkingDirectory = $env:SAC_LNK_WORKDIR; "
        "$sc.IconLocation = $env:SAC_LNK_ICON; "
        "$sc.Save()"
    )
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
        env=env,
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if res.returncode != 0 or not os.path.isfile(lnk_path):
        detail = (res.stderr or res.stdout or "").strip() or f"exit code {res.returncode}"
        raise RuntimeError(f"Failed to create shortcut: {detail}")


def apply_game_shortcuts(
    target_exe: str,
    shortcut_name: str,
    appid: int = 0,
    create_start_menu: bool = True,
    create_desktop: bool = False,
    remove_steam_urls: bool = True,
    icon_file: str = "",
    icon_index: int = 0,
) -> list:
    """Create direct .lnk shortcuts and optionally remove matching steam://rungameid .url files."""
    if not target_exe or not os.path.isfile(target_exe):
        raise ValueError("Invalid target executable.")
    safe_name = sanitize_shortcut_name(shortcut_name)
    if not safe_name:
        safe_name = sanitize_shortcut_name(os.path.splitext(os.path.basename(target_exe))[0]) or "Game"

    existing_urls = find_steam_url_shortcuts(appid) if appid else []
    if not icon_file:
        for u in existing_urls:
            if u.get("icon_file") and os.path.isfile(u["icon_file"]):
                icon_file = u["icon_file"]
                icon_index = u.get("icon_index", 0)
                break

    actions = []
    dests = []
    if create_start_menu:
        sm_dir = get_steam_start_menu_dir()
        if sm_dir:
            dests.append(("start_menu", sm_dir))
    if create_desktop:
        dk_dir = get_desktop_dir()
        if dk_dir:
            dests.append(("desktop", dk_dir))

    if not dests:
        raise ValueError("No shortcut destination selected.")

    for loc_key, dest_dir in dests:
        lnk_path = os.path.join(dest_dir, f"{safe_name}.lnk")
        create_windows_lnk(
            lnk_path=lnk_path,
            target_exe=target_exe,
            work_dir=os.path.dirname(os.path.abspath(target_exe)),
            icon_path=icon_file,
            icon_index=icon_index,
        )
        actions.append(f"Created {lnk_path} -> {os.path.basename(target_exe)}")

        if remove_steam_urls:
            for u in existing_urls:
                if u["location"] == loc_key and os.path.isfile(u["path"]):
                    try:
                        os.remove(u["path"])
                        actions.append(f"Removed Steam .url shortcut: {u['path']}")
                    except OSError as exc:
                        actions.append(f"[!] Could not remove {u['path']}: {exc}")

    return actions


def auto_sanitize_game_shortcuts(
    game_dir: str,
    appid: int = 0,
    game_name: str = "",
    preferred_exes: list = None,
) -> list:
    """Automatically sanitize existing Steam .url shortcuts (Start Menu / Desktop) into direct .lnk
    shortcuts, or create a Start Menu .lnk if none exist.
    """
    exes = find_game_executables(game_dir, preferred_exes=preferred_exes)
    if not exes:
        return ["[!] No game executable found to create/sanitize shortcut."]

    target_exe = exes[0]["abs"]
    found_urls = find_steam_url_shortcuts(appid) if appid else []
    shortcut_name = (
        found_urls[0]["name"]
        if found_urls
        else sanitize_shortcut_name(game_name or os.path.basename(os.path.normpath(game_dir)))
    )

    if found_urls:
        has_sm = any(u["location"] == "start_menu" for u in found_urls)
        has_dk = any(u["location"] == "desktop" for u in found_urls)
        return apply_game_shortcuts(
            target_exe=target_exe,
            shortcut_name=shortcut_name,
            appid=appid,
            create_start_menu=has_sm,
            create_desktop=has_dk,
            remove_steam_urls=True,
        )

    return apply_game_shortcuts(
        target_exe=target_exe,
        shortcut_name=shortcut_name,
        appid=appid,
        create_start_menu=True,
        create_desktop=False,
        remove_steam_urls=False,
    )

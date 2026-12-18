import os
import re
import struct
import winreg

_IGNORED_EXE_PREFIXES = (
    "unitycrashhandler",
    "crashreportclient",
    "crashpad_handler",
    "easyanticheat",
    "battleye",
    "vc_redist",
    "vcredist",
    "dxsetup",
    "dxwebsetup",
    "ue4prereq",
    "ueprereq",
    "unins0",
    "dotnetfx",
    "ndp4",
    "physx",
    "openal",
)

_IGNORED_APPIDS = {
    228980,   # Steamworks Common Redistributables
    1070560,  # Steam Linux Runtime
    1391110,  # Steam Linux Runtime - Soldier
    1628350,  # Steam Linux Runtime - Sniper
    1493710,  # Proton Experimental
    1887720,  # Proton 7.0
    2348590,  # Proton 8.0
}

_IGNORED_NAME_KEYWORDS = (
    "steamworks common",
    "redistributable",
    "steam linux runtime",
    "proton ",
    "steam controller",
)


def is_ignored_exe(filename: str) -> bool:
    low = filename.lower()
    return any(low.startswith(p) for p in _IGNORED_EXE_PREFIXES)


def has_steamstub_section(exe_path: str):
    """Inspect PE section headers for SteamStub's '.bind' section.
    Returns True if '.bind' is present, False if valid PE without '.bind',
    or None if the file cannot be parsed as a PE.
    """
    try:
        with open(exe_path, "rb") as f:
            dos = f.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                return None
            pe_off = struct.unpack_from("<I", dos, 0x3C)[0]
            f.seek(pe_off)
            pe_hdr = f.read(24)
            if len(pe_hdr) < 24 or pe_hdr[:4] != b"PE\x00\x00":
                return None
            num_sections = struct.unpack_from("<H", pe_hdr, 6)[0]
            opt_hdr_size = struct.unpack_from("<H", pe_hdr, 20)[0]
            if num_sections == 0 or num_sections > 96:
                return None
            f.seek(pe_off + 24 + opt_hdr_size)
            sec_table = f.read(num_sections * 40)
            if len(sec_table) < num_sections * 40:
                return None
            for i in range(num_sections):
                raw_name = sec_table[i * 40 : i * 40 + 8].split(b"\x00", 1)[0].strip(b"\x00 ")
                if raw_name.lower() == b".bind":
                    return True
            return False
    except Exception:
        return None


def _get_steam_root() -> str:
    for hive, subkey, val in (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
    ):
        try:
            with winreg.OpenKey(hive, subkey) as k:
                path, _ = winreg.QueryValueEx(k, val)
                if path and os.path.isdir(path):
                    return os.path.normpath(path)
        except OSError:
            continue
    return ""


def _parse_library_paths(steam_root: str) -> list:
    libs = []
    seen_norm = set()

    def _add_lib(path_str: str):
        p = os.path.normpath(path_str)
        key = os.path.normcase(p)
        if os.path.isdir(p) and key not in seen_norm:
            seen_norm.add(key)
            libs.append(p)

    if steam_root:
        _add_lib(steam_root)
    vdf_path = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(vdf_path):
        try:
            with open(vdf_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            for m in re.finditer(r'"path"\s+"([^"]+)"', content, re.I):
                _add_lib(m.group(1).replace("\\\\", "\\"))
        except Exception:
            pass
    return libs


def discover_steam_games() -> list:
    """Discover installed Steam games from libraryfolders.vdf and appmanifest_*.acf."""
    steam_root = _get_steam_root()
    if not steam_root:
        return []

    games = []
    seen_appids = set()
    for lib in _parse_library_paths(steam_root):
        steamapps = os.path.join(lib, "steamapps")
        if not os.path.isdir(steamapps):
            continue
        try:
            entries = os.listdir(steamapps)
        except OSError:
            continue
        for fn in entries:
            if not (fn.startswith("appmanifest_") and fn.endswith(".acf")):
                continue
            acf_path = os.path.join(steamapps, fn)
            try:
                with open(acf_path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                m_id = re.search(r'"appid"\s+"(\d+)"', text, re.I)
                m_name = re.search(r'"name"\s+"((?:[^"\\]|\\.)+)"', text, re.I)
                m_dir = re.search(r'"installdir"\s+"((?:[^"\\]|\\.)+)"', text, re.I)
                if not (m_id and m_name and m_dir):
                    continue
                m_flags = re.search(r'"StateFlags"\s+"(\d+)"', text, re.I)
                if m_flags and (int(m_flags.group(1)) & 4) == 0:
                    continue
                appid = int(m_id.group(1))
                name = m_name.group(1).replace('\\"', '"').replace("\\\\", "\\")
                installdir = m_dir.group(1).replace('\\"', '"').replace("\\\\", "\\")
                low_name = name.lower()
                if appid in seen_appids or appid in _IGNORED_APPIDS:
                    continue
                if any(kw in low_name for kw in _IGNORED_NAME_KEYWORDS):
                    continue
                game_dir = os.path.join(steamapps, "common", installdir)
                if os.path.isdir(game_dir):
                    seen_appids.add(appid)
                    games.append({
                        "appid": appid,
                        "name": name,
                        "path": game_dir.replace("\\", "/"),
                    })
            except Exception:
                continue

    games.sort(key=lambda g: g["name"].lower())
    return games

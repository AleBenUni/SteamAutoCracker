import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import zipfile
import requests

from . import VERSION

_TLS = threading.local()

COMPONENTS = {
    "goldberg": {
        "label": "Goldberg (gbe_fork)",
        "repo": "Detanup01/gbe_fork",
        "info_path": os.path.join("sacEmu", "gameGoldberg", "infos.txt"),
    },
    "smokeapi": {
        "label": "SmokeAPI (DLC)",
        "repo": "acidicoala/SmokeAPI",
        "info_path": os.path.join("sacEmu", "dlcSmokeApi", "infos.txt"),
    },
    "steamless": {
        "label": "Steamless CLI",
        "repo": "atom0s/Steamless",
        "info_path": os.path.join("steamlessCli", "infos.txt"),
    },
}


def _get_session() -> requests.Session:
    s = getattr(_TLS, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": f"SteamAutoCracker-Updater/{VERSION}"})
        _TLS.session = s
    return s


def _find_windows_tar() -> str:
    sys_root = os.environ.get("SystemRoot", r"C:\Windows")
    sys_tar = os.path.join(sys_root, "System32", "tar.exe")
    if os.path.isfile(sys_tar):
        return sys_tar
    return shutil.which("tar") or ""


def _find_7z() -> str:
    found = shutil.which("7z") or shutil.which("7za") or shutil.which("7zr")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    for candidate in (
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
        os.path.join(local_app, "Programs", "7-Zip", "7z.exe") if local_app else "",
    ):
        if candidate and os.path.isfile(candidate):
            return candidate
    return ""


def _rmtree_force(path: str):
    def _on_err(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            func(p)
        except OSError:
            pass
    shutil.rmtree(path, onerror=_on_err)


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: str):
    dest_real = os.path.realpath(dest_dir)
    for member in zf.infolist():
        target = os.path.realpath(os.path.join(dest_real, member.filename))
        if not (target == dest_real or target.startswith(dest_real + os.sep)):
            raise RuntimeError(f"Unsafe ZIP path: {member.filename}")
    zf.extractall(dest_real)


def get_installed_version(key: str, base_dir: str) -> str:
    info_file = os.path.join(base_dir, COMPONENTS[key]["info_path"])
    if not os.path.isfile(info_file):
        return "unknown"
    try:
        with open(info_file, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        if key == "goldberg":
            m = re.search(r"(release-\d{4}_\d{2}_\d{2}|commit\s+[0-9a-f]+|\bv?\d+\.\d+(?:\.\d+)*\b)", txt, re.I)
            return m.group(1) if m else "installed"
        m = re.search(r"\bv?\d+\.\d+(?:\.\d+)*\b", txt, re.I)
        return m.group(0) if m else "installed"
    except Exception:
        return "unknown"


def fetch_latest_release(key: str) -> dict:
    repo = COMPONENTS[key]["repo"]
    r = _get_session().get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=15)
    if r.status_code == 403 and r.headers.get("X-RateLimit-Remaining") == "0":
        raise RuntimeError("GitHub API rate limit exceeded")
    r.raise_for_status()
    data = r.json()
    if not isinstance(data, dict) or "tag_name" not in data:
        raise RuntimeError("Invalid GitHub API response")
    return {
        "tag": str(data.get("tag_name", "")),
        "published": str(data.get("published_at", ""))[:10],
        "assets": data.get("assets", []),
        "html_url": data.get("html_url", ""),
    }


def _download_file(url: str, dest: str):
    with _get_session().get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        expected = r.headers.get("Content-Length")
        written = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=131072):
                if chunk:
                    f.write(chunk)
                    written += len(chunk)
        if expected and expected.isdigit() and written != int(expected):
            raise RuntimeError(f"Incomplete download ({written}/{expected} bytes)")


def update_component(key: str, base_dir: str, log_fn=None) -> str:
    def log(msg):
        if log_fn:
            log_fn(msg)

    rel = fetch_latest_release(key)
    tag = rel["tag"]
    assets = rel["assets"]

    if key == "goldberg":
        tar_exe = _find_windows_tar()
        seven_z = _find_7z()
        if not tar_exe and not seven_z:
            raise RuntimeError("Windows tar.exe (bsdtar) not found to extract .7z archives.")

        asset = (
            next((a for a in assets if a["name"] == "emu-win-release-vs26.7z"), None)
            or next((a for a in assets if a["name"] == "emu-win-release-vs22.7z"), None)
            or next((a for a in assets if "emu-win-release" in a["name"] and a["name"].endswith(".7z")), None)
        )
        if not asset:
            raise RuntimeError(f"No Windows release .7z asset found in {tag}")

        with tempfile.TemporaryDirectory(prefix=".sac_tmp_gbe_", dir=base_dir, ignore_cleanup_errors=True) as tmp:
            arch = os.path.join(tmp, asset["name"])
            log(f"[Goldberg] Downloading {asset['name']} ({tag})...")
            _download_file(asset["browser_download_url"], arch)

            ext_dir = os.path.join(tmp, "ext")
            os.makedirs(ext_dir, exist_ok=True)
            extracted_ok = False
            last_err = ""

            if tar_exe:
                lst = subprocess.run(
                    [tar_exe, "-tf", arch],
                    capture_output=True,
                    text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if lst.returncode == 0:
                    ext_real = os.path.realpath(ext_dir)
                    targets = []
                    for raw_line in lst.stdout.splitlines():
                        name = raw_line.strip()
                        if not name or name.endswith(("/", "\\")):
                            continue
                        target_p = os.path.realpath(os.path.join(ext_real, name))
                        if not (target_p == ext_real or target_p.startswith(ext_real + os.sep)):
                            raise RuntimeError(f"Unsafe 7z path: {name}")
                        parts = [p.lower() for p in os.path.normpath(name).split(os.sep)]
                        if "experimental" not in parts or "debug" in parts:
                            continue
                        base = parts[-1]
                        if (base == "steam_api.dll" and "x86" in parts) or (
                            base == "steam_api64.dll" and ("x64" in parts or "x86_64" in parts)
                        ):
                            targets.append(name)
                    if targets:
                        ext_res = subprocess.run(
                            [tar_exe, "-xf", arch, "-C", ext_dir, *targets],
                            capture_output=True,
                            text=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                        if ext_res.returncode == 0:
                            extracted_ok = True
                        else:
                            detail = (ext_res.stderr or ext_res.stdout or "").strip().splitlines()[-1:] or [f"exit {ext_res.returncode}"]
                            last_err = f"tar extraction failed (check Defender exclusion): {detail[0]}"
                    else:
                        last_err = "Could not locate experimental x86/x64 DLLs inside .7z archive."
                else:
                    detail = (lst.stderr or lst.stdout or "").strip().splitlines()[-1:] or [f"exit {lst.returncode}"]
                    last_err = f"tar listing failed: {detail[0]}"

            if not extracted_ok:
                if seven_z:
                    res = subprocess.run(
                        [seven_z, "x", arch, f"-o{ext_dir}", "-y", "-r", "steam_api.dll", "steam_api64.dll"],
                        capture_output=True,
                        text=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if res.returncode != 0:
                        detail = (res.stderr or res.stdout or "").strip().splitlines()[-1:] or [f"exit {res.returncode}"]
                        raise RuntimeError(f"7z extraction failed (check Defender exclusion): {detail[0]}")
                else:
                    raise RuntimeError(last_err or "Failed to extract .7z archive.")

            found_32 = found_64 = None
            for root_d, _, files in os.walk(ext_dir):
                parts = [p.lower() for p in os.path.normpath(root_d).split(os.sep)]
                if "experimental" not in parts or "debug" in parts:
                    continue
                if "x86" in parts and "steam_api.dll" in files and not found_32:
                    found_32 = os.path.join(root_d, "steam_api.dll")
                if ("x64" in parts or "x86_64" in parts) and "steam_api64.dll" in files and not found_64:
                    found_64 = os.path.join(root_d, "steam_api64.dll")

            if not (found_32 and found_64):
                raise RuntimeError("Could not locate both experimental x86/x64 DLLs inside archive.")

            dst_files = os.path.join(base_dir, "sacEmu", "gameGoldberg", "files")
            os.makedirs(dst_files, exist_ok=True)
            shutil.copy2(found_32, os.path.join(dst_files, "steam_api.dll"))
            shutil.copy2(found_64, os.path.join(dst_files, "steam_api64.dll"))

            info_path = os.path.join(base_dir, COMPONENTS[key]["info_path"])
            with open(info_path, "w", encoding="utf-8") as f:
                f.write(
                    "The goal of this is to crack the game as well as unlock every DLC for an uncracked game.\n\n"
                    f"The DLLs included are: gbe_fork (experimental) {tag} (source: {rel['html_url']})"
                )
            return tag

    if key == "smokeapi":
        asset = next((a for a in assets if a["name"].lower().endswith(".zip") and "smokeapi" in a["name"].lower()), None)
        if not asset:
            raise RuntimeError(f"No SmokeAPI .zip asset found in {tag}")

        with tempfile.TemporaryDirectory(prefix=".sac_tmp_smoke_", dir=base_dir, ignore_cleanup_errors=True) as tmp:
            arch = os.path.join(tmp, asset["name"])
            log(f"[SmokeAPI] Downloading {asset['name']} ({tag})...")
            _download_file(asset["browser_download_url"], arch)
            ext_dir = os.path.join(tmp, "ext")
            with zipfile.ZipFile(arch, "r") as zf:
                _safe_extract_zip(zf, ext_dir)

            found_32 = found_64 = None
            for root_d, _, files in os.walk(ext_dir):
                parts = [p.lower() for p in os.path.normpath(root_d).split(os.sep)]
                if "debug" in parts:
                    continue
                if "smoke_api32.dll" in files and not found_32:
                    found_32 = os.path.join(root_d, "smoke_api32.dll")
                if "smoke_api64.dll" in files and not found_64:
                    found_64 = os.path.join(root_d, "smoke_api64.dll")

            if not (found_32 and found_64):
                raise RuntimeError("Could not locate both smoke_api32/64.dll inside archive.")

            dst_files = os.path.join(base_dir, "sacEmu", "dlcSmokeApi", "files")
            os.makedirs(dst_files, exist_ok=True)
            shutil.copy2(found_32, os.path.join(dst_files, "steam_api.dll"))
            shutil.copy2(found_64, os.path.join(dst_files, "steam_api64.dll"))

            info_path = os.path.join(base_dir, COMPONENTS[key]["info_path"])
            with open(info_path, "w", encoding="utf-8") as f:
                f.write(
                    "The goal of this is to unlock all DLCs for a legit bought Steam game.\n\n"
                    f"The DLLs included are: SmokeAPI {tag} (source: {rel['html_url']})"
                )
            return tag

    if key == "steamless":
        asset = next((a for a in assets if a["name"].lower().endswith(".zip")), None)
        if not asset:
            raise RuntimeError(f"No Steamless .zip asset found in {tag}")

        with tempfile.TemporaryDirectory(prefix=".sac_tmp_sl_", dir=base_dir, ignore_cleanup_errors=True) as tmp:
            arch = os.path.join(tmp, asset["name"])
            log(f"[Steamless] Downloading {asset['name']} ({tag})...")
            _download_file(asset["browser_download_url"], arch)
            ext_dir = os.path.join(tmp, "ext")
            with zipfile.ZipFile(arch, "r") as zf:
                _safe_extract_zip(zf, ext_dir)

            dst_dir = os.path.join(base_dir, "steamlessCli")
            os.makedirs(dst_dir, exist_ok=True)
            copied = 0
            for root_d, _, files in os.walk(ext_dir):
                if "Steamless.CLI.exe" in files:
                    for fn in ("Steamless.CLI.exe", "Steamless.CLI.exe.config"):
                        src_f = os.path.join(root_d, fn)
                        if os.path.isfile(src_f):
                            shutil.copy2(src_f, os.path.join(dst_dir, fn))
                            copied += 1
                    src_plugins = os.path.join(root_d, "Plugins")
                    if os.path.isdir(src_plugins):
                        dst_plugins = os.path.join(dst_dir, "Plugins")
                        if os.path.isdir(dst_plugins):
                            try:
                                _rmtree_force(dst_plugins)
                            except OSError:
                                pass
                        shutil.copytree(src_plugins, dst_plugins, dirs_exist_ok=True)
                    break
            if copied == 0:
                raise RuntimeError("Could not locate Steamless.CLI.exe inside archive.")

            info_path = os.path.join(base_dir, COMPONENTS[key]["info_path"])
            with open(info_path, "w", encoding="utf-8") as f:
                f.write(
                    "The goal of this is to remove the SteamStub DRM from Steam games executable (.exe) files.\n\n"
                    f"The version included is: Steamless {tag} (CLI) (source: {rel['html_url']})"
                )
            return tag

    raise ValueError(f"Unknown component: {key}")

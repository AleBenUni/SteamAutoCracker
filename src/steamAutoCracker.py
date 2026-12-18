import traceback

VERSION = "3.0.0"

try: # Handles Python errors to write them to a log file so they can be reported and fixed more easily.
    import tkinter as tk
    from tkinter import ttk, filedialog, font
    from tkinterdnd2 import DND_FILES, TkinterDnD

    import requests
    import argparse
    import configparser
    import ctypes
    import html
    import json
    import os
    import queue
    import re
    import shlex
    import subprocess
    import sys
    import threading
    from urllib.parse import quote
    from sacLib.fileVersion import GetFileVersion
    from sacLib.steamHelpers import discover_steam_games, has_steamstub_section, is_ignored_exe
    from sacLib.i18n import STRINGS, THEMES
    from PIL import Image, ImageTk
    from sacLib.uiWidgets import RoundedButton, RoundedEntry, ModernScrollbar, RoundedPanel, center_toplevel, make_rounded_rect_image, make_radio_icon, make_checkbox_icon
    from sacLib.emuUpdater import COMPONENTS as EMU_COMPONENTS, get_installed_version, fetch_latest_release, update_component
    from sacLib.shortcutManager import find_steam_url_shortcuts, find_game_executables, apply_game_shortcuts, sanitize_shortcut_name
    import shutil

    if getattr(sys, "frozen", False):
        APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
        RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
    else:
        _script_dir = os.path.dirname(os.path.abspath(__file__))
        APP_DIR = os.path.dirname(_script_dir) if os.path.basename(_script_dir).lower() == "src" else _script_dir
        RES_DIR = _script_dir

    CONFIG_PATH = os.path.join(APP_DIR, "config.ini")
    HEADLESS_MODE = False
    steam_library_games = []
    _UI_QUEUE = queue.Queue()
    _TLS = threading.local()
    _CANCEL_EVENT = threading.Event()
    _IS_BUSY = False
    _UPDATER_BUSY = False
    _last_unpacked_exes = []

    def _get_http_session() -> requests.Session:
        s = getattr(_TLS, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": f"SteamAutoCracker-GUI/{VERSION}"})
            _TLS.session = s
        return s

    def current_lang() -> str:
        lang = config["Preferences"].get("Language", "it").lower()
        return lang if lang in STRINGS else "it"

    def current_theme_name() -> str:
        th = config["Preferences"].get("Theme", "dark").lower()
        return th if th in THEMES else "dark"

    def t(key: str, **kwargs) -> str:
        lang = current_lang()
        val = STRINGS.get(lang, STRINGS["it"]).get(key, STRINGS["en"].get(key, key))
        return val.format(**kwargs) if kwargs else val

    def ui_call(fn, *args, **kwargs):
        if HEADLESS_MODE:
            return None
        if threading.current_thread() is threading.main_thread():
            return fn(*args, **kwargs)
        _UI_QUEUE.put((fn, args, kwargs))

    def _pump_ui_queue():
        try:
            while True:
                fn, args, kwargs = _UI_QUEUE.get_nowait()
                try:
                    fn(*args, **kwargs)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        try:
            root.after(25, _pump_ui_queue)
        except Exception:
            pass

    def safe_root_update():
        if not HEADLESS_MODE and threading.current_thread() is threading.main_thread():
            try:
                root.update()
            except Exception:
                pass

    def set_status(text: str):
        if HEADLESS_MODE:
            return
        ui_call(gameFoundStatus.config, text=text)

    RETRY_DELAY = 15 # Delay in seconds before retrying a failed request. (default, can be modified in config.ini)
    RETRY_MAX = 30 # Number of failed tries (includes the first try) after which SAC will stop trying and quit. (default, can be modified in config.ini)

    HIGH_DLC_WARNING = 125

    folder_path = ""
    appID = 0
    gameSearchDone = False

    EXTS_TO_REPLACE = (".txt", ".ini", ".cfg")

    def OnTkinterError(exc, val, tb):
        log_path = os.path.join(APP_DIR, "error_tkinter.log")
        try:
            with open(log_path, "w", encoding="utf-8") as errorFile:
                errorFile.write(f"SteamAutoCracker GUI v{VERSION}\n---\n")
                traceback.print_exception(exc, val, tb, file=errorFile)
        except OSError:
            pass
        traceback.print_exception(exc, val, tb)
        try:
            update_logs("[!!!] A Tkinter Python error occurred! Details written to error_tkinter.log.")
        except Exception:
            pass

    class SACRequest:
        def __init__(self, url:str, name:str = "Unnamed", retry_delay:int = None, retry_max:int = None):
            self.url = url
            self.tries = 0
            self.name = name
            try:
                cfg_delay = max(0, int(config["Advanced"].get("RetryDelay", RETRY_DELAY)))
            except ValueError:
                cfg_delay = RETRY_DELAY
            try:
                cfg_max = max(1, int(config["Advanced"].get("RetryMax", RETRY_MAX)))
            except ValueError:
                cfg_max = RETRY_MAX
            self.retry_delay = cfg_delay if retry_delay is None else max(0, int(retry_delay))
            self.retry_max = cfg_max if retry_max is None else max(1, int(retry_max))
            self.req = None
            self.DoRequest()

        def DoRequest(self):
            sess = _get_http_session()
            while self.tries < self.retry_max:
                if _CANCEL_EVENT.is_set():
                    raise RuntimeError("Request cancelled")
                self.tries += 1
                req = None
                err_detail = ""
                try:
                    req = sess.get(self.url, timeout=15)
                    if req.ok:
                        self.req = req
                        return
                    err_detail = f"HTTP {req.status_code}"
                except requests.RequestException as exc:
                    err_detail = exc.__class__.__name__

                if self.tries < self.retry_max:
                    wait_s = self.retry_delay
                    if req is not None and req.status_code == 429:
                        retry_after = req.headers.get("Retry-After")
                        if retry_after and retry_after.isdigit():
                            wait_s = max(wait_s, min(int(retry_after), 120))
                    update_logs(f"- {self.name} request failed ({err_detail}), retrying in {wait_s}s... ({self.tries}/{self.retry_max} tries)")
                    safe_root_update()
                    if _CANCEL_EVENT.wait(wait_s):
                        raise RuntimeError("Request cancelled")
                else:
                    update_logs(f"[!] Connection failed after {self.retry_max} tries ({err_detail}). Are you connected to the Internet? Is Steam online?\nIf you being rate limited (too many DLCs), you should try increasing retrydelay and retrymax in the config")
                    raise Exception(f"SACRequest: Connection failed after {self.retry_max} tries ({err_detail})")

    def handle_folder_selection(event=None):
        global folder_path
        global last_selected_folder
        global gameSearchDone
        global appID
        if _IS_BUSY:
            return
        last_selected_folder = config["Preferences"].get("last_selected_folder", "")

        if event:
            try:
                items = root.tk.splitlist(event.data)
                folder_path_temp = items[0] if items else ""
            except Exception:
                folder_path_temp = event.data.strip("{}")
            if os.path.isfile(folder_path_temp):
                folder_path_temp = os.path.dirname(folder_path_temp)
        else:
            initial_dir = last_selected_folder if last_selected_folder and os.path.isdir(last_selected_folder) else os.path.expanduser("~")
            folder_path_temp = filedialog.askdirectory(initialdir=initial_dir)

        folder_path_temp = os.path.normpath(folder_path_temp).replace("\\", "/").rstrip("/") if folder_path_temp else ""
        th = THEMES[current_theme_name()]

        if folder_path_temp and os.path.isdir(folder_path_temp):
            folder_path = folder_path_temp
            gameSearchDone = False
            appID = 0
            gameFoundStatus.config(text="")
            crackGameButton.config(state=tk.DISABLED)
            restoreGameButton.config(state=tk.NORMAL)
            shortcutButton.config(state=tk.NORMAL)
            last_selected_folder = os.path.dirname(folder_path)
            config["Preferences"]["last_selected_folder"] = last_selected_folder
            UpdateConfig()
            folder_name = os.path.basename(folder_path)

            update_logs(f"\n{t('selected_folder', path=folder_path)}")
            selectedFolderLabel.config(text=t("selected_folder", path=folder_path), fg=th["accent"])

            gameNameEntry.delete(0, tk.END)
            gameNameEntry.insert(0, folder_name)
        elif not event and not folder_path:
            update_logs(f"\n{t('no_folder')}")
            folder_path = ""
            gameSearchDone = False
            appID = 0
            selectedFolderLabel.config(text=t("no_folder"), fg=th["muted"])
            restoreGameButton.config(state=tk.DISABLED)
            shortcutButton.config(state=tk.DISABLED)
            crackGameButton.config(state=tk.DISABLED)

    def update_logs(log_message):
        if HEADLESS_MODE:
            print(str(log_message))
            return
        def _append():
            logs_text.config(state=tk.NORMAL)
            logs_text.insert(tk.END, "\n" + str(log_message))
            line_count = int(logs_text.index("end-1c").split(".")[0])
            if line_count > 1500:
                logs_text.delete("1.0", f"{line_count - 1500}.0")
            logs_text.yview_moveto(1.0)
            logs_text.see(tk.END)
            logs_text.config(state=tk.DISABLED)
        ui_call(_append)

    _copy_feedback_job = [None]

    def copy_logs():
        root.clipboard_clear()
        root.clipboard_append(logs_text.get("1.0", tk.END).strip())
        update_logs(t("logs_copied"))
        copyLogsBtn.config(text=t("copied_btn"))
        if _copy_feedback_job[0] is not None:
            try:
                root.after_cancel(_copy_feedback_job[0])
            except Exception:
                pass
        _copy_feedback_job[0] = root.after(1600, lambda: copyLogsBtn.config(text=t("copy_logs")))

    def clear_logs():
        logs_text.config(state=tk.NORMAL)
        logs_text.delete("1.0", tk.END)
        banner = t("app_title", version=VERSION)
        line_sep = "-" * len(banner)
        logs_text.insert("1.0", f"{line_sep}\n{banner}\n{line_sep}")
        logs_text.config(state=tk.DISABLED)

    def search_game():
        global _IS_BUSY, gameSearchDone, appID
        if _IS_BUSY:
            return
        query_text = gameNameEntry.get().strip()
        if query_text == "":
            update_logs("\n[!] Please enter a valid Name or AppID")
            return

        _IS_BUSY = True
        searchGameButton.config(state=tk.DISABLED)
        selectFolderButton.config(state=tk.DISABLED)
        steamLibButton.config(state=tk.DISABLED)
        crackGameButton.config(state=tk.DISABLED)
        restoreGameButton.config(state=tk.DISABLED)
        shortcutButton.config(state=tk.DISABLED)
        gameNameEntry.config(state=tk.DISABLED)
        gameFoundStatus.config(text="")

        gameSearchDone = False
        appID = 0

        def _worker():
            global appID, gameSearchDone, _IS_BUSY
            ok = False
            try:
                try:
                    parsed_id = int(query_text)
                    if parsed_id <= 0:
                        update_logs("\n[!] AppID must be a positive integer.")
                        parsed_id = 0
                    appID = parsed_id
                except ValueError:
                    appID = FindInAppList(query_text)

                ok = (appID > 0 and RetrieveGame())
            except Exception as exc:
                update_logs(f"[!] Search error: {exc}")
            finally:
                _IS_BUSY = False
                def _finish():
                    global gameSearchDone
                    if ok:
                        gameSearchDone = True
                        if folder_path and os.path.isdir(folder_path):
                            crackGameButton.config(state=tk.NORMAL)
                    gameNameEntry.config(state=tk.NORMAL)
                    searchGameButton.config(state=tk.NORMAL)
                    selectFolderButton.config(state=tk.NORMAL)
                    steamLibButton.config(state=tk.NORMAL)
                    restoreGameButton.config(state=tk.NORMAL if (folder_path and os.path.isdir(folder_path)) else tk.DISABLED)
                    shortcutButton.config(state=tk.NORMAL if (folder_path and os.path.isdir(folder_path)) else tk.DISABLED)
                ui_call(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def FindInAppList(appName):
        update_logs(f"\nSearching Steam Store for '{appName}'...")
        set_status("Searching Steam Store...")
        safe_root_update()

        try:
            search_url = f"https://store.steampowered.com/api/storesearch/?term={quote(appName)}&l=english&cc=US"
            req = SACRequest(search_url, "StoreSearch").req
            payload = req.json()
            items = payload.get("items", []) if isinstance(payload, dict) else []
            if items:
                for item in items:
                    if item.get("name", "").lower() == appName.lower():
                        return int(item["id"])
                best = items[0]
                update_logs(f"- No exact name match; using closest Steam match: {best.get('name')} ({best.get('id')})")
                return int(best["id"])
        except Exception as exc:
            update_logs(f"[!] StoreSearch error: {exc}")

        applist_path = os.path.join(APP_DIR, "applist.txt")
        if os.path.isfile(applist_path):
            try:
                with open(applist_path, "r", encoding="utf-8") as file:
                    data = json.load(file)
                for elem in data.get("applist", {}).get("apps", []):
                    if elem.get("name", "").lower() == appName.lower():
                        return int(elem["appid"])
            except Exception:
                pass

        update_logs("[!] The App was not found, make sure you entered the Steam Game's name or try entering the AppID directly.")
        set_status("App not found!")
        return 0

    def RetrieveAppName(appID: int) -> str:
        try:
            req = SACRequest("https://store.steampowered.com/api/appdetails?appids=" + str(appID) + "&filters=basic", "RetrieveAppName").req
            payload = req.json()
        except Exception:
            return "error"

        if not isinstance(payload, dict):
            return "error"
        entry = payload.get(str(appID))
        if not isinstance(entry, dict):
            return "error"
        app_data = entry.get("data")
        if not isinstance(app_data, dict) or "name" not in app_data:
            return "error"
        return app_data["name"]

    def RetrieveGame() -> bool:
        global appID
        global gameName
        global dlcIDs
        global dlcNames

        dlcIDs = []
        dlcNames = []

        update_logs("\n[1/2] Retrieving game informations from Steam...")
        set_status("[1/2] Retrieving game informations from Steam...")
        safe_root_update()
        # https://wiki.teamfortress.com/wiki/User:RJackson/StorefrontAPI#appdetails
        try:
            req = SACRequest("https://store.steampowered.com/api/appdetails?appids=" + str(appID) + "&filters=basic", "RetrieveGame").req
            payload = req.json()
        except Exception:
            set_status("An error has occurred")
            return False

        data = payload.get(str(appID)) if isinstance(payload, dict) else None
        if not isinstance(data, dict) or not data.get("success") or not isinstance(data.get("data"), dict):
            update_logs(f"\n[!] AppID {appID} not found or Steam returned empty data.")
            set_status(f"AppID {appID} not found.")
            appID = 0
            return False

        app_data = data["data"]
        if config["Advanced"]["BypassGameVerification"] != "1" and app_data.get("type") != "game":
            update_logs(f"\n[!] AppID {appID} is not a game (type: {app_data.get('type', 'unknown')}). You can bypass this verification in the Advanced settings.")
            set_status(f"AppID {appID} is not a game.")
            appID = 0
            return False

        gameName = app_data.get("name", f"App_{appID}")
        appID = app_data.get("steam_appid", appID)
        update_logs(f"- Game found! Name: {gameName} - AppID: {appID}")

        update_logs("\n[2/2] Retrieving DLCs...")
        set_status("[2/2] Retrieving DLCs...")
        safe_root_update()

        option = config.get("Developer", "RetrieveDLCOption", fallback="0")

        if option == "1":
            # Old retrieve option
            update_logs("Using the old retrieve option (RetrieveDLCOption is set to 1)")

            if "dlc" in data["data"]:
                dlcIDs = data["data"]["dlc"]
                dlcIDsLen = len(dlcIDs)

                if dlcIDsLen >= HIGH_DLC_WARNING:
                    update_logs(f"/!\\ WARNING: This game has more than {HIGH_DLC_WARNING} DLCs. Requests may fail due to Steam rate limiting. If it does, just give it time, it'll eventually manage to retrieve all DLCs.")

                # Get DLCs names
                for i in range(dlcIDsLen):
                    appName = RetrieveAppName(dlcIDs[i])
                    if appName == "error":
                        update_logs(f"[!] Error! No App Name found for AppID {dlcIDs[i]}")
                        set_status(f"[!] Error! No App Name found for AppID {dlcIDs[i]}")
                        appID = 0
                        return False
                    dlcNames.append(appName)
                    update_logs("- Found DLC " + str(i+1) + "/" + str(dlcIDsLen) + ": " + appName + " (" + str(dlcIDs[i]) + ")")
                    set_status(f"[2/2] Retrieving DLCs... ({i+1}/{dlcIDsLen})")
                    safe_root_update()
            else:
                update_logs("- No DLC found for this game!")
        else:
            start = 0
            page_size = 100
            seen_ids = set()
            total_count = None

            while True:
                url = (
                    f"https://store.steampowered.com/dlc/{appID}/random/"
                    f"ajaxgetfilteredrecommendations/?query&start={start}&count={page_size}"
                )
                try:
                    req2 = SACRequest(url, "RetrieveDLC").req
                    data2 = req2.json()
                except Exception:
                    set_status("An error has occurred")
                    return False

                if not isinstance(data2, dict) or not data2.get("success"):
                    update_logs("[!] Retrieve DLC request failed!")
                    set_status("Retrieve DLC request failed!")
                    appID = 0
                    return False

                if total_count is None:
                    total_count = int(data2.get("total_count", 0))
                    if total_count == 0:
                        update_logs("- No DLC found for this game!")
                        break
                    if total_count >= HIGH_DLC_WARNING:
                        update_logs(f"/!\\ WARNING: This game has {total_count} DLCs. Extracting from Store response...")

                results_html = data2.get("results_html", "")
                blocks = re.split(r'(?=<div[^>]+class=["\'][^"\']*\brecommendation\b)', results_html)
                added_this_page = 0
                for block in blocks:
                    id_match = re.search(r'data-ds-appid="(\d+)"', block)
                    if not id_match:
                        continue
                    dlcID = int(id_match.group(1))
                    if dlcID in seen_ids:
                        continue
                    seen_ids.add(dlcID)
                    added_this_page += 1

                    name_match = re.search(r"<span\s+class=['\"]color_created['\"]>(.*?)</span>", block, re.DOTALL)
                    if not name_match:
                        name_match = re.search(r'<img[^>]+alt="([^"]+)"', block)

                    if name_match:
                        appName = html.unescape(name_match.group(1)).strip()
                    else:
                        appName = RetrieveAppName(dlcID)
                        if appName == "error":
                            update_logs(f"[!] Error! No App Name found for AppID {dlcID}")
                            set_status(f"Error! No App Name found for AppID {dlcID}")
                            appID = 0
                            return False

                    dlcIDs.append(dlcID)
                    dlcNames.append(appName)
                    idx = len(dlcIDs)
                    update_logs(f"- Found DLC {idx}/{total_count}: {appName} ({dlcID})")
                    set_status(f"[2/2] Retrieving DLCs... ({idx}/{total_count})")
                    safe_root_update()

                if added_this_page == 0 or len(seen_ids) >= total_count:
                    break
                start += page_size

        update_logs(f"Finished retrieving all the details about the game {gameName} (appID: {appID})")
        set_status(f"All details retrieved for {gameName}!")
        return True # Retrieved game and DLCs successfully

    def CrackGame():
        global _IS_BUSY
        if not HEADLESS_MODE:
            if _IS_BUSY:
                return
            if not folder_path or not os.path.isdir(folder_path):
                update_logs(f"\n{t('select_folder_first')}")
                return
            if not gameSearchDone or appID == 0:
                update_logs(f"\n{t('search_first')}")
                return
            _IS_BUSY = True
            selectFolderButton.config(state=tk.DISABLED)
            steamLibButton.config(state=tk.DISABLED)
            searchGameButton.config(state=tk.DISABLED)
            gameNameEntry.config(state=tk.DISABLED)
            selectCrackButton.config(state=tk.DISABLED)
            crackGameButton.config(state=tk.DISABLED)
            restoreGameButton.config(state=tk.DISABLED)
            shortcutButton.config(state=tk.DISABLED)
            snap_args = (folder_path, appID, list(dlcIDs), list(dlcNames))
            threading.Thread(target=_CrackGameWorker, args=snap_args, daemon=True).start()
        else:
            _CrackGameWorker(folder_path, appID, list(dlcIDs), list(dlcNames))

    def _CrackGameWorker(target_folder: str, target_appid: int, target_dlc_ids: list, target_dlc_names: list):
        global _IS_BUSY
        _IS_BUSY = True
        try:
            update_logs("\nSearching Steam API DLLs and cracking them...")
            cracked = False

            local_cfg = configparser.ConfigParser()
            local_cfg.read_dict({s: dict(config.items(s)) for s in config.sections()})

            selected_crack = local_cfg["Crack"]["SelectedCrack"]
            if selected_crack == "dlcCreamApi" and len(target_dlc_ids) == 0:
                update_logs("-----\nNo DLC is available, and you selected CreamAPI. Aborting the cracking process.")
                return

            emu_root = os.path.join(APP_DIR, "sacEmu", selected_crack)
            override_path = os.path.join(emu_root, "configOverride.ini")
            if os.path.isfile(override_path):
                try:
                    local_cfg.read(override_path, encoding="utf-8-sig")
                except Exception:
                    pass

            configDir = os.path.join(emu_root, "files")
            if not os.path.isdir(configDir):
                update_logs(f"[!] Emulator directory missing: {configDir}")
                return

            crack_opt = local_cfg["Preferences"]["CrackOption"]
            use_steamless = (
                crack_opt == "0"
                and local_cfg["Preferences"]["Steamless"] == "1"
                and crackListSteamless.get(selected_crack, False)
            )
            steamless_exe = os.path.join(APP_DIR, "steamlessCli", "Steamless.CLI.exe")
            raw_sl_opts = local_cfg.get("Developer", "SteamlessOptions", fallback="").strip()
            steamless_opts = [
                tok[1:-1] if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'") else tok
                for tok in shlex.split(raw_sl_opts, posix=False)
            ] if raw_sl_opts else []

            if use_steamless and os.path.isfile(steamless_exe):
                _last_unpacked_exes.clear()
                for root_dir, _, files in os.walk(target_folder):
                    for fileName in files:
                        if not fileName.lower().endswith(".exe") or is_ignored_exe(fileName):
                            continue
                        fileLocation = os.path.join(root_dir, fileName)
                        if has_steamstub_section(fileLocation) is False:
                            continue
                        update_logs(f"- Attempting to run Steamless on {fileName}")
                        sl_res = subprocess.run(
                            [steamless_exe, *steamless_opts, fileLocation],
                            shell=False,
                            capture_output=True,
                            text=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                        unpacked_path = fileLocation + ".unpacked.exe"
                        if not os.path.isfile(unpacked_path):
                            sl_out = (sl_res.stdout or sl_res.stderr or "").strip()
                            last_line = sl_out.splitlines()[-1] if sl_out else f"exit code {sl_res.returncode}"
                            update_logs(f"- Steamless did not unpack {fileName} ({last_line}).")
                            continue

                        update_logs(f"- Removed Steam Stub DRM from {fileName}")
                        exe_bak_suffix = local_cfg["FileNames"]["GameEXE"]
                        if exe_bak_suffix:
                            bak_path = fileLocation + exe_bak_suffix
                            if not os.path.isfile(bak_path):
                                os.replace(fileLocation, bak_path)
                        os.replace(unpacked_path, fileLocation)
                        _last_unpacked_exes.append(fileLocation)

            dllLocations = {}
            for root_dir, _, files in os.walk(target_folder):
                files_ci = {f.lower(): f for f in files}
                dir_versions = {}
                for dll_low, cfg_bak_key in (("steam_api.dll", "SteamAPI"), ("steam_api64.dll", "SteamAPI64")):
                    if dll_low not in files_ci:
                        continue
                    actual_dll = files_ci[dll_low]
                    apiFile = os.path.join(root_dir, actual_dll)
                    bak_name = local_cfg["FileNames"][cfg_bak_key]
                    if crack_opt == "0" and bak_name and bak_name.lower() != dll_low and bak_name.lower() in files_ci:
                        bak_path = os.path.join(root_dir, files_ci[bak_name.lower()])
                        update_logs(f"[!] {bak_name} already exists; restoring original {actual_dll} before re-cracking.")
                        os.replace(bak_path, apiFile)
                    try:
                        ver = GetFileVersion(apiFile)
                    except Exception:
                        ver = ""
                        update_logs(f"[!] {actual_dll}: could not read version resource, continuing with empty version.")
                    dir_versions[dll_low] = ver
                    update_logs(f"- Found {actual_dll} in {root_dir} (v{ver or 'unknown'})")

                if dir_versions:
                    dllLocations[root_dir] = dir_versions.get("steam_api64.dll") or dir_versions.get("steam_api.dll") or ""
                    cracked = True

            if crack_opt == "2":
                export_dir = os.path.join(APP_DIR, f"sac_output_{target_appid}")
                os.makedirs(export_dir, exist_ok=True)
                first_ver = next(iter(dllLocations.values()), "")
                target_map = {export_dir: first_ver}
                cracked = True
                update_logs(f"- Exporting crack config only to {export_dir}")
            else:
                target_map = dllLocations

            for dllCurrentLocation, currentApiVersion in target_map.items():
                for root_dir, dirs, files in os.walk(configDir):
                    rel = os.path.relpath(root_dir, configDir)
                    rel = "" if rel == "." else rel
                    dllAbsoluteRelativeLocation = os.path.join(dllCurrentLocation, rel) if rel else dllCurrentLocation
                    os.makedirs(dllAbsoluteRelativeLocation, exist_ok=True)
                    rel_display = (rel + "\\") if rel else ""

                    for d in dirs:
                        dst_sub = os.path.join(dllAbsoluteRelativeLocation, d)
                        if not os.path.isdir(dst_sub):
                            os.mkdir(dst_sub)
                            update_logs("Created new directory " + rel_display + d)

                    for fileName in files:
                        dst_file = os.path.join(dllAbsoluteRelativeLocation, fileName)
                        if os.path.isfile(dst_file):
                            newName = fileName + local_cfg["FileNames"]["BakSuffix"]
                            if fileName.lower() in ("steam_api.dll", "steam_api64.dll"):
                                if crack_opt != "0":
                                    update_logs("Ignoring " + rel_display + fileName + " (config-only mode)")
                                    continue
                                newName = local_cfg["FileNames"]["SteamAPI"] if fileName.lower() == "steam_api.dll" else local_cfg["FileNames"]["SteamAPI64"]

                            if newName == "" or newName.lower() == fileName.lower():
                                os.remove(dst_file)
                                update_logs("Removed old " + rel_display + fileName)
                            elif os.path.isfile(os.path.join(dllAbsoluteRelativeLocation, newName)):
                                update_logs("[!] Backup of " + rel_display + fileName + " already exists; overwriting active file.")
                                os.remove(dst_file)
                            else:
                                shutil.move(dst_file, os.path.join(dllAbsoluteRelativeLocation, newName))
                                update_logs("Backupped old file " + rel_display + fileName + " -> " + newName)
                        elif fileName.lower() in ("steam_api.dll", "steam_api64.dll"):
                            continue

                        shutil.copyfile(os.path.join(root_dir, fileName), dst_file)

                        if any(fileName.lower().endswith(extension) for extension in EXTS_TO_REPLACE):
                            with open(dst_file, "r", encoding="utf-8-sig", errors="replace") as file:
                                fileContent = file.read()

                            fileContent = fileContent.replace("SAC_AppID", str(target_appid))
                            fileContent = fileContent.replace("SAC_APIVersion", currentApiVersion)
                            fileContent = fileContent.replace("SAC_DLC", "".join(f"{d_id} = {d_name}\n" for d_id, d_name in zip(target_dlc_ids, target_dlc_names)))
                            fileContent = fileContent.replace("SAC_NoSpaceDLC", "".join(f"{d_id}={d_name}\n" for d_id, d_name in zip(target_dlc_ids, target_dlc_names)))

                            with open(dst_file, "w", encoding="utf-8") as file:
                                file.write(fileContent)

                        update_logs("Created new file " + rel_display + fileName)

            update_logs("\n-----\nFinished cracking the game!")
            if not cracked:
                update_logs("[!] No Steam API DLL was found in the game!")
            else:
                update_logs("The game has been cracked successfully!")
        except Exception as exc:
            update_logs(f"[!] Unexpected error during crack: {exc}")
        finally:
            _IS_BUSY = False
            EndCrack()

    def RestoreGame():
        global _IS_BUSY
        if not folder_path or not os.path.isdir(folder_path):
            update_logs(f"\n{t('select_folder_first')}")
            return
        if not HEADLESS_MODE:
            if _IS_BUSY:
                return
            _IS_BUSY = True
            selectFolderButton.config(state=tk.DISABLED)
            steamLibButton.config(state=tk.DISABLED)
            searchGameButton.config(state=tk.DISABLED)
            gameNameEntry.config(state=tk.DISABLED)
            selectCrackButton.config(state=tk.DISABLED)
            crackGameButton.config(state=tk.DISABLED)
            restoreGameButton.config(state=tk.DISABLED)
            shortcutButton.config(state=tk.DISABLED)
            threading.Thread(target=_RestoreGameWorker, args=(folder_path,), daemon=True).start()
        else:
            _RestoreGameWorker(folder_path)

    def _RestoreGameWorker(target_folder: str):
        global _IS_BUSY
        try:
            update_logs(f"\nRestoring backups in {target_folder}...")
            restored = 0
            exe_suffix = (config["FileNames"]["GameEXE"] or ".bak").lower()
            bak_suffix = (config["FileNames"]["BakSuffix"] or ".bak").lower()
            api32_baks = {x.lower() for x in (config["FileNames"]["SteamAPI"], "steam_api.dll.bak", "steam_api_o.dll") if x}
            api64_baks = {x.lower() for x in (config["FileNames"]["SteamAPI64"], "steam_api64.dll.bak", "steam_api64_o.dll") if x}
            api32_baks.discard("steam_api.dll")
            api64_baks.discard("steam_api64.dll")

            for root_dir, _, files in os.walk(target_folder):
                for fn in files:
                    low = fn.lower()
                    src_path = os.path.join(root_dir, fn)
                    dst_path = None
                    if low in api32_baks:
                        dst_path = os.path.join(root_dir, "steam_api.dll")
                    elif low in api64_baks:
                        dst_path = os.path.join(root_dir, "steam_api64.dll")
                    elif exe_suffix and low.endswith(".exe" + exe_suffix):
                        dst_path = os.path.join(root_dir, fn[:-len(exe_suffix)])
                    elif bak_suffix and low.endswith(bak_suffix) and not low.endswith(".exe" + bak_suffix):
                        dst_path = os.path.join(root_dir, fn[:-len(bak_suffix)])

                    if dst_path and os.path.normcase(src_path) != os.path.normcase(dst_path):
                        try:
                            os.replace(src_path, dst_path)
                            update_logs(f"- Restored {os.path.relpath(dst_path, target_folder)} from {fn}")
                            restored += 1
                        except Exception as exc:
                            update_logs(f"[!] Failed to restore {fn}: {exc}")

            if restored == 0:
                update_logs("- No backup files found to restore.")
            else:
                update_logs(f"Finished restoring {restored} file(s).")
        finally:
            _IS_BUSY = False
            EndCrack()

    def EndCrack():
        ReloadConfig()
        if not HEADLESS_MODE:
            def _unlock():
                selectFolderButton.config(state=tk.NORMAL)
                steamLibButton.config(state=tk.NORMAL)
                searchGameButton.config(state=tk.NORMAL)
                gameNameEntry.config(state=tk.NORMAL)
                selectCrackButton.config(state=tk.NORMAL)
                crackGameButton.config(state=tk.NORMAL if gameSearchDone and folder_path and os.path.isdir(folder_path) else tk.DISABLED)
                restoreGameButton.config(state=tk.NORMAL if (folder_path and os.path.isdir(folder_path)) else tk.DISABLED)
                shortcutButton.config(state=tk.NORMAL if (folder_path and os.path.isdir(folder_path)) else tk.DISABLED)
            ui_call(_unlock)

    # ----- Settings -----

    _settings_win = None

    def SettingsButton():
        global _settings_win
        if _settings_win is not None:
            try:
                if _settings_win.winfo_exists():
                    _settings_win.lift()
                    _settings_win.focus_force()
                    return
            except Exception:
                pass
            _settings_win = None

        th = THEMES[current_theme_name()]
        top = tk.Toplevel(root)
        _settings_win = top
        top.withdraw()
        top.transient(root)
        top.configure(bg=th["bg"])
        top.title(t("settings_title", version=VERSION))
        top.resizable(False, False)
        _apply_win_icon(top)

        CANVAS_W = 580
        CANVAS_H = 440

        bg_frames = []
        dividers = []
        title_labels = []
        section_labels = []
        field_labels = []
        radio_redraws = []
        relang_cbs = []
        retheme_cbs = []
        save_btns = []

        header_lbl = tk.Label(top, text=t("settings"), font=FONT2, bg=th["bg"], fg=th["accent"])
        header_lbl.pack(pady=(12, 8), anchor="center")
        title_labels.append(header_lbl)
        relang_cbs.append(lambda: header_lbl.configure(text=t("settings")))

        bodyFrame = tk.Frame(top, bg=th["bg"])
        bodyFrame.pack(padx=14, pady=(0, 6), fill=tk.BOTH, expand=True)
        bg_frames.append(bodyFrame)

        scrollCanvas = tk.Canvas(bodyFrame, width=CANVAS_W, height=CANVAS_H, highlightthickness=0, bd=0, bg=th["bg"])
        scrollCanvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollFrame = tk.Frame(scrollCanvas, bg=th["bg"])
        bg_frames.append(scrollFrame)
        win_id = scrollCanvas.create_window((0, 0), window=scrollFrame, anchor="nw", width=CANVAS_W)

        scrollbar = ModernScrollbar(bodyFrame, command=scrollCanvas.yview, width=10, trough_key="bg")
        scrollbar.apply_theme(th)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
        scrollCanvas.config(yscrollcommand=scrollbar.set)

        def _sync_scrollregion(event=None):
            if scrollCanvas.winfo_exists():
                bbox = scrollCanvas.bbox("all")
                if bbox:
                    scrollCanvas.config(scrollregion=bbox)

        def _sync_canvas_width(event):
            if scrollCanvas.winfo_exists():
                scrollCanvas.itemconfigure(win_id, width=max(event.width, CANVAS_W))

        scrollFrame.bind("<Configure>", _sync_scrollregion)
        scrollCanvas.bind("<Configure>", _sync_canvas_width)

        def on_mousewheel(event):
            if not scrollCanvas.winfo_exists():
                return
            bbox = scrollCanvas.bbox("all")
            if not bbox:
                return
            content_h = bbox[3] - bbox[1]
            view_h = scrollCanvas.winfo_height()
            if content_h <= view_h:
                return
            step = -1 if event.delta > 0 else 1
            scrollCanvas.yview_scroll(step * 2, "units")

        top.bind("<MouseWheel>", on_mousewheel)

        status_clear_job = [None]
        status_lbl = tk.Label(top, text="", font=FONT4, bg=th["bg"], fg=th["muted"])
        status_lbl.pack(pady=(0, 2), anchor="center")

        def show_status(msg: str, is_error: bool = False):
            if not top.winfo_exists():
                return
            cur_th = THEMES[current_theme_name()]
            fg_col = "#ef4444" if is_error else cur_th["accent"]
            status_lbl.configure(text=msg, fg=fg_col)
            if status_clear_job[0] is not None:
                try:
                    top.after_cancel(status_clear_job[0])
                except Exception:
                    pass
            status_clear_job[0] = top.after(2600, lambda: status_lbl.configure(text="") if top.winfo_exists() else None)

        def add_divider():
            d = tk.Frame(scrollFrame, height=1, bg=th["border"])
            d.pack(fill="x", padx=8, pady=8)
            dividers.append(d)

        def add_section_header(i18n_key: str, top_pad: int = 2):
            lbl = tk.Label(scrollFrame, text=t(i18n_key), font=FONT3, bg=th["bg"], fg=th["fg"], anchor="w")
            lbl.pack(padx=(8, 8), pady=(top_pad, 4), fill="x", anchor="w")
            section_labels.append(lbl)
            relang_cbs.append(lambda l=lbl, k=i18n_key: l.configure(text=t(k)))
            return lbl

        def refresh_settings_theme():
            if not top.winfo_exists():
                return
            cur_th = THEMES[current_theme_name()]
            top.configure(bg=cur_th["bg"])
            scrollCanvas.configure(bg=cur_th["bg"])
            status_lbl.configure(bg=cur_th["bg"])
            for f in bg_frames:
                if f.winfo_exists():
                    f.configure(bg=cur_th["bg"])
            for d in dividers:
                if d.winfo_exists():
                    d.configure(bg=cur_th["border"])
            for l in title_labels:
                if l.winfo_exists():
                    l.configure(bg=cur_th["bg"], fg=cur_th["accent"])
            for l in section_labels:
                if l.winfo_exists():
                    l.configure(bg=cur_th["bg"], fg=cur_th["fg"])
            for l in field_labels:
                if l.winfo_exists():
                    l.configure(bg=cur_th["bg"], fg=cur_th["fg"])
            for redraw_fn in radio_redraws:
                redraw_fn()
            for cb in retheme_cbs:
                cb()

        def refresh_settings_language():
            if not top.winfo_exists():
                return
            top.title(t("settings_title", version=VERSION))
            for cb in relang_cbs:
                cb()
            for b in save_btns:
                if b.winfo_exists():
                    b.config(text=t("save"))
            rb_reset.config(text=t("reset_default"))
            rb_close.config(text=t("close"))
            _sync_scrollregion()

        def make_radio_group(parent_f, var, options, on_change):
            """options: list of (i18n_key, value)"""
            rows = []

            def _redraw_group(hovered_val=None):
                if not parent_f.winfo_exists():
                    return
                cur = var.get()
                cur_th = THEMES[current_theme_name()]
                for val, i18n_key, rf, ico_l, txt_l in rows:
                    sel = (val == cur)
                    row_bg = cur_th["surface"] if (hovered_val == val) else cur_th["bg"]
                    icon_img = make_radio_icon(16, sel, cur_th["accent"], cur_th["muted"], row_bg)
                    ico_l._photo = icon_img
                    ico_l.configure(image=icon_img, bg=row_bg)
                    txt_l.configure(fg=cur_th["fg"] if (sel or hovered_val == val) else cur_th["muted"], bg=row_bg)
                    rf.configure(bg=row_bg)

            for idx, (i18n_key, val) in enumerate(options):
                rf = tk.Frame(parent_f, bg=th["bg"], cursor="hand2", padx=6, pady=3)
                rf.pack(fill="x", anchor="w", pady=1)
                ico_l = tk.Label(rf, bg=th["bg"], bd=0, cursor="hand2")
                ico_l.pack(side=tk.LEFT, padx=(0, 8), pady=(1, 0), anchor="n")
                txt_l = tk.Label(
                    rf,
                    text=t(i18n_key),
                    font=DEFAULT_FONT,
                    bg=th["bg"],
                    fg=th["fg"],
                    wraplength=500,
                    justify="left",
                    anchor="w",
                    cursor="hand2",
                )
                txt_l.pack(side=tk.LEFT, fill="x", expand=True)

                def _pick(v=val):
                    if var.get() != v:
                        var.set(v)
                        on_change(v)
                    _redraw_group()

                def _enter(e, v=val):
                    _redraw_group(hovered_val=v)

                def _leave(e):
                    _redraw_group(hovered_val=None)

                for w in (rf, ico_l, txt_l):
                    w.bind("<Button-1>", lambda e, fn=_pick: fn())
                    w.bind("<Enter>", _enter)
                    w.bind("<Leave>", _leave)

                rows.append((val, i18n_key, rf, ico_l, txt_l))
                relang_cbs.append(lambda l=txt_l, k=i18n_key: l.configure(text=t(k)))

            _redraw_group()
            radio_redraws.append(_redraw_group)
            return _redraw_group

        # Theme selector
        add_section_header("theme_section", top_pad=4)
        theme_frame = tk.Frame(scrollFrame, bg=th["bg"])
        theme_frame.pack(padx=(14, 10), pady=(0, 2), fill="x")
        bg_frames.append(theme_frame)
        global Theme_var
        Theme_var = tk.StringVar(value=current_theme_name())
        make_radio_group(
            theme_frame,
            Theme_var,
            [("theme_opt_dark", "dark"), ("theme_opt_light", "light")],
            lambda v: (set_theme(v), refresh_settings_theme()),
        )

        add_divider()

        # Language selector
        add_section_header("lang_section")
        lang_frame = tk.Frame(scrollFrame, bg=th["bg"])
        lang_frame.pack(padx=(14, 10), pady=(0, 2), fill="x")
        bg_frames.append(lang_frame)
        global Lang_var
        Lang_var = tk.StringVar(value=current_lang())
        make_radio_group(
            lang_frame,
            Lang_var,
            [("lang_opt_it", "it"), ("lang_opt_en", "en")],
            lambda v: (set_language(v), refresh_settings_language()),
        )

        add_divider()

        # Crack approach (CrackOption)
        add_section_header("crack_approach")
        settings_frame1 = tk.Frame(scrollFrame, bg=th["bg"])
        settings_frame1.pack(padx=(14, 10), pady=(0, 2), fill="x")
        bg_frames.append(settings_frame1)
        global CrackOption_var
        CrackOption_var = tk.StringVar(value=config["Preferences"]["CrackOption"])
        make_radio_group(
            settings_frame1,
            CrackOption_var,
            [("crack_opt_0", "0"), ("crack_opt_1", "1"), ("crack_opt_2", "2")],
            lambda v: (UpdateConfigKey("Preferences", "CrackOption", v), show_status(t("settings_saved"))),
        )

        add_divider()

        # Steamless
        add_section_header("steamless_section")
        settings_frame2 = tk.Frame(scrollFrame, bg=th["bg"])
        settings_frame2.pack(padx=(14, 10), pady=(0, 2), fill="x")
        bg_frames.append(settings_frame2)
        global Steamless_var
        Steamless_var = tk.StringVar(value=config["Preferences"]["Steamless"])
        make_radio_group(
            settings_frame2,
            Steamless_var,
            [("steamless_opt_0", "0"), ("steamless_opt_1", "1")],
            lambda v: (UpdateConfigKey("Preferences", "Steamless", v), show_status(t("settings_saved"))),
        )

        add_divider()

        # FileNames
        add_section_header("filenames_section")
        fileNamesFrame = tk.Frame(scrollFrame, bg=th["bg"])
        fileNamesFrame.pack(padx=(14, 10), pady=(0, 4), fill="x")
        bg_frames.append(fileNamesFrame)

        global SteamApi_var, SteamApi64_var, GameEXE_var, BakSuffix_var
        SteamApi_var = tk.StringVar(value=config["FileNames"]["SteamAPI"])
        SteamApi64_var = tk.StringVar(value=config["FileNames"]["SteamAPI64"])
        GameEXE_var = tk.StringVar(value=config["FileNames"]["GameEXE"])
        BakSuffix_var = tk.StringVar(value=config["FileNames"]["BakSuffix"])

        fn_rows = [
            ("fn_steam_api", "SteamAPI", SteamApi_var),
            ("fn_steam_api64", "SteamAPI64", SteamApi64_var),
            ("fn_game_exe", "GameEXE", GameEXE_var),
            ("fn_bak_suffix", "BakSuffix", BakSuffix_var),
        ]

        def _save_fn(cfg_key, var):
            ok = UpdateFileName(cfg_key, var)
            show_status(t("settings_saved") if ok else t("settings_invalid"), is_error=not ok)

        for r_idx, (i18n_key, cfg_key, var) in enumerate(fn_rows):
            lbl = tk.Label(fileNamesFrame, text=t(i18n_key), width=23, anchor="w", bg=th["bg"], fg=th["fg"], font=DEFAULT_FONT)
            lbl.grid(row=r_idx, column=0, sticky="w", pady=4)
            field_labels.append(lbl)
            relang_cbs.append(lambda l=lbl, k=i18n_key: l.configure(text=t(k)))

            ent = RoundedEntry(fileNamesFrame, width_px=210, height_px=30, font=FONT_APP_ENTRY, textvariable=var)
            ent.apply_theme(th)
            ent.grid(row=r_idx, column=1, padx=8, pady=4)
            ent.bind("<Return>", lambda e, k=cfg_key, v=var: _save_fn(k, v))
            ent.bind("<FocusOut>", lambda e, k=cfg_key, v=var: UpdateFileName(k, v), add="+")

            btn = RoundedButton(fileNamesFrame, text=t("save"), padx=10, pady=4, command=lambda k=cfg_key, v=var: _save_fn(k, v))
            btn.apply_theme(th)
            btn.grid(row=r_idx, column=2, pady=4)
            save_btns.append(btn)

        add_divider()

        # Advanced
        add_section_header("advanced_section")
        advTextFrame = tk.Frame(scrollFrame, bg=th["bg"])
        advTextFrame.pack(padx=(14, 10), pady=(0, 4), fill="x")
        bg_frames.append(advTextFrame)

        global RetryDelay_var, RetryMax_var, BypassGameVerification_var
        RetryDelay_var = tk.StringVar(value=config["Advanced"]["RetryDelay"])
        RetryMax_var = tk.StringVar(value=config["Advanced"]["RetryMax"])

        def _save_adv(cfg_key, var):
            ok = UpdateAdvanced(cfg_key, var)
            show_status(t("settings_saved") if ok else t("settings_invalid"), is_error=not ok)

        for r_idx, (i18n_key, cfg_key, var) in enumerate([
            ("adv_retry_delay", "RetryDelay", RetryDelay_var),
            ("adv_retry_max", "RetryMax", RetryMax_var),
        ]):
            lbl = tk.Label(advTextFrame, text=t(i18n_key), width=23, anchor="w", bg=th["bg"], fg=th["fg"], font=DEFAULT_FONT)
            lbl.grid(row=r_idx, column=0, sticky="w", pady=4)
            field_labels.append(lbl)
            relang_cbs.append(lambda l=lbl, k=i18n_key: l.configure(text=t(k)))

            ent = RoundedEntry(advTextFrame, width_px=210, height_px=30, font=FONT_APP_ENTRY, textvariable=var)
            ent.apply_theme(th)
            ent.grid(row=r_idx, column=1, padx=8, pady=4)
            ent.bind("<Return>", lambda e, k=cfg_key, v=var: _save_adv(k, v))
            ent.bind("<FocusOut>", lambda e, k=cfg_key, v=var: UpdateAdvanced(k, v), add="+")

            btn = RoundedButton(advTextFrame, text=t("save"), padx=10, pady=4, command=lambda k=cfg_key, v=var: _save_adv(k, v))
            btn.apply_theme(th)
            btn.grid(row=r_idx, column=2, pady=4)
            save_btns.append(btn)

        # Custom anti-aliased checkbox for BypassGameVerification
        BypassGameVerification_var = tk.StringVar(value=config["Advanced"]["BypassGameVerification"])
        chk_row = tk.Frame(scrollFrame, bg=th["bg"], cursor="hand2", padx=6, pady=4)
        chk_row.pack(padx=(14, 10), pady=(4, 10), fill="x")
        bg_frames.append(chk_row)
        chk_ico = tk.Label(chk_row, bg=th["bg"], bd=0, cursor="hand2")
        chk_ico.pack(side=tk.LEFT, padx=(0, 8), pady=(1, 0), anchor="n")
        chk_txt = tk.Label(
            chk_row,
            text=t("bypass_verify"),
            font=DEFAULT_FONT,
            bg=th["bg"],
            fg=th["fg"],
            wraplength=500,
            justify="left",
            anchor="w",
            cursor="hand2",
        )
        chk_txt.pack(side=tk.LEFT, fill="x", expand=True)
        relang_cbs.append(lambda: chk_txt.configure(text=t("bypass_verify")))

        def _redraw_chk(hovered=False):
            if not chk_row.winfo_exists():
                return
            cur_th = THEMES[current_theme_name()]
            checked = (BypassGameVerification_var.get() == "1")
            row_bg = cur_th["surface"] if hovered else cur_th["bg"]
            img = make_checkbox_icon(16, checked, cur_th["accent"], cur_th["muted"], cur_th["accent_fg"], row_bg)
            chk_ico._photo = img
            chk_ico.configure(image=img, bg=row_bg)
            chk_txt.configure(bg=row_bg, fg=cur_th["fg"] if (checked or hovered) else cur_th["muted"])
            chk_row.configure(bg=row_bg)

        def _toggle_chk(e=None):
            BypassGameVerification_var.set("0" if BypassGameVerification_var.get() == "1" else "1")
            _save_adv("BypassGameVerification", BypassGameVerification_var)
            _redraw_chk()

        for w in (chk_row, chk_ico, chk_txt):
            w.bind("<Button-1>", _toggle_chk)
            w.bind("<Enter>", lambda e: _redraw_chk(hovered=True))
            w.bind("<Leave>", lambda e: _redraw_chk(hovered=False))

        _redraw_chk()
        retheme_cbs.append(_redraw_chk)

        def _on_settings_close():
            global _settings_win
            for _, cfg_key, var in fn_rows:
                UpdateFileName(cfg_key, var)
            UpdateAdvanced("RetryDelay", RetryDelay_var)
            UpdateAdvanced("RetryMax", RetryMax_var)
            _settings_win = None
            if top.winfo_exists():
                top.destroy()

        def _on_settings_reset():
            ResetSettingsButton()
            refresh_settings_theme()
            refresh_settings_language()
            show_status(t("settings_reset_ok"))

        btnBar = tk.Frame(top, bg=th["bg"])
        btnBar.pack(pady=(4, 12))
        bg_frames.append(btnBar)
        rb_reset = RoundedButton(btnBar, text=t("reset_default"), command=_on_settings_reset, padx=12, pady=5)
        rb_close = RoundedButton(btnBar, text=t("close"), accent=True, command=_on_settings_close, padx=14, pady=5)
        for col, b in enumerate((rb_reset, rb_close)):
            b.apply_theme(th)
            b.grid(row=0, column=col, padx=6)

        top.protocol("WM_DELETE_WINDOW", _on_settings_close)
        top.bind("<Escape>", lambda e: _on_settings_close())

        scrollFrame.update_idletasks()
        scrollCanvas.itemconfigure(win_id, width=CANVAS_W)
        _sync_scrollregion()
        scrollCanvas.yview_moveto(0)
        center_toplevel(top, root)
        top.grab_set()
        top.focus_force()

    def UpdateFileName(key, strVar) -> bool:
        value = re.sub(r'[\\/:*?"<>|]+', "", strVar.get().strip())
        if not value:
            strVar.set(config["FileNames"][key])
            return False
        low = value.lower()
        if (key == "SteamAPI" and low == "steam_api.dll") or (key == "SteamAPI64" and low == "steam_api64.dll"):
            strVar.set(config["FileNames"][key])
            return False
        strVar.set(value)
        if config["FileNames"].get(key) != value:
            UpdateConfigKey("FileNames", key, value)
        return True

    def UpdateAdvanced(key, strVar) -> bool:
        value = strVar.get().strip()
        try:
            num = int(value)
            if key == "RetryDelay" and not (0 <= num <= 60):
                raise ValueError("RetryDelay out of range")
            if key == "RetryMax" and not (1 <= num <= 20):
                raise ValueError("RetryMax out of range")
            if key == "BypassGameVerification" and num not in (0, 1):
                raise ValueError("BypassGameVerification must be 0 or 1")
        except Exception:
            strVar.set(config["Advanced"][key])
            return False
        else:
            s_num = str(num)
            strVar.set(s_num)
            if config["Advanced"].get(key) != s_num:
                UpdateConfigKey("Advanced", key, s_num)
            return True

    def ResetSettingsButton():
        ResetConfig(1)
        Theme_var.set(current_theme_name())
        Lang_var.set(current_lang())
        CrackOption_var.set(config["Preferences"]["CrackOption"])
        Steamless_var.set(config["Preferences"]["Steamless"])
        SteamApi_var.set(config["FileNames"]["SteamAPI"])
        SteamApi64_var.set(config["FileNames"]["SteamAPI64"])
        GameEXE_var.set(config["FileNames"]["GameEXE"])
        BakSuffix_var.set(config["FileNames"]["BakSuffix"])
        RetryDelay_var.set(config["Advanced"]["RetryDelay"])
        RetryMax_var.set(config["Advanced"]["RetryMax"])
        BypassGameVerification_var.set(config["Advanced"]["BypassGameVerification"])
        apply_theme(current_theme_name())
        apply_language()

    # ----- Crack List -----

    crackList = { # A list of all selectable cracks
        "gameAli213": ["ALI213 (Game)", "The ALI213 crack is simple and can crack a full game. It will unlock all DLCs and will also prevent the game from connecting to the internet.\nThe game folder can then freely be shared with others as the crack is contained inside the game folder.\nIf it doesn't work, consider using Goldberg instead."],
        "gameGoldberg": ["Goldberg (Game)", "The Goldberg (experimental) crack is similar to ALI213's one.\nIt is open-source, which is better, but might not work with older games, due to SAC's current partial support.\nThis crack will however work better for recent games, where ALI213 could fail.\nInternet connection is blocked, but LAN is enabled."],
        "dlcCreamApi": ["CreamAPI (DLC)", "The CreamAPI crack will unlock all DLCs but will not crack the main game. It is meant to be used with bought copies of a game, with your real Steam account.\nOnly use this is you have purchased the game on Steam and want to unlock its DLCs.\nWill not work for most online games, but might exceptionally work with some like Beat Saber."],
        "dlcSmokeApi": ["SmokeAPI (DLC)", "Open-source Steam DLC unlocker (v4.1.3) for legit Steam games.\nUnlocks all DLCs automatically via proxy steam_api(64).dll without needing manual DLC lists in config."]
    }

    crackListSteamless = { # Whether to use Steamless with a specific crack. True = use Steamless
        "gameAli213": True,
        "gameGoldberg": True,
        "dlcCreamApi": False,
        "dlcSmokeApi": False
    }

    _CRACK_I18N_MAP = {
        "gameAli213": ("crack_ali213_title", "crack_ali213_desc"),
        "gameGoldberg": ("crack_goldberg_title", "crack_goldberg_desc"),
        "dlcCreamApi": ("crack_creamapi_title", "crack_creamapi_desc"),
        "dlcSmokeApi": ("crack_smokeapi_title", "crack_smokeapi_desc"),
    }

    def get_crack_text(k: str) -> tuple:
        if k in _CRACK_I18N_MAP:
            tk_title, tk_desc = _CRACK_I18N_MAP[k]
            return t(tk_title), t(tk_desc)
        v = crackList.get(k, [k, ""])
        return v[0], (v[1] if len(v) > 1 else "")

    _crack_win = None
    _steam_lib_win = None
    _updater_win = None
    _shortcut_win = None

    def _apply_win_icon(win):
        # High-DPI multi-resolution icon is already propagated via root.iconphoto(True, ...)
        if _APP_ICONS:
            return
        if os.path.isfile(_ico_path):
            try:
                win.iconbitmap(_ico_path)
            except Exception:
                pass

    def DisplayCrackList():
        global _crack_win
        if _crack_win is not None:
            try:
                if _crack_win.winfo_exists():
                    _crack_win.lift()
                    _crack_win.focus_force()
                    return
            except Exception:
                pass
            _crack_win = None

        th = THEMES[current_theme_name()]
        top = tk.Toplevel(root)
        _crack_win = top
        top.withdraw()
        top.transient(root)
        top.configure(bg=th["bg"])
        top.title(t("crack_list_title", version=VERSION))
        top.resizable(False, False)
        _apply_win_icon(top)

        ttk.Label(top, text=t("selected_crack").rstrip(":"), font=FONT2, style="Title.TLabel").pack(pady=(12, 8), anchor="center")

        cardsFrame = tk.Frame(top, bg=th["bg"])
        cardsFrame.pack(padx=16, pady=(0, 8), fill=tk.BOTH)

        global SelectedCrack_var
        SelectedCrack_var = tk.StringVar(value=config["Crack"]["SelectedCrack"])
        card_canvases = {}
        card_w, card_h = 580, 96

        def draw_card(cv, k_id, title_txt, desc_txt, hovered=False):
            is_sel = (SelectedCrack_var.get() == k_id)
            fill = th["surface"] if is_sel else (th["surface_hover"] if hovered else th["log_bg"])
            outline = th["accent"] if is_sel else th["border"]
            title_fg = th["accent"] if is_sel else th["fg"]
            desc_fg = th["fg"] if is_sel else th["muted"]

            cv.delete("all")
            cv._photo = make_rounded_rect_image(card_w, card_h, 11, fill, th["bg"], outline=outline, outline_width=1)
            cv.create_image(0, 0, image=cv._photo, anchor="nw")
            cv._radio_photo = make_radio_icon(16, is_sel, th["accent"], th["muted"], fill)
            cv.create_image(16, 20, image=cv._radio_photo, anchor="w")
            cv.create_text(40, 20, text=title_txt, fill=title_fg, font=FONT3, anchor="w")
            cv.create_text(40, 38, text=desc_txt, fill=desc_fg, font=FONT4, anchor="nw", width=card_w - 56)

        def refresh_cards():
            for k_id, (cv, title_txt, desc_txt) in card_canvases.items():
                draw_card(cv, k_id, title_txt, desc_txt, hovered=False)

        def _close_crack():
            global _crack_win
            _crack_win = None
            if top.winfo_exists():
                top.destroy()

        def select_card(k_id):
            SelectedCrack_var.set(k_id)
            UpdateSelectedCrack()
            refresh_cards()

        for k in crackList:
            title_txt, desc_txt = get_crack_text(k)
            cv = tk.Canvas(cardsFrame, width=card_w, height=card_h, bg=th["bg"], highlightthickness=0, bd=0, takefocus=0, cursor="hand2")
            cv.pack(pady=4)
            cv.bind("<Button-1>", lambda e, key=k: select_card(key))
            cv.bind("<Double-Button-1>", lambda e, key=k: (select_card(key), _close_crack()))
            cv.bind("<Enter>", lambda e, c=cv, key=k, tt=title_txt, dt=desc_txt: draw_card(c, key, tt, dt, hovered=True))
            cv.bind("<Leave>", lambda e, c=cv, key=k, tt=title_txt, dt=desc_txt: draw_card(c, key, tt, dt, hovered=False))
            card_canvases[k] = (cv, title_txt, desc_txt)

        refresh_cards()

        btnRow = tk.Frame(top, bg=th["bg"])
        btnRow.pack(pady=(4, 12))
        b_rst = RoundedButton(btnRow, text=t("reset_default"), command=lambda: (ResetCrackListButton(), refresh_cards()), padx=12, pady=5)
        b_cls = RoundedButton(btnRow, text=t("close"), accent=True, command=_close_crack, padx=14, pady=5)
        for col, b in enumerate((b_rst, b_cls)):
            b.apply_theme(th)
            b.grid(row=0, column=col, padx=5)

        top.protocol("WM_DELETE_WINDOW", _close_crack)
        top.bind("<Escape>", lambda e: _close_crack())
        center_toplevel(top, root)
        top.grab_set()
        top.focus_force()

    def UpdateSelectedCrack():
        value = SelectedCrack_var.get()
        UpdateConfigKey("Crack", "SelectedCrack", value)
        UpdateSelectedCrackDisplay()

    def UpdateSelectedCrackDisplay():
        selected = config["Crack"].get("SelectedCrack", "gameAli213")
        if selected not in crackList:
            selected = "gameAli213"
            UpdateConfigKey("Crack", "SelectedCrack", selected)
        title_txt, _ = get_crack_text(selected)
        selectCrackButton.config(text=title_txt)

    def ResetCrackListButton():
        ResetConfig(2)

        # Update the radio buttons values
        SelectedCrack_var.set(config["Crack"]["SelectedCrack"])

        # Update the root button's text
        UpdateSelectedCrackDisplay()

    # ---------------------------------------

    def UpdateConfig():
        with open(CONFIG_PATH, "w", encoding="utf-8") as configFile:
            config.write(configFile)

    def UpdateConfigKey(section: str, key: str, value: str):
        config[section][key] = value
        UpdateConfig()

    def ResetConfig(resetLevel = 0, customConfig=None):
        """resetLevel values:
        0 = Everything
        1 = Main settings only (Preferences, FileNames, Advanced)
        2 = Crack selection settings only (Crack)
        """
        if customConfig:
            currentConfig = customConfig
        else:
            currentConfig = config

        if resetLevel == 0 or resetLevel == 1:
            currentConfig["Preferences"] = {}
            currentConfig["Preferences"]["UpdateOption"] = "0"
            currentConfig["Preferences"]["CrackOption"] = "0"
            currentConfig["Preferences"]["Steamless"] = "1"
            currentConfig["Preferences"]["last_selected_folder"] = ""
            currentConfig["Preferences"]["Theme"] = "dark"
            currentConfig["Preferences"]["Language"] = "it"

            currentConfig["FileNames"] = {}
            currentConfig["FileNames"]["GameEXE"] = ".bak"
            currentConfig["FileNames"]["BakSuffix"] = ".bak"
            currentConfig["FileNames"]["SteamAPI"] = "steam_api.dll.bak"
            currentConfig["FileNames"]["SteamAPI64"] = "steam_api64.dll.bak"

            currentConfig["Advanced"] = {}
            currentConfig["Advanced"]["RetryDelay"] = str(RETRY_DELAY)
            currentConfig["Advanced"]["RetryMax"] = str(RETRY_MAX)
            currentConfig["Advanced"]["BypassGameVerification"] = "0"
        if resetLevel == 0 or resetLevel == 2:
            currentConfig["Crack"] = {}
            currentConfig["Crack"]["SelectedCrack"] = "gameAli213"

        if not customConfig:
            UpdateConfig()

    def FillConfig(currentConfig, configDefault):
        changed = False
        for k, v in configDefault.items():
            if k not in currentConfig:
                currentConfig[k] = v
                print("Updated", k, "->", v)
                changed = True
            if type(v) == configparser.SectionProxy:
                if FillConfig(currentConfig[k], v):
                    changed = True

        return changed

    def ReloadConfig():
        global config
        config = configparser.ConfigParser()

        try:
            read_files = config.read(CONFIG_PATH, encoding="utf-8")
        except (configparser.Error, OSError, UnicodeDecodeError):
            read_files = []

        if not read_files:
            # Config doesn't exist or is corrupted, recreate it
            ResetConfig()
        else:
            # Create a config with default values
            configDefault = configparser.ConfigParser()
            ResetConfig(0, configDefault)

            # Check if the config is complete. If not, complete it.
            changed = FillConfig(config, configDefault)
            if changed:
                print("[SAC] config.ini has been updated, missing entries have been created")
                UpdateConfig()

    ReloadConfig()

    # ---------------------------------------

    # ----- CLI / Headless Mode -----
    def run_cli_if_requested():
        global HEADLESS_MODE, folder_path, appID
        if len(sys.argv) <= 1:
            return
        if sys.stdout is None or sys.stderr is None:
            _devnull = open(os.devnull, "w", encoding="utf-8")
            if sys.stdout is None:
                sys.stdout = _devnull
            if sys.stderr is None:
                sys.stderr = _devnull
        parser = argparse.ArgumentParser(description=f"SteamAutoCracker v{VERSION}")
        parser.add_argument("--dir", dest="game_dir", help="Target game directory")
        parser.add_argument("--appid", type=int, default=0, help="Steam AppID (optional if --restore)")
        parser.add_argument("--crack", choices=list(crackList.keys()), help="Crack/emulator profile")
        parser.add_argument("--restore", action="store_true", help="Restore backups in --dir")
        parser.add_argument("--no-steamless", action="store_true", help="Disable Steamless for this run")
        args, unknown = parser.parse_known_args()
        if not args.game_dir and not args.restore:
            return
        HEADLESS_MODE = True
        if not args.game_dir or not os.path.isdir(args.game_dir):
            print("[!] Invalid --dir path")
            sys.exit(2)
        folder_path = os.path.normpath(args.game_dir).replace("\\", "/").rstrip("/")
        if args.restore:
            RestoreGame()
            sys.exit(0)
        if args.crack:
            config["Crack"]["SelectedCrack"] = args.crack
        if args.no_steamless:
            config["Preferences"]["Steamless"] = "0"
        if args.appid:
            appID = args.appid
        else:
            appID = FindInAppList(os.path.basename(folder_path))
        if appID == 0 or not RetrieveGame():
            print("[!] Failed to resolve game/AppID")
            sys.exit(1)
        CrackGame()
        sys.exit(0)

    run_cli_if_requested()

    # Let's now create the main window
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SteamAutoCracker.GUI.3")
    except Exception:
        pass
    root = TkinterDnD.Tk()
    root.resizable(False, False)
    root.title(t("app_title", version=VERSION))
    _ico_path = os.path.join(RES_DIR, "appIcon.ico")
    _APP_ICONS = []
    if os.path.isfile(_ico_path):
        try:
            with Image.open(_ico_path) as _ico_im:
                _base_rgba = _ico_im.convert("RGBA")
                for _sz in (256, 128, 64, 48, 32, 24, 16):
                    _frame = _base_rgba.resize((_sz, _sz), Image.Resampling.LANCZOS)
                    _APP_ICONS.append(ImageTk.PhotoImage(_frame))
            if _APP_ICONS:
                root.iconphoto(True, *_APP_ICONS)
        except Exception:
            try:
                root.iconbitmap(_ico_path)
            except Exception:
                pass
    root.drop_target_register(DND_FILES)
    root.dnd_bind("<<Drop>>", lambda event: handle_folder_selection(event=event))

    DEFAULT_FONT = font.nametofont('TkTextFont')
    FONT2 = DEFAULT_FONT.copy()
    FONT2.config(size=14, weight="bold")
    FONT3 = DEFAULT_FONT.copy()
    FONT3.config(size=10, weight="bold")
    FONT4 = DEFAULT_FONT.copy()
    FONT4.config(size=8)
    FONT_APP_ENTRY = DEFAULT_FONT.copy()
    FONT_APP_ENTRY.config(size=10)

    style = ttk.Style()

    def apply_theme(theme_name: str = None):
        name = theme_name if theme_name in THEMES else current_theme_name()
        th = THEMES[name]
        try:
            style.theme_use(th["ttk_theme"])
        except Exception:
            style.theme_use("clam")
        root.configure(bg=th["bg"])
        style.configure("TFrame", background=th["bg"], padding=0)
        style.configure("TLabel", background=th["bg"], foreground=th["fg"], padding=3)
        style.configure("Muted.TLabel", background=th["bg"], foreground=th["muted"], padding=2)
        style.configure("Title.TLabel", background=th["bg"], foreground=th["accent"], padding=0)
        style.configure("TRadiobutton", background=th["bg"], foreground=th["fg"], padding=4)
        style.map("TRadiobutton", background=[("active", th["bg"])], foreground=[("active", th["accent"])])
        style.configure("TCheckbutton", background=th["bg"], foreground=th["fg"], padding=4)
        style.map("TCheckbutton", background=[("active", th["bg"])])
        style.configure("TButton", background=th["surface"], foreground=th["fg"], borderwidth=0, padding=(10, 5))
        style.map("TButton", background=[("active", th["surface_hover"]), ("disabled", th["disabled_bg"])], foreground=[("disabled", th["disabled_fg"])])
        style.configure("Accent.TButton", background=th["accent"], foreground=th["accent_fg"], font=(DEFAULT_FONT.cget("family"), 10, "bold"), padding=(16, 7))
        style.map("Accent.TButton", background=[("active", th["accent_hover"]), ("disabled", th["disabled_bg"])], foreground=[("disabled", th["disabled_fg"])])
        style.configure("TSeparator", background=th["border"])
        style.configure(
            "Vertical.TScrollbar",
            gripcount=0,
            background=th["surface"],
            darkcolor=th["surface"],
            lightcolor=th["surface"],
            troughcolor=th["log_bg"],
            bordercolor=th["log_bg"],
            arrowcolor=th["muted"],
            arrowsize=10,
            width=10,
        )
        style.map("Vertical.TScrollbar", background=[("active", th["surface_hover"])])

        selectedFolderLabel.configure(bg=th["bg"], fg=th["accent"] if folder_path else th["muted"])
        logs_text.configure(bg=th["log_bg"], fg=th["fg"], insertbackground=th["accent"])
        for btn in list(RoundedButton._instances):
            btn.apply_theme(th)
        for ent in list(RoundedEntry._instances):
            ent.apply_theme(th)
        for pnl in list(RoundedPanel._instances):
            pnl.apply_theme(th)
        for sb_w in list(ModernScrollbar._instances):
            sb_w.apply_theme(th)
        themeToggleBtn.config(text=t("theme_dark") if name == "dark" else t("theme_light"))

    def set_theme(theme_name: str):
        UpdateConfigKey("Preferences", "Theme", theme_name)
        apply_theme(theme_name)

    def toggle_theme():
        new_th = "light" if current_theme_name() == "dark" else "dark"
        set_theme(new_th)

    def apply_language():
        root.title(t("app_title", version=VERSION))
        titleLabel.config(text=t("app_title", version=VERSION))
        settingsBtn.config(text=t("settings"))
        updateApisBtn.config(text=t("update_apis"))
        themeToggleBtn.config(text=t("theme_dark") if current_theme_name() == "dark" else t("theme_light"))
        langToggleBtn.config(text=t("lang_btn"))
        step1Label.config(text=t("step1_label"))
        selectFolderButton.config(text=t("select_folder"))
        update_steam_lib_button_text()
        restoreGameButton.config(text=t("restore_backups"))
        shortcutButton.config(text=t("shortcut_btn"))
        selectedFolderLabel.config(text=t("selected_folder", path=folder_path) if folder_path else t("no_folder"))
        step2Label.config(text=t("step2_label"))
        searchGameButton.config(text=t("search"))
        step3Label.config(text=t("step3_label"))
        selectedCrackLabel.config(text=t("selected_crack"))
        UpdateSelectedCrackDisplay()
        crackGameButton.config(text=t("crack_game"))
        copyLogsBtn.config(text=t("copy_logs"))
        clearLogsBtn.config(text=t("clear_logs"))

    def set_language(lang_code: str):
        UpdateConfigKey("Preferences", "Language", lang_code)
        apply_language()

    def toggle_language():
        new_lang = "en" if current_lang() == "it" else "it"
        set_language(new_lang)

    def update_steam_lib_button_text():
        cnt = len(steam_library_games)
        steamLibButton.config(text=t("steam_library", count=cnt) if cnt else t("steam_library_empty"))

    def refresh_steam_library(on_done=None):
        def _worker():
            games = discover_steam_games()
            def _apply():
                global steam_library_games
                steam_library_games = games
                update_steam_lib_button_text()
                if on_done:
                    on_done()
            ui_call(_apply)
        threading.Thread(target=_worker, daemon=True).start()

    def OpenSteamLibraryPicker():
        global _steam_lib_win
        if _IS_BUSY:
            return
        if _steam_lib_win is not None:
            try:
                if _steam_lib_win.winfo_exists():
                    _steam_lib_win.lift()
                    _steam_lib_win.focus_force()
                    return
            except Exception:
                pass
            _steam_lib_win = None

        th = THEMES[current_theme_name()]
        top = tk.Toplevel(root)
        _steam_lib_win = top
        top.withdraw()
        top.transient(root)
        top.configure(bg=th["bg"])
        top.title(t("steam_library_title"))
        top.resizable(False, False)
        _apply_win_icon(top)

        title_lbl = tk.Label(top, text=t("steam_library_title"), font=FONT2, bg=th["bg"], fg=th["accent"])
        title_lbl.pack(pady=(12, 6))

        filterFrame = tk.Frame(top, bg=th["bg"])
        filterFrame.pack(padx=16, pady=(0, 8), fill=tk.X)
        tk.Label(filterFrame, text=t("steam_library_search"), font=DEFAULT_FONT, bg=th["bg"], fg=th["fg"]).pack(side=tk.LEFT, padx=(0, 8))
        filterVar = tk.StringVar()
        filterEntry = RoundedEntry(filterFrame, width_px=380, height_px=32, font=FONT_APP_ENTRY, textvariable=filterVar)
        filterEntry.apply_theme(th)
        filterEntry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        listPanel = RoundedPanel(top, width_px=540, height_px=265, radius=11, pad=7, fill_key="log_bg")
        listPanel.apply_theme(th)
        listPanel.pack(padx=16, pady=(0, 6))
        sb = ModernScrollbar(listPanel.body, width=10, trough_key="log_bg")
        sb.apply_theme(th)
        sb.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))

        ROW_W = 508
        ROW_H = 34
        ROW_GAP = 4
        listCanvas = tk.Canvas(
            listPanel.body,
            bg=th["log_bg"],
            highlightthickness=0,
            bd=0,
            takefocus=0,
            yscrollcommand=sb.set,
        )
        listCanvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.config(command=listCanvas.yview)

        infoLbl = tk.Label(top, text="", font=FONT4, bg=th["bg"], fg=th["muted"], anchor="w", wraplength=540, justify="left")
        infoLbl.pack(padx=18, pady=(0, 6), fill=tk.X)

        filtered_games = []
        sel_idx = [0]
        hover_idx = [-1]
        row_photos = []

        def _close_lib():
            global _steam_lib_win
            _steam_lib_win = None
            if top.winfo_exists():
                top.destroy()

        def _update_info():
            if not top.winfo_exists():
                return
            if not filtered_games or not (0 <= sel_idx[0] < len(filtered_games)):
                infoLbl.configure(text="")
                return
            g = filtered_games[sel_idx[0]]
            infoLbl.configure(text=t("steam_library_path", path=g["path"]))

        def _render_rows():
            if not listCanvas.winfo_exists():
                return
            listCanvas.delete("all")
            row_photos.clear()
            if not filtered_games:
                listCanvas.create_text(14, 20, text=t("steam_library_none"), fill=th["muted"], font=FONT_APP_ENTRY, anchor="w")
                listCanvas.config(scrollregion=(0, 0, ROW_W, 40))
                sb.set(0.0, 1.0)
                return

            y = 2
            for idx, g in enumerate(filtered_games):
                is_sel = (idx == sel_idx[0])
                is_hov = (idx == hover_idx[0])
                if is_sel:
                    fill = th["surface"]
                    outline = th["accent"]
                    ow = 1
                    name_fg = th["accent"]
                    id_fg = th["fg"]
                elif is_hov:
                    fill = th["surface_hover"]
                    outline = None
                    ow = 0
                    name_fg = th["fg"]
                    id_fg = th["muted"]
                else:
                    fill = th["log_bg"]
                    outline = None
                    ow = 0
                    name_fg = th["fg"]
                    id_fg = th["muted"]

                if is_sel or is_hov:
                    img = make_rounded_rect_image(ROW_W, ROW_H, 8, fill, th["log_bg"], outline=outline, outline_width=ow)
                    row_photos.append(img)
                    listCanvas.create_image(2, y, image=img, anchor="nw")
                id_txt = str(g["appid"])
                max_name_w = ROW_W - 36 - FONT4.measure(id_txt)
                disp_name = g["name"]
                if FONT_APP_ENTRY.measure(disp_name) > max_name_w:
                    while len(disp_name) > 1 and FONT_APP_ENTRY.measure(disp_name + "…") > max_name_w:
                        disp_name = disp_name[:-1]
                    disp_name = disp_name.rstrip() + "…"
                listCanvas.create_text(14, y + ROW_H // 2, text=disp_name, fill=name_fg, font=FONT_APP_ENTRY, anchor="w")
                listCanvas.create_text(ROW_W - 10, y + ROW_H // 2, text=id_txt, fill=id_fg, font=FONT4, anchor="e")
                y += ROW_H + ROW_GAP

            total_h = max(y, 1)
            listCanvas.config(scrollregion=(0, 0, ROW_W + 4, total_h))

        def _ensure_visible(idx: int):
            if not filtered_games or not listCanvas.winfo_exists():
                return
            step = ROW_H + ROW_GAP
            total_h = max(1, len(filtered_games) * step + 2)
            view_h = max(1, listCanvas.winfo_height())
            if total_h <= view_h:
                listCanvas.yview_moveto(0.0)
                return
            y0 = 2 + idx * step
            y1 = y0 + ROW_H
            top_v, bot_v = listCanvas.yview()
            cur_top = top_v * total_h
            cur_bot = bot_v * total_h
            if y0 < cur_top:
                listCanvas.yview_moveto(y0 / total_h)
            elif y1 > cur_bot:
                listCanvas.yview_moveto(max(0.0, (y1 - view_h) / total_h))

        def _row_at_y(event_y: int) -> int:
            cy = listCanvas.canvasy(event_y)
            rel_y = cy - 2
            if rel_y < 0:
                return -1
            step = ROW_H + ROW_GAP
            idx = int(rel_y // step)
            if (rel_y % step) >= ROW_H:
                return -1
            return idx if 0 <= idx < len(filtered_games) else -1

        def _on_canvas_click(event):
            idx = _row_at_y(event.y)
            if idx != -1:
                sel_idx[0] = idx
                _render_rows()
                _update_info()

        def _on_canvas_dblclick(event):
            idx = _row_at_y(event.y)
            if idx != -1:
                sel_idx[0] = idx
                pick_selected()

        def _on_canvas_motion(event):
            idx = _row_at_y(event.y)
            if idx != hover_idx[0]:
                hover_idx[0] = idx
                listCanvas.configure(cursor="hand2" if idx != -1 else "")
                _render_rows()

        def _on_canvas_leave(_):
            if hover_idx[0] != -1:
                hover_idx[0] = -1
                listCanvas.configure(cursor="")
                _render_rows()

        def populate(*args):
            if not top.winfo_exists():
                return
            q = filterVar.get().strip().lower()
            filtered_games.clear()
            for g in steam_library_games:
                if q and (q not in g["name"].lower() and q not in str(g["appid"])):
                    continue
                filtered_games.append(g)
            sel_idx[0] = 0 if filtered_games else -1
            hover_idx[0] = -1
            _render_rows()
            _update_info()
            listCanvas.yview_moveto(0.0)

        def _move_sel(delta: int):
            if not filtered_games:
                return "break"
            cur = sel_idx[0] if sel_idx[0] >= 0 else 0
            nxt = max(0, min(len(filtered_games) - 1, cur + delta))
            sel_idx[0] = nxt
            _render_rows()
            _ensure_visible(nxt)
            _update_info()
            return "break"

        def _on_wheel(event):
            if not listCanvas.winfo_exists():
                return
            bbox = listCanvas.bbox("all")
            if not bbox or (bbox[3] - bbox[1]) <= listCanvas.winfo_height():
                return
            step = -1 if event.delta > 0 else 1
            listCanvas.yview_scroll(step * 2, "units")

        def pick_selected(event=None):
            global folder_path, gameSearchDone, appID
            if _IS_BUSY or not filtered_games:
                return
            idx = sel_idx[0] if 0 <= sel_idx[0] < len(filtered_games) else 0
            g = filtered_games[idx]
            folder_path = g["path"]
            gameSearchDone = False
            appID = 0
            gameFoundStatus.config(text="")
            crackGameButton.config(state=tk.DISABLED)
            restoreGameButton.config(state=tk.NORMAL)
            shortcutButton.config(state=tk.NORMAL)
            update_logs(f"\n[Steam] {g['name']} ({g['appid']}) -> {folder_path}")
            selectedFolderLabel.config(text=t("selected_folder", path=folder_path), fg=THEMES[current_theme_name()]["accent"])
            gameNameEntry.delete(0, tk.END)
            gameNameEntry.insert(0, str(g["appid"]))
            _close_lib()
            root.after(40, search_game)

        def do_refresh():
            if top.winfo_exists():
                b2.config(state=tk.DISABLED)
                infoLbl.configure(text=t("steam_library_scanning"))
            def _after_scan():
                if top.winfo_exists():
                    b2.config(state=tk.NORMAL)
                    populate()
            refresh_steam_library(on_done=_after_scan)

        filterVar.trace_add("write", populate)
        filterEntry.bind("<Return>", pick_selected)
        filterEntry.bind("<Down>", lambda e: _move_sel(1))
        filterEntry.bind("<Up>", lambda e: _move_sel(-1))
        listCanvas.bind("<Button-1>", _on_canvas_click)
        listCanvas.bind("<Double-Button-1>", _on_canvas_dblclick)
        listCanvas.bind("<Motion>", _on_canvas_motion)
        listCanvas.bind("<Leave>", _on_canvas_leave)
        top.bind("<MouseWheel>", _on_wheel)
        top.protocol("WM_DELETE_WINDOW", _close_lib)
        top.bind("<Escape>", lambda e: _close_lib())

        btnFrame = tk.Frame(top, bg=th["bg"])
        btnFrame.pack(pady=(2, 12))
        b1 = RoundedButton(btnFrame, text=t("steam_library_select"), accent=True, command=pick_selected, padx=14, pady=6)
        b2 = RoundedButton(btnFrame, text=t("steam_library_refresh"), command=do_refresh, padx=12, pady=6)
        b3 = RoundedButton(btnFrame, text=t("close"), command=_close_lib, padx=12, pady=6)
        for col, b in enumerate((b1, b2, b3)):
            b.apply_theme(th)
            b.grid(row=0, column=col, padx=5)

        populate()
        if not steam_library_games:
            do_refresh()
        center_toplevel(top, root)
        top.grab_set()
        top.focus_force()
        filterEntry.focus_set()

    def OpenEmuUpdater():
        global _updater_win
        if _updater_win is not None:
            try:
                if _updater_win.winfo_exists():
                    _updater_win.lift()
                    _updater_win.focus_force()
                    return
            except Exception:
                pass
            _updater_win = None

        th = THEMES[current_theme_name()]
        base_dir = APP_DIR
        top = tk.Toplevel(root)
        _updater_win = top
        top.withdraw()
        top.transient(root)
        top.configure(bg=th["bg"])
        top.title(t("update_apis_title"))
        top.resizable(False, False)
        _apply_win_icon(top)

        ttk.Label(top, text=t("update_apis_title"), font=FONT2, style="Title.TLabel").pack(pady=(12, 8))

        gridFrame = tk.Frame(top, bg=th["bg"])
        gridFrame.pack(padx=16, pady=(0, 8))

        ttk.Label(gridFrame, text="Tool", font=FONT3).grid(row=0, column=0, padx=8, pady=4, sticky="w")
        ttk.Label(gridFrame, text=t("installed_col"), font=FONT3).grid(row=0, column=1, padx=8, pady=4, sticky="w")
        ttk.Label(gridFrame, text=t("latest_col"), font=FONT3).grid(row=0, column=2, padx=8, pady=4, sticky="w")

        row_widgets = {}
        for idx, (key, meta) in enumerate(EMU_COMPONENTS.items(), start=1):
            inst = get_installed_version(key, base_dir)
            ttk.Label(gridFrame, text=meta["label"], width=22, anchor="w").grid(row=idx, column=0, padx=8, pady=4, sticky="w")
            lbl_inst = ttk.Label(gridFrame, text=inst, style="Muted.TLabel", width=22, anchor="w")
            lbl_inst.grid(row=idx, column=1, padx=8, pady=4, sticky="w")
            lbl_latest = ttk.Label(gridFrame, text="...", style="Muted.TLabel", width=30, anchor="w")
            lbl_latest.grid(row=idx, column=2, padx=8, pady=4, sticky="w")
            btn_upd = RoundedButton(gridFrame, text=t("update_btn"), padx=10, pady=4, command=lambda k=key: do_update_one(k))
            btn_upd.apply_theme(th)
            btn_upd.grid(row=idx, column=3, padx=8, pady=4)
            row_widgets[key] = (lbl_inst, lbl_latest, btn_upd)

        statusLbl = ttk.Label(top, text="", style="Muted.TLabel", wraplength=520)
        statusLbl.pack(pady=(2, 6), padx=14)

        def _safe_ui(fn, *args, **kwargs):
            def _run():
                try:
                    if top.winfo_exists():
                        fn(*args, **kwargs)
                except Exception:
                    pass
            ui_call(_run)

        def _set_all_btns(state):
            b_all.config(state=state)
            b_chk.config(state=state)
            for k in EMU_COMPONENTS:
                row_widgets[k][2].config(state=state)

        def do_check_all():
            global _UPDATER_BUSY
            if _UPDATER_BUSY:
                return
            _UPDATER_BUSY = True
            _set_all_btns(tk.DISABLED)
            _safe_ui(statusLbl.config, text=t("checking"))
            def _worker():
                global _UPDATER_BUSY
                try:
                    for key in EMU_COMPONENTS:
                        lbl_inst, lbl_latest, _ = row_widgets[key]
                        try:
                            rel = fetch_latest_release(key)
                            tag = rel["tag"]
                            _safe_ui(lbl_latest.config, text=f"{tag} ({rel['published']})")
                        except Exception as exc:
                            _safe_ui(lbl_latest.config, text=f"err: {exc.__class__.__name__}")
                        _safe_ui(lbl_inst.config, text=get_installed_version(key, base_dir))
                    _safe_ui(statusLbl.config, text="")
                finally:
                    _UPDATER_BUSY = False
                    _safe_ui(_set_all_btns, tk.NORMAL)
            threading.Thread(target=_worker, daemon=True).start()

        def do_update_one(key):
            global _UPDATER_BUSY
            if _UPDATER_BUSY:
                return
            _UPDATER_BUSY = True
            _set_all_btns(tk.DISABLED)
            lbl_inst, lbl_latest, _ = row_widgets[key]
            statusLbl.config(text=f"{EMU_COMPONENTS[key]['label']}: {t('updating')}")
            def _worker():
                global _UPDATER_BUSY
                try:
                    new_tag = update_component(key, base_dir, log_fn=update_logs)
                    update_logs(f"[Updater] {EMU_COMPONENTS[key]['label']} -> {new_tag}")
                    _safe_ui(lbl_inst.config, text=get_installed_version(key, base_dir))
                    _safe_ui(statusLbl.config, text=f"{EMU_COMPONENTS[key]['label']}: {t('up_to_date')} ({new_tag})")
                except Exception as exc:
                    update_logs(f"[Updater] {EMU_COMPONENTS[key]['label']} failed: {exc}")
                    _safe_ui(statusLbl.config, text=t("updater_error", err=exc))
                finally:
                    _UPDATER_BUSY = False
                    _safe_ui(_set_all_btns, tk.NORMAL)
            threading.Thread(target=_worker, daemon=True).start()

        def do_update_all():
            global _UPDATER_BUSY
            if _UPDATER_BUSY:
                return
            _UPDATER_BUSY = True
            _set_all_btns(tk.DISABLED)
            statusLbl.config(text=t("updating"))
            def _worker():
                global _UPDATER_BUSY
                msgs = []
                try:
                    for k in EMU_COMPONENTS:
                        try:
                            new_tag = update_component(k, base_dir, log_fn=update_logs)
                            update_logs(f"[Updater] {EMU_COMPONENTS[k]['label']} -> {new_tag}")
                            _safe_ui(row_widgets[k][0].config, text=get_installed_version(k, base_dir))
                            msgs.append(f"{k}: OK ({new_tag})")
                        except Exception as exc:
                            update_logs(f"[Updater] {EMU_COMPONENTS[k]['label']} failed: {exc}")
                            msgs.append(f"{k}: ERR")
                    _safe_ui(statusLbl.config, text=" | ".join(msgs))
                finally:
                    _UPDATER_BUSY = False
                    _safe_ui(_set_all_btns, tk.NORMAL)
            threading.Thread(target=_worker, daemon=True).start()

        def _close_updater():
            global _updater_win
            _updater_win = None
            if top.winfo_exists():
                top.destroy()

        btnRow = tk.Frame(top, bg=th["bg"])
        btnRow.pack(pady=(4, 12))
        b_all = RoundedButton(btnRow, text=t("update_all"), accent=True, command=do_update_all, padx=14, pady=5)
        b_chk = RoundedButton(btnRow, text=t("check_now"), command=do_check_all, padx=12, pady=5)
        b_cls = RoundedButton(btnRow, text=t("close"), command=_close_updater, padx=12, pady=5)
        for col, b in enumerate((b_all, b_chk, b_cls)):
            b.apply_theme(th)
            b.grid(row=0, column=col, padx=5)

        top.protocol("WM_DELETE_WINDOW", _close_updater)
        top.bind("<Escape>", lambda e: _close_updater())
        center_toplevel(top, root)
        top.grab_set()
        top.focus_force()
        do_check_all()

    def OpenShortcutManager():
        global _shortcut_win
        if _IS_BUSY:
            return
        if not folder_path or not os.path.isdir(folder_path):
            update_logs(f"\n{t('select_folder_first')}")
            return
        if _shortcut_win is not None:
            try:
                if _shortcut_win.winfo_exists():
                    _shortcut_win.lift()
                    _shortcut_win.focus_force()
                    return
            except Exception:
                pass
            _shortcut_win = None

        th = THEMES[current_theme_name()]
        top = tk.Toplevel(root)
        _shortcut_win = top
        top.withdraw()
        top.transient(root)
        top.configure(bg=th["bg"])
        top.title(t("shortcut_title"))
        top.resizable(False, False)
        _apply_win_icon(top)

        def _close_sc():
            global _shortcut_win
            _shortcut_win = None
            if top.winfo_exists():
                top.destroy()

        tk.Label(top, text=t("shortcut_title"), font=FONT2, bg=th["bg"], fg=th["accent"]).pack(pady=(12, 4))

        found_urls = find_steam_url_shortcuts(appID)
        info_txt = t("shortcut_found_urls", count=len(found_urls)) if found_urls else t("shortcut_no_urls")
        tk.Label(top, text=info_txt, font=FONT4, bg=th["bg"], fg=th["accent"] if found_urls else th["muted"], wraplength=540).pack(padx=16, pady=(0, 8))

        default_name = (
            found_urls[0]["name"]
            if found_urls
            else sanitize_shortcut_name(gameName if "gameName" in globals() and gameName else os.path.basename(folder_path))
        )
        nameRow = tk.Frame(top, bg=th["bg"])
        nameRow.pack(padx=16, pady=(0, 8), fill=tk.X)
        tk.Label(nameRow, text=t("shortcut_name_lbl"), font=DEFAULT_FONT, bg=th["bg"], fg=th["fg"], width=18, anchor="w").pack(side=tk.LEFT)
        scNameVar = tk.StringVar(value=default_name)
        scNameEntry = RoundedEntry(nameRow, width_px=360, height_px=30, font=FONT_APP_ENTRY, textvariable=scNameVar)
        scNameEntry.apply_theme(th)
        scNameEntry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        exeHeader = tk.Frame(top, bg=th["bg"])
        exeHeader.pack(padx=16, pady=(0, 4), fill=tk.X)
        tk.Label(exeHeader, text=t("shortcut_exe_lbl"), font=FONT3, bg=th["bg"], fg=th["fg"], anchor="w").pack(side=tk.LEFT)

        exes = find_game_executables(folder_path, preferred_exes=_last_unpacked_exes)
        sel_idx = [0 if exes else -1]
        hover_idx = [-1]
        row_photos = []
        ROW_W, ROW_H, ROW_GAP = 508, 32, 4

        exePanel = RoundedPanel(top, width_px=540, height_px=156, radius=11, pad=7, fill_key="log_bg")
        exePanel.apply_theme(th)
        exePanel.pack(padx=16, pady=(0, 8))
        exeSb = ModernScrollbar(exePanel.body, width=10, trough_key="log_bg")
        exeSb.apply_theme(th)
        exeSb.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
        exeCanvas = tk.Canvas(exePanel.body, bg=th["log_bg"], highlightthickness=0, bd=0, takefocus=0, yscrollcommand=exeSb.set)
        exeCanvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        exeSb.config(command=exeCanvas.yview)

        def _render_exes():
            if not exeCanvas.winfo_exists():
                return
            exeCanvas.delete("all")
            row_photos.clear()
            if not exes:
                exeCanvas.create_text(14, 20, text=t("shortcut_no_exe"), fill=th["muted"], font=FONT_APP_ENTRY, anchor="w")
                exeCanvas.config(scrollregion=(0, 0, ROW_W, 40))
                exeSb.set(0.0, 1.0)
                return
            y = 2
            for idx, item in enumerate(exes):
                is_sel = (idx == sel_idx[0])
                is_hov = (idx == hover_idx[0])
                if is_sel:
                    fill, outline, ow, fg_c = th["surface"], th["accent"], 1, th["accent"]
                elif is_hov:
                    fill, outline, ow, fg_c = th["surface_hover"], None, 0, th["fg"]
                else:
                    fill, outline, ow, fg_c = th["log_bg"], None, 0, th["fg"]
                if is_sel or is_hov:
                    img = make_rounded_rect_image(ROW_W, ROW_H, 8, fill, th["log_bg"], outline=outline, outline_width=ow)
                    row_photos.append(img)
                    exeCanvas.create_image(2, y, image=img, anchor="nw")
                sz_mb = f"{item['size'] / (1024 * 1024):.1f} MB"
                max_w = ROW_W - 36 - FONT4.measure(sz_mb)
                disp = item["rel"]
                if FONT_APP_ENTRY.measure(disp) > max_w:
                    while len(disp) > 4 and FONT_APP_ENTRY.measure("…" + disp) > max_w:
                        disp = disp[1:]
                    disp = "…" + disp
                exeCanvas.create_text(14, y + ROW_H // 2, text=disp, fill=fg_c, font=FONT_APP_ENTRY, anchor="w")
                exeCanvas.create_text(ROW_W - 10, y + ROW_H // 2, text=sz_mb, fill=th["muted"], font=FONT4, anchor="e")
                y += ROW_H + ROW_GAP
            exeCanvas.config(scrollregion=(0, 0, ROW_W + 4, max(y, 1)))

        def _exe_at_y(ev_y: int) -> int:
            cy = exeCanvas.canvasy(ev_y) - 2
            if cy < 0:
                return -1
            step = ROW_H + ROW_GAP
            idx = int(cy // step)
            if (cy % step) >= ROW_H:
                return -1
            return idx if 0 <= idx < len(exes) else -1

        def _browse_exe():
            picked = filedialog.askopenfilename(
                parent=top,
                initialdir=folder_path,
                filetypes=[("Executables", "*.exe"), ("All files", "*.*")],
            )
            if picked and os.path.isfile(picked):
                norm_p = os.path.normpath(picked)
                for i, it in enumerate(exes):
                    if os.path.normcase(it["abs"]) == os.path.normcase(norm_p):
                        sel_idx[0] = i
                        _render_exes()
                        return
                try:
                    rel = os.path.relpath(norm_p, folder_path)
                except ValueError:
                    rel = norm_p
                exes.insert(0, {"abs": norm_p, "rel": rel, "size": os.path.getsize(norm_p), "score": 9999})
                sel_idx[0] = 0
                _render_exes()

        b_browse = RoundedButton(exeHeader, text=t("shortcut_browse"), command=_browse_exe, padx=10, pady=3)
        b_browse.apply_theme(th)
        b_browse.pack(side=tk.RIGHT)

        exeCanvas.bind("<Button-1>", lambda e: (sel_idx.__setitem__(0, _exe_at_y(e.y)) if _exe_at_y(e.y) != -1 else None, _render_exes()))
        exeCanvas.bind("<Motion>", lambda e: (hover_idx.__setitem__(0, _exe_at_y(e.y)), exeCanvas.configure(cursor="hand2" if _exe_at_y(e.y) != -1 else ""), _render_exes()) if _exe_at_y(e.y) != hover_idx[0] else None)
        exeCanvas.bind("<Leave>", lambda e: (hover_idx.__setitem__(0, -1), exeCanvas.configure(cursor=""), _render_exes()))
        top.bind("<MouseWheel>", lambda e: exeCanvas.yview_scroll((-1 if e.delta > 0 else 1) * 2, "units") if exeCanvas.winfo_exists() else None)

        has_sm_url = any(u["location"] == "start_menu" for u in found_urls)
        has_dk_url = any(u["location"] == "desktop" for u in found_urls)
        v_start = tk.BooleanVar(value=True if (has_sm_url or not has_dk_url) else False)
        v_desk = tk.BooleanVar(value=has_dk_url)
        v_rem = tk.BooleanVar(value=bool(found_urls))

        optsFrame = tk.Frame(top, bg=th["bg"])
        optsFrame.pack(padx=16, pady=(0, 6), fill=tk.X)

        def _add_chk(var, text_str):
            row = tk.Frame(optsFrame, bg=th["bg"], cursor="hand2", padx=4, pady=3)
            row.pack(fill="x", anchor="w")
            ico = tk.Label(row, bg=th["bg"], bd=0, cursor="hand2")
            ico.pack(side=tk.LEFT, padx=(0, 8))
            lbl = tk.Label(row, text=text_str, font=DEFAULT_FONT, bg=th["bg"], fg=th["fg"], anchor="w", cursor="hand2")
            lbl.pack(side=tk.LEFT, fill="x", expand=True)

            def _draw(hov=False):
                if not row.winfo_exists():
                    return
                rbg = th["surface"] if hov else th["bg"]
                img = make_checkbox_icon(16, var.get(), th["accent"], th["muted"], th["accent_fg"], rbg)
                ico._photo = img
                ico.configure(image=img, bg=rbg)
                lbl.configure(bg=rbg, fg=th["fg"] if (var.get() or hov) else th["muted"])
                row.configure(bg=rbg)

            def _tog(_=None):
                var.set(not var.get())
                _draw()

            for w in (row, ico, lbl):
                w.bind("<Button-1>", _tog)
                w.bind("<Enter>", lambda e: _draw(True))
                w.bind("<Leave>", lambda e: _draw(False))
            _draw()

        _add_chk(v_start, t("shortcut_dest_start"))
        _add_chk(v_desk, t("shortcut_dest_desktop"))
        _add_chk(v_rem, t("shortcut_remove_url"))

        scStatus = tk.Label(top, text="", font=FONT4, bg=th["bg"], fg=th["muted"], wraplength=540)
        scStatus.pack(padx=16, pady=(2, 4))

        def _do_apply():
            if sel_idx[0] < 0 or sel_idx[0] >= len(exes):
                scStatus.configure(text=t("shortcut_no_exe"), fg="#ef4444")
                return
            if not v_start.get() and not v_desk.get():
                scStatus.configure(text=t("shortcut_select_dest"), fg="#ef4444")
                return
            target_exe = exes[sel_idx[0]]["abs"]
            try:
                actions = apply_game_shortcuts(
                    target_exe=target_exe,
                    shortcut_name=scNameVar.get(),
                    appid=appID,
                    create_start_menu=v_start.get(),
                    create_desktop=v_desk.get(),
                    remove_steam_urls=v_rem.get(),
                )
                for line in actions:
                    update_logs(f"[Shortcut] {line}")
                scStatus.configure(text=t("shortcut_done"), fg=th["accent"])
            except Exception as exc:
                update_logs(f"[Shortcut] Error: {exc}")
                scStatus.configure(text=str(exc), fg="#ef4444")

        btnRow = tk.Frame(top, bg=th["bg"])
        btnRow.pack(pady=(4, 12))
        b_go = RoundedButton(btnRow, text=t("shortcut_apply"), accent=True, command=_do_apply, padx=14, pady=6)
        b_cl = RoundedButton(btnRow, text=t("close"), command=_close_sc, padx=14, pady=6)
        for col, b in enumerate((b_go, b_cl)):
            b.apply_theme(th)
            b.grid(row=0, column=col, padx=5)

        _render_exes()
        top.protocol("WM_DELETE_WINDOW", _close_sc)
        top.bind("<Escape>", lambda e: _close_sc())
        center_toplevel(top, root)
        top.grab_set()
        top.focus_force()

    # ----- Vertical Main Layout (All sections always visible) -----
    titleLabel = ttk.Label(root, text=t("app_title", version=VERSION), font=FONT2, style="Title.TLabel")
    titleLabel.pack(pady=(12, 4), anchor="center")

    topBarFrame = ttk.Frame(root)
    topBarFrame.pack(pady=(2, 10), anchor="center")
    themeToggleBtn = RoundedButton(topBarFrame, text=t("theme_dark"), command=toggle_theme, padx=12, pady=5)
    themeToggleBtn.grid(row=0, column=0, padx=4)
    langToggleBtn = RoundedButton(topBarFrame, text=t("lang_btn"), command=toggle_language, padx=12, pady=5)
    langToggleBtn.grid(row=0, column=1, padx=4)
    updateApisBtn = RoundedButton(topBarFrame, text=t("update_apis"), command=OpenEmuUpdater, padx=12, pady=5)
    updateApisBtn.grid(row=0, column=2, padx=4)
    settingsBtn = RoundedButton(topBarFrame, text=t("settings"), command=SettingsButton, padx=12, pady=5)
    settingsBtn.grid(row=0, column=3, padx=4)

    ttk.Separator(root, orient='horizontal').pack(fill="x", padx=24, pady=(0, 8))

    # Step 1: Folder & Steam Library
    step1Label = ttk.Label(root, text=t("step1_label"), font=FONT3)
    step1Label.pack(pady=(4, 4), anchor="center")

    folderActionsFrame = ttk.Frame(root)
    folderActionsFrame.pack(pady=(0, 4), anchor="center")
    selectFolderButton = RoundedButton(folderActionsFrame, text=t("select_folder"), command=lambda: handle_folder_selection(), padx=14, pady=6)
    selectFolderButton.grid(row=0, column=0, padx=4)
    steamLibButton = RoundedButton(folderActionsFrame, text=t("steam_library_empty"), command=OpenSteamLibraryPicker, padx=14, pady=6)
    steamLibButton.grid(row=0, column=1, padx=4)
    restoreGameButton = RoundedButton(folderActionsFrame, text=t("restore_backups"), command=RestoreGame, state=tk.DISABLED, padx=14, pady=6)
    restoreGameButton.grid(row=0, column=2, padx=4)
    shortcutButton = RoundedButton(folderActionsFrame, text=t("shortcut_btn"), command=OpenShortcutManager, state=tk.DISABLED, padx=14, pady=6)
    shortcutButton.grid(row=0, column=3, padx=4)

    selectedFolderLabel = tk.Label(root, text=t("no_folder"), wraplength=700)
    selectedFolderLabel.pack(pady=(2, 6), anchor="center")

    ttk.Separator(root, orient='horizontal').pack(fill="x", padx=24, pady=(2, 8))

    # Step 2: Game Name / AppID
    step2Label = ttk.Label(root, text=t("step2_label"), font=FONT3)
    step2Label.pack(pady=(2, 4), anchor="center")

    frame4 = ttk.Frame(root)
    frame4.pack(pady=(2, 2), anchor="center")
    gameNameEntry = RoundedEntry(frame4, width_px=310, height_px=32, font=FONT_APP_ENTRY)
    gameNameEntry.grid(row=0, column=0)
    gameNameEntry.bind("<Return>", lambda event: search_game())
    searchGameButton = RoundedButton(frame4, text=t("search"), command=search_game, padx=14, pady=5)
    searchGameButton.grid(row=0, column=1, padx=(8, 0))

    gameFoundStatus = ttk.Label(root, text="", style="Muted.TLabel")
    gameFoundStatus.pack(pady=(2, 6), anchor="center")

    ttk.Separator(root, orient='horizontal').pack(fill="x", padx=24, pady=(2, 8))

    # Step 3: Emulator & Apply
    step3Label = ttk.Label(root, text=t("step3_label"), font=FONT3)
    step3Label.pack(pady=(2, 4), anchor="center")

    selectedCrackFrame = ttk.Frame(root)
    selectedCrackFrame.pack(pady=(2, 6), anchor="center")
    selectedCrackLabel = ttk.Label(selectedCrackFrame, text=t("selected_crack"))
    selectedCrackLabel.grid(row=0, column=0, padx=(0, 6))
    selectCrackButton = RoundedButton(selectedCrackFrame, text="None", command=DisplayCrackList, padx=14, pady=5)
    selectCrackButton.grid(row=0, column=1)
    UpdateSelectedCrackDisplay()

    crackGameButton = RoundedButton(root, text=t("crack_game"), accent=True, font=FONT3, command=CrackGame, state=tk.DISABLED, padx=22, pady=8)
    crackGameButton.pack(pady=(4, 8), anchor="center")

    # Logs
    logsPanel = RoundedPanel(root, width_px=690, height_px=236, radius=11, pad=7, fill_key="log_bg")
    logsPanel.pack(pady=(4, 4), padx=14)
    logsScroll = ModernScrollbar(logsPanel.body, width=10, trough_key="log_bg")
    logsScroll.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
    logs_text = tk.Text(
        logsPanel.body,
        font=("Consolas", 9),
        relief=tk.FLAT,
        highlightthickness=0,
        padx=4,
        pady=2,
        spacing1=1,
        spacing3=2,
        wrap=tk.WORD,
        yscrollcommand=logsScroll.set,
    )
    logs_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    logsScroll.config(command=logs_text.yview)

    logActionsFrame = ttk.Frame(root)
    logActionsFrame.pack(pady=(2, 10), anchor="center")
    copyLogsBtn = RoundedButton(logActionsFrame, text=t("copy_logs"), command=copy_logs, padx=12, pady=5)
    copyLogsBtn.grid(row=0, column=0, padx=4)
    clearLogsBtn = RoundedButton(logActionsFrame, text=t("clear_logs"), command=clear_logs, padx=12, pady=5)
    clearLogsBtn.grid(row=0, column=1, padx=4)

    banner = t("app_title", version=VERSION)
    line_sep = "-" * len(banner)
    logs_text.insert("1.0", f"{line_sep}\n{banner}\n{line_sep}")
    logs_text.config(state=tk.DISABLED)

    refresh_steam_library()
    apply_theme(current_theme_name())
    apply_language()
    root.update_idletasks()
    _rw = root.winfo_reqwidth()
    _rh = root.winfo_reqheight()
    _rx = max(0, (root.winfo_screenwidth() - _rw) // 2)
    _ry = max(0, (root.winfo_screenheight() - _rh) // 2)
    root.geometry(f"+{_rx}+{_ry}")

    def _on_close():
        _CANCEL_EVENT.set()
        try:
            root.destroy()
        except Exception:
            pass

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.report_callback_exception = OnTkinterError
    root.after(25, _pump_ui_queue)
    root.mainloop()

except Exception:
    print("\n[!!!] A Python error occurred! Writing the error to error.log.\n---")
    _err_log = os.path.join(APP_DIR, "error.log") if "APP_DIR" in globals() else "error.log"
    with open(_err_log, "w", encoding="utf-8") as errorFile:
        errorFile.write(f"SteamAutoCracker GUI v{VERSION}\n---\nA Python error occurred!\n---\n\n")
        traceback.print_exc(file=errorFile)
    traceback.print_exc()
    print("---\nError written to error.log.")

import os
import re
import string
import struct
import sys
import tempfile
import unittest
from unittest import mock

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from sacLib import VERSION
from sacLib.appUpdater import (
    check_for_app_update,
    is_newer_version,
    is_valid_release_url,
    parse_latest_release,
    parse_version,
)
from sacLib.fileVersion import GetFileVersion
from sacLib.i18n import STRINGS, THEMES
from sacLib.steamHelpers import (
    _parse_library_paths,
    discover_steam_games,
    has_steamstub_section,
    is_ignored_exe,
)


def _extract_placeholders(template: str) -> set:
    return {
        field_name
        for _, field_name, _, _ in string.Formatter().parse(template)
        if field_name is not None
    }


def _make_minimal_pe(section_names: list) -> bytes:
    pe_offset = 0x80
    dos_header = bytearray(pe_offset)
    dos_header[0:2] = b"MZ"
    struct.pack_into("<I", dos_header, 0x3C, pe_offset)

    pe_header = bytearray(24)
    pe_header[0:4] = b"PE\x00\x00"
    struct.pack_into("<H", pe_header, 6, len(section_names))
    struct.pack_into("<H", pe_header, 20, 0)  # OptionalHeaderSize = 0

    sections = bytearray()
    for name in section_names:
        sec = bytearray(40)
        raw = name.encode("ascii")[:8]
        sec[0 : len(raw)] = raw
        sections.extend(sec)

    return bytes(dos_header + pe_header + sections)


class TestI18n(unittest.TestCase):
    def test_language_keys_parity(self):
        it_keys = set(STRINGS["it"].keys())
        en_keys = set(STRINGS["en"].keys())
        self.assertEqual(it_keys, en_keys)

    def test_format_placeholders_parity(self):
        for key in STRINGS["it"]:
            it_val = STRINGS["it"][key]
            en_val = STRINGS["en"][key]
            self.assertTrue(it_val.strip(), f"Empty IT string for key '{key}'")
            self.assertTrue(en_val.strip(), f"Empty EN string for key '{key}'")
            self.assertEqual(
                _extract_placeholders(it_val),
                _extract_placeholders(en_val),
                f"Placeholder mismatch for key '{key}'",
            )

    def test_theme_keys_and_hex_colors(self):
        dark_keys = set(THEMES["dark"].keys())
        light_keys = set(THEMES["light"].keys())
        self.assertEqual(dark_keys, light_keys)
        hex_re = re.compile(r"^#[0-9a-fA-F]{6}$")
        for theme_name, theme in THEMES.items():
            for key, value in theme.items():
                if key == "ttk_theme":
                    self.assertTrue(value)
                else:
                    self.assertRegex(
                        value,
                        hex_re,
                        f"Invalid hex color '{value}' for {theme_name}.{key}",
                    )


class TestSteamHelpers(unittest.TestCase):
    def test_is_ignored_exe(self):
        self.assertTrue(is_ignored_exe("UnityCrashHandler64.exe"))
        self.assertTrue(is_ignored_exe("VC_redist.x64.exe"))
        self.assertTrue(is_ignored_exe("EasyAntiCheat_EOS.exe"))
        self.assertFalse(is_ignored_exe("Hades.exe"))
        self.assertFalse(is_ignored_exe("Honeycomb-Win64-Shipping.exe"))

    def test_parse_library_paths_dedup_and_vdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            steam_root = os.path.join(tmp, "Steam")
            lib_two = os.path.join(tmp, "SteamLibrary")
            os.makedirs(os.path.join(steam_root, "steamapps"))
            os.makedirs(os.path.join(lib_two, "steamapps"))

            vdf_content = (
                '"libraryfolders"\n{\n'
                f'  "0"\n  {{\n    "path"\t\t"{steam_root.upper().replace(os.sep, os.sep * 2)}"\n  }}\n'
                f'  "1"\n  {{\n    "path"\t\t"{lib_two.replace(os.sep, os.sep * 2)}"\n  }}\n'
                '  "2"\n  {\n    "path"\t\t"Z:\\\\NonExistent\\\\SteamLib"\n  }\n'
                "}\n"
            )
            with open(
                os.path.join(steam_root, "steamapps", "libraryfolders.vdf"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(vdf_content)

            libs = _parse_library_paths(steam_root)
            norm_libs = [os.path.normcase(os.path.normpath(p)) for p in libs]
            self.assertEqual(len(norm_libs), 2)
            self.assertEqual(
                set(norm_libs),
                {
                    os.path.normcase(os.path.normpath(steam_root)),
                    os.path.normcase(os.path.normpath(lib_two)),
                },
            )

    def test_discover_steam_games_parsing_and_filtering(self):
        with tempfile.TemporaryDirectory() as tmp:
            steam_root = os.path.join(tmp, "Steam")
            steamapps = os.path.join(steam_root, "steamapps")
            common = os.path.join(steamapps, "common")
            os.makedirs(os.path.join(common, "AlphaGame"))
            os.makedirs(os.path.join(common, "BetaGame"))
            os.makedirs(os.path.join(common, "DownloadingGame"))
            os.makedirs(os.path.join(common, "Steamworks Shared"))
            os.makedirs(os.path.join(common, "Proton 9"))

            manifests = {
                "appmanifest_100.acf": (
                    '"AppState"\n{\n'
                    '  "AppID" "100"\n'
                    '  "Name" "Beta \\"Special\\" Edition"\n'
                    '  "InstallDir" "BetaGame"\n'
                    '  "StateFlags" "4"\n'
                    "}\n"
                ),
                "appmanifest_200.acf": (
                    '"AppState"\n{\n'
                    '  "appid" "200"\n'
                    '  "name" "alpha game"\n'
                    '  "installdir" "AlphaGame"\n'
                    '  "StateFlags" "4"\n'
                    "}\n"
                ),
                "appmanifest_300.acf": (
                    '"AppState"\n{\n'
                    '  "appid" "300"\n'
                    '  "name" "Downloading Game"\n'
                    '  "installdir" "DownloadingGame"\n'
                    '  "StateFlags" "1026"\n'
                    "}\n"
                ),
                "appmanifest_228980.acf": (
                    '"AppState"\n{\n'
                    '  "appid" "228980"\n'
                    '  "name" "Steamworks Common Redistributables"\n'
                    '  "installdir" "Steamworks Shared"\n'
                    '  "StateFlags" "4"\n'
                    "}\n"
                ),
                "appmanifest_400.acf": (
                    '"AppState"\n{\n'
                    '  "appid" "400"\n'
                    '  "name" "Proton 9.0"\n'
                    '  "installdir" "Proton 9"\n'
                    '  "StateFlags" "4"\n'
                    "}\n"
                ),
                "appmanifest_500.acf": (
                    '"AppState"\n{\n'
                    '  "appid" "500"\n'
                    '  "name" "Missing Folder Game"\n'
                    '  "installdir" "DoesNotExist"\n'
                    '  "StateFlags" "4"\n'
                    "}\n"
                ),
            }
            for filename, content in manifests.items():
                with open(os.path.join(steamapps, filename), "w", encoding="utf-8") as f:
                    f.write(content)

            with mock.patch("sacLib.steamHelpers._get_steam_root", return_value=steam_root):
                games = discover_steam_games()

            self.assertEqual([g["appid"] for g in games], [200, 100])
            self.assertEqual(games[0]["name"], "alpha game")
            self.assertEqual(games[1]["name"], 'Beta "Special" Edition')
            self.assertTrue(games[0]["path"].endswith("/AlphaGame"))

    def test_has_steamstub_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt_path = os.path.join(tmp, "not_pe.bin")
            with open(txt_path, "wb") as f:
                f.write(b"plain text data")
            self.assertIsNone(has_steamstub_section(txt_path))

            clean_pe = os.path.join(tmp, "clean.exe")
            with open(clean_pe, "wb") as f:
                f.write(_make_minimal_pe([".text", ".rdata", ".data"]))
            self.assertFalse(has_steamstub_section(clean_pe))

            bind_pe = os.path.join(tmp, "stub.exe")
            with open(bind_pe, "wb") as f:
                f.write(_make_minimal_pe([".text", ".bind", ".rsrc"]))
            self.assertTrue(has_steamstub_section(bind_pe))


@unittest.skipUnless(sys.platform == "win32", "Windows-only version.dll check")
class TestFileVersion(unittest.TestCase):
    def test_kernel32_version(self):
        ver = GetFileVersion(r"C:\Windows\System32\kernel32.dll")
        self.assertRegex(ver, r"^\d+\.\d+\.\d+\.\d+$")

    def test_missing_version_resource_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            dummy = os.path.join(tmp, "empty.txt")
            with open(dummy, "w", encoding="utf-8") as f:
                f.write("no version info")
            with self.assertRaises(ValueError):
                GetFileVersion(dummy)


class TestAppUpdater(unittest.TestCase):
    def test_version_constant_format(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")

    def test_parse_version(self):
        self.assertEqual(parse_version("v3.1.0"), (3, 1, 0))
        self.assertEqual(parse_version("3.2.10"), (3, 2, 10))
        self.assertEqual(parse_version(" V4.0 "), (4, 0))
        self.assertIsNone(parse_version(""))
        self.assertIsNone(parse_version("v3.1.0-beta.1"))
        self.assertIsNone(parse_version("invalid"))
        self.assertIsNone(parse_version(None))

    def test_is_newer_version(self):
        self.assertTrue(is_newer_version("v3.2.0", "3.1.0"))
        self.assertTrue(is_newer_version("3.1.1", "3.1.0"))
        self.assertTrue(is_newer_version("v3.10.0", "3.2.9"))
        self.assertTrue(is_newer_version("4.0", "3.9.9"))
        self.assertFalse(is_newer_version("v3.1.0", "3.1.0"))
        self.assertFalse(is_newer_version("3.1", "3.1.0"))
        self.assertFalse(is_newer_version("v3.0.9", "3.1.0"))
        self.assertFalse(is_newer_version("v2.9.9", "3.1.0"))
        self.assertFalse(is_newer_version("v3.2.0-rc1", "3.1.0"))
        self.assertFalse(is_newer_version("bad", "3.1.0"))

    def test_is_valid_release_url(self):
        self.assertTrue(
            is_valid_release_url("https://github.com/AleBenUni/SteamAutoCracker/releases/tag/v3.2.0")
        )
        self.assertFalse(
            is_valid_release_url("http://github.com/AleBenUni/SteamAutoCracker/releases/tag/v3.2.0")
        )
        self.assertFalse(
            is_valid_release_url("https://evil.com/AleBenUni/SteamAutoCracker/releases/tag/v3.2.0")
        )
        self.assertFalse(
            is_valid_release_url("https://github.com.evil.com/releases/tag/v3.2.0")
        )
        self.assertFalse(
            is_valid_release_url("https://user@github.com/AleBenUni/SteamAutoCracker/releases/tag/v3.2.0")
        )
        self.assertFalse(is_valid_release_url("https://github.com/"))
        self.assertFalse(is_valid_release_url("https://github.com/repo with spaces"))
        self.assertFalse(is_valid_release_url("javascript:alert(1)"))
        self.assertFalse(is_valid_release_url(""))
        self.assertFalse(is_valid_release_url(None))

    def test_parse_latest_release(self):
        valid_url = "https://github.com/AleBenUni/SteamAutoCracker/releases/tag/v3.2.0"

        # Higher stable version -> accepted
        res = parse_latest_release(
            {"tag_name": "v3.2.0", "html_url": valid_url, "draft": False, "prerelease": False},
            current_version="3.1.0",
        )
        self.assertEqual(res, {"version": "3.2.0", "tag": "v3.2.0", "url": valid_url})

        # Draft -> ignored
        self.assertIsNone(
            parse_latest_release(
                {"tag_name": "v3.2.0", "html_url": valid_url, "draft": True, "prerelease": False},
                current_version="3.1.0",
            )
        )

        # Prerelease -> ignored
        self.assertIsNone(
            parse_latest_release(
                {"tag_name": "v3.2.0", "html_url": valid_url, "draft": False, "prerelease": True},
                current_version="3.1.0",
            )
        )

        # Equal version -> ignored
        self.assertIsNone(
            parse_latest_release(
                {"tag_name": "v3.1.0", "html_url": valid_url, "draft": False, "prerelease": False},
                current_version="3.1.0",
            )
        )

        # Lower version -> ignored
        self.assertIsNone(
            parse_latest_release(
                {"tag_name": "v3.0.0", "html_url": valid_url, "draft": False, "prerelease": False},
                current_version="3.1.0",
            )
        )

        # Invalid URL -> ignored
        self.assertIsNone(
            parse_latest_release(
                {"tag_name": "v3.2.0", "html_url": "https://evil.example/v3.2.0", "draft": False, "prerelease": False},
                current_version="3.1.0",
            )
        )

        # Malformed payload -> ignored
        self.assertIsNone(parse_latest_release(None, current_version="3.1.0"))
        self.assertIsNone(parse_latest_release(["not-a-dict"], current_version="3.1.0"))
        self.assertIsNone(parse_latest_release({}, current_version="3.1.0"))

    def test_check_for_app_update_handles_network_errors(self):
        with mock.patch("sacLib.appUpdater.requests.get", side_effect=OSError("offline")):
            self.assertIsNone(check_for_app_update("3.1.0"))


if __name__ == "__main__":
    unittest.main()

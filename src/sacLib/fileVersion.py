import ctypes
from ctypes import wintypes


class _VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [
        ("dwSignature", wintypes.DWORD),
        ("dwStrucVersion", wintypes.DWORD),
        ("dwFileVersionMS", wintypes.DWORD),
        ("dwFileVersionLS", wintypes.DWORD),
        ("dwProductVersionMS", wintypes.DWORD),
        ("dwProductVersionLS", wintypes.DWORD),
        ("dwFileFlagsMask", wintypes.DWORD),
        ("dwFileFlags", wintypes.DWORD),
        ("dwFileOS", wintypes.DWORD),
        ("dwFileType", wintypes.DWORD),
        ("dwFileSubtype", wintypes.DWORD),
        ("dwFileDateMS", wintypes.DWORD),
        ("dwFileDateLS", wintypes.DWORD),
    ]


def GetFileVersion(filename: str) -> str:
    version_dll = ctypes.windll.version
    dummy = wintypes.DWORD(0)
    size = version_dll.GetFileVersionInfoSizeW(filename, ctypes.byref(dummy))
    if size == 0:
        raise ValueError(f"No version info resource in {filename}")
    buf = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(filename, 0, size, buf):
        raise OSError(f"GetFileVersionInfoW failed for {filename}")
    lp_val = ctypes.c_void_p()
    val_len = wintypes.UINT(0)
    if not version_dll.VerQueryValueW(buf, "\\", ctypes.byref(lp_val), ctypes.byref(val_len)):
        raise ValueError(f"VerQueryValueW failed for {filename}")
    info = ctypes.cast(lp_val, ctypes.POINTER(_VS_FIXEDFILEINFO)).contents
    ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
    return f"{(ms >> 16) & 0xFFFF}.{ms & 0xFFFF}.{(ls >> 16) & 0xFFFF}.{ls & 0xFFFF}"

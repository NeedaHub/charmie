# -*- coding: utf-8 -*-
import ctypes
import os
import re
import shutil
import subprocess

from charmie.resources import hidden_subprocess_kwargs


CREATE_NEW_PROCESS_GROUP = 0x00000200
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOCOPYBITS = 0x0100
SW_SHOW = 5
WM_SIZE = 0x0005
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
GCLP_HICON = -14
GCLP_HICONSM = -34
GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_OVERLAPPEDWINDOW = WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU


class WINRECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class WINPOINT(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_long),
        ("y", ctypes.c_long),
    ]


user32 = ctypes.windll.user32 if os.name == "nt" else None
dwmapi = ctypes.windll.dwmapi if os.name == "nt" else None
get_window_long = None
set_window_long = None
set_class_long = None

if os.name == "nt":
    try:
        get_window_long = user32.GetWindowLongPtrW
        set_window_long = user32.SetWindowLongPtrW
        set_class_long = user32.SetClassLongPtrW
    except AttributeError:
        get_window_long = user32.GetWindowLongW
        set_window_long = user32.SetWindowLongW
        set_class_long = user32.SetClassLongW
    user32.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.SetParent.restype = ctypes.c_void_p
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = ctypes.c_bool
    user32.MoveWindow.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_bool,
    ]
    user32.MoveWindow.restype = ctypes.c_bool
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.ShowWindow.restype = ctypes.c_bool
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    user32.SendMessageW.restype = ctypes.c_void_p
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINRECT)]
    user32.GetWindowRect.restype = ctypes.c_bool
    user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINRECT)]
    user32.GetClientRect.restype = ctypes.c_bool
    user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINPOINT)]
    user32.ClientToScreen.restype = ctypes.c_bool
    user32.InvalidateRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
    user32.InvalidateRect.restype = ctypes.c_bool
    user32.UpdateWindow.argtypes = [ctypes.c_void_p]
    user32.UpdateWindow.restype = ctypes.c_bool
    user32.LoadImageW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_uint,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.LoadImageW.restype = ctypes.c_void_p
    get_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    get_window_long.restype = ctypes.c_ssize_t
    set_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_window_long.restype = ctypes.c_ssize_t
    set_class_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_class_long.restype = ctypes.c_ssize_t
    if dwmapi is not None:
        dwmapi.DwmSetWindowAttribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long


def _colorref(hex_color):
    value = hex_color.strip().lstrip("#")
    if len(value) != 6:
        return 0
    red = int(value[0:2], 16)
    green = int(value[2:4], 16)
    blue = int(value[4:6], 16)
    return red | (green << 8) | (blue << 16)


def apply_native_window_theme(widget, theme):
    if os.name != "nt" or dwmapi is None or widget is None or theme is None:
        return
    try:
        hwnd = int(widget.winId())
    except Exception:
        return
    if not hwnd:
        return

    is_dark = 0 if theme.key == "light" else 1
    dark_value = ctypes.c_int(is_dark)
    for attr in (20, 19):
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(attr),
            ctypes.byref(dark_value),
            ctypes.sizeof(dark_value),
        )

    caption = ctypes.c_uint(_colorref(theme.color("panel")))
    text = ctypes.c_uint(_colorref(theme.color("text")))
    border = ctypes.c_uint(_colorref(theme.color("border")))
    for attr, value in ((35, caption), (36, text), (34, border)):
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(attr),
            ctypes.byref(value),
            ctypes.sizeof(value),
        )

    rounded = ctypes.c_int(2)
    dwmapi.DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd),
        ctypes.c_uint(33),
        ctypes.byref(rounded),
        ctypes.sizeof(rounded),
    )


def _scrcpy_runtime_ok(exe):
    """True si junto al scrcpy.exe está su SDL2.dll (instalación completa y usable)."""
    if not exe:
        return False
    return os.path.exists(os.path.join(os.path.dirname(exe), "SDL2.dll"))


def find_scrcpy():
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(base, "tools", "scrcpy", "scrcpy.exe"),
        os.path.join(base, "scrcpy", "scrcpy.exe"),
        os.path.join(base, "scrcpy.exe"),
        os.path.join(home, "Downloads", "scrcpy-win64-v3.3.4", "scrcpy-win64-v3.3.4", "scrcpy.exe"),
        shutil.which("scrcpy"),
        shutil.which("scrcpy.exe"),
        r"C:\Program Files\scrcpy\scrcpy.exe",
        r"C:\Program Files (x86)\scrcpy\scrcpy.exe",
    ]
    # Último recurso: un scrcpy.exe que exista pero al que le falten DLLs (SDL2.dll).
    # Lanzarlo da "no se encontró SDL2.dll", así que solo se usa si no hay otro mejor.
    fallback = ""
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            if _scrcpy_runtime_ok(candidate):
                return candidate
            if not fallback:
                fallback = candidate
    search_roots = [
        os.path.join(home, "Downloads"),
        os.path.join(home, "Desktop"),
        base,
    ]
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        try:
            for dirpath, dirnames, filenames in os.walk(root):
                names = [f.lower() for f in filenames]
                name = os.path.basename(dirpath).lower()
                if "scrcpy" not in name and "scrcpy.exe" not in names:
                    dirnames[:] = [d for d in dirnames if "scrcpy" in d.lower()]
                    continue
                if "scrcpy.exe" in names:
                    exe = os.path.join(dirpath, "scrcpy.exe")
                    if _scrcpy_runtime_ok(exe):
                        return exe
                    if not fallback:
                        fallback = exe
        except Exception:
            continue
    return fallback


def connected_adb_devices(adb, timeout=2):
    try:
        result = subprocess.run(
            [adb, "devices"],
            capture_output=True,
            text=True,
            timeout=timeout,
            **hidden_subprocess_kwargs(),
        )
    except Exception:
        return []
    devices = []
    for line in result.stdout.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    return devices


def adb_device_screen_aspect(adb, serial=""):
    if not adb:
        return None
    cmd = [adb]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(["shell", "wm", "size"])
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=4,
            **hidden_subprocess_kwargs(),
        )
    except Exception:
        return None
    matches = re.findall(r"(\d+)\s*x\s*(\d+)", result.stdout or "")
    if not matches:
        return None
    try:
        width, height = (int(value) for value in matches[-1])
    except Exception:
        return None
    if width <= 0 or height <= 0:
        return None
    return width / height


def find_window_by_title(title):
    if os.name != "nt":
        return 0
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_proc(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value == title:
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(enum_proc, 0)
    return found[0] if found else 0


def find_window_by_pid(pid, title_hint=""):
    if os.name != "nt" or not pid:
        return 0
    candidates = []
    hint = (title_hint or "").lower()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_proc(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        proc_id = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
        if proc_id.value != pid:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        class_name = cls.value
        score = 0
        if hint and hint in title.lower():
            score += 100
        if class_name == "SDL_app":
            score += 80
        if "scrcpy" in title.lower():
            score += 40
        if class_name == "ConsoleWindowClass":
            score -= 100
        candidates.append((score, hwnd, class_name, title))
        return True

    user32.EnumWindows(enum_proc, 0)
    if not candidates:
        return 0
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1] if candidates[0][0] > -100 else 0

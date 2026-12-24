# -*- coding: utf-8 -*-
import ctypes
import os

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from charmie.themes import active_theme


WM_NCHITTEST = 0x0084

HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

GWL_STYLE = -16
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000

user32 = ctypes.windll.user32 if os.name == "nt" else None
get_window_long = None
set_window_long = None

if os.name == "nt":
    try:
        get_window_long = user32.GetWindowLongPtrW
        set_window_long = user32.SetWindowLongPtrW
    except AttributeError:
        get_window_long = user32.GetWindowLongW
        set_window_long = user32.SetWindowLongW
    get_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    get_window_long.restype = ctypes.c_ssize_t
    set_window_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_window_long.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint,
    ]
    user32.SetWindowPos.restype = ctypes.c_bool


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_void_p),
        ("lParam", ctypes.c_void_p),
        ("time", ctypes.c_ulong),
        ("pt", _POINT),
    ]


def _signed_word(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def enable_native_resize(widget):
    if os.name != "nt" or widget is None or user32 is None or get_window_long is None or set_window_long is None:
        return
    try:
        hwnd = int(widget.winId())
    except Exception:
        return
    if not hwnd:
        return
    style = int(get_window_long(ctypes.c_void_p(hwnd), GWL_STYLE))
    style |= WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
    set_window_long(ctypes.c_void_p(hwnd), GWL_STYLE, style)
    user32.SetWindowPos(
        ctypes.c_void_p(hwnd),
        None,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


def native_hit_test(widget, message, title_bar, resize_margin=8):
    if os.name != "nt" or title_bar is None:
        return None

    try:
        msg = _MSG.from_address(int(message))
    except Exception:
        return None
    if msg.message != WM_NCHITTEST:
        return None

    # c_void_p devuelve None cuando el valor es 0.
    lparam = int(msg.lParam or 0)
    global_pos = QPoint(_signed_word(lparam), _signed_word(lparam >> 16))
    pos = widget.mapFromGlobal(global_pos)
    if not widget.rect().contains(pos):
        return HTCLIENT

    if not widget.isMaximized():
        width = widget.width()
        height = widget.height()
        margin = max(4, int(resize_margin))
        on_left = pos.x() < margin
        on_right = pos.x() >= width - margin
        on_top = pos.y() < margin
        on_bottom = pos.y() >= height - margin

        if on_top and on_left:
            return HTTOPLEFT
        if on_top and on_right:
            return HTTOPRIGHT
        if on_bottom and on_left:
            return HTBOTTOMLEFT
        if on_bottom and on_right:
            return HTBOTTOMRIGHT
        if on_left:
            return HTLEFT
        if on_right:
            return HTRIGHT
        if on_top:
            return HTTOP
        if on_bottom:
            return HTBOTTOM

    title_pos = title_bar.mapFromGlobal(global_pos)
    if title_bar.rect().contains(title_pos) and _caption_can_drag(title_bar, title_pos):
        return HTCAPTION
    return HTCLIENT


def _caption_can_drag(title_bar, pos):
    child = title_bar.childAt(pos)
    if child is None:
        return True
    current = child
    while current is not None and current is not title_bar:
        if current.property("chrome_no_drag"):
            return False
        if isinstance(current, QPushButton):
            return False
        current = current.parentWidget() if isinstance(current, QWidget) else None
    return True


class WindowControlButton(QPushButton):
    def __init__(self, kind, tooltip="", parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setProperty("chrome_no_drag", True)
        self.setToolTip(tooltip)
        self.setFixedSize(46, 34)
        self.setCursor(Qt.ArrowCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFlat(True)
        self.setStyleSheet("background: transparent; border: 0;")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        hovered = self.underMouse()
        down = self.isDown()
        theme = active_theme()
        text_color = QColor(theme.color("text", "#CCCCCC"))
        panel_color = QColor(theme.color("panel", "#2A2D2E"))
        border_color = QColor(theme.color("border", "#34383A"))
        if hovered or down:
            bg = QColor("#C42B1C") if self.kind == "close" else panel_color
            if down and self.kind != "close":
                bg = border_color
            painter.fillRect(self.rect(), bg)

        pen = QPen(QColor("#FFFFFF") if hovered and self.kind == "close" else text_color, 1.15)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        cx = self.width() // 2
        cy = self.height() // 2
        if self.kind == "min":
            painter.drawLine(cx - 5, cy + 4, cx + 5, cy + 4)
        elif self.kind == "max":
            painter.drawRect(cx - 5, cy - 5, 10, 10)
        elif self.kind == "restore":
            painter.drawRect(cx - 3, cy - 6, 8, 8)
            painter.drawRect(cx - 6, cy - 3, 8, 8)
        else:
            painter.drawLine(cx - 5, cy - 5, cx + 5, cy + 5)
            painter.drawLine(cx + 5, cy - 5, cx - 5, cy + 5)

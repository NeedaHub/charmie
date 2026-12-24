# -*- coding: utf-8 -*-
# ── Diagnóstico scrcpy (poner False para desactivar) ──────────────────────────
SCRCPY_DEBUG = False
# ──────────────────────────────────────────────────────────────────────────────
import ctypes
import datetime
import html
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

from shiboken6 import isValid
from PySide6.QtCore import (
    QAbstractAnimation, QModelIndex, QObject, QPoint, QRect,
    QEvent, QEasingCurve, QPropertyAnimation, QSettings, QSize, QStandardPaths, Qt, QThread, QTime, QTimer, QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction, QActionGroup, QColor, QCursor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
    QComboBox, QLabel, QLineEdit, QListView, QMainWindow, QMenu, QMenuBar,
    QMessageBox, QPushButton, QCheckBox, QDialog, QInputDialog, QListWidget, QListWidgetItem,
    QProgressDialog, QScrollArea, QSpacerItem, QSplitter, QTabWidget,
    QVBoxLayout, QWidget, QSizePolicy,
    QTreeWidget, QTreeWidgetItem, QHeaderView, QDialogButtonBox, QFormLayout, QPlainTextEdit,
    QStyle, QTimeEdit,
)

from charmie import __version__
from charmie.engine.adb import find_adb
from charmie.engine.barcodes import LINE_BLANKS, visible_controls
from charmie.engine.profile import (
    PROFILE_ENV_VAR, Profile, active_profile, create_profile, discover_profiles,
    load_profile, profile_display_name, profile_exists, profile_file, profile_summary,
    set_active_profile,
)
from charmie.facade import EngineFacade
from charmie.legacy import migrate_local_data, migrate_settings
from charmie.device_images import clear_temporary_device_cache, resolve_device_image
from charmie.formatting import endpoint_display, search_matches_text
from charmie.models import ApiListModel, LogListModel
from charmie.platform import (
    CREATE_NEW_PROCESS_GROUP, GCLP_HICON, GCLP_HICONSM, GWL_STYLE, ICON_BIG, ICON_SMALL,
    IMAGE_ICON, LR_LOADFROMFILE, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOCOPYBITS,
    SWP_NOSIZE, SWP_NOZORDER, SW_SHOW, WINPOINT, WINRECT, WM_SETICON, WM_SIZE, WS_CAPTION,
    WS_CHILD, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_OVERLAPPEDWINDOW, WS_SYSMENU,
    WS_THICKFRAME, WS_VISIBLE, adb_device_screen_aspect, connected_adb_devices,
    find_scrcpy, find_window_by_pid, find_window_by_title, get_window_long, set_class_long,
    set_window_long, user32,
)
from charmie.resources import (
    APP_ICON_PATH, APP_ICON_PNG_PATH, APP_MASCOT_PATH, APP_NAME, APP_SETTINGS_NAME, CREATE_NO_WINDOW,
    DEVICE_SPEC_ICON_DIR, FUNCTION_ICON_PNG_DIR, FUNCTION_ICON_SVG_DIR,
    RELEASES_URL, hidden_subprocess_kwargs, resource_path,
)
from charmie.themes import DEFAULT_THEME_KEY, apply_theme as apply_app_theme, available_themes, get_theme
from charmie.ui.api_dialog import ApiDialog
from charmie.ui.barcode_dialog import BarcodeDialog
from charmie.ui.codesnap_dialog import CodeSnapDialog
from charmie.ui.delegates import ApiDelegate, LogItemDelegate, reset_color_cache
from charmie.ui.annotate_dialog import AnnotateDialog
from charmie.ui.explain_dialog import ExplainDialog
from charmie.ui.log_list import LogListView
from charmie.engine.builtin_profiles import logcat_profile, logcat_profile_data
from charmie.ui.profile_editor import open_profile_editor
from charmie.workers import LogcatWorker
from charmie.ui.forms_panel import FormsTab
from charmie.ui.evidence_dialog import EvidenceDialog
from charmie.ui.macros_panel import MacrosTab
from charmie.ui.json_view import JsonDialog
from charmie.ui import log_tools
from charmie.ui.login_history_dialog import LoginHistoryDialog
from charmie.engine.devices import pick_device_serial
from charmie.engine.recording import append_mark, make_mark_record
from charmie.ui.device_tools import AppActionsController, ScreenRecorder, fill_device_menu
from charmie.ui.start_screen import build_start_overlay, line_icon, mascot_pixmap, toggle_icon
from charmie.ui.screen_inspector import (
    InspectorDialog,
    LiveInspectOverlay,
    parse_ui_elements,
    pixmap_from_screencap,
)
from charmie.ui.search import FloatingSearchBar, SearchGlyph, install_text_search
from charmie.ui.window_chrome import WindowControlButton, enable_native_resize, native_hit_test, _MSG, _signed_word
from charmie.workers import ApkInstallWorker, LiveWorker, LoadLogWorker

# ── Dialogs ───────────────────────────────────────────────────────────────────
from charmie.ui.help_dialog import HelpDialog


NO_PROFILE_SETTING = "<none>"
TITLE_BAR_HEIGHT = 52
CALLS_PANEL_MIN_WIDTH = 250
CALLS_PANEL_DEFAULT_WIDTH = 340
META_LABEL_COLOR = "#8B9197"
META_VALUE_COLOR = "#E3E6E9"
START_SCREEN_CAPTURE_SECONDS = 6
SCREEN_PREVIEW_VEIL_ALPHA = 150  # opacidad (0-255) del velo negro sobre la captura del móvil
DEVICE_INFO_SEARCH_URL = "https://www.gsmarena.com/res.php3?sSearch="
NO_REMOTE_LOGS_MESSAGE = (
    "El perfil activo no indica en qué carpeta del dispositivo deja los logs la app."
)


def _remote_find_command(profile, printf=""):
    """Comando de shell que lista en el dispositivo los logs del perfil."""
    action = f" -printf {shlex.quote(printf)}" if printf else ""
    return (
        f"find {shlex.quote(profile.remote_dir)} -maxdepth 1 -type f "
        f"-name {shlex.quote(profile.file_glob)}{action} 2>/dev/null"
    )


class PhonePreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._title = "Dispositivo no conectado"
        self._subtitle = "Conecta un dispositivo por ADB"
        self._connected = False
        self._idle_mascot = QPixmap()
        self._idle_colors = None
        self._screen_shot = QPixmap()
        self._model = ""
        self._manufacturer = ""
        self._image = QPixmap()
        self._details = {}
        self._device_color = QColor("#3B4A4A")
        self.setMinimumSize(260, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_idle_style(self, mascot, frame, edge, screen, caption, title="#F3F5F7"):
        """Colores del marco del móvil y logo que se pinta sobre su pantalla."""
        self._idle_mascot = mascot
        self._idle_colors = (QColor(frame), QColor(edge), QColor(screen), QColor(caption), QColor(title))
        self.update()

    def set_screen_preview(self, png_bytes):
        """Guarda la captura de pantalla del dispositivo (o la quita si viene vacía)."""
        image = QImage.fromData(png_bytes) if png_bytes else QImage()
        if image.isNull():
            self._screen_shot = QPixmap()
        else:
            # Basta con el ancho al que se va a pintar, con margen para pantallas densas.
            if image.width() > 720:
                image = image.scaledToWidth(720, Qt.SmoothTransformation)
            self._screen_shot = QPixmap.fromImage(image)
        self.update()

    def set_device(self, title, subtitle, model="", manufacturer="", image_path="", details=None, connected=True):
        self._connected = bool(connected)
        self._title = title or "Dispositivo conectado"
        self._subtitle = subtitle or ""
        self._model = model or ""
        self._manufacturer = manufacturer or ""
        self._details = details or {}
        self._image = QPixmap()
        self._device_color = self._color_from_details(self._details)
        if image_path and os.path.exists(image_path) and os.path.getsize(image_path) > 8000:
            candidate = QPixmap(image_path)
            if not candidate.isNull():
                self._image = candidate
        self.update()

    def _color_from_details(self, details):
        text = " ".join(str(details.get(key, "")) for key in ("Color", "Código producto", "product_code")).lower()
        product = str(details.get("Código producto", ""))
        color_code = product[8:10].lower() if len(product) >= 10 else ""
        if color_code == "zk" or any(token in text for token in ("black", "negro")):
            return QColor("#22272B")
        if color_code == "zg" or any(token in text for token in ("green", "verde")):
            return QColor("#4E625E")
        if color_code == "zv" or any(token in text for token in ("lavender", "violet", "purple", "lila")):
            return QColor("#B8A6C9")
        if color_code == "zw" or any(token in text for token in ("cream", "white", "blanco")):
            return QColor("#E7DED0")
        if color_code == "zs" or any(token in text for token in ("silver", "gris")):
            return QColor("#B8BEC4")
        return QColor("#3B4A4A")

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = self.rect().adjusted(16, 10, -16, -10)
        model_key = f"{self._manufacturer} {self._model}".lower()
        is_flip = any(token in model_key for token in ("sm-f7", "flip", "b2q"))
        if self._idle_colors and (not self._connected or not self._screen_shot.isNull()):
            self._paint_frame(painter, rect)
            return
        if not self._image.isNull():
            self._paint_product_image(painter, rect)
        elif is_flip:
            self._paint_flip_mockup(painter, rect)
        else:
            self._paint_bar_mockup(painter, rect)

        painter.setPen(QColor("#F8FBFF"))
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        painter.drawText(rect.adjusted(0, 0, 0, -12), Qt.AlignBottom | Qt.AlignHCenter, self._title)
        painter.setPen(QColor("#9DB1C7"))
        painter.setFont(QFont("Segoe UI", 9))
        painter.drawText(rect.adjusted(0, 0, 0, 10), Qt.AlignBottom | Qt.AlignHCenter, self._subtitle)

    def _paint_frame(self, painter, rect):
        """Móvil del diseño: vacío con marca de agua, o con la pantalla real bajo un velo oscuro y el logo."""
        frame, edge, screen_color, caption, title_color = self._idle_colors
        live = self._connected and not self._screen_shot.isNull()
        caption_height = 58 if live else 34
        area = rect.adjusted(0, 4, 0, -caption_height)
        phone_h = area.height()
        phone_w = int(phone_h / 1.82)
        if phone_w > area.width():
            phone_w = area.width()
            phone_h = int(phone_w * 1.82)
        phone = QRect(area.center().x() - phone_w // 2, area.top() + (area.height() - phone_h) // 2, phone_w, phone_h)
        radius = max(18, int(phone_w * 0.11))

        # Botones laterales, por detrás del marco.
        painter.setPen(Qt.NoPen)
        painter.setBrush(edge)
        button_w = max(3, int(phone_w * 0.012))
        painter.drawRoundedRect(QRect(phone.right() - 1, phone.top() + int(phone_h * 0.20), button_w + 2, int(phone_h * 0.14)), 2, 2)
        painter.drawRoundedRect(QRect(phone.right() - 1, phone.top() + int(phone_h * 0.40), button_w + 2, int(phone_h * 0.08)), 2, 2)

        painter.setPen(QPen(edge, 2))
        painter.setBrush(frame)
        painter.drawRoundedRect(phone, radius, radius)

        bezel = max(10, int(phone_w * 0.047))
        screen = phone.adjusted(bezel, int(bezel * 1.25), -bezel, -int(bezel * 1.25))
        screen_radius = radius * 0.7
        painter.setPen(Qt.NoPen)
        painter.setBrush(screen_color)
        painter.drawRoundedRect(screen, screen_radius, screen_radius)

        if live:
            clip = QPainterPath()
            clip.addRoundedRect(screen, screen_radius, screen_radius)
            painter.save()
            painter.setClipPath(clip)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            shot = self._screen_shot.scaled(screen.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            painter.drawPixmap(
                screen.center().x() - shot.width() // 2,
                screen.center().y() - shot.height() // 2,
                shot,
            )
            painter.fillRect(screen, QColor(0, 0, 0, SCREEN_PREVIEW_VEIL_ALPHA))
            painter.restore()

        speaker_w = int(phone_w * 0.12)
        painter.setBrush(edge)
        painter.drawRoundedRect(QRect(phone.center().x() - speaker_w // 2, phone.top() + int(bezel * 0.55), speaker_w, 4), 2, 2)

        if not self._idle_mascot.isNull():
            size = int(screen.width() * (0.56 if live else 0.62))
            mascot = self._idle_mascot.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.setOpacity(1.0 if live else 0.26)
            painter.drawPixmap(
                screen.center().x() - mascot.width() // 2,
                screen.center().y() - mascot.height() // 2,
                mascot,
            )
            painter.setOpacity(1.0)

        font = QFont("Segoe UI")
        if live:
            font.setPixelSize(17)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(title_color)
            painter.drawText(
                QRect(rect.left(), rect.bottom() - caption_height + 8, rect.width(), 24),
                Qt.AlignHCenter | Qt.AlignVCenter,
                self._title,
            )
            font.setPixelSize(14)
            font.setWeight(QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(caption)
            painter.drawText(
                QRect(rect.left(), rect.bottom() - caption_height + 33, rect.width(), 20),
                Qt.AlignHCenter | Qt.AlignVCenter,
                self._subtitle,
            )
            return
        font.setPixelSize(15)
        painter.setFont(font)
        painter.setPen(caption)
        painter.drawText(
            QRect(rect.left(), rect.bottom() - caption_height + 8, rect.width(), caption_height - 8),
            Qt.AlignHCenter | Qt.AlignVCenter,
            self._subtitle,
        )

    def _paint_product_image(self, painter, rect):
        shadow = QColor(0, 0, 0, 80)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shadow)
        image_rect = rect.adjusted(8, 6, -8, -58)
        target = image_rect.adjusted(42, 20, -42, -24)
        scaled = self._image.scaled(target.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        x = target.center().x() - scaled.width() // 2
        y = target.center().y() - scaled.height() // 2
        painter.drawPixmap(QPoint(x, y), scaled)

    def _paint_bar_mockup(self, painter, rect):
        shadow = QColor(0, 0, 0, 85)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(rect.adjusted(0, 12, 0, 12), 34, 34)

        phone_w = min(rect.width(), int(rect.height() * 0.53))
        phone_h = min(rect.height(), int(phone_w * 1.9))
        phone_x = rect.center().x() - phone_w // 2
        phone_y = rect.center().y() - phone_h // 2
        phone = QRect(phone_x, phone_y, phone_w, phone_h)

        painter.setBrush(self._device_color.darker(135))
        painter.setPen(QPen(QColor("#3A4653"), 2))
        painter.drawRoundedRect(phone, 32, 32)

        screen = phone.adjusted(14, 22, -14, -22)
        painter.setPen(QPen(QColor("#1F2A34"), 1))
        painter.setBrush(QColor("#101820"))
        painter.drawRoundedRect(screen, 22, 22)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#162736"))
        painter.drawRoundedRect(screen.adjusted(18, 28, -18, -screen.height() + 88), 10, 10)
        painter.setBrush(QColor("#213B4D"))
        for idx in range(5):
            y = screen.top() + 116 + idx * 46
            painter.drawRoundedRect(QRect(screen.left() + 22, y, screen.width() - 44, 24), 8, 8)

        speaker = QRect(phone.center().x() - 28, phone.top() + 9, 56, 5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#26313B"))
        painter.drawRoundedRect(speaker, 3, 3)

    def _paint_flip_mockup(self, painter, rect):
        shadow = QColor(0, 0, 0, 95)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(rect.adjusted(0, 12, 0, 12), 34, 34)

        phone_w = min(rect.width(), int(rect.height() * 0.54))
        phone_h = min(rect.height() - 34, int(phone_w * 1.86))
        phone_x = rect.center().x() - phone_w // 2
        phone_y = rect.center().y() - phone_h // 2 - 8
        phone = QRect(phone_x, phone_y, phone_w, phone_h)
        half_h = phone_h // 2
        top_half = QRect(phone.left(), phone.top(), phone_w, half_h + 4)
        bottom_half = QRect(phone.left(), phone.top() + half_h - 4, phone_w, half_h + 4)

        painter.setPen(QPen(QColor("#4C5967"), 2))
        painter.setBrush(self._device_color.darker(135))
        painter.drawRoundedRect(top_half, 30, 30)
        painter.drawRoundedRect(bottom_half, 30, 30)

        hinge = QRect(phone.left() + 12, phone.top() + half_h - 7, phone_w - 24, 14)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._device_color.darker(115))
        painter.drawRoundedRect(hinge, 7, 7)
        painter.setPen(QPen(QColor("#5C6A78"), 1))
        painter.drawLine(hinge.left() + 10, hinge.center().y(), hinge.right() - 10, hinge.center().y())

        outer_panel = QRect(top_half.left() + 18, top_half.top() + 22, top_half.width() - 36, int(top_half.height() * 0.36))
        painter.setPen(QPen(QColor("#273645"), 1))
        painter.setBrush(QColor("#0B1118"))
        painter.drawRoundedRect(outer_panel, 16, 16)
        painter.setBrush(QColor("#172A39"))
        painter.drawRoundedRect(outer_panel.adjusted(16, 14, -70, -outer_panel.height() + 44), 7, 7)
        painter.setBrush(QColor("#2A5364"))
        painter.drawRoundedRect(outer_panel.adjusted(16, 58, -26, -outer_panel.height() + 84), 6, 6)

        camera_x = outer_panel.right() - 44
        for y in (outer_panel.top() + 25, outer_panel.top() + 67):
            painter.setBrush(QColor("#05080C"))
            painter.setPen(QPen(QColor("#516274"), 1))
            painter.drawEllipse(QPoint(camera_x, y), 13, 13)
            painter.setBrush(QColor("#1A2F42"))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPoint(camera_x - 3, y - 3), 4, 4)

        inner_screen = bottom_half.adjusted(16, 20, -16, -22)
        painter.setPen(QPen(QColor("#1F2A34"), 1))
        painter.setBrush(QColor("#111B24"))
        painter.drawRoundedRect(inner_screen, 22, 22)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#183044"))
        painter.drawRoundedRect(inner_screen.adjusted(22, 26, -22, -inner_screen.height() + 74), 10, 10)
        painter.setBrush(QColor("#223D50"))
        for idx in range(3):
            y = inner_screen.top() + 116 + idx * 42
            painter.drawRoundedRect(QRect(inner_screen.left() + 24, y, inner_screen.width() - 48, 22), 7, 7)

        painter.setPen(QColor("#8B949E"))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        painter.drawText(outer_panel.adjusted(14, 8, -64, 0), Qt.AlignTop | Qt.AlignLeft, "Z Flip")


class DeviceValueCard(QFrame):
    def __init__(self, key, value, copy_callback, parent=None):
        super().__init__(parent)
        self.key = key
        self.value = value
        self.copy_callback = copy_callback
        self.setObjectName("DeviceInfoValueCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Copiar {key}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.copy_callback(self.key, self.value)
            event.accept()
            return
        super().mousePressEvent(event)


class AdbStatusWorker(QObject):
    """Worker que comprueba el estado ADB en un hilo secundario para no bloquear la UI."""
    result = Signal(list, bool, str, dict)   # (devices, adb_found, adb_path, modelos nuevos)

    def __init__(self, adb_path="", known_models=None):
        super().__init__()
        self.adb_path = adb_path
        self.known_models = set(known_models or ())

    def run(self):
        try:
            adb = self.adb_path or find_adb()
            if not adb:
                self.result.emit([], False, "", {})
                return
            devices = connected_adb_devices(adb, timeout=1)
            # El modelo solo se pregunta una vez por dispositivo (para el menú de elección).
            models = {}
            for serial in devices:
                if serial in self.known_models:
                    continue
                try:
                    proc = subprocess.run(
                        [adb, "-s", serial, "shell", "getprop", "ro.product.model"],
                        capture_output=True, timeout=2, **hidden_subprocess_kwargs(),
                    )
                    models[serial] = (proc.stdout or b"").decode("utf-8", "replace").strip()
                except Exception:
                    models[serial] = ""
            self.result.emit(devices, True, adb, models)
        except Exception:
            self.result.emit([], False, self.adb_path or "", {})


class StartDeviceWorker(QObject):
    finished = Signal(dict)

    def __init__(self, mobileapi_key="", adb_path="", capture_screen=False, preferred_serial=""):
        super().__init__()
        self.mobileapi_key = mobileapi_key or ""
        self._adb_path = adb_path or ""
        self._capture_screen = bool(capture_screen)
        self._preferred_serial = preferred_serial or ""

    def _battery_summary(self, text):
        if not text:
            return ""
        level = ""
        status = ""
        plugged = ""
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("level:"):
                level = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("status:"):
                status = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("powered:") or stripped.startswith("USB powered:") or stripped.startswith("AC powered:"):
                if stripped.endswith("true"):
                    plugged = "conectada"
        parts = []
        if level:
            parts.append(f"{level}%")
        if plugged:
            parts.append(plugged)
        elif status:
            parts.append(f"estado {status}")
        return " · ".join(parts)

    def run(self):
        result = {
            "connected": False,
            "status": "Sin dispositivo conectado",
            "title": "Dispositivo no conectado",
            "subtitle": "Conecta un dispositivo por ADB",
            "model": "",
            "manufacturer": "",
            "image_path": "",
            "image_source": "",
            "device_details": {},
            "logs_count": 0,
            "quota_warning": "",
            "error": "",
            "stale": False,
        }
        adb = self._adb_path or find_adb()
        if not adb:
            result["status"] = "ADB no encontrado"
            result["error"] = "ADB no encontrado"
            self.finished.emit(result)
            return

        devices = connected_adb_devices(adb)
        if not devices:
            self.finished.emit(result)
            return
        serial, _error = pick_device_serial(devices, self._preferred_serial)
        if not serial:
            result.update({
                "connected": True,
                "status": f"{len(devices)} dispositivos conectados",
                "title": "Varios dispositivos",
                "subtitle": "Elige uno en el menú «⋮» o pulsando el estado de la barra superior",
            })
            self.finished.emit(result)
            return

        def adb_cmd(*args, timeout=4, binary=False):
            cmd = [adb, "-s", serial]
            cmd.extend(args)
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                **hidden_subprocess_kwargs(),
            )
            if proc.returncode != 0:
                return b"" if binary else ""
            return proc.stdout if binary else proc.stdout.decode("utf-8", errors="replace").strip()

        try:
            props_output = adb_cmd(
                "shell",
                "printf 'manufacturer=%s\\nmodel=%s\\nproduct_code=%s\\ndevice=%s\\nproduct=%s\\nsoc=%s\\nandroid=%s\\n' "
                "\"$(getprop ro.product.manufacturer)\" "
                "\"$(getprop ro.product.model)\" "
                "\"$(getprop ril.product_code)\" "
                "\"$(getprop ro.product.device)\" "
                "\"$(getprop ro.product.name)\" "
                "\"$(getprop ro.soc.model)\" "
                "\"$(getprop ro.build.version.release)\"; "
                "wm size | sed 's/^/screen=/'; wm density | sed 's/^/density=/'",
                timeout=3,
            )
            props = {}
            for line in props_output.splitlines():
                key, sep, value = line.partition("=")
                if sep:
                    props[key.strip()] = value.strip()
            manufacturer = props.get("manufacturer", "").title()
            model = props.get("model", "")
            product_code = props.get("product_code", "")
            device_name = props.get("device", "")
            product_name = props.get("product", "")
            soc = props.get("soc", "")
            android_version = props.get("android", "")
            screen_size = props.get("screen", "")
            density = props.get("density", "")
            battery = adb_cmd("shell", "dumpsys", "battery", timeout=2)
            logs_output = adb_cmd(
                "shell",
                _remote_find_command(active_profile()),
                timeout=3,
            ) if active_profile().remote_dir else ""
        except Exception as exc:
            result["error"] = str(exc)
            self.finished.emit(result)
            return

        screen_png = b""
        if self._capture_screen:
            try:
                screen_png = adb_cmd("exec-out", "screencap", "-p", timeout=6, binary=True)
            except Exception:
                screen_png = b""

        label = " ".join(part for part in (manufacturer, model) if part).strip() or serial
        subtitle = f"Android {android_version} · {serial}" if android_version else serial
        logs_count = len([line for line in logs_output.splitlines() if line.strip().endswith(".log")])
        # Las llamadas extra a connected_adb_devices() (2ª y 3ª) se eliminan:
        # si los comandos ADB anteriores respondieron con éxito, el device está activo.
        image_meta = None
        try:
            image_meta = resolve_device_image(manufacturer, model, self.mobileapi_key)
        except Exception:
            image_meta = None
        api_warning = ""
        if (image_meta or {}).get("temporary"):
            api_warning = (image_meta or {}).get("reason") or "MobileAPI.dev no está disponible temporalmente."
        result.update({
            "connected": True,
            "status": "Conectado",
            "title": (image_meta or {}).get("device_name") or label,
            "subtitle": subtitle,
            "model": model,
            "manufacturer": manufacturer,
            "image_path": (image_meta or {}).get("image_path") or "",
            "image_source": (image_meta or {}).get("image_source") or "",
            "device_details": {
                "Fabricante": manufacturer,
                "Modelo ADB": model,
                "Nombre": (image_meta or {}).get("device_name") or label,
                "Serial ADB": serial,
                "Android": android_version,
                "Código producto": product_code,
                "Dispositivo": device_name,
                "Producto": product_name,
                "SoC": soc,
                "Pantalla": screen_size.replace("Physical size:", "").strip(),
                "Densidad": density.replace("Physical density:", "").strip(),
                "Batería": self._battery_summary(battery),
                "Logs disponibles": str(logs_count),
                **{str(k): str(v) for k, v in ((image_meta or {}).get("specs") or {}).items()},
                **({"Imagen": (image_meta or {}).get("reason")} if (image_meta or {}).get("reason") else {}),
            },
            "mobileapi_device": (image_meta or {}).get("raw_device") or {},
            "logs_count": logs_count,
            "quota_warning": api_warning,
            "quota_exhausted": bool((image_meta or {}).get("quota_exhausted")),
            "serial": serial,
            "screen_png": screen_png,
            "screen_captured": self._capture_screen,
        })
        self.finished.emit(result)


class ScreenHostFrame(QFrame):
    """QFrame transparente para WM_NCHITTEST en el margen de resize de la ventana.

    Al llamar a screen_host.winId() para embeber scrcpy, Qt crea un HWND nativo
    que intercepta WM_NCHITTEST en toda el área del widget.  Si esa área cubre
    los ≤8 px del borde donde viven los handles de resize, Windows nunca envía
    el mensaje a la ventana principal y el drag/resize queda bloqueado aunque
    WS_THICKFRAME siga presente.

    Devolviendo HTTRANSPARENT (-1) para esas posiciones, Windows reenvía el
    mensaje al padre, que lo gestiona correctamente en native_hit_test.
    """

    _WM_NCHITTEST = 0x0084
    _HTTRANSPARENT = -1
    _RESIZE_MARGIN = 8

    def nativeEvent(self, event_type, message):
        if os.name == "nt":
            try:
                msg = _MSG.from_address(int(message))
                if msg.message == self._WM_NCHITTEST:
                    lp = int(msg.lParam)
                    gx = _signed_word(lp)
                    gy = _signed_word(lp >> 16)
                    top = self.window()
                    if top is not None:
                        fg = top.frameGeometry()
                        rx = gx - fg.left()
                        ry = gy - fg.top()
                        m = self._RESIZE_MARGIN
                        if rx < m or rx >= fg.width() - m or ry < m or ry >= fg.height() - m:
                            return True, self._HTTRANSPARENT
            except Exception:
                pass
        return super().nativeEvent(event_type, message)


class ScrcpyLoadingOverlay(QWidget):
    """Overlay de carga que cubre screen_host mientras scrcpy se está conectando.

    Se pinta entero en paintEvent (sin widgets hijo) para evitar parpadeos.
    El spinner es un arco rotatorio dibujado con QPainter.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(20)          # ~50 fps
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        if parent:
            self.setGeometry(parent.rect())
            self.raise_()

    def _tick(self):
        self._angle = (self._angle + 5) % 360
        self.update()

    def stop(self):
        self._timer.stop()
        self.hide()
        self.deleteLater()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w // 2, h // 2

        # Fondo
        p.fillRect(self.rect(), QColor("#101214"))

        # Silueta de teléfono (bordes redondeados + speaker + botón home)
        phone_w, phone_h = 38, 64
        px = cx - phone_w // 2
        py = cy - phone_h // 2 - 28
        phone_rect = QRect(px, py, phone_w, phone_h)
        pen = QPen(QColor("#3A4050"), 2)
        p.setPen(pen)
        p.setBrush(QColor("#181C22"))
        p.drawRoundedRect(phone_rect, 7, 7)
        # Speaker
        p.setPen(QPen(QColor("#3A4050"), 2))
        sp_w = 14
        p.drawLine(cx - sp_w // 2, py + 8, cx + sp_w // 2, py + 8)
        # Pantalla interior
        screen_margin = 5
        p.setBrush(QColor("#101214"))
        p.setPen(Qt.NoPen)
        p.drawRect(px + screen_margin, py + 16,
                   phone_w - screen_margin * 2, phone_h - 28)
        # Botón home
        p.setPen(QPen(QColor("#3A4050"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(cx - 4, py + phone_h - 11, 8, 8)

        # Arco spinner — fondo (track)
        r = 18
        arc_rect = QRect(cx - r, cy + 10, r * 2, r * 2)
        p.setPen(QPen(QColor("#1E2128"), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(arc_rect, 0, 360 * 16)

        # Arco spinner — progreso
        span = 260 * 16
        pen_arc = QPen(QColor("#4EC9B0"), 3, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen_arc)
        p.drawArc(arc_rect, (90 - self._angle) * 16, -span)

        # Texto
        p.setPen(QColor("#5A6070"))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRect(cx - 90, cy + r + 18, 180, 20),
                   Qt.AlignCenter, "Conectando pantalla...")
        p.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setWindowTitle(APP_NAME)
        icon_path = resource_path(APP_MASCOT_PATH)
        if not os.path.exists(icon_path):
            icon_path = resource_path(APP_ICON_PATH)
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1280, 760)
        self._chrome_title_bar = None
        self._chrome_repair_timer = None
        self.settings         = QSettings("Charmie", APP_SETTINGS_NAME)
        migrate_settings(self.settings)
        migrate_local_data()
        self.theme_base_dir   = os.path.dirname(os.path.abspath(__file__))
        self.theme_key        = str(self.settings.value("theme", DEFAULT_THEME_KEY) or DEFAULT_THEME_KEY)
        self.available_themes = available_themes(self.theme_base_dir)
        self.current_theme    = get_theme(self.theme_key, self.theme_base_dir)
        self._restore_profile()
        self.facade           = EngineFacade()
        self.records          = []
        self.api_calls        = []
        self.login_history    = []
        self.current_session_user = ""
        self.live_thread      = None
        self.live_worker      = None
        self.live_stop        = threading.Event()
        self.scrcpy_process   = None
        self.scrcpy_hwnd      = 0
        self.scrcpy_title     = ""
        self.scrcpy_embedded  = False
        self.scrcpy_attach_attempts = 0
        self.scrcpy_aspect    = None
        self._inspect_overlay = None
        self._screen_fit_guard = False
        self._window_icon_handles = []
        self.line_buf         = ""
        self.search_matches   = []
        self.search_pos       = -1
        self.calls_search_matches = []
        self.calls_search_pos = -1
        self.auto_scroll_enabled = self._setting_bool("auto_scroll", True)
        self.meta_visible     = self._setting_bool("show_meta", False)
        self.word_wrap_enabled = self._setting_bool("word_wrap", True)
        self.raw_json_enabled = self._setting_bool("raw_json_view", False)
        self.calls_auto_width = 0
        self._calls_longest_px = 0   # max px de endpoint visto hasta ahora
        self._calls_fit_count  = 0   # nº de calls ya evaluadas en _fit_calls_panel_width
        self._api_calls_signature = ()
        self._auto_scroll_pending = False
        self._auto_scroll_settle_attempts = 0
        self._auto_scroll_sticky_bottom = False
        self._auto_scroll_follow_until = 0.0
        self._auto_scroll_smooth_started = False
        self._wheel_scroll_targets = {}
        self.scroll_animations = []
        self.log_model        = LogListModel()
        self.api_model        = ApiListModel()
        self.start_overlay    = None
        self.start_device_thread = None
        self.start_device_worker = None
        self.start_device_refresh_running = False
        self.activity_buttons = []
        self._search_buttons = []
        # Dispositivo elegido cuando hay varios conectados (se recuerda entre sesiones).
        self.selected_device_serial = str(self.settings.value("device_serial", "") or "")
        self._known_devices = []
        self._device_models = {}
        self.app_actions = AppActionsController(self)
        self.screen_recorder = ScreenRecorder(self, find_scrcpy)
        self._build_ui()
        enable_native_resize(self)
        self._schedule_chrome_repair()
        self._restore_persistent_ui()
        self.start_device_timer = QTimer(self)
        self.start_device_timer.setInterval(2500)
        self.start_device_timer.timeout.connect(self.refresh_start_device_preview)
        self.adb_status_timer = QTimer(self)
        self.adb_status_timer.setInterval(1600)
        self.adb_status_timer.timeout.connect(self.refresh_adb_title_status)
        self.adb_status_timer.start()
        self.auto_scroll_timer = QTimer(self)
        self.auto_scroll_timer.setSingleShot(True)
        self.auto_scroll_timer.setInterval(45)
        self.auto_scroll_timer.timeout.connect(self._finish_auto_scroll_bottom)
        self.log_view.verticalScrollBar().rangeChanged.connect(self._on_log_scroll_range_changed)
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(140)
        self.filter_timer.timeout.connect(self._apply_filter_now)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(120)
        self.search_timer.timeout.connect(self._update_search_now)
        self.calls_search_timer = QTimer(self)
        self.calls_search_timer.setSingleShot(True)
        self.calls_search_timer.setInterval(150)
        self.calls_search_timer.timeout.connect(self.apply_calls_search)
        self.layout_timer = QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.setInterval(60)
        self.layout_timer.timeout.connect(self._refresh_log_layout)
        self.scrcpy_resize_timer = QTimer(self)
        self.scrcpy_resize_timer.setSingleShot(True)
        self.scrcpy_resize_timer.setInterval(70)
        self.scrcpy_resize_timer.timeout.connect(self._resize_embedded_scrcpy)
        self.scrcpy_watchdog_timer = QTimer(self)
        self.scrcpy_watchdog_timer.setInterval(1500)
        self.scrcpy_watchdog_timer.timeout.connect(self._check_scrcpy_alive)
        self._screen_refit_force = False
        self.screen_refit_timer = QTimer(self)
        self.screen_refit_timer.setSingleShot(True)
        self.screen_refit_timer.setInterval(45)
        self.screen_refit_timer.timeout.connect(self._refit_embedded_screen)
        self._start_clock()
        QTimer.singleShot(0, self.refresh_adb_title_status)
        self.find_shortcut = QShortcut(QKeySequence.Find, self)
        self.find_shortcut.setContext(Qt.ApplicationShortcut)
        self.find_shortcut.activated.connect(self.show_context_search)
        self.find_shortcut.activatedAmbiguously.connect(self.show_context_search)
        QApplication.instance().installEventFilter(self)
        QTimer.singleShot(0, self.show_start_screen)

    def _setting_bool(self, key, default):
        value = self.settings.value(key, default)
        if isinstance(value, bool):
            return value
        if value is None:
            return bool(default)
        return str(value).strip().lower() in ("1", "true", "yes", "on", "si", "sí")

    def _restore_persistent_ui(self):
        geometry = self.settings.value("window_geometry")
        if geometry:
            self.restoreGeometry(geometry)
        splitter_state = self.settings.value("main_splitter")
        if splitter_state and hasattr(self, "main_splitter"):
            self.main_splitter.restoreState(splitter_state)
        if hasattr(self, "calls_panel"):
            self.calls_panel.setVisible(self._setting_bool("calls_panel_visible", True))
            QTimer.singleShot(0, lambda: self._schedule_fit_calls_panel(force=True))
        self._update_activity_states()
        self._sync_menu_actions()

    def _save_persistent_ui(self):
        self.settings.setValue("theme", self.theme_key)
        self.settings.setValue("word_wrap", bool(self.wrap_check.isChecked()))
        self.settings.setValue("show_meta", bool(self.meta_check.isChecked()))
        self.settings.setValue("raw_json_view", bool(self.raw_json_check.isChecked()))
        self.settings.setValue("auto_scroll", bool(self.auto_scroll_check.isChecked()))
        self.settings.setValue("calls_panel_visible", bool(self.calls_panel.isVisible()))
        self.settings.setValue("screen_panel_visible", bool(self.screen_panel.isVisible()))
        self.settings.setValue("window_geometry", self.saveGeometry())
        if hasattr(self, "main_splitter"):
            self.settings.setValue("main_splitter", self.main_splitter.saveState())
        self.settings.sync()

    def apply_theme(self, theme_key, persist=True):
        self.available_themes = available_themes(self.theme_base_dir)
        self.current_theme = get_theme(theme_key, self.theme_base_dir)
        self.theme_key = self.current_theme.key
        apply_app_theme(QApplication.instance(), self, self.current_theme)
        reset_color_cache()
        self._refresh_theme_sensitive_ui()
        for attr in ("log_delegate", "api_delegate"):
            delegate = getattr(self, attr, None)
            if delegate and hasattr(delegate, "clear_size_cache"):
                delegate.clear_size_cache()
        for attr in ("log_view", "api_view"):
            view = getattr(self, attr, None)
            if view is not None:
                view.viewport().update()
        if hasattr(self, "theme_combo"):
            idx = self.theme_combo.findData(self.theme_key)
            if idx >= 0 and self.theme_combo.currentIndex() != idx:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(idx)
                self.theme_combo.blockSignals(False)
        self._sync_menu_actions()
        if persist:
            self.settings.setValue("theme", self.theme_key)
            self.settings.sync()

    def _theme_color(self, key, fallback="#000000"):
        return self.current_theme.color(key, fallback) if hasattr(self, "current_theme") else fallback

    def _contrast_text_for(self, color_key, light="#0F172A", dark="#F8FBFF"):
        color = QColor(self._theme_color(color_key, "#1E1E1E"))
        if not color.isValid():
            return dark
        luminance = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255
        return light if luminance > 0.58 else dark

    def _theme_rgba(self, color_key, alpha, fallback="#000000"):
        color = QColor(self._theme_color(color_key, fallback))
        if not color.isValid():
            color = QColor(fallback)
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {int(alpha)})"

    def _search_button_qss(self):
        text = self._theme_color("text", "#D4D4D4")
        muted = self._theme_color("muted", "#808080")
        accent = self._theme_color("accent", "#4EC9B0")
        hover_text = self._contrast_text_for("selection")
        return (
            f"QPushButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; "
            f"color: {muted}; font-family: Segoe UI; font-size: 8pt; font-weight: 700; padding: 0; }}"
            f"QPushButton:hover {{ background: {self._theme_color('panel', '#1F2125')}; color: {text}; }}"
            f"QPushButton:checked {{ background: {self._theme_rgba('accent', 58, '#4EC9B0')}; "
            f"border-color: {accent}; color: {hover_text}; }}"
        )

    def _calls_search_qss(self):
        text = self._theme_color("text", "#D4D4D4")
        muted = self._theme_color("muted", "#808080")
        border = self._theme_color("border", "#34343A")
        selection = self._theme_color("selection", "#264F78")
        return (
            f"QFrame#CallsSearchBar {{ background: {self._theme_color('window', '#17191A')}; "
            f"border: 1px solid {border}; border-radius: 8px; }}"
            f"QLineEdit {{ background: transparent; border: 0; padding: 3px 4px; color: {text}; "
            f"font-family: Segoe UI; font-size: 9.5pt; selection-background-color: {selection}; }}"
            f"QLineEdit:focus {{ border-color: {self._theme_color('accent', '#4EC9B0')}; }}"
            f"QLabel {{ background: transparent; color: {muted}; font-family: Segoe UI; font-size: 8pt; }}"
        )

    def _scroll_overlay_qss(self):
        text = self._theme_color("text", "#D4D4D4")
        accent = self._theme_color("accent", "#4EC9B0")
        border = self._theme_color("border", "#34343A")
        return (
            "QFrame#FloatingScrollControls { background: transparent; border: none; }"
            f"QPushButton {{ background: {self._theme_rgba('card', 220, '#202124')}; border: 1px solid {border}; "
            f"border-radius: 14px; color: {text}; font-family: Segoe UI; font-size: 11pt; "
            f"font-weight: 700; padding: 0; }}"
            f"QPushButton:hover {{ background: {self._theme_rgba('selection', 235, '#264F78')}; "
            f"border-color: {accent}; color: {text}; }}"
            f"QPushButton:pressed {{ background: {self._theme_rgba('accent', 78, '#4EC9B0')}; }}"
        )

    def _apply_runtime_theme_styles(self):
        if not hasattr(self, "current_theme"):
            return
        window = self._theme_color("window", "#1E1E1E")
        panel = self._theme_color("panel", "#252526")
        card = self._theme_color("card", "#202124")
        input_bg = self._theme_color("input", "#3C3C3C")
        text = self._theme_color("text", "#D4D4D4")
        muted = self._theme_color("muted", "#808080")
        meta = self._theme_color("meta", "#9CDCFE")
        accent = self._theme_color("accent", "#4EC9B0")
        border = self._theme_color("border", "#34343A")
        selection = self._theme_color("selection", "#264F78")
        contrast_panel = self._contrast_text_for("panel")
        contrast_window = self._contrast_text_for("window")

        accent_soft = self._theme_rgba("accent", 40, "#54DDC1")
        if hasattr(self, "activity_bar"):
            self.activity_bar.setStyleSheet(f"""
                QFrame#ActivityBar {{
                    background: {window};
                    border-right: 1px solid {border};
                }}
                QFrame#ActivitySeparator {{
                    background: {border};
                    border: 0;
                    margin: 0 4px;
                }}
                QPushButton#ActivityButton {{
                    background: transparent;
                    border: 0;
                    border-radius: 10px;
                    padding: 0;
                }}
                QPushButton#ActivityButton:hover {{
                    background: {panel};
                }}
                QPushButton#ActivityButton:checked {{
                    background: {accent_soft};
                }}
            """)
        if hasattr(self, "top_block"):
            self.top_block.setStyleSheet(f"""
                QFrame#TopBlock {{
                    background: {panel};
                    border-bottom: 1px solid {border};
                }}
                QFrame#WindowTitleBar {{
                    background: transparent;
                    border: 0;
                }}
                QWidget#TitleGroup, QWidget#BrandBox {{
                    background: transparent;
                }}
                QPushButton#WindowIconButton {{
                    background: transparent;
                    border: 0;
                    border-radius: 8px;
                    padding: 0;
                }}
                QPushButton#WindowIconButton:hover {{
                    background: {card};
                }}
                QFrame#MainToolbar {{
                    background: transparent;
                    border: 0;
                    border-top: 1px solid {border};
                }}
                QLineEdit#ToolFilter {{
                    background: {window};
                    border: 1px solid {border};
                    border-radius: 8px;
                    padding: 0 8px;
                    color: {text};
                    font-family: Segoe UI;
                    font-size: 9.5pt;
                }}
                QLineEdit#ToolFilter:focus {{
                    border-color: {accent};
                }}
                QPushButton#ToolButton {{
                    background: transparent;
                    border: 1px solid transparent;
                    border-radius: 8px;
                    padding: 0 10px;
                    color: {muted};
                    font-family: Segoe UI;
                    font-size: 9.5pt;
                    font-weight: 600;
                }}
                QPushButton#ToolButton:hover {{
                    background: {window};
                    color: {text};
                }}
                QPushButton#ToolButton:checked {{
                    background: {accent_soft};
                    color: {accent};
                }}
            """)
        if hasattr(self, "title_menu_bar"):
            menu_style = f"""
                QMenuBar {{
                    background: transparent;
                    color: {contrast_window};
                    border: 0;
                    font-family: Segoe UI;
                    font-size: 9pt;
                }}
                QMenuBar::item {{
                    background: transparent;
                    color: {contrast_window};
                    padding: 5px 10px;
                    border-radius: 6px;
                }}
                QMenuBar::item:selected {{
                    background: {panel};
                    color: {text};
                }}
                QMenu {{
                    background: {card};
                    color: {text};
                    border: 1px solid {border};
                    border-radius: 8px;
                    padding: 6px;
                    font-family: Segoe UI;
                    font-size: 9pt;
                }}
                QMenu::separator {{
                    height: 1px;
                    background: {border};
                    margin: 6px 4px;
                }}
                QMenu::item {{
                    padding: 6px 92px 6px 22px;
                    border-radius: 5px;
                    background: transparent;
                }}
                QMenu::item:selected {{
                    background: {selection};
                    color: {text};
                }}
                QMenu::item:disabled {{
                    color: {muted};
                }}
            """
            self.title_menu_bar.setStyleSheet(menu_style)
        if hasattr(self, "calls_panel"):
            self.calls_panel.setStyleSheet(f"background: {panel};")
        if hasattr(self, "footer_bar"):
            self.footer_bar.setStyleSheet(f"background: {panel}; border-top: 1px solid {border};")
        if hasattr(self, "screen_panel"):
            self.screen_panel.setStyleSheet(f"background: {panel}; border-left: 1px solid {border};")
        if hasattr(self, "screen_host"):
            self.screen_host.setStyleSheet(f"background: {input_bg}; border: 1px solid {border};")
        if hasattr(self, "brand_box"):
            self.brand_box.setStyleSheet("background: transparent;")
        if hasattr(self, "brand_title"):
            self.brand_title.setStyleSheet(
                f"background: transparent; color: {contrast_panel}; font-family: Segoe UI; "
                "font-size: 14pt; font-weight: 700; letter-spacing: 0;"
            )
        if hasattr(self, "brand_subtitle"):
            self.brand_subtitle.setStyleSheet(
                f"background: transparent; color: {muted}; font-family: Segoe UI; "
                "font-size: 6.5pt; font-weight: 700; letter-spacing: 1px;"
            )
        if hasattr(self, "status_label"):
            self.status_label.setStyleSheet(f"color: {muted}; font-family: Segoe UI; font-size: 9pt;")
        if hasattr(self, "calls_search_overlay"):
            self.calls_search_overlay.setStyleSheet(self._calls_search_qss())
        for button in getattr(self, "_search_buttons", []):
            button.setStyleSheet(self._search_button_qss())
        for overlay_name in ("log_scroll_overlay", "calls_scroll_overlay"):
            overlay = getattr(self, overlay_name, None)
            if overlay is not None:
                overlay.setStyleSheet(self._scroll_overlay_qss())
        _ = meta

    def _function_icon(self, name, size=32):
        svg_path = resource_path(FUNCTION_ICON_SVG_DIR, f"{name}.svg")
        if os.path.exists(svg_path):
            icon = QIcon(svg_path)
            if not icon.isNull():
                return icon
        png_path = resource_path(FUNCTION_ICON_PNG_DIR, f"{size}px", f"{name}_{size}.png")
        return QIcon(png_path) if os.path.exists(png_path) else QIcon()

    def _refresh_theme_sensitive_ui(self):
        self._apply_runtime_theme_styles()
        if hasattr(self, "brand_title"):
            text_color = self._contrast_text_for("panel")
            accent_color = self._theme_color("accent", "#4EC9B0")
            self.brand_title.setText(
                f"<span style='color:{text_color}'>Charm</span><span style='color:{accent_color}'>ie</span>"
            )
        muted_color = self._theme_color("muted", "#8B9197")
        accent_color = self._theme_color("accent", "#54DDC1")
        for button in getattr(self, "activity_buttons", []):
            icon_name = button.property("line_icon_name")
            if icon_name:
                button.setIcon(toggle_icon(str(icon_name), muted_color, accent_color, 22))
        for button, icon_name, checkable, icon_size in getattr(self, "_tool_icons", []):
            if checkable:
                button.setIcon(toggle_icon(icon_name, muted_color, accent_color, icon_size))
            else:
                button.setIcon(line_icon(icon_name, muted_color, icon_size))
        if hasattr(self, "_filter_icon_action"):
            self._filter_icon_action.setIcon(line_icon("filter", muted_color, 16))
        if hasattr(self, "login_history_btn"):
            self.login_history_btn.setIcon(line_icon("clock", muted_color, 16))

    def _populate_theme_combo(self):
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        builtin_order = {DEFAULT_THEME_KEY: 0, "light": 1}
        for key, theme in sorted(self.available_themes.items(), key=lambda item: (builtin_order.get(item[0], 99), item[1].name.lower())):
            self.theme_combo.addItem(theme.name, key)
        idx = self.theme_combo.findData(self.theme_key)
        self.theme_combo.setCurrentIndex(max(0, idx))
        self.theme_combo.blockSignals(False)

    def _on_theme_changed(self, index):
        key = self.theme_combo.itemData(index)
        if key:
            self.apply_theme(str(key), persist=True)

    # ── Build UI ──────────────────────────────────────────────────────────────
    def _build_ui(self):
        self.apply_theme(self.theme_key, persist=False)
        central = QWidget()
        outer_layout = QVBoxLayout(central)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)
        # ── Bloque superior: barra de título integrada + filtros ───────────
        top_block = QFrame()
        top_block.setObjectName("TopBlock")
        self.top_block = top_block
        self.main_header = top_block
        top_layout = QVBoxLayout(top_block)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(0)
        top_layout.addWidget(self._build_window_title_bar())
        # Si la ventana es estrecha, los metadatos bajan a una fila propia dentro del bloque.
        self.meta_row_container = QWidget()
        self.meta_row_container.setObjectName("MetaRowContainer")
        self.meta_row_container.setStyleSheet("background: transparent; border: 0;")
        meta_row = QHBoxLayout(self.meta_row_container)
        self.meta_row = meta_row
        meta_row.setContentsMargins(0, 0, 0, 8)
        meta_row.setSpacing(0)
        meta_row.addStretch(1)
        meta_row.addStretch(1)
        self.meta_row_container.hide()
        top_layout.addWidget(self.meta_row_container)
        self.meta_inline = True
        outer_layout.addWidget(top_block)

        root_layout = QHBoxLayout()
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        outer_layout.addLayout(root_layout, 1)
        self.setCentralWidget(central)

        root_layout.addWidget(self._build_activity_bar())
        content_layout = QVBoxLayout()
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        root_layout.addLayout(content_layout, 1)
        QTimer.singleShot(0, self._update_header_meta_layout)

        # ── Toolbar ───────────────────────────────────────────────────────
        toolbar = QFrame()
        toolbar.setObjectName("MainToolbar")
        self.main_toolbar = toolbar
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(14, 7, 14, 8)
        tb.setSpacing(8)
        self._tool_icons = []  # (botón, nombre de icono, con estado marcado, tamaño)

        self.filter_edit = QLineEdit()
        self.filter_edit.setObjectName("ToolFilter")
        self.filter_edit.setFixedWidth(260)
        self.filter_edit.setFixedHeight(32)
        self.filter_edit.setPlaceholderText("Filtrar registros…")
        self._filter_icon_action = self.filter_edit.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.filter_edit.textChanged.connect(self.schedule_filter)
        tb.addWidget(self.filter_edit)

        self.count_label = QLabel("0 eventos")
        self.count_label.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 9pt;")
        tb.addWidget(self.count_label)
        tb.addSpacing(8)

        search_btn = self._tool_button("search", "Buscar en el panel activo (Ctrl+F)")
        search_btn.clicked.connect(self.show_context_search)
        tb.addWidget(search_btn)

        tb.addSpacing(10)
        # Resaltar el bloque petición→respuesta de la llamada API al pasar el ratón
        self.hover_block_btn = self._tool_button(
            "calls",
            "Resaltar el bloque (petición→respuesta) de una llamada API al pasar el ratón por el log",
            text="API",
            checkable=True,
        )
        self.hover_highlight_enabled = self._setting_bool("hover_highlight_api", False)
        self.hover_block_btn.setChecked(self.hover_highlight_enabled)
        self.hover_block_btn.toggled.connect(self.toggle_hover_highlight)
        tb.addWidget(self.hover_block_btn)

        # Filtros rápidos: nivel (avisos+errores / solo errores) y líneas marcadas
        self.warn_filter_btn = self._tool_button(
            "warning", "Ver solo avisos y errores", text="Avisos", checkable=True
        )
        self.warn_filter_btn.toggled.connect(lambda on: self._on_level_filter_toggled("warn", on))
        tb.addWidget(self.warn_filter_btn)
        self.error_filter_btn = self._tool_button(
            "error", "Ver solo errores", text="Errores", checkable=True
        )
        self.error_filter_btn.toggled.connect(lambda on: self._on_level_filter_toggled("error", on))
        tb.addWidget(self.error_filter_btn)
        self.marked_filter_btn = self._tool_button(
            "bookmark",
            "Ver solo las líneas marcadas (Ctrl+B marca; F2 / Mayús+F2 salta entre marcas)",
            text="Marcadas",
            checkable=True,
        )
        self.marked_filter_btn.toggled.connect(self._on_marked_filter_toggled)
        tb.addWidget(self.marked_filter_btn)
        for seq, slot in (("Ctrl+B", self.toggle_log_mark), ("F2", self.next_log_mark),
                          ("Shift+F2", self.prev_log_mark)):
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(slot)

        # Filtro por rango de hora (inicio–fin)
        self.time_filter_btn = self._tool_button(
            "clock", "Mostrar solo el log entre una hora de inicio y una de fin", checkable=True
        )
        self.time_filter_btn.toggled.connect(self.toggle_time_filter)
        tb.addWidget(self.time_filter_btn)
        self.time_start_edit = QTimeEdit()
        self.time_start_edit.setDisplayFormat("HH:mm:ss")
        self.time_start_edit.setToolTip("Hora de inicio")
        self.time_start_edit.setTime(QTime(0, 0, 0))
        self.time_start_edit.timeChanged.connect(self._on_time_filter_changed)
        tb.addWidget(self.time_start_edit)
        self.time_dash_label = QLabel("–")
        tb.addWidget(self.time_dash_label)
        self.time_end_edit = QTimeEdit()
        self.time_end_edit.setDisplayFormat("HH:mm:ss")
        self.time_end_edit.setToolTip("Hora de fin")
        self.time_end_edit.setTime(QTime(23, 59, 59))
        self.time_end_edit.timeChanged.connect(self._on_time_filter_changed)
        tb.addWidget(self.time_end_edit)
        for _w in (self.time_start_edit, self.time_dash_label, self.time_end_edit):
            _w.setVisible(False)

        self.file_label = QLabel("—")
        self.file_label.setVisible(False)

        self.theme_combo = QComboBox()
        self.theme_combo.setFixedWidth(130)
        self.theme_combo.setToolTip("Cambiar tema visual. Los temas JSON personalizados se cargan desde la carpeta themes.")
        self._populate_theme_combo()
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.theme_combo.setVisible(False)

        tb.addStretch(1)
        self.clear_button = self._tool_button("trash", "Vaciar el log cargado (Ctrl+Shift+L)", text="Limpiar")
        self.clear_button.clicked.connect(self.clear)
        tb.addWidget(self.clear_button)

        self.auto_scroll_check = QCheckBox()
        self.auto_scroll_check.setChecked(bool(self.auto_scroll_enabled))
        self.auto_scroll_check.toggled.connect(self.toggle_auto_scroll)

        self.wrap_check = QCheckBox()
        self.wrap_check.setChecked(bool(self.word_wrap_enabled))
        self.wrap_check.toggled.connect(self.toggle_word_wrap)

        self.raw_json_check = QCheckBox()
        self.raw_json_check.setToolTip("Muestra JSON en bruto, sin adaptar ni truncar")
        self.raw_json_check.setChecked(bool(self.raw_json_enabled))
        self.raw_json_check.toggled.connect(self.toggle_raw_json)

        self.meta_check = QCheckBox()
        self.meta_check.setChecked(bool(self.meta_visible))
        self.meta_check.toggled.connect(self.toggle_meta)

        top_layout.addWidget(toolbar)

        # ── Splitter: llamadas | log ───────────────────────────────────────
        splitter = QSplitter()
        self.main_splitter = splitter
        splitter.splitterMoved.connect(self._on_splitter_moved)
        content_layout.addWidget(splitter, 1)

        # Panel de llamadas
        self.calls_panel = QWidget()
        self.calls_panel.setObjectName("CallsPanel")
        self.calls_panel.setMinimumWidth(CALLS_PANEL_MIN_WIDTH)
        calls_layout = QVBoxLayout(self.calls_panel)
        calls_layout.setContentsMargins(12, 12, 8, 8)
        calls_layout.setSpacing(10)
        calls_header = QHBoxLayout()
        calls_header.setSpacing(8)
        calls_title = QLabel("Llamadas")
        calls_title.setObjectName("PanelTitle")
        self.calls_title_label = calls_title
        calls_header.addWidget(calls_title)
        self.api_count_label = QLabel("0")
        self.api_count_label.setObjectName("PanelCount")
        calls_header.addWidget(self.api_count_label)
        calls_header.addStretch(1)
        self.export_calls_btn = self._panel_button(
            "export", "Exportar las llamadas visibles a HAR o a una colección Postman", text=" Exportar"
        )
        self.export_calls_btn.clicked.connect(self._open_export_calls_menu)
        calls_header.addWidget(self.export_calls_btn)
        calls_layout.addLayout(calls_header)
        self.calls_search_overlay = self._build_calls_search_bar()
        calls_layout.addWidget(self.calls_search_overlay)
        self.api_view = QListView()
        self.api_view.setModel(self.api_model)
        self.api_view.setItemDelegate(ApiDelegate(self.api_view))
        self.api_view.setUniformItemSizes(True)
        self.api_view.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.api_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.api_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.api_view.setMouseTracking(True)
        self.api_view.viewport().setMouseTracking(True)
        self.api_view.clicked.connect(self.open_api_detail)
        self.api_view.customContextMenuRequested.connect(self.open_api_menu)
        self.api_view.installEventFilter(self)
        self.api_view.viewport().installEventFilter(self)
        self.api_view.verticalScrollBar().installEventFilter(self)
        self.calls_scroll_overlay = self._build_scroll_overlay(
            self.api_view,
            self.scroll_calls_top,
            self.scroll_calls_bottom,
            "Inicio de llamadas",
            "Final de llamadas",
        )
        calls_layout.addWidget(self.api_view)
        splitter.addWidget(self.calls_panel)

        # Panel de log
        self.log_view = LogListView()
        self.log_view.setObjectName("LogConsole")
        self.log_view.setModel(self.log_model)
        self.log_delegate = LogItemDelegate(self.log_view)
        self.log_delegate.word_wrap = bool(self.word_wrap_enabled)
        self.log_delegate.show_meta = bool(self.meta_visible)
        self.log_delegate.raw_json_view = bool(self.raw_json_enabled)
        self.log_view.setItemDelegate(self.log_delegate)
        self.log_view.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.log_view.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.log_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if not self.word_wrap_enabled else Qt.ScrollBarAlwaysOff
        )
        self.log_view.setSelectionMode(QListView.ExtendedSelection)
        self.log_view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.log_view.setMouseTracking(True)
        self.log_view.viewport().setMouseTracking(True)
        self.log_view.viewport().setAttribute(Qt.WA_StaticContents, True)
        self.log_view.customContextMenuRequested.connect(self.open_log_menu)
        self.log_view.doubleClicked.connect(self.open_json_from_index)
        self.log_view.installEventFilter(self)
        self.log_view.viewport().installEventFilter(self)
        self.log_view.verticalScrollBar().installEventFilter(self)
        self.log_scroll_overlay = self._build_scroll_overlay(
            self.log_view,
            self.scroll_log_top,
            self.scroll_log_bottom,
            "Inicio del log",
            "Final del log",
        )
        self.log_search_overlay = FloatingSearchBar(
            self.log_view,
            "buscar en log...",
            on_text=self.schedule_search,
            on_prev=self.search_prev,
            on_next=self.search_next,
            on_close=self.hide_log_search,
        )
        splitter.addWidget(self.log_view)

        # Panel de pantalla integrada
        self.screen_panel = QWidget()
        self.screen_panel.setObjectName("ScreenPanel")
        screen_layout = QVBoxLayout(self.screen_panel)
        screen_layout.setContentsMargins(8, 8, 8, 8)
        screen_header = QHBoxLayout()
        screen_title = QLabel("Pantalla")
        screen_title.setObjectName("PanelTitle")
        self.screen_title_label = screen_title
        screen_header.addWidget(screen_title)
        screen_header.addStretch(1)
        capture_btn = self._panel_button("camera", "Capturar pantalla y copiar al portapapeles")
        capture_btn.clicked.connect(self.capture_screen_to_clipboard)
        screen_header.addWidget(capture_btn)
        highlight_btn = self._panel_button("highlight", "Capturar la pantalla y resaltar algo antes de copiarla")
        highlight_btn.clicked.connect(self.capture_and_highlight)
        screen_header.addWidget(highlight_btn)
        self.record_screen_btn = self._panel_button(
            "record", "Grabar la pantalla del móvil a MP4 (deja una marca en el log al empezar y al terminar)",
            checkable=True,
        )
        self.record_screen_btn.clicked.connect(self.screen_recorder.toggle)
        screen_header.addWidget(self.record_screen_btn)
        self.scrcpy_force_capture = self._setting_bool("scrcpy_force_capture", False)
        self.force_capture_btn = self._panel_button(
            "pointer",
            "Forzar captura de ratón y teclado (control UHID).\n"
            "Necesario en Xiaomi/HyperOS 2 para poder hacer clic. Pulsa Alt para soltar el ratón.",
            checkable=True,
        )
        self.force_capture_btn.setChecked(self.scrcpy_force_capture)
        self.force_capture_btn.toggled.connect(self.set_force_capture)
        screen_header.addWidget(self.force_capture_btn)
        inspect_btn = self._panel_button(
            "inspect",
            "Inspeccionar: congela el fotograma y lee el contenido "
            "(doble clic para leer y copiar, clic derecho para más opciones)",
            checkable=True,
        )
        inspect_btn.toggled.connect(self.toggle_screen_inspect)
        self.screen_inspect_btn = inspect_btn
        screen_header.addWidget(inspect_btn)
        detach_btn = self._panel_button("external", "Abrir scrcpy como ventana externa")
        detach_btn.clicked.connect(lambda: self.open_device_screen(embed=False))
        screen_header.addWidget(detach_btn)
        reembed_btn = self._panel_button("embed", "Volver a incrustar la pantalla")
        reembed_btn.clicked.connect(lambda: self.open_device_screen(embed=True))
        screen_header.addWidget(reembed_btn)
        close_screen_btn = self._panel_button("close", "Cerrar pantalla")
        close_screen_btn.clicked.connect(self.close_device_screen)
        screen_header.addWidget(close_screen_btn)
        screen_layout.addLayout(screen_header)

        self.screen_host = ScreenHostFrame()
        self.screen_host.setObjectName("ScreenHost")
        self.screen_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.screen_host.setMinimumWidth(280)
        self.screen_host.installEventFilter(self)
        screen_layout.addWidget(self.screen_host, 1)
        self.screen_panel.setVisible(False)

        # Panel lateral de herramientas (Portapapeles / Guardados), a la IZQUIERDA de la
        # Pantalla, como SECCIÓN HERMANA del splitter (índice 2), no anidado junto al
        # screen_panel. Envolverlo en un contenedor anidaba screen_host más profundo y
        # rompía la captura de clics del espejo scrcpy embebido; por eso va aparte.
        # Orden del splitter: [llamadas(0) | log(1) | herramientas(2) | pantalla(3)].
        self.side_tools_panel = self._build_side_tools_panel()
        splitter.addWidget(self.side_tools_panel)
        splitter.addWidget(self.screen_panel)
        splitter.setSizes([380, 900, 0, 360])
        splitter.setCollapsible(0, False)  # el panel de llamadas se oculta con su botón, no se aplasta a cero
        # Bloquear el handle a la izquierda de la Pantalla (índice 3) para que el usuario
        # no la redimensione a mano; el ancho se autogestiona en _fit_screen_panel_width.
        _sh = splitter.handle(3)
        if _sh:
            self._screen_panel_handle = _sh
            _sh.installEventFilter(self)
            _sh.setCursor(Qt.ArrowCursor)

        # ── Footer ────────────────────────────────────────────────────────
        footer = QFrame()
        footer.setObjectName("FooterBar")
        self.footer_bar = footer
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(10, 2, 10, 2)
        self.footer_label = QLabel("Esperando conexión ADB...")
        self.footer_label.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        foot.addWidget(self.footer_label)
        foot.addStretch(1)
        self.clock_label = QLabel("")
        self.clock_label.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        self.clock_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        foot.addWidget(self.clock_label)
        content_layout.addWidget(footer)
        self._refresh_theme_sensitive_ui()
        self._build_menu_bar()

    def _tool_button(self, icon_name, tooltip, text="", checkable=False):
        """Botón de la barra de filtros con icono de línea."""
        btn = QPushButton(f" {text}" if text else "")
        btn.setObjectName("ToolButton")
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(32)
        if not text:
            btn.setFixedWidth(34)
        btn.setIconSize(QSize(18, 18))
        self._tool_icons.append((btn, icon_name, checkable, 18))
        return btn

    def _panel_button(self, icon_name, tooltip, checkable=False, text=""):
        """Botón pequeño de cabecera de panel con icono de línea."""
        btn = QPushButton(text)
        btn.setObjectName("PanelButton")
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFixedHeight(28)
        if not text:
            btn.setFixedWidth(28)
        btn.setIconSize(QSize(16, 16))
        self._tool_icons.append((btn, icon_name, checkable, 16))
        return btn

    def _build_activity_bar(self):
        bar = QFrame()
        bar.setObjectName("ActivityBar")
        self.activity_bar = bar
        bar.setFixedWidth(56)

        layout = QVBoxLayout(bar)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)

        self.activity_screen_btn = self._activity_button(
            "phone", "Pantalla del móvil", self.open_activity_screen, checkable=True
        )
        self.activity_inspector_btn = self._activity_button(
            "inspect", "Inspector de pantalla", self.open_inspector
        )
        self.activity_calls_btn = self._activity_button(
            "calls", "Llamadas backend", self.toggle_calls, checkable=True
        )
        self.activity_tools_btn = self._activity_button(
            "clipboard", "Portapapeles y Guardados", self.toggle_side_tools, checkable=True
        )
        layout.addWidget(self.activity_screen_btn)
        layout.addWidget(self.activity_inspector_btn)
        layout.addWidget(self.activity_calls_btn)
        layout.addWidget(self.activity_tools_btn)
        layout.addStretch(1)
        return bar

    def _activity_button(self, icon_name, tooltip, callback, checkable=False):
        btn = QPushButton()
        btn.setObjectName("ActivityButton")
        btn.setProperty("line_icon_name", icon_name)
        btn.setToolTip(tooltip)
        btn.setFixedSize(40, 40)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setCheckable(checkable)
        btn.setIconSize(QSize(22, 22))
        btn.clicked.connect(callback)
        self.activity_buttons.append(btn)
        return btn

    def _update_activity_states(self):
        if hasattr(self, "activity_calls_btn") and hasattr(self, "calls_panel"):
            self.activity_calls_btn.blockSignals(True)
            self.activity_calls_btn.setChecked(self.calls_panel.isVisible())
            self.activity_calls_btn.blockSignals(False)
        if hasattr(self, "activity_screen_btn") and hasattr(self, "screen_panel"):
            self.activity_screen_btn.blockSignals(True)
            self.activity_screen_btn.setChecked(self.screen_panel.isVisible())
            self.activity_screen_btn.blockSignals(False)
        if hasattr(self, "activity_tools_btn") and hasattr(self, "side_tools_panel"):
            self.activity_tools_btn.blockSignals(True)
            self.activity_tools_btn.setChecked(not self.side_tools_panel.isHidden())
            self.activity_tools_btn.blockSignals(False)

    def _update_header_meta_layout(self):
        if not hasattr(self, "title_left_group"):
            return
        required = (
            self.title_left_group.sizeHint().width()
            + self.meta_frame.sizeHint().width()
            + self.title_right_group.sizeHint().width()
            + 56
        )
        available = self.main_header.width() if hasattr(self, "main_header") else self.width()
        should_inline = available >= required
        if should_inline == getattr(self, "meta_inline", None):
            return
        self.header_row.removeWidget(self.meta_frame)
        self.meta_row.removeWidget(self.meta_frame)
        if should_inline:
            self.meta_row_container.hide()
            self.header_row.insertWidget(2, self.meta_frame, 0, Qt.AlignVCenter)
        else:
            self.meta_row.insertWidget(1, self.meta_frame, 0, Qt.AlignHCenter)
            self.meta_row_container.show()
        self.meta_inline = should_inline
        self.main_header.updateGeometry()

    def _set_header_mode(self, subtitle, show_clear=True):
        if hasattr(self, "brand_subtitle"):
            self.brand_subtitle.setText(subtitle)
        if hasattr(self, "clear_button"):
            self.clear_button.setVisible(bool(show_clear))
        if hasattr(self, "meta_frame"):
            QTimer.singleShot(0, self._update_header_meta_layout)

    def _set_title_connection_status(self, text, connected=False, error=False):
        if not hasattr(self, "status_label") or not hasattr(self, "status_dot"):
            return
        color = self._theme_color("accent", "#54DDC1") if connected else ("#F44747" if error else "#8B949E")
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 11pt;")
        self.status_label.setText(text)

    def refresh_adb_title_status(self):
        if getattr(self, "_adb_status_checking", False):
            return
        # Nunca llamar find_adb() en el hilo principal — bloquea el event loop.
        # Se pasa el path cacheado (o vacío para que el worker lo busque en su hilo).
        self._adb_status_checking = True
        self._adb_status_thread = QThread(self)
        self._adb_status_worker = AdbStatusWorker(
            getattr(self, "_cached_adb_path", "") or "", known_models=self._device_models,
        )
        self._adb_status_worker.moveToThread(self._adb_status_thread)
        self._adb_status_thread.started.connect(self._adb_status_worker.run)
        self._adb_status_worker.result.connect(self._on_adb_status_result)
        self._adb_status_worker.result.connect(self._adb_status_thread.quit)
        self._adb_status_thread.finished.connect(self._adb_status_thread.deleteLater)
        self._adb_status_thread.finished.connect(self._adb_status_worker.deleteLater)
        self._adb_status_thread.start()

    def _on_adb_status_result(self, devices, adb_found, adb_path, models=None):
        self._adb_status_checking = False
        if not adb_found:
            self._known_devices = []
            self._set_title_connection_status("ADB no encontrado", connected=False, error=True)
            return
        # Cachear el path encontrado para no llamar find_adb() en hilos futuros
        if adb_path and not getattr(self, "_cached_adb_path", ""):
            self._cached_adb_path = adb_path
        self._known_devices = list(devices)
        self._device_models.update(models or {})
        if len(devices) == 1:
            self._set_title_connection_status("Conectado", connected=True)
        elif len(devices) > 1:
            serial, _error = pick_device_serial(devices, self.selected_device_serial)
            if serial:
                name = self._device_models.get(serial) or serial
                self._set_title_connection_status(f"{name} · {len(devices)} dispositivos", connected=True)
            else:
                self._set_title_connection_status(f"{len(devices)} dispositivos · elige uno", connected=True)
        else:
            self._set_title_connection_status("Desconectado", connected=False)

    # ── Elección de dispositivo ───────────────────────────────────────────────
    def show_device_menu(self, anchor=None):
        """Menú con los dispositivos conectados, bajo ``anchor`` (o bajo el estado de conexión)."""
        anchor = anchor or getattr(self, "status_box", None)
        menu = QMenu(self)
        fill_device_menu(menu, self)
        if anchor is not None:
            menu.popup(anchor.mapToGlobal(QPoint(0, anchor.height())))
        else:
            menu.popup(QCursor.pos())
        self._device_menu = menu

    def select_device_from_action(self, _checked=False):
        action = self.sender()
        serial = str(action.data() or "") if action is not None else ""
        self.select_device(serial)

    def select_device(self, serial):
        serial = serial or ""
        if serial == self.selected_device_serial:
            return
        self.selected_device_serial = serial
        self.settings.setValue("device_serial", serial)
        self.settings.sync()
        name = self._device_models.get(serial) or serial
        self.footer_label.setText(f"Dispositivo elegido: {name}" if serial else "Sin dispositivo elegido")
        self.refresh_adb_title_status()
        if self.start_overlay is not None:
            self.start_device_info = {}
            self.refresh_start_device_preview()

    def _current_device_serial(self):
        """Serial del dispositivo con el que trabajar ("" si no hay o no se sabe cuál)."""
        _adb, serial, _error = self._adb_command_base()
        return serial or ""

    # ── Grabación de pantalla ─────────────────────────────────────────────────
    def _sync_recording_controls(self, active):
        for control in (getattr(self, "record_screen_btn", None), getattr(self, "record_screen_action", None)):
            if control is None:
                continue
            control.blockSignals(True)
            control.setChecked(bool(active))
            control.blockSignals(False)
        if getattr(self, "record_screen_btn", None) is not None:
            self.record_screen_btn.setToolTip(
                "Terminar la grabación" if active else
                "Grabar la pantalla del móvil a MP4 (deja una marca en el log al empezar y al terminar)"
            )

    def add_log_mark(self, text):
        """Añade al log una línea de marca (p. ej. de grabación) como un registro más.

        No pasa por el motor: no altera las llamadas reconstruidas ni las sesiones.
        """
        rec = make_mark_record(text, fields=active_profile().fields)
        start = len(self.records)
        was_at_bottom = self._is_log_at_bottom(margin=8)
        append_mark(self.records, rec)
        self.log_model.records = self.records
        self.log_model.append_filtered(start, len(self.records))
        self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")
        if self.auto_scroll_enabled and was_at_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=220)

    def open_activity_screen(self, _checked=False):
        self.close_start_screen()
        self.open_device_screen(embed=True)
        QTimer.singleShot(0, self._update_activity_states)

    # ───────────────── Requisitos de control del móvil (MIUI) ───────────────
    def _adb_input_injection_blocked(self):
        """(blocked, detail): True si el móvil bloquea la inyección de eventos (MIUI)."""
        adb, serial, error = self._adb_command_base()
        if error:
            return (False, error)
        cmd = [adb] + (["-s", serial] if serial else []) + ["shell", "input", "keyevent", "0"]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=8, **hidden_subprocess_kwargs())
        except Exception as exc:
            return (False, str(exc))
        err = (r.stderr or b"").decode("utf-8", "replace")
        blocked = "SecurityException" in err and "INJECT_EVENTS" in err
        return (blocked, err)

    def _open_device_developer_settings(self):
        adb, serial, error = self._adb_command_base()
        if error:
            return False
        base = [adb] + (["-s", serial] if serial else [])
        for action in (
            "android.settings.APPLICATION_DEVELOPMENT_SETTINGS",
            "android.settings.DEVICE_INFO_SETTINGS",
        ):
            try:
                r = subprocess.run(
                    base + ["shell", "am", "start", "-a", action],
                    capture_output=True, timeout=8, **hidden_subprocess_kwargs(),
                )
                if r.returncode == 0 and b"Error" not in (r.stderr or b""):
                    return True
            except Exception:
                continue
        return False

    def _check_device_control(self, auto=False):
        """Comprueba si el móvil permite controlar (inyectar toques). Si no, ofrece ayuda.

        auto=True: llamado automáticamente al abrir la pantalla; solo avisa una vez por
        sesión y no molesta si no hay móvil. auto=False: comprobación manual (menú).
        """
        blocked, detail = self._adb_input_injection_blocked()
        if not blocked:
            if not auto:
                QMessageBox.information(
                    self, "Requisitos del móvil",
                    "✅ El móvil permite inyectar eventos: clics, escribir texto e instalar "
                    "apps por USB deberían funcionar.",
                )
            return True
        if auto:
            if getattr(self, "_injection_warned", False):
                return False
            self._injection_warned = True

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Requisitos del móvil")
        box.setText(
            "Tu móvil (Xiaomi/MIUI) bloquea la <b>inyección de eventos</b>."
        )
        box.setInformativeText(
            "Los clics de la pantalla funcionan igualmente si activas la captura UHID "
            "(botón 🎮). Pero SÍ queda bloqueado:\n"
            "• «Escribir en el móvil» del Portapapeles y Guardados (usan adb input).\n\n"
            "Para habilitarlo: activa «Depuración USB (ajustes de seguridad)» en Opciones de "
            "desarrollador (requiere cuenta Xiaomi; suele pedir SIM).\n\n"
            "¿Abro Opciones de desarrollador en el móvil y te guío?"
        )
        open_btn = box.addButton("Abrir ajustes en el móvil", QMessageBox.AcceptRole)
        recheck_btn = box.addButton("Volver a comprobar", QMessageBox.ActionRole)
        box.addButton("Ahora no", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is recheck_btn:
            return self._check_device_control(auto=False)
        if clicked is open_btn:
            opened = self._open_device_developer_settings()
            QMessageBox.information(
                self, "Pasos en el móvil",
                ("He abierto los ajustes en el móvil.\n\n" if opened else "") +
                "En el móvil:\n"
                "1. Entra en Opciones de desarrollador.\n"
                "2. Activa «Depuración USB (ajustes de seguridad)»\n"
                "   (USB debugging (Security settings)).\n"
                "3. Acepta el aviso (puede pedir cuenta Xiaomi).\n"
                "4. Vuelve aquí y pulsa «Volver a comprobar» o reabre la pantalla.",
            )
        return False

    def _build_meta_frame(self):
        self.meta_frame = QFrame()
        self.meta_frame.setObjectName("MetaGlassBar")
        self.meta_frame.setStyleSheet(
            "QFrame#MetaGlassBar {"
            "background: rgba(255, 255, 255, 10);"
            "border: 1px solid rgba(255, 255, 255, 14);"
            "border-radius: 9px;"
            "}"
            "QFrame#MetaGlassBar QLabel { background: transparent; border: none; }"
            "QFrame#MetaGlassBar QPushButton { background: transparent; border: none; }"
        )
        meta_layout = QHBoxLayout(self.meta_frame)
        meta_layout.setContentsMargins(14, 5, 14, 5)
        meta_layout.setSpacing(16)
        self.meta_layout = meta_layout
        self.meta_labels = {}
        self._meta_titles = {}
        self.profile_label = QLabel()
        self.profile_label.setStyleSheet("font-family: Segoe UI; font-size: 9pt;")
        self.profile_label.setToolTip("Perfil de app activo. Se cambia en Archivo → Perfil de app.")
        meta_layout.addWidget(self.profile_label)
        self.login_history_btn = QPushButton()
        self.login_history_btn.setIcon(line_icon("clock", "#8B9197", 16))
        self.login_history_btn.setIconSize(QSize(16, 16))
        self.login_history_btn.setToolTip("Histórico de inicios de sesión")
        self.login_history_btn.setObjectName("LoginHistoryButton")
        self.login_history_btn.setFixedSize(22, 22)
        self.login_history_btn.setCursor(Qt.PointingHandCursor)
        self.login_history_btn.setStyleSheet(
            "QPushButton#LoginHistoryButton {"
            "color: #9CDCFE;"
            "background: rgba(255, 255, 255, 22);"
            "border: none;"
            "border-radius: 11px;"
            "padding: 0;"
            "}"
            "QPushButton#LoginHistoryButton:hover {"
            "color: #FFFFFF;"
            "background: rgba(78, 201, 176, 58);"
            "}"
            "QPushButton#LoginHistoryButton:pressed {"
            "background: rgba(78, 201, 176, 92);"
            "}"
        )
        self.login_history_btn.clicked.connect(self.open_login_history)
        self._rebuild_meta_labels()
        self.meta_frame.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return self.meta_frame

    def _build_window_title_bar(self):
        bar = QFrame()
        bar.setObjectName("WindowTitleBar")
        bar.setFixedHeight(TITLE_BAR_HEIGHT)

        layout = QHBoxLayout(bar)
        self.header_row = layout
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Izquierda: logo, marca y menú.
        left = QWidget()
        left.setObjectName("TitleGroup")
        self.title_left_group = left
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(12, 0, 0, 0)
        left_layout.setSpacing(10)

        logo_btn = QPushButton()
        logo_btn.setObjectName("WindowIconButton")
        logo_btn.setProperty("chrome_no_drag", True)
        logo_btn.setToolTip("Inicio")
        logo_btn.setFixedSize(36, 36)
        logo_btn.setCursor(Qt.PointingHandCursor)
        mascot = mascot_pixmap()
        logo_icon = QIcon(mascot) if not mascot.isNull() else QIcon(resource_path(APP_ICON_PNG_PATH))
        if not logo_icon.isNull():
            logo_btn.setIcon(logo_icon)
            logo_btn.setIconSize(QSize(30, 30))
        logo_btn.clicked.connect(self.show_start_screen)
        left_layout.addWidget(logo_btn)

        brand_box = QWidget()
        brand_box.setObjectName("BrandBox")
        brand_box.setProperty("chrome_no_drag", True)
        self.brand_box = brand_box
        brand_box.setCursor(Qt.PointingHandCursor)
        brand_box.mousePressEvent = lambda _event: self.show_start_screen()
        brand_layout = QVBoxLayout(brand_box)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(0)
        brand_layout.addStretch(1)
        title = QLabel()
        title.setObjectName("AppBrandTitle")
        self.brand_title = title
        title.setTextFormat(Qt.RichText)
        subtitle = QLabel("REAL-TIME ANDROID OBSERVABILITY")
        subtitle.setObjectName("AppBrandSubtitle")
        self.brand_subtitle = subtitle
        brand_layout.addWidget(title)
        brand_layout.addWidget(subtitle)
        brand_layout.addStretch(1)
        left_layout.addWidget(brand_box)
        left_layout.addSpacing(10)

        self.title_menu_bar = QMenuBar()
        self.title_menu_bar.setProperty("chrome_no_drag", True)
        self.title_menu_bar.setNativeMenuBar(False)
        self.title_menu_bar.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        left_layout.addWidget(self.title_menu_bar, 0, Qt.AlignVCenter)
        layout.addWidget(left)

        # Centro: perfil activo y datos de cabecera del log.
        layout.addStretch(1)
        layout.addWidget(self._build_meta_frame(), 0, Qt.AlignVCenter)
        layout.addStretch(1)

        # Derecha: estado de conexión y controles de ventana.
        right = QWidget()
        right.setObjectName("TitleGroup")
        self.title_right_group = right
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Estado de conexión: al pulsarlo se elige dispositivo (si hay varios conectados).
        self.status_box = QWidget()
        # Con este nombre le aplica la regla de fondo transparente de la barra superior.
        self.status_box.setObjectName("TitleGroup")
        self.status_box.setProperty("chrome_no_drag", True)
        self.status_box.setCursor(Qt.PointingHandCursor)
        self.status_box.setToolTip("Dispositivo con el que trabajar")
        self.status_box.mousePressEvent = lambda _event: self.show_device_menu(self.status_box)
        status_layout = QHBoxLayout(self.status_box)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(6)
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("TitleStatusDot")
        self.status_dot.setProperty("chrome_no_drag", True)
        self.status_dot.setAlignment(Qt.AlignCenter)
        self.status_dot.setFixedSize(14, 16)
        self.status_dot.setStyleSheet("color: #F44747; font-size: 11pt;")
        status_layout.addWidget(self.status_dot)

        self.status_label = QLabel("Sin dispositivo")
        self.status_label.setObjectName("TitleStatusLabel")
        self.status_label.setProperty("chrome_no_drag", True)
        self.status_label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        status_layout.addWidget(self.status_label)
        right_layout.addWidget(self.status_box)
        right_layout.addSpacing(16)

        self.minimize_btn = WindowControlButton("min", "Minimizar", self)
        self.minimize_btn.clicked.connect(self.showMinimized)
        self.maximize_btn = WindowControlButton("max", "Maximizar", self)
        self.maximize_btn.clicked.connect(self._toggle_max_restore)
        self.close_btn = WindowControlButton("close", "Cerrar", self)
        self.close_btn.clicked.connect(self.close)
        for button in (self.minimize_btn, self.maximize_btn, self.close_btn):
            button.setFixedSize(46, TITLE_BAR_HEIGHT)
            right_layout.addWidget(button)
        layout.addWidget(right)

        self._chrome_title_bar = bar
        return bar

    def _active_title_bar(self):
        """Barra que hace de título de ventana ahora mismo: la de la portada si está a la vista."""
        overlay = getattr(self, "start_overlay", None)
        header = getattr(overlay, "header", None) if overlay is not None else None
        if header is not None and overlay.isVisible():
            return header
        return self._chrome_title_bar

    def _toggle_max_restore(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_maximize_button()
        self._schedule_chrome_repair()

    def _update_maximize_button(self):
        if hasattr(self, "maximize_btn"):
            maximized = self.isMaximized()
            self.maximize_btn.kind = "restore" if maximized else "max"
            self.maximize_btn.setToolTip("Restaurar" if maximized else "Maximizar")
            self.maximize_btn.update()
        start_button = getattr(self, "start_max_button", None)
        if start_button is not None:
            try:
                start_button.setIcon(line_icon(
                    "restore" if self.isMaximized() else "maximize", self._start_status_palette["text"], 22, 1.7
                ))
            except RuntimeError:
                self.start_max_button = None  # la portada anterior ya se destruyó

    def _repair_window_chrome(self):
        # No llamar SetWindowPos(SWP_FRAMECHANGED) mientras scrcpy está embebido.
        # WS_THICKFRAME nunca se pierde durante el embed; lo que sí rompe el resize
        # es SWP_FRAMECHANGED sobre el padre mientras el child existe: DWM recalcula
        # las zonas de hit-testing y las reasigna al child, dejando el resize del
        # padre inoperativo aunque WS_THICKFRAME siga presente.
        if not getattr(self, "scrcpy_embedded", False):
            self._dbg_style("_repair_window_chrome  antes enable_native_resize")
            enable_native_resize(self)
            self._dbg_style("_repair_window_chrome  tras  enable_native_resize")
        if hasattr(self, "_chrome_title_bar") and self._chrome_title_bar is not None:
            self._chrome_title_bar.raise_()
        if self.start_overlay is not None and self.start_overlay.isVisible():
            self.start_overlay.raise_()
        self._update_maximize_button()

    def _schedule_chrome_repair(self):
        QTimer.singleShot(0, self._repair_window_chrome)
        QTimer.singleShot(120, self._repair_window_chrome)
        QTimer.singleShot(450, self._repair_window_chrome)

    def _on_enter_size_move(self):
        """WM_ENTERSIZEMOVE: usuario empieza a arrastrar (resize o move).

        Durante el bucle modal de Windows, los QTimers se reinician en cada
        mensaje sin llegar a dispararse. Activar el flag _sizing_moving para
        que resizeEvent omita operaciones costosas (word-wrap, splitter fit,
        header layout) y arrancar el follow-timer de scrcpy (16 ms), que sí
        se ejecuta dentro del bucle modal de Windows al procesar eventos Qt.
        """
        self._sizing_moving = True
        self._size_at_enter = self.size()   # detectar si el tamaño cambió realmente
        # scrcpy ya no necesita follow-timer: el QEvent.Resize de screen_host
        # llama _resize_embedded_scrcpy síncronamente en cada cambio de tamaño.

    def _on_exit_size_move(self):
        """WM_EXITSIZEMOVE: usuario soltó el mouse → flush de operaciones diferidas.

        Las operaciones relacionadas con el TAMAÑO (word-wrap, splitter fit, screen
        refit) solo se ejecutan si la ventana cambió de tamaño. Para un arrastre de
        MOVIMIENTO puro (tamaño inalterado), no hay nada que recalcular.
        scrcpy no necesita pasos extra: el QEvent.Resize de screen_host ya lo
        reposicionó síncronamente durante el drag.
        """
        self._sizing_moving = False
        size_changed = (self.size() != getattr(self, "_size_at_enter", self.size()))

        if size_changed:
            # Solo si el tamaño cambió: recalcular word-wrap, splitter, header.
            # _exit_flushed impide que resizeEvent (disparado por setSizes dentro
            # de _fit_calls_panel_width) duplique estas mismas operaciones.
            self._exit_flushed = True
            try:
                if hasattr(self, "layout_timer") and hasattr(self, "log_delegate") and self.log_delegate.word_wrap:
                    self.layout_timer.start()
                if hasattr(self, "calls_panel") and self.calls_panel.isVisible():
                    self._schedule_fit_calls_panel()
                    self._update_calls_search_layout()
                if hasattr(self, "meta_frame"):
                    self._update_header_meta_layout()
                if getattr(self, "screen_panel", None) and self.screen_panel.isVisible():
                    self._schedule_screen_refit(force=True)
            finally:
                self._exit_flushed = False

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_chrome_repair()

    def event(self, event):
        t = event.type()
        if t == QEvent.WinIdChange:
            # WinId cambiado: siempre reparar el chrome nativo
            self._schedule_chrome_repair()
        elif t == QEvent.ActivationChange:
            # Cambio de foco: solo reparar si scrcpy NO está embebido.
            # Cuando scrcpy está como WS_CHILD, el SWP_FRAMECHANGED que lanza
            # _repair_window_chrome sobre el padre provoca un WM_NCCALCSIZE en
            # cascada que hace que DWM pierda el hit-testing del borde de resize
            # y que SDL2 resetee los flags de su ventana al recibir WM_NCACTIVATE.
            if not getattr(self, "scrcpy_embedded", False):
                self._schedule_chrome_repair()
        return super().event(event)

    # ── Diagnóstico de chrome ──────────────────────────────────────────────────
    def _dbg_style(self, label=""):
        """Imprime si WS_THICKFRAME está activo en la ventana principal."""
        if not SCRCPY_DEBUG or os.name != "nt" or not get_window_long:
            return
        try:
            hwnd = int(self.winId())
            style = int(get_window_long(ctypes.c_void_p(hwnd), GWL_STYLE))
            tf = "✓ THICKFRAME" if (style & WS_THICKFRAME) else "✗ SIN THICKFRAME"
            print(f"[DBG chrome] {label:50s}  {tf}  style={style:#010x}  hwnd={hwnd:#x}",
                  flush=True)
        except Exception as exc:
            print(f"[DBG chrome] {label} ERROR: {exc}", flush=True)
    # ──────────────────────────────────────────────────────────────────────────

    def nativeEvent(self, event_type, message):
        # ── WM_ENTERSIZEMOVE / WM_EXITSIZEMOVE / WM_SIZE ────────────────────────
        # WM_ENTERSIZEMOVE: usuario empieza a arrastrar → flag + follow-timer scrcpy.
        # WM_EXITSIZEMOVE: usuario suelta → flush operaciones diferidas.
        # WM_SIZE (fallback): para redimensionados programáticos sin ENTERSIZEMOVE.
        if os.name == "nt":
            try:
                _msg = _MSG.from_address(int(message))
                _mid = _msg.message
                if _mid == 0x0231:    # WM_ENTERSIZEMOVE
                    self._on_enter_size_move()
                elif _mid == 0x0232:  # WM_EXITSIZEMOVE
                    self._on_exit_size_move()
                # WM_SIZE: scrcpy se reposiciona via QEvent.Resize de screen_host (síncrono)
            except Exception:
                pass

        # Detectar cuándo Windows cambia el estilo de la ventana
        if SCRCPY_DEBUG and os.name == "nt":
            try:
                import struct
                _WM_STYLECHANGED = 0x007D
                # leer el campo 'message' del MSG struct (offset 4 en 64-bit)
                msg_int = int(message)
                raw = (ctypes.c_uint * 2).from_address(msg_int + ctypes.sizeof(ctypes.c_void_p))
                wm = raw[0]
                if wm == _WM_STYLECHANGED:
                    self._dbg_style("WM_STYLECHANGED recibido")
                    import traceback
                    traceback.print_stack(limit=6)
            except Exception:
                pass

        # Detectar WM_NCHITTEST mientras scrcpy está embebido
        if SCRCPY_DEBUG and os.name == "nt" and getattr(self, "scrcpy_embedded", False):
            try:
                msg2 = _MSG.from_address(int(message))
                if msg2.message == 0x0084:  # WM_NCHITTEST
                    lp = int(msg2.lParam)
                    gx = _signed_word(lp)
                    gy = _signed_word(lp >> 16)
                    r = native_hit_test(self, message, self._active_title_bar())
                    tb_ok = hasattr(self, "_chrome_title_bar") and self._chrome_title_bar is not None
                    print(f"[DBG NCHIT] pos=({gx},{gy})  result={r}  title_bar={'OK' if tb_ok else 'NONE'}  scrcpy_emb={self.scrcpy_embedded}", flush=True)
                    if r is not None:
                        return True, r
                    return super().nativeEvent(event_type, message)
            except Exception:
                pass

        result = native_hit_test(self, message, self._active_title_bar())
        if result is not None:
            return True, result
        return super().nativeEvent(event_type, message)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)

    def _build_menu_bar(self):
        self.menuBar().hide()
        menu = self.title_menu_bar
        menu.clear()
        menu.setNativeMenuBar(False)

        file_menu = menu.addMenu("Archivo")
        self.open_action = file_menu.addAction("Abrir archivo...", self.open_file)
        self.open_action.setShortcut(QKeySequence.Open)
        self.save_action = file_menu.addAction("Guardar log...", self.save_log)
        self.save_action.setShortcut(QKeySequence.Save)
        file_menu.addSeparator()
        self.profile_menu = file_menu.addMenu("Perfil de app")
        self._rebuild_profile_menu()
        file_menu.addSeparator()
        self.clear_action = file_menu.addAction("Limpiar", self.clear)
        self.clear_action.setShortcut(QKeySequence("Ctrl+Shift+L"))
        file_menu.addSeparator()
        exit_action = file_menu.addAction("Salir", self.close)
        exit_action.setShortcut(QKeySequence.Quit)

        view_menu = menu.addMenu("Ver")
        self.auto_scroll_action = self._check_menu_action(
            "Auto-scroll", self.auto_scroll_check.isChecked(), self.toggle_auto_scroll
        )
        self.auto_scroll_action.setShortcut(QKeySequence("Alt+A"))
        self.wrap_action = self._check_menu_action(
            "Ajuste de línea", self.wrap_check.isChecked(), self.toggle_word_wrap
        )
        self.wrap_action.setShortcut(QKeySequence("Alt+Z"))
        self.raw_json_action = self._check_menu_action(
            "JSON raw", self.raw_json_check.isChecked(), self.toggle_raw_json
        )
        self.meta_action = self._check_menu_action(
            "Mostrar metadatos", self.meta_check.isChecked(), self.toggle_meta
        )
        view_menu.addAction(self.auto_scroll_action)
        view_menu.addAction(self.wrap_action)
        view_menu.addAction(self.raw_json_action)
        view_menu.addAction(self.meta_action)
        view_menu.addSeparator()
        self.calls_action = QAction("Panel de llamadas", self)
        self.calls_action.setCheckable(True)
        self.calls_action.setChecked(self.calls_panel.isVisible())
        self.calls_action.setShortcut(QKeySequence("Ctrl+Alt+L"))
        self.calls_action.toggled.connect(self.set_calls_panel_visible)
        view_menu.addAction(self.calls_action)
        search_action = view_menu.addAction("Buscar", self.show_context_search)
        search_action.setShortcutVisibleInContextMenu(True)

        theme_menu = view_menu.addMenu("Tema")
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        self.theme_actions = {}
        builtin_order = {DEFAULT_THEME_KEY: 0, "light": 1}
        for key, theme in sorted(self.available_themes.items(), key=lambda item: (builtin_order.get(item[0], 99), item[1].name.lower())):
            action = QAction(theme.name, self)
            action.setCheckable(True)
            action.setChecked(key == self.theme_key)
            action.triggered.connect(lambda _checked=False, theme_key=key: self.apply_theme(theme_key, persist=True))
            self.theme_action_group.addAction(action)
            self.theme_actions[key] = action
            theme_menu.addAction(action)

        tools_menu = menu.addMenu("Herramientas")
        live_action = tools_menu.addAction("Dispositivo conectado", self.start_live)
        live_action.setShortcut(QKeySequence("F5"))
        screen_action = tools_menu.addAction("Pantalla del móvil", self.open_activity_screen)
        screen_action.setShortcut(QKeySequence("Ctrl+Alt+P"))
        inspector_action = tools_menu.addAction("Inspector de pantalla", self.open_inspector)
        inspector_action.setShortcut(QKeySequence("Ctrl+Alt+I"))
        login_history_action = tools_menu.addAction("Histórico de inicios de sesión", self.open_login_history)
        login_history_action.setShortcut(QKeySequence("Ctrl+Alt+H"))

        tools_menu.addSeparator()
        install_apk_action = tools_menu.addAction("Instalar APK en el móvil…", self.install_apk)
        install_apk_action.setShortcut(QKeySequence("Ctrl+Alt+K"))
        self.app_actions.build_menu(tools_menu)
        tools_menu.aboutToShow.connect(self.app_actions.refresh_menu)
        self.record_screen_action = tools_menu.addAction("Grabar pantalla del móvil")
        self.record_screen_action.setCheckable(True)
        self.record_screen_action.triggered.connect(self.screen_recorder.toggle)
        self.screen_recorder.stateChanged.connect(self._sync_recording_controls)
        tools_menu.addAction("Comprobar control del móvil…", lambda: self._check_device_control(auto=False))
        barcode_action = tools_menu.addAction("Generador de QR / código de barras", self.open_barcode_generator)
        barcode_action.setShortcut(QKeySequence("Ctrl+Alt+B"))
        codesnap_action = tools_menu.addAction("Crear imagen de código (CodeSnap)", lambda: self.open_codesnap())
        codesnap_action.setShortcut(QKeySequence("Ctrl+Alt+C"))
        evidence_action = tools_menu.addAction("Generar evidencia…", self.open_evidence)
        evidence_action.setShortcut(QKeySequence("Ctrl+E"))
        tools_menu.addAction("Macros", self.open_macros_tab)
        logs_folder_action = tools_menu.addAction("Abrir carpeta de logs", self.open_logs_folder)
        logs_folder_action.setShortcut(QKeySequence("Ctrl+Shift+L"))
        tools_menu.addAction("Configurar MobileAPI.dev...", self.configure_mobileapi_key)

        help_menu = menu.addMenu("Ayuda")
        help_action = help_menu.addAction("Procesos automáticos", self.show_help)
        help_action.setShortcut(QKeySequence.HelpContents)
        help_menu.addAction("Acerca de Charmie", self.show_about)
        self._apply_runtime_theme_styles()

    # ── Perfil de app ─────────────────────────────────────────────────────────
    def _restore_profile(self):
        """Aplica el perfil guardado en ajustes, salvo que lo fije la variable de entorno."""
        if os.environ.get(PROFILE_ENV_VAR):
            return
        saved = str(self.settings.value("profile_path", "") or "")
        if saved == NO_PROFILE_SETTING:
            set_active_profile(logcat_profile())
        elif profile_exists(saved):
            try:
                set_active_profile(load_profile(saved))
            except Exception:
                pass  # perfil guardado ilegible: se queda el perfil por defecto

    def _rebuild_meta_labels(self):
        """Reconstruye los campos de cabecera según el perfil activo."""
        profile = active_profile()
        layout = self.meta_layout
        for label in self.meta_labels.values():
            layout.removeWidget(label)
            label.deleteLater()
        layout.removeWidget(self.login_history_btn)
        self.meta_labels = {}
        self._meta_titles = {}
        self.profile_label.setText(
            f"<span style='color:{META_LABEL_COLOR}'>Perfil</span>&nbsp; "
            f"<b style='color:{self._theme_color('accent', '#54DDC1')}'>{html.escape(profile.name)}</b>"
        )
        has_user_field = False
        for key, title in profile.header_fields:
            item = QLabel(f"<span style='color:{META_LABEL_COLOR}'>{title}</span>&nbsp; <b style='color:{META_VALUE_COLOR}'>—</b>")
            item.setStyleSheet("font-family: Segoe UI; font-size: 9pt;")
            self.meta_labels[key] = item
            self._meta_titles[key] = title
            layout.addWidget(item)
            if key == profile.session_user_field:
                layout.addWidget(self.login_history_btn)
                has_user_field = True
        if not has_user_field:
            self.login_history_btn.setParent(self.meta_frame)
        self.login_history_btn.setVisible(has_user_field)
        self._last_meta_sig = None

    def _rebuild_profile_menu(self):
        menu = self.profile_menu
        menu.clear()
        group = QActionGroup(menu)
        group.setExclusive(True)
        current = active_profile()

        def norm(path):
            return os.path.normcase(os.path.abspath(path)) if path else ""

        paths = list(discover_profiles())
        if current.source_path and norm(current.source_path) not in [norm(p) for p in paths]:
            paths.append(current.source_path)
        for path in paths:
            action = QAction(profile_display_name(path), menu)
            action.setCheckable(True)
            action.setChecked(norm(path) == norm(current.source_path))
            action.setToolTip(path)
            action.triggered.connect(lambda _checked=False, p=path: self.apply_profile(p))
            group.addAction(action)
            menu.addAction(action)
        none_action = QAction("Sin perfil (Logcat de Android)", menu)
        none_action.setCheckable(True)
        none_action.setChecked(current.is_empty or current.is_builtin)
        none_action.setToolTip("Perfil integrado: interpreta la salida de adb logcat de cualquier app")
        none_action.triggered.connect(lambda _checked=False: self.apply_profile(None))
        group.addAction(none_action)
        menu.addAction(none_action)
        menu.addSeparator()
        menu.addAction("Editar perfil activo…", self.edit_active_profile)
        menu.addAction("Nuevo perfil…", self.create_new_profile)
        menu.addAction("Importar .json…", self.import_profile_file)

    def import_profile_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar perfil de app", "", "Perfil de app (*.json)")
        if path:
            self.apply_profile(os.path.normpath(path))

    def create_new_profile(self):
        folder = open_profile_editor(self)
        if folder:
            self.footer_label.setText(f"Perfil creado en {folder}")

    def edit_profile(self, path):
        if open_profile_editor(self, path):
            self.footer_label.setText(f"Perfil guardado: {active_profile().name}")

    def edit_active_profile(self):
        current = active_profile()
        if current.source_path:
            self.edit_profile(current.source_path)
            return
        # El perfil integrado no tiene fichero: se edita una copia como perfil nuevo.
        template = logcat_profile_data() if current.is_builtin or current.is_empty else dict(current.data)
        template["name"] = f"{template.get('name') or 'Perfil'} (copia)"
        folder = open_profile_editor(self, template=template)
        if folder:
            self.footer_label.setText(f"Perfil creado en {folder}")

    # ── Perfiles recientes ────────────────────────────────────────────────────
    @staticmethod
    def _profile_key(path):
        return os.path.normcase(os.path.abspath(path)) if path else ""

    def _saved_recent_profiles(self):
        raw = self.settings.value("recent_profiles", [])
        if isinstance(raw, str):
            raw = [raw] if raw else []
        return [p for p in (raw or []) if isinstance(p, str) and p]

    def _recent_profiles(self):
        """Perfil actual primero, luego los usados recientemente y los instalados."""
        current = active_profile().source_path
        ordered = ([current] if current else []) + self._saved_recent_profiles() + list(discover_profiles())
        seen = set()
        result = []
        for path in ordered:
            key = self._profile_key(path)
            if key in seen or not profile_exists(path):
                continue
            seen.add(key)
            result.append(path)
        return result[:6]

    def _remember_profile(self, path):
        if not path:
            return
        key = self._profile_key(path)
        recents = [p for p in self._saved_recent_profiles() if self._profile_key(p) != key]
        recents.insert(0, path)
        self.settings.setValue("recent_profiles", recents[:8])

    def _forget_profile(self, path):
        key = self._profile_key(path)
        self.settings.setValue(
            "recent_profiles", [p for p in self._saved_recent_profiles() if self._profile_key(p) != key]
        )
        self.settings.sync()
        self._refresh_start_screen()

    def _refresh_start_screen(self):
        overlay = getattr(self, "start_overlay", None)
        if overlay is not None and overlay.isVisible():
            QTimer.singleShot(0, self.show_start_screen)

    def apply_profile(self, path, persist=True):
        """Cambia el perfil activo. El log cargado se descarta: hay que volver a abrirlo."""
        try:
            profile = load_profile(path) if path else logcat_profile()
        except Exception as exc:
            QMessageBox.critical(self, "Perfil de app", f"No se pudo cargar el perfil:\n\n{exc}")
            QTimer.singleShot(0, self._rebuild_profile_menu)
            return
        set_active_profile(profile)
        if persist:
            self.settings.setValue("profile_path", path or NO_PROFILE_SETTING)
            self._remember_profile(path)
            self.settings.sync()
        self.clear()
        self.facade = EngineFacade(profile)
        self._rebuild_meta_labels()
        self._update_meta({})
        self.apply_theme(self.theme_key)
        # El menú se reconstruye fuera de la señal de su propia acción.
        QTimer.singleShot(0, self._rebuild_profile_menu)
        QTimer.singleShot(0, self._update_header_meta_layout)
        self.footer_label.setText(f"Perfil activo: {profile.name}")
        if hasattr(self, "forms_tab"):
            self.forms_tab.refresh()
        if hasattr(self, "macros_tab"):
            self.macros_tab.refresh()
        self._refresh_start_screen()

    def _check_menu_action(self, text, checked, callback):
        action = QAction(text, self)
        action.setCheckable(True)
        action.setChecked(bool(checked))
        action.toggled.connect(callback)
        return action

    def _sync_menu_actions(self):
        pairs = (
            ("auto_scroll_action", self.auto_scroll_check.isChecked() if hasattr(self, "auto_scroll_check") else False),
            ("wrap_action", self.wrap_check.isChecked() if hasattr(self, "wrap_check") else False),
            ("raw_json_action", self.raw_json_check.isChecked() if hasattr(self, "raw_json_check") else False),
            ("meta_action", self.meta_check.isChecked() if hasattr(self, "meta_check") else False),
            ("calls_action", self.calls_panel.isVisible() if hasattr(self, "calls_panel") else False),
        )
        for attr, checked in pairs:
            action = getattr(self, attr, None)
            if action is not None and action.isChecked() != bool(checked):
                action.blockSignals(True)
                action.setChecked(bool(checked))
                action.blockSignals(False)
        for key, action in getattr(self, "theme_actions", {}).items():
            if action.isChecked() != (key == self.theme_key):
                action.blockSignals(True)
                action.setChecked(key == self.theme_key)
                action.blockSignals(False)

    def _small_search_button(self, text, tip, checkable=False):
        btn = QPushButton(text)
        btn.setToolTip(tip)
        btn.setCheckable(checkable)
        btn.setFixedSize(24, 22)
        btn.setStyleSheet(self._search_button_qss())
        self._search_buttons.append(btn)
        return btn

    def _build_calls_search_bar(self):
        bar = QFrame(self.calls_panel)
        bar.setObjectName("CallsSearchBar")
        bar.setStyleSheet(self._calls_search_qss())
        bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)
        layout.addWidget(SearchGlyph())
        self.calls_search_edit = QLineEdit()
        self.calls_search_edit.setPlaceholderText("buscar llamadas...")
        self.calls_search_edit.setMinimumWidth(72)
        self.calls_search_edit.textChanged.connect(self._schedule_calls_search)
        self.calls_search_edit.returnPressed.connect(self.calls_search_next)
        layout.addWidget(self.calls_search_edit, 1)
        self.calls_search_count = QLabel("")
        self.calls_search_count.setMinimumWidth(0)
        self.calls_search_count.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.calls_search_count.hide()
        layout.addWidget(self.calls_search_count)
        self.calls_match_case_btn = self._small_search_button("Aa", "Distinguir mayúsculas/minúsculas", True)
        self.calls_whole_word_btn = self._small_search_button("W", "Solo palabra completa", True)
        self.calls_regex_btn = self._small_search_button(".*", "Expresión regular", True)
        self.calls_advanced_search_buttons = (
            self.calls_match_case_btn,
            self.calls_whole_word_btn,
            self.calls_regex_btn,
        )
        for btn in (self.calls_match_case_btn, self.calls_whole_word_btn, self.calls_regex_btn):
            btn.toggled.connect(lambda _checked=False: self._schedule_calls_search())
            layout.addWidget(btn)
        prev_btn = self._small_search_button("↑", "Anterior")
        prev_btn.clicked.connect(self.calls_search_prev)
        next_btn = self._small_search_button("↓", "Siguiente")
        next_btn.clicked.connect(self.calls_search_next)
        close_btn = self._small_search_button("×", "Limpiar búsqueda")
        close_btn.clicked.connect(self.clear_calls_search)
        for btn in (prev_btn, next_btn, close_btn):
            layout.addWidget(btn)
        QTimer.singleShot(0, self._update_calls_search_layout)
        return bar

    def _update_calls_search_layout(self):
        if not hasattr(self, "calls_advanced_search_buttons"):
            return
        show_advanced = self.calls_panel.width() >= 340
        for btn in self.calls_advanced_search_buttons:
            btn.setVisible(show_advanced)

    def _build_scroll_overlay(self, parent, top_callback, bottom_callback, top_tip, bottom_tip):
        overlay = QFrame(parent)
        overlay.setObjectName("FloatingScrollControls")
        overlay.setStyleSheet(self._scroll_overlay_qss())
        layout = QVBoxLayout(overlay)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(5)
        top_btn = QPushButton("↑")
        top_btn.setToolTip(top_tip)
        top_btn.setFixedSize(28, 28)
        top_btn.clicked.connect(top_callback)
        layout.addWidget(top_btn)
        layout.addStretch(1)
        bottom_btn = QPushButton("↓")
        bottom_btn.setToolTip(bottom_tip)
        bottom_btn.setFixedSize(28, 28)
        bottom_btn.clicked.connect(bottom_callback)
        layout.addWidget(bottom_btn)
        overlay.setFixedWidth(34)
        overlay.resize(34, 68)
        overlay._expanded = False
        overlay._animating = False
        overlay._target_expanded = False
        overlay._scroll_anim = None
        overlay.hide()
        overlay.raise_()
        return overlay

    def _scroll_overlay_rects(self, view, overlay):
        margin = 12
        edge_margin = 4
        compact_h = 68
        viewport = view.viewport() if hasattr(view, "viewport") else view
        host_rect = viewport.geometry() if viewport is not view else view.rect()
        width = overlay.width() or 32
        x = max(host_rect.left() + edge_margin, host_rect.right() - width - edge_margin)
        compact_y = max(host_rect.top() + margin, host_rect.top() + int((host_rect.height() - compact_h) / 2))
        expanded_h = max(compact_h, host_rect.height() - (margin * 2))
        expanded_y = max(host_rect.top() + margin, host_rect.top() + int((host_rect.height() - expanded_h) / 2))
        return (
            QRect(x, compact_y, width, compact_h),
            QRect(x, expanded_y, width, expanded_h),
        )

    def _position_scroll_overlays(self):
        for view_name, overlay_name in (
            ("log_view", "log_scroll_overlay"),
            ("api_view", "calls_scroll_overlay"),
        ):
            view = getattr(self, view_name, None)
            overlay = getattr(self, overlay_name, None)
            if not view or not overlay:
                continue
            if getattr(overlay, "_animating", False):
                continue
            compact, expanded = self._scroll_overlay_rects(view, overlay)
            overlay.setGeometry(expanded if getattr(overlay, "_expanded", False) else compact)
            overlay.raise_()

    def _animate_scroll_overlay(self, overlay, start_rect, end_rect, hide_when_done=False, expanded_when_done=False):
        if getattr(overlay, "_scroll_anim", None):
            overlay._scroll_anim.stop()
        anim = QPropertyAnimation(overlay, b"geometry", self)
        anim.setStartValue(start_rect)
        anim.setEndValue(end_rect)
        anim.setDuration(150)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        overlay._scroll_anim = anim
        overlay._animating = True
        overlay._target_expanded = bool(expanded_when_done and not hide_when_done)
        self.scroll_animations.append(anim)

        def done():
            overlay._scroll_anim = None
            overlay._animating = False
            overlay._expanded = bool(expanded_when_done and not hide_when_done)
            overlay._target_expanded = overlay._expanded
            self._discard_scroll_animation(anim)
            if hide_when_done:
                overlay.hide()

        anim.finished.connect(done)
        anim.start()

    def _show_scroll_overlay(self, view, overlay):
        if not view or not overlay:
            return
        if getattr(overlay, "_animating", False):
            if getattr(overlay, "_target_expanded", False):
                overlay.raise_()
                return
        compact, expanded = self._scroll_overlay_rects(view, overlay)
        if overlay.isVisible() and getattr(overlay, "_expanded", False):
            overlay.setGeometry(expanded)
            overlay.raise_()
            return
        overlay._expanded = False
        overlay.setGeometry(compact)
        overlay.show()
        overlay.raise_()
        self._animate_scroll_overlay(overlay, compact, expanded, expanded_when_done=True)

    def _maybe_hide_scroll_overlay(self, view, overlay):
        if not view or not overlay:
            return
        if view.rect().contains(view.mapFromGlobal(QCursor.pos())):
            return
        if getattr(overlay, "_animating", False) and not getattr(overlay, "_target_expanded", False):
            return
        compact, _expanded = self._scroll_overlay_rects(view, overlay)
        overlay._expanded = False
        start = overlay.geometry() if overlay.isVisible() else _expanded
        self._animate_scroll_overlay(overlay, start, compact, hide_when_done=True)

    def _position_search_overlays(self):
        for view_name, overlay_name in (
            ("log_view", "log_search_overlay"),
        ):
            view = getattr(self, view_name, None)
            overlay = getattr(self, overlay_name, None)
            if not view or not overlay:
                continue
            viewport = view.viewport() if hasattr(view, "viewport") else view
            host_rect = viewport.geometry() if viewport is not view else view.rect()
            overlay.adjustSize()
            x = host_rect.left() + max(12, int((host_rect.width() - overlay.width()) / 2))
            y = host_rect.top() + 12
            overlay.move(x, y)
            overlay.raise_()

    # ── Clock ─────────────────────────────────────────────────────────────────
    # ── Start screen ───────────────────────────────────────────────────────────
    def show_start_screen(self):
        if hasattr(self, "screen_panel") and self.screen_panel.isVisible():
            self.close_device_screen()
        if hasattr(self, "title_menu_bar"):
            self.title_menu_bar.hide()
        # Detener el timer antes de destruir el overlay para evitar que callbacks
        # pendientes accedan a widgets del overlay anterior ya destruido.
        if hasattr(self, "start_device_timer"):
            self.start_device_timer.stop()
        self.start_device_refresh_running = False
        if self.start_overlay is not None:
            self.start_overlay.hide()
            self.start_overlay.deleteLater()
            self.start_overlay = None

        overlay = build_start_overlay(self, PhonePreviewWidget, self.centralWidget())
        overlay.setGeometry(self.centralWidget().rect())
        self.start_overlay = overlay
        overlay.show()
        overlay.raise_()
        overlay.setFocus()
        self.start_device_timer.start()
        QTimer.singleShot(40, self.refresh_start_device_preview)

    def show_help(self):
        dlg = HelpDialog(self)
        dlg.exec()

    def show_about(self):
        box = QMessageBox(self)
        box.setWindowTitle("Acerca de Charmie")
        box.setIconPixmap(mascot_pixmap(72))
        box.setText(f"{APP_NAME} {__version__}")
        box.setInformativeText("Visor de logs y diagnóstico para apps Android.")
        releases = box.addButton("Ver versiones", QMessageBox.ActionRole)
        box.setDefaultButton(box.addButton(QMessageBox.Close))
        box.exec()
        if box.clickedButton() is releases:
            QDesktopServices.openUrl(QUrl(RELEASES_URL))

    def _start_link_button(self, text, callback):
        btn = QPushButton(text)
        btn.setObjectName("StartTopAction")
        btn.clicked.connect(callback)
        return btn

    def _enable_start_drag(self, widget):
        widget.setCursor(Qt.ArrowCursor)

        def mouse_press(event):
            if event.button() == Qt.LeftButton:
                self._start_drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()

        def mouse_move(event):
            if event.buttons() & Qt.LeftButton and hasattr(self, "_start_drag_offset"):
                self.move(event.globalPosition().toPoint() - self._start_drag_offset)
                event.accept()

        def mouse_release(event):
            if hasattr(self, "_start_drag_offset"):
                delattr(self, "_start_drag_offset")
            event.accept()

        widget.mousePressEvent = mouse_press
        widget.mouseMoveEvent = mouse_move
        widget.mouseReleaseEvent = mouse_release

    def _adb_command_base(self):
        adb = getattr(self, "_cached_adb_path", "") or find_adb()
        if adb:
            self._cached_adb_path = adb
        if not adb:
            return None, "", "ADB no encontrado"
        serial, error = pick_device_serial(connected_adb_devices(adb), self.selected_device_serial)
        if error:
            return None, "", error
        return adb, serial, ""

    def _run_adb_for_start(self, *args, timeout=5, binary=False):
        adb, serial, error = self._adb_command_base()
        if error:
            return None, error
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            return None, str(exc)
        if result.returncode != 0:
            raw = result.stderr if binary else result.stderr.decode("utf-8", errors="replace")
            return None, str(raw).strip() or "ADB devolvió error"
        return (result.stdout if binary else result.stdout.decode("utf-8", errors="replace")), ""

    def refresh_start_device_preview(self):
        if self.start_overlay is None or not hasattr(self, "start_phone_preview"):
            return
        if self.start_device_refresh_running:
            return
        self.start_device_refresh_running = True
        if hasattr(self, "start_device_badge") and not getattr(self, "start_device_info", None):
            self.start_device_badge.setText("Comprobando...")
        self.start_device_thread = QThread(self)
        # La pantalla se captura como mucho cada pocos segundos: es una vista previa, no un espejo.
        now = time.monotonic()
        capture_screen = now - getattr(self, "_start_screen_capture_at", 0.0) >= START_SCREEN_CAPTURE_SECONDS
        if capture_screen:
            self._start_screen_capture_at = now
        self.start_device_worker = StartDeviceWorker(
            self.mobileapi_key(),
            adb_path=getattr(self, "_cached_adb_path", "") or "",
            capture_screen=capture_screen,
            preferred_serial=self.selected_device_serial,
        )
        self.start_device_worker.moveToThread(self.start_device_thread)
        self.start_device_thread.started.connect(self.start_device_worker.run)
        self.start_device_worker.finished.connect(self._start_device_preview_loaded)
        self.start_device_worker.finished.connect(self.start_device_thread.quit)
        self.start_device_worker.finished.connect(self.start_device_worker.deleteLater)
        self.start_device_thread.finished.connect(self.start_device_thread.deleteLater)
        self.start_device_thread.finished.connect(lambda: setattr(self, "start_device_refresh_running", False))
        self.start_device_thread.start()

    def _start_device_preview_loaded(self, info):
        if self.start_overlay is None or not hasattr(self, "start_phone_preview"):
            return
        if info.get("stale"):
            QTimer.singleShot(150, self.refresh_start_device_preview)
        status = info.get("status") or "Sin dispositivo conectado"
        logs_count = int(info.get("logs_count") or 0)
        if info.get("connected") and logs_count:
            status = f"{status} · {logs_count} logs"
        if info.get("quota_warning"):
            status = f"{status} · {'límite mensual API' if info.get('quota_exhausted') else 'API temporal'}"
        self.start_device_badge.setText(status)
        connected = bool(info.get("connected"))
        self._set_start_status(connected)
        if hasattr(self, "start_device_warning"):
            warning = info.get("quota_warning") or ""
            self.start_device_warning.setText(warning)
            self.start_device_warning.setVisible(bool(warning))
        subtitle = info.get("subtitle") or ""
        self.start_phone_preview.set_device(
            info.get("title") or "Dispositivo no conectado",
            subtitle,
            info.get("model") or "",
            info.get("manufacturer") or "",
            info.get("image_path") or "",
            info.get("device_details") or {},
            connected=connected,
        )
        if not connected:
            self.start_phone_preview.set_screen_preview(b"")
            self._start_screen_capture_at = 0.0  # capturar en cuanto vuelva a conectarse
        elif info.get("screen_captured") and info.get("screen_png"):
            self.start_phone_preview.set_screen_preview(info.get("screen_png"))
        self._start_device_web_query = ""
        if connected and info.get("model"):
            name = info.get("title") or ""
            adb_label = " ".join(p for p in (info.get("manufacturer") or "", info.get("model") or "") if p)
            self._start_device_web_query = name or adb_label
            self.start_device_link.setText(f"Ver ficha de {self._start_device_web_query}  ↗")
        self.start_device_link.setVisible(bool(self._start_device_web_query))
        self.start_device_info = info.get("device_details") or {}
        self.start_mobileapi_device = info.get("mobileapi_device") or {}
        self.start_device_image_path = info.get("image_path") or ""

    def open_device_web_info(self):
        """Abre en el navegador la búsqueda del modelo conectado en GSMArena."""
        query = getattr(self, "_start_device_web_query", "")
        if query:
            QDesktopServices.openUrl(QUrl(DEVICE_INFO_SEARCH_URL + urllib.parse.quote_plus(query)))

    def _set_start_status(self, connected):
        """Punto y texto de conexión en la cabecera y en la tarjeta del dispositivo."""
        palette = getattr(self, "_start_status_palette", None) or {}
        accent = palette.get("accent", "#54DDC1")
        dot = accent if connected else palette.get("status_dot", "#858F95")
        text = "Conectado" if connected else "Desconectado"
        self.start_status_label.setText(text)
        self.start_status_dot.setStyleSheet(f"background: {dot}; border-radius: 5px;")
        self.start_status_label.parentWidget().adjustSize()
        if hasattr(self, "start_device_dot"):
            self.start_device_dot.setStyleSheet(f"background: {accent}; border-radius: 6px;")

    def show_start_device_info(self):
        info = getattr(self, "start_device_info", {}) or {}
        mobile = self._enriched_mobile_device(getattr(self, "start_mobileapi_device", {}) or {}, info)
        if not info:
            QMessageBox.information(self, "Dispositivo", "Todavía no hay información del dispositivo.")
            return
        existing = getattr(self, "device_info_dialog", None)
        if existing is not None and existing.isVisible():
            existing.raise_()
            existing.activateWindow()
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Información del dispositivo")
        dlg.setAttribute(Qt.WA_DeleteOnClose, True)
        dlg.resize(920, 720)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(16)
        hero = QFrame()
        hero.setObjectName("DeviceInfoHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(16, 16, 16, 16)
        hero_layout.setSpacing(18)
        hero_layout.addWidget(self._device_info_photo_widget(), 0, Qt.AlignTop)

        summary = QVBoxLayout()
        summary.setSpacing(9)
        eyebrow = QLabel(str(mobile.get("manufacturer_name") or info.get("Fabricante") or "Dispositivo").upper())
        eyebrow.setObjectName("DeviceInfoEyebrow")
        title = QLabel(str(mobile.get("name") or info.get("Nombre") or "Dispositivo conectado"))
        title.setObjectName("DeviceInfoTitle")
        subtitle_text = f"{info.get('Modelo ADB','')} · Android {info.get('Android','')} · {info.get('Serial ADB','')}".strip(" ·")
        subtitle = QLabel(subtitle_text)
        subtitle.setObjectName("DeviceInfoSubtitle")
        description = self._device_description_panel(str(mobile.get("description") or ""), str(mobile.get("colors") or ""))
        chips = QHBoxLayout()
        chips.setSpacing(8)
        for text in (
            str(mobile.get("device_type") or "").upper(),
            mobile.get("release_date"),
            mobile.get("storage"),
            mobile.get("weight"),
        ):
            if text:
                chips.addWidget(self._device_info_chip(str(text)))
        chips.addStretch(1)
        summary.addWidget(eyebrow)
        summary.addWidget(title)
        summary.addWidget(subtitle)
        summary.addWidget(description, 1)
        summary.addLayout(chips)
        hero_layout.addLayout(summary, 1)
        layout.addWidget(hero)

        sections = QTabWidget()
        sections.setObjectName("DeviceInfoTabs")
        sections.setDocumentMode(True)
        sections.tabBar().setDrawBase(False)
        sections.tabBar().setExpanding(True)
        sections.tabBar().setUsesScrollButtons(False)
        for name, data in self._device_info_sections(info, mobile):
            scroll = QScrollArea()
            scroll.setObjectName("DeviceInfoScroll")
            scroll.setWidgetResizable(True)
            content = QWidget()
            grid = QGridLayout(content)
            grid.setContentsMargins(12, 12, 12, 12)
            grid.setSpacing(10)
            card_index = 0
            for key, value in data:
                if value in ("", None):
                    continue
                grid.addWidget(self._device_value_card(str(key), str(value), name), card_index // 3, card_index % 3)
                card_index += 1
            grid.setRowStretch((card_index + 2) // 3, 1)
            scroll.setWidget(content)
            sections.addTab(scroll, name)
        layout.addWidget(sections, 1)

        close = QPushButton("Cerrar")
        close.setObjectName("StartSecondaryAction")
        close.clicked.connect(dlg.accept)
        layout.addWidget(close, alignment=Qt.AlignRight)
        self.device_info_dialog = dlg
        dlg.destroyed.connect(lambda: setattr(self, "device_info_dialog", None))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _enriched_mobile_device(self, mobile, adb_info):
        enriched = dict(mobile or {})
        model_text = " ".join(str(value or "") for value in (
            enriched.get("name"),
            enriched.get("model_numbers"),
            adb_info.get("Modelo ADB"),
            adb_info.get("Código producto"),
        )).upper().replace("-", "")
        if enriched.get("id") == 11758 or "SMF711" in model_text or "Z FLIP3" in model_text:
            zflip3 = {
                "id": 11758,
                "name": "Galaxy Z Flip3 5G",
                "manufacturer_name": "Samsung",
                "device_type": "phone",
                "description": "Samsung Galaxy Z Flip3 5G Android smartphone. Announced Aug 2021. Features 6.7\" display, Snapdragon 888 5G chipset, 3300 mAh battery, 256 GB storage, 8 GB RAM.",
                "colors": "Phantom Black, Green, Lavender, Cream, White, Pink, Gray, Thom Browne Edition, Bespoke Edition, Wooyoungmi Edition, Dream White",
                "storage": "128GB, 256GB",
                "screen_resolution": "6.7\", 1080x2640 pixels",
                "weight": "183g",
                "thickness": "6.9mm",
                "release_date": "Released 2021, August 27",
                "camera": "12MP",
                "battery_capacity": "3300 mAh",
                "hardware": "8GB RAM, Snapdragon 888 5G",
                "network": {
                    "technology": "GSM / CDMA / HSPA / EVDO / LTE / 5G",
                    "bands_2g": "GSM 850 / 900 / 1800 / 1900; CDMA 800 / 1900",
                    "bands_3g": "HSDPA 850 / 900 / 1700(AWS) / 1900 / 2100; CDMA2000 1xEV-DO",
                    "bands_4g": "1, 2, 3, 4, 5, 7, 8, 12, 13, 14, 17, 18, 19, 20, 25, 26, 28, 30, 32, 38, 39, 40, 41, 46, 48, 66, 71, 78",
                    "bands_5g": "1, 2, 3, 5, 7, 8, 20, 25, 28, 38, 40, 41, 66, 71, 77, 78, 260, 261 SA/NSA/Sub6/mmWave",
                    "speed": "HSPA 42.2/5.76 Mbps, LTE Cat20 2000/200 Mbps, 5G",
                },
                "body": {
                    "dimensions": "Unfolded: 166 x 72.2 x 6.9 mm; Folded: 86.4 x 72.2 x 15.9-17.1 mm",
                    "weight": "183 g (6.46 oz)",
                    "build": "Plastic front, glass back (Gorilla Glass Victus), aluminum frame",
                    "sim": "Nano-SIM + eSIM",
                    "other": "IPX8 water resistant; Armor aluminum frame",
                },
                "display": {
                    "type": "Foldable Dynamic AMOLED 2X, 120Hz, HDR10+, 1200 nits peak",
                    "size": "6.7 inches, 101.5 cm2 (~84.7% screen-to-body ratio)",
                    "resolution": "1080 x 2640 pixels (~426 ppi density)",
                    "other": "Cover display: Super AMOLED, 1.9 inches, 260 x 512 pixels",
                },
                "platform": {
                    "os": "Android 11, upgradable to Android 14, One UI 6.1",
                    "chipset": "Qualcomm SM8350 Snapdragon 888 5G (5 nm)",
                    "cpu": "Octa-core Cortex-X1/Cortex-A78/Cortex-A55",
                    "gpu": "Adreno 660",
                },
                "memory": {
                    "card_slot": "No",
                    "internal": "128GB 8GB RAM, 256GB 8GB RAM",
                },
                "main_camera": {
                    "modules": "12 MP wide, dual pixel PDAF, OIS; 12 MP ultrawide",
                    "features": "LED flash, HDR, panorama",
                    "video": "4K@30/60fps, 1080p@60/240fps, HDR10+",
                },
                "selfie_camera": {
                    "modules": "10 MP wide",
                    "features": "HDR",
                    "video": "4K@30fps",
                },
                "sound": {
                    "loudspeaker": "Yes, with stereo speakers",
                    "audio_jack": "No",
                },
                "comms": {
                    "wlan": "Wi-Fi 802.11 a/b/g/n/ac/6, dual-band, Wi-Fi Direct",
                    "bluetooth": "5.1, A2DP, LE",
                    "positioning": "GPS, GLONASS, GALILEO, BDS",
                    "nfc": "Yes",
                    "radio": "No",
                    "usb": "USB Type-C 2.0, OTG",
                },
                "features": {
                    "sensors": "Fingerprint side-mounted, accelerometer, gyro, proximity, compass, barometer",
                },
                "battery": {
                    "type": "Li-Po 3300 mAh",
                    "charging": "15W wired, 10W wireless, 4.5W reverse wireless",
                },
                "misc": {
                    "model_numbers": "SM-F711B, SM-F711N, SM-F711U, SM-F711U1, SM-F711W, SM-F7110",
                    "sar_eu": "0.86 W/kg head, 1.58 W/kg body",
                    "price": "£208 / €279 / $207.93 / C$313.47",
                },
            }
            for key, value in zflip3.items():
                if isinstance(value, dict):
                    merged = dict(value)
                    merged.update(enriched.get(key) or {})
                    enriched[key] = merged
                else:
                    enriched.setdefault(key, value)
        return enriched

    def _device_info_photo_widget(self):
        frame = QFrame()
        frame.setObjectName("DeviceInfoPhotoPanel")
        frame.setFixedSize(240, 260)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignCenter)
        image_label.setMinimumSize(210, 210)
        pixmap = QPixmap()
        image_path = getattr(self, "start_device_image_path", "") or ""
        if image_path and os.path.exists(image_path):
            pixmap = QPixmap(image_path)
        if pixmap.isNull() and hasattr(self, "start_phone_preview"):
            pixmap = getattr(self.start_phone_preview, "_image", QPixmap())
        if not pixmap.isNull():
            image_label.setPixmap(pixmap.scaled(210, 210, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            image_label.setText("Sin imagen")
            image_label.setObjectName("DeviceInfoMissingImage")
        layout.addWidget(image_label, 1)
        return frame

    def _device_info_chip(self, text):
        chip = QLabel(text)
        chip.setObjectName("DeviceInfoChip")
        chip.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return chip

    def _device_description_panel(self, text, colors=""):
        panel = QFrame()
        panel.setObjectName("DeviceInfoDescriptionPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        label = QLabel("Descripción")
        label.setObjectName("DeviceInfoDescriptionLabel")
        body = QLabel(text or "Sin descripción disponible en caché.")
        body.setObjectName("DeviceInfoDescription")
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(label)
        layout.addWidget(body)
        if colors:
            color_label = QLabel("Colores")
            color_label.setObjectName("DeviceInfoDescriptionLabel")
            color_body = QLabel(colors)
            color_body.setObjectName("DeviceInfoDescription")
            color_body.setWordWrap(True)
            color_body.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(color_label)
            layout.addWidget(color_body)
        return panel

    def _device_value_card(self, key, value, section=""):
        card = DeviceValueCard(key, value, self._copy_device_value)
        card.setMinimumHeight(74)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setObjectName("DeviceInfoValueIcon")
        icon_lbl.setFixedSize(34, 34)
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_path = self._device_spec_icon_path(section, key)
        pixmap = QPixmap(icon_path) if icon_path else QPixmap()
        if not pixmap.isNull():
            icon_lbl.setPixmap(pixmap.scaled(28, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            icon_lbl.setText(self._device_value_icon(key))
        key_lbl = QLabel(key.upper())
        key_lbl.setObjectName("DeviceInfoValueKey")
        value_lbl = QLabel(value)
        value_lbl.setObjectName("DeviceInfoValueText")
        value_lbl.setWordWrap(True)
        value_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        icon_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        key_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        value_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text_box = QVBoxLayout()
        text_box.setSpacing(4)
        text_box.addWidget(key_lbl)
        text_box.addWidget(value_lbl, 1)
        layout.addWidget(icon_lbl, 0, Qt.AlignTop)
        layout.addLayout(text_box, 1)
        return card

    def _device_spec_icon_path(self, section, key):
        icon_name = self._device_spec_icon_name(section, key)
        if not icon_name:
            return ""
        path = resource_path(DEVICE_SPEC_ICON_DIR, f"{icon_name}_32.png")
        return path if os.path.exists(path) else ""

    def _device_spec_icon_name(self, section, key):
        section_norm = self._norm_spec_key(section)
        key_norm = self._norm_spec_key(key)
        tab_names = {
            "general": "tab_general",
            "pantalla": "tab_display",
            "camaras": "tab_cameras",
            "rendimiento": "tab_performance",
            "conectividad": "tab_connectivity",
            "bateria": "tab_battery",
            "adb": "tab_adb",
        }
        if key_norm == "tab":
            return tab_names.get(section_norm, "")
        exact = {
            "general": {
                "grosor": "general_thickness",
                "codigo producto": "general_product_code",
                "modelos": "general_models",
                "precio": "general_price",
                "sar eu": "general_sar_eu",
            },
            "pantalla": {
                "resumen": "display_summary",
                "type": "display_type",
                "size": "display_size",
                "resolution": "display_resolution",
                "other": "display_other",
            },
            "camaras": {
                "resumen": "camera_summary",
                "principal modules": "camera_main_modules",
                "principal features": "camera_main_features",
                "principal video": "camera_main_video",
                "selfie modules": "camera_selfie_modules",
                "selfie features": "camera_selfie_features",
                "selfie video": "camera_selfie_video",
            },
            "rendimiento": {
                "hardware": "performance_hardware",
                "almacenamiento": "performance_storage",
                "os": "performance_os",
                "chipset": "performance_chipset",
                "cpu": "performance_cpu",
                "gpu": "performance_gpu",
                "card slot": "performance_card_slot",
                "internal": "performance_internal",
            },
            "conectividad": {
                "technology": "connectivity_technology",
                "bands 2g": "connectivity_bands_2g",
                "bands 3g": "connectivity_bands_3g",
                "bands 4g": "connectivity_bands_4g",
                "bands 5g": "connectivity_bands_5g",
                "speed": "connectivity_speed",
                "wlan": "connectivity_wlan",
                "bluetooth": "connectivity_bluetooth",
                "positioning": "connectivity_positioning",
                "nfc": "connectivity_nfc",
                "radio": "connectivity_radio",
                "usb": "connectivity_usb",
                "loudspeaker": "connectivity_loudspeaker",
                "audio jack": "connectivity_audio_jack",
                "sensors": "connectivity_sensors",
            },
            "bateria": {
                "resumen": "battery_summary",
                "type": "battery_type",
                "charging": "battery_charging",
            },
            "adb": {
                "fabricante": "adb_manufacturer",
                "modelo adb": "adb_model",
                "serial adb": "adb_serial",
                "android actual": "adb_android_current",
                "codigo producto": "adb_product_code",
                "dispositivo": "adb_device",
                "producto": "adb_product",
                "soc detectado": "adb_detected_soc",
                "pantalla detectada": "adb_detected_display",
                "densidad": "adb_density",
                "bateria actual": "adb_current_battery",
                "logs disponibles": "adb_logs_available",
                "dimensions": "adb_dimensions",
                "weight": "adb_weight",
                "build": "adb_build",
                "sim": "adb_sim",
                "other": "adb_other",
            },
        }
        return exact.get(section_norm, {}).get(key_norm, "")

    def _norm_spec_key(self, text):
        normalized = str(text or "").lower()
        replacements = {
            "á": "a", "à": "a", "ä": "a", "â": "a",
            "é": "e", "è": "e", "ë": "e", "ê": "e",
            "í": "i", "ì": "i", "ï": "i", "î": "i",
            "ó": "o", "ò": "o", "ö": "o", "ô": "o",
            "ú": "u", "ù": "u", "ü": "u", "û": "u",
            "ñ": "n",
        }
        for source, target in replacements.items():
            normalized = normalized.replace(source, target)
        normalized = normalized.replace("·", " ").replace("-", " ").replace("_", " ")
        return " ".join(normalized.split())

    def _device_value_icon(self, key):
        raw = key.lower()
        if "resumen" in raw:
            return "OK"
        if "charging" in raw or "carga" in raw:
            return "PWR"
        if "type" in raw or "tipo" in raw:
            return "TYP"
        if "resolution" in raw or "resolución" in raw:
            return "PX"
        if "size" in raw or "tamaño" in raw:
            return "SZ"
        if "cover" in raw or "other" in raw:
            return "EXT"
        if "display" in raw or "pantalla" in raw:
            return "DSP"
        if "modules" in raw or "principal" in raw:
            return "CAM"
        if "selfie" in raw:
            return "SELF"
        if "video" in raw:
            return "VID"
        if "camera" in raw or "cámara" in raw:
            return "CAM"
        if "technology" in raw:
            return "NET"
        if "bands 5g" in raw or "5g" in raw:
            return "5G"
        if "bands 4g" in raw or "4g" in raw:
            return "4G"
        if "bands 3g" in raw or "3g" in raw:
            return "3G"
        if "bands 2g" in raw or "2g" in raw:
            return "2G"
        if "bluetooth" in raw:
            return "BT"
        if "wlan" in raw or "wifi" in raw:
            return "WiFi"
        if "nfc" in raw:
            return "NFC"
        if "usb" in raw:
            return "USB"
        if "positioning" in raw or "gps" in raw:
            return "GPS"
        if "speed" in raw:
            return "SPD"
        if "battery" in raw or "batería" in raw:
            return "BAT"
        if "chipset" in raw:
            return "SOC"
        if "cpu" in raw:
            return "CPU"
        if "gpu" in raw:
            return "GPU"
        if "os" in raw:
            return "OS"
        if "ram" in raw or "memoria" in raw:
            return "RAM"
        if "storage" in raw or "internal" in raw:
            return "GB"
        if "card slot" in raw:
            return "SD"
        if "dimensions" in raw or "grosor" in raw or "thickness" in raw:
            return "DIM"
        if "build" in raw:
            return "BLD"
        if "sim" in raw:
            return "SIM"
        if "weight" in raw or "peso" in raw:
            return "WT"
        if "price" in raw or "precio" in raw:
            return "EUR"
        if "sar" in raw:
            return "SAR"
        if "modelo" in raw or "model" in raw:
            return "MDL"
        if "serial" in raw:
            return "SN"
        if "producto" in raw:
            return "SKU"
        if "logs" in raw:
            return "LOG"
        if "sensor" in raw or "fingerprint" in raw or "features" in raw:
            return "SEN"
        if "loudspeaker" in raw or "sound" in raw:
            return "SPK"
        if "audio" in raw:
            return "AUD"
        return "INF"

    def _copy_device_value(self, key, value):
        QApplication.clipboard().setText(str(value))
        if hasattr(self, "footer_label"):
            self.footer_label.setText(f"Copiado: {key}")
        self._show_copy_toast(key)

    def _show_copy_toast(self, key):
        parent = QApplication.activeModalWidget() or QApplication.activeWindow() or self
        toast = QLabel(f"Copiado · {key}", parent)
        toast.setObjectName("DeviceCopyToast")
        toast.setAttribute(Qt.WA_DeleteOnClose, True)
        toast.setWindowFlags(Qt.Widget)
        toast.ensurePolished()
        toast.adjustSize()
        toast.resize(max(190, toast.width() + 28), max(42, toast.height() + 14))
        x = max(12, parent.width() - toast.width() - 24)
        y = max(12, parent.height() - toast.height() - 70)
        toast.move(x, y)
        effect = QGraphicsOpacityEffect(toast)
        toast.setGraphicsEffect(effect)
        effect.setOpacity(0.0)
        animation = QPropertyAnimation(effect, b"opacity", toast)
        animation.setDuration(170)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.start()
        toast._fade_in = animation
        toast.show()
        toast.raise_()

        def fade_out():
            # Usar try/except RuntimeError para el caso en que Qt destruya el
            # widget antes de que el timer dispare (WA_DeleteOnClose).
            try:
                out = QPropertyAnimation(effect, b"opacity", toast)
                out.setDuration(220)
                out.setStartValue(1.0)
                out.setEndValue(0.0)
                out.finished.connect(toast.close)
                toast._fade_out = out
                out.start()
            except RuntimeError:
                pass

        QTimer.singleShot(1150, fade_out)

    def _device_info_sections(self, adb_info, mobile):
        def pairs_from(section_key, prefix=""):
            data = mobile.get(section_key)
            if not isinstance(data, dict):
                return []
            rows = []
            for key, value in data.items():
                if key == "id" or value in ("", None):
                    continue
                label = self._pretty_device_key(key)
                rows.append((f"{prefix}{label}" if prefix else label, value))
            return rows

        general = [
            ("Grosor", mobile.get("thickness")),
            ("Código producto", adb_info.get("Código producto")),
            ("Modelos", (mobile.get("misc") or {}).get("model_numbers") if isinstance(mobile.get("misc"), dict) else None),
            ("Precio", (mobile.get("misc") or {}).get("price") if isinstance(mobile.get("misc"), dict) else None),
            ("SAR EU", (mobile.get("misc") or {}).get("sar_eu") if isinstance(mobile.get("misc"), dict) else None),
        ]
        pantalla = [
            ("Resumen", mobile.get("screen_resolution") or adb_info.get("Pantalla")),
        ] + pairs_from("display")
        camaras = [
            ("Resumen", mobile.get("camera")),
        ] + pairs_from("main_camera", "Principal · ") + pairs_from("selfie_camera", "Selfie · ")
        rendimiento = [
            ("Hardware", mobile.get("hardware") or adb_info.get("SoC")),
            ("Almacenamiento", mobile.get("storage")),
        ] + pairs_from("platform") + pairs_from("memory")
        conectividad = pairs_from("network") + pairs_from("comms") + pairs_from("sound") + pairs_from("features")
        bateria = [
            ("Resumen", mobile.get("battery_capacity") or adb_info.get("Batería")),
        ] + pairs_from("battery")
        adb = [
            ("Fabricante", adb_info.get("Fabricante")),
            ("Modelo ADB", adb_info.get("Modelo ADB")),
            ("Serial ADB", adb_info.get("Serial ADB")),
            ("Android actual", adb_info.get("Android")),
            ("Código producto", adb_info.get("Código producto")),
            ("Dispositivo", adb_info.get("Dispositivo")),
            ("Producto", adb_info.get("Producto")),
            ("SoC detectado", adb_info.get("SoC")),
            ("Pantalla detectada", adb_info.get("Pantalla")),
            ("Densidad", adb_info.get("Densidad")),
            ("Batería actual", adb_info.get("Batería")),
            ("Logs disponibles", adb_info.get("Logs disponibles")),
        ] + pairs_from("body")
        sections = [
            ("General", general),
            ("Pantalla", pantalla),
            ("Cámaras", camaras),
            ("Rendimiento", rendimiento),
            ("Conectividad", conectividad),
            ("Batería", bateria),
            ("ADB", adb),
        ]
        return [(name, rows) for name, rows in sections if any(value not in ("", None) for _key, value in rows)]

    def _pretty_device_key(self, key):
        return str(key).replace("_", " ").strip().capitalize()

    def _copy_device_table_value(self, table, item):
        row = item.row()
        key_item = table.item(row, 0)
        value_item = table.item(row, 1)
        if value_item is None:
            return
        text = value_item.text()
        QApplication.clipboard().setText(text)
        field = key_item.text() if key_item else "Valor"
        self.footer_label.setText(f"Copiado: {field}")

    def _device_info_card(self, icon, label, value):
        card = QFrame()
        card.setObjectName("StartCard")
        card.setMinimumHeight(112)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet("font-size: 22pt;")
        layout.addWidget(icon_lbl)
        text_box = QVBoxLayout()
        text_box.setSpacing(3)
        label_lbl = QLabel(label.upper())
        label_lbl.setStyleSheet("color: #9DB1C7; font-size: 8pt; font-weight: 800;")
        value_lbl = QLabel(value)
        value_lbl.setWordWrap(True)
        value_lbl.setStyleSheet("color: #F8FBFF; font-size: 11pt; font-weight: 750;")
        text_box.addWidget(label_lbl)
        text_box.addWidget(value_lbl, 1)
        layout.addLayout(text_box, 1)
        return card

    def mobileapi_key(self):
        configured = str(self.settings.value("mobileapi_key", "") or "").strip()
        return configured or os.environ.get("MOBILEAPI_DEV_KEY", "").strip()

    def configure_mobileapi_key(self):
        current = self.mobileapi_key()
        key, ok = QInputDialog.getText(
            self,
            "MobileAPI.dev",
            "API key de MobileAPI.dev:",
            QLineEdit.Password,
            current,
        )
        if not ok:
            return
        self.settings.setValue("mobileapi_key", key.strip())
        self.settings.sync()
        clear_temporary_device_cache()
        QMessageBox.information(self, "MobileAPI.dev", "API key guardada. La próxima detección usará la caché y solo llamará a la API si falta el dispositivo.")
        if self.start_overlay is not None:
            self.refresh_start_device_preview()

    def _remote_log_paths(self):
        adb, serial, error = self._adb_command_base()
        if error:
            raise RuntimeError(error)
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        profile = active_profile()
        if not profile.remote_dir:
            raise RuntimeError(NO_REMOTE_LOGS_MESSAGE)
        cmd.extend([
            "shell",
            _remote_find_command(profile, printf="%T@ %s %p\\n"),
        ])
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=8,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc
        output = result.stdout.decode("utf-8", errors="replace")
        if result.returncode != 0 and not output.strip():
            return []
        items = []
        for line in (output or "").splitlines():
            parts = line.strip().split(" ", 2)
            if len(parts) == 3 and parts[2].endswith(".log"):
                try:
                    stamp = float(parts[0])
                except Exception:
                    stamp = 0.0
                try:
                    size = int(parts[1])
                except Exception:
                    size = 0
                items.append((stamp, size, parts[2]))
        if not items:
            fallback_cmd = [adb]
            if serial:
                fallback_cmd.extend(["-s", serial])
            fallback_cmd.extend([
                "shell",
                _remote_find_command(profile),
            ])
            fallback = subprocess.run(
                fallback_cmd,
                capture_output=True,
                timeout=8,
                **hidden_subprocess_kwargs(),
            )
            output = fallback.stdout.decode("utf-8", errors="replace")
            return [(0.0, 0, line.strip()) for line in output.splitlines() if line.strip().endswith(".log")]
        return sorted(items, key=lambda item: item[0], reverse=True)

    def _format_bytes(self, size):
        try:
            value = float(size)
        except Exception:
            return ""
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024
        return ""

    def show_remote_logs(self):
        try:
            logs = self._remote_log_paths()
        except Exception as exc:
            QMessageBox.warning(self, "Logs del dispositivo", f"No he podido listar los logs del dispositivo.\n\n{exc}")
            return
        if not logs:
            QMessageBox.information(self, "Logs del dispositivo", "No hay logs .log disponibles en la ruta de la aplicación.")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Logs disponibles en el dispositivo")
        dlg.resize(560, 460)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(10)
        title = QLabel("Logs disponibles en el dispositivo")
        title.setObjectName("StartSectionTitle")
        layout.addWidget(title)
        hint = QLabel(active_profile().remote_dir)
        hint.setObjectName("StartCardDesc")
        layout.addWidget(hint)
        list_widget = QListWidget()
        for _stamp, size, path in logs:
            name = os.path.basename(path)
            size_label = self._format_bytes(size) if size else ""
            item = QListWidgetItem(f"{name}    {size_label}".rstrip())
            item.setData(Qt.UserRole, path)
            list_widget.addItem(item)
        if list_widget.count():
            list_widget.setCurrentRow(0)
        layout.addWidget(list_widget, 1)
        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(dlg.reject)
        actions.addWidget(cancel)
        load = QPushButton("Cargar seleccionado")
        load.setObjectName("StartPrimaryAction")
        actions.addWidget(load)
        layout.addLayout(actions)

        def accept_selected():
            item = list_widget.currentItem()
            if not item:
                return
            dlg.accept()
            self.load_remote_log(str(item.data(Qt.UserRole)))

        load.clicked.connect(accept_selected)
        list_widget.itemDoubleClicked.connect(lambda _item: accept_selected())
        dlg.exec()

    def _local_logs_dir(self):
        """Carpeta local donde se descargan los logs del móvil: Documentos\\Charmie\\logs."""
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
        return os.path.join(docs, "Charmie", "logs")

    def _open_in_explorer(self, folder):
        try:
            os.startfile(folder)  # noqa: S606 (Windows-only)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Abrir carpeta de logs",
                f"No se pudo abrir la carpeta:\n{folder}\n\n{exc}",
            )

    def open_logs_folder(self):
        """Descarga por adb los logs del dispositivo a una carpeta local y la abre en el Explorador."""
        local_dir = self._local_logs_dir()
        parent_dir = os.path.dirname(local_dir)  # ...\Documentos\Charmie
        os.makedirs(local_dir, exist_ok=True)

        adb, serial, error = self._adb_command_base()
        if error:
            # Sin móvil conectado: abrimos la carpeta local con lo descargado anteriormente.
            QMessageBox.warning(
                self,
                "Abrir carpeta de logs",
                f"{error}\n\nSe abrirá la carpeta local con los logs descargados anteriormente.",
            )
            self._open_in_explorer(local_dir)
            return

        remote_dir = active_profile().remote_dir
        if not remote_dir:
            QMessageBox.warning(self, "Abrir carpeta de logs", NO_REMOTE_LOGS_MESSAGE)
            return

        # adb pull <remote_dir> <parent>  ->  crea <parent>\logs con los archivos del móvil.
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(["pull", remote_dir, parent_dir])

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=120,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Abrir carpeta de logs", f"No se pudieron descargar los logs:\n{exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()

        if result.returncode != 0:
            err = result.stderr.decode("utf-8", errors="replace").strip()
            QMessageBox.warning(
                self,
                "Abrir carpeta de logs",
                f"No se pudieron descargar los logs del móvil:\n{err or 'Error de adb'}\n\n"
                "Se abrirá la carpeta local de todas formas.",
            )

        self._open_in_explorer(local_dir)

    def load_remote_log(self, remote_path):
        adb, serial, error = self._adb_command_base()
        if error:
            QMessageBox.warning(self, "Cargar log del dispositivo", error)
            return
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(["exec-out", "cat", remote_path])
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=25,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Cargar log del dispositivo", str(exc))
            return
        if result.returncode != 0 or not result.stdout:
            error_text = result.stderr.decode("utf-8", errors="replace").strip()
            QMessageBox.critical(self, "Cargar log del dispositivo", error_text or "No se pudo leer el log remoto.")
            return
        name = os.path.basename(remote_path) or "device.log"
        local_path = os.path.join(tempfile.gettempdir(), f"charmie_{name}")
        with open(local_path, "wb") as handle:
            handle.write(result.stdout)
        self._loading_source_title = "Log del dispositivo"
        self._loading_footer = f"Log del dispositivo cargado: {remote_path}"
        self._load_file_path(local_path, close_start=True)

    def close_start_screen(self):
        if self.start_overlay is not None:
            self.start_overlay.hide()
        if hasattr(self, "start_device_timer"):
            self.start_device_timer.stop()
        if hasattr(self, "title_menu_bar"):
            self.title_menu_bar.show()

    def resizeEvent(self, event):
        keep_bottom = self._should_preserve_log_bottom()
        super().resizeEvent(event)
        if self.start_overlay is not None:
            self.start_overlay.setGeometry(self.centralWidget().rect())

        # Durante un arrastre activo: omitir operaciones costosas (_sizing_moving=True).
        # Justo al salir del drag: _on_exit_size_move ya las hace → _exit_flushed=True
        # para evitar duplicarlas si resizeEvent se dispara de nuevo (p.ej. por setSizes).
        if not getattr(self, "_sizing_moving", False) and not getattr(self, "_exit_flushed", False):
            if hasattr(self, "layout_timer") and hasattr(self, "log_delegate") and self.log_delegate.word_wrap:
                self.layout_timer.start()
                if keep_bottom:
                    self._request_auto_scroll_bottom(sticky=True, duration_ms=1000)
            if hasattr(self, "calls_panel") and self.calls_panel.isVisible():
                self._schedule_fit_calls_panel()
                self._update_calls_search_layout()
            if hasattr(self, "meta_frame"):
                self._update_header_meta_layout()
            if getattr(self, "screen_panel", None) and self.screen_panel.isVisible():
                self._schedule_screen_refit(force=True)
                # scrcpy se reposiciona via QEvent.Resize de screen_host; no se
                # necesita scrcpy_resize_timer en resizeEvent.

        # Overlays de scroll y búsqueda siempre se reposicionan (son baratos)
        self._position_scroll_overlays()
        self._position_search_overlays()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and event.matches(QKeySequence.Find):
            self.show_context_search()
            event.accept()
            return True
        # Bloquear el handle del splitter entre log y screen_panel (no redimensionable)
        if obj is getattr(self, "_screen_panel_handle", None):
            if event.type() in (
                QEvent.MouseButtonPress,
                QEvent.MouseMove,
                QEvent.MouseButtonRelease,
                QEvent.MouseButtonDblClick,
            ):
                return True  # consumir el evento → no arrastra
        if obj is getattr(self, "screen_host", None) and event.type() == QEvent.Resize:
            self._schedule_screen_refit()
            # Reposicionar scrcpy síncronamente: Qt ya actualizó screen_host.rect()
            # antes de enviar QEvent.Resize, así que las coordenadas son correctas
            # aquí mismo. No hacen falta timers: window moves siguen automáticamente
            # (scrcpy es WS_CHILD de MainWindow, sus coords son relativas al cliente),
            # y resizes se cubren con este handler.
            if getattr(self, "scrcpy_embedded", False):
                self._resize_embedded_scrcpy()
            overlay = getattr(self, "_scrcpy_loading_overlay", None)
            if overlay is not None:
                try:
                    overlay.setGeometry(self.screen_host.rect())
                except RuntimeError:
                    self._scrcpy_loading_overlay = None
        log_view = getattr(self, "log_view", None)
        api_view = getattr(self, "api_view", None)
        if log_view and obj in (log_view, log_view.viewport()):
            if event.type() == QEvent.Resize:
                keep_bottom = self._should_preserve_log_bottom()
                self._log_width_changed()
                if keep_bottom:
                    self._request_auto_scroll_bottom(sticky=True, duration_ms=1000)
                self._position_scroll_overlays()
                self._position_search_overlays()
            elif event.type() == QEvent.FocusOut:
                QTimer.singleShot(0, self._clear_log_selection_if_focus_left)
            elif event.type() in (QEvent.Enter, QEvent.MouseMove):
                self._show_scroll_overlay(log_view, getattr(self, "log_scroll_overlay", None))
                if self.hover_highlight_enabled and event.type() == QEvent.MouseMove:
                    self._update_hover_highlight(event)
            elif event.type() == QEvent.Leave:
                self._clear_hover_highlight()
                QTimer.singleShot(
                    120,
                    lambda: self._maybe_hide_scroll_overlay(
                        self.log_view,
                        getattr(self, "log_scroll_overlay", None),
                    ),
                )
            elif event.type() == QEvent.Wheel:
                if self._auto_scroll_pending:
                    self._clear_auto_scroll_state()
                if self._handle_smooth_wheel(log_view, event):
                    return True
            elif event.type() == QEvent.KeyPress and self._auto_scroll_pending:
                if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Home, Qt.Key_End):
                    self._clear_auto_scroll_state()
        if log_view and obj is log_view.verticalScrollBar():
            if event.type() == QEvent.MouseButtonPress and self._auto_scroll_pending:
                self._clear_auto_scroll_state()
            elif event.type() == QEvent.Wheel:
                if self._auto_scroll_pending:
                    self._clear_auto_scroll_state()
                if self._handle_smooth_wheel(log_view, event):
                    return True
        if api_view and obj in (api_view, api_view.viewport()):
            if event.type() == QEvent.Resize:
                self._position_scroll_overlays()
                self._position_search_overlays()
            elif event.type() in (QEvent.Enter, QEvent.MouseMove):
                self._show_scroll_overlay(api_view, getattr(self, "calls_scroll_overlay", None))
            elif event.type() == QEvent.Leave:
                QTimer.singleShot(
                    120,
                    lambda: self._maybe_hide_scroll_overlay(
                        self.api_view,
                        getattr(self, "calls_scroll_overlay", None),
                    ),
                )
            elif event.type() == QEvent.Wheel:
                if self._handle_smooth_wheel(api_view, event):
                    return True
        if api_view and obj is api_view.verticalScrollBar() and event.type() == QEvent.Wheel:
            if self._handle_smooth_wheel(api_view, event):
                return True
        return super().eventFilter(obj, event)

    def _clear_log_selection_if_focus_left(self):
        log_view = getattr(self, "log_view", None)
        if not log_view:
            return
        focus = QApplication.focusWidget()
        if focus and (focus is log_view or focus is log_view.viewport() or log_view.isAncestorOf(focus)):
            return
        selection = log_view.selectionModel()
        if selection:
            selection.clearSelection()
        log_view.setCurrentIndex(QModelIndex())

    def _start_clock(self):
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)
        self._tick_clock()

    def _tick_clock(self):
        self.clock_label.setText(datetime.datetime.now().strftime("%Y-%m-%d  %H:%M:%S"))

    # ── Meta panel ────────────────────────────────────────────────────────────
    def _update_meta(self, meta):
        # Guard: evitar 7 setText() con HTML en cada batch si el meta no cambió
        user = self.current_session_user or ""
        meta_sig = (user, tuple(sorted(meta.items())))
        if getattr(self, "_last_meta_sig", None) == meta_sig:
            return
        self._last_meta_sig = meta_sig
        user_field = active_profile().session_user_field
        for key, label in self.meta_labels.items():
            title = self._meta_titles.get(key, key)
            if key == user_field:
                value = self.current_session_user or "Sin sesión"
                value_color = META_VALUE_COLOR if self.current_session_user else "#CE9178"
            else:
                value = meta.get(key, "") or "—"
                value_color = META_VALUE_COLOR
            label.setText(f"<span style='color:{META_LABEL_COLOR}'>{title}</span>&nbsp; <b style='color:{value_color}'>{value}</b>")

    # ── Live ADB ──────────────────────────────────────────────────────────────
    def start_live(self):
        self.clear()
        adb = getattr(self, "_cached_adb_path", "") or find_adb()
        if adb:
            self._cached_adb_path = adb
        if not adb:
            QMessageBox.warning(self, "ADB", "ADB no encontrado. Instala Android Platform Tools.")
            return
        if not active_profile().remote_dir:
            self._start_logcat_live()
            return
        remote_path = active_profile().remote_log_path(datetime.datetime.now())
        if not remote_path:
            QMessageBox.warning(self, "Tiempo real", NO_REMOTE_LOGS_MESSAGE)
            return
        self.close_start_screen()
        self._set_header_mode("REALTIME DEVICE", show_clear=True)
        self.live_stop.clear()
        self.live_thread = QThread(self)
        self.live_worker = LiveWorker(adb, remote_path, self.live_stop, self._current_device_serial())
        self.live_worker.moveToThread(self.live_thread)
        self.live_thread.started.connect(self.live_worker.run)
        self.live_worker.batch.connect(self.add_live_batch)
        # Método de la ventana y no una lambda: así el aviso se pinta en el hilo de la interfaz.
        self.live_worker.failed.connect(self._on_live_failed)
        self.live_worker.finished.connect(self.live_thread.quit)
        self.live_thread.finished.connect(self.live_worker.deleteLater)
        self.live_thread.finished.connect(self.live_thread.deleteLater)
        self.live_thread.start()
        self._set_title_connection_status("Conectado", connected=True)
        log_name = os.path.basename(remote_path)
        self.footer_label.setText(f"Monitorizando en tiempo real  |  {log_name}  |  doble clic en línea JSON para ver formateado")
        self.file_label.setText(f"  {log_name}")

    def _on_live_failed(self, message):
        self._set_title_connection_status(f"ADB: {str(message)[:80]}", error=True)

    def _start_logcat_live(self):
        """Directo cuando el perfil no tiene carpeta de logs: ``adb logcat`` en streaming."""
        adb, serial, error = self._adb_command_base()
        if error:
            QMessageBox.warning(self, "Tiempo real", f"No se puede leer logcat: {error}.")
            return
        package = active_profile().package
        self.close_start_screen()
        self._set_header_mode("REALTIME DEVICE", show_clear=True)
        self.live_stop.clear()
        self.live_thread = QThread(self)
        self.live_worker = LogcatWorker(adb, serial, package, self.live_stop)
        self.live_worker.moveToThread(self.live_thread)
        self.live_thread.started.connect(self.live_worker.run)
        self.live_worker.batch.connect(self.add_live_batch)
        self.live_worker.failed.connect(self._on_logcat_failed)
        self.live_worker.notice.connect(self._on_logcat_notice)
        self.live_worker.finished.connect(self.live_thread.quit)
        self.live_thread.finished.connect(self.live_worker.deleteLater)
        self.live_thread.finished.connect(self.live_thread.deleteLater)
        self.live_thread.start()
        self._set_title_connection_status("Conectado", connected=True)
        source = f"logcat · {package}" if package else "logcat"
        self.footer_label.setText(f"Monitorizando en tiempo real  |  {source}  |  doble clic en línea JSON para ver formateado")
        self.file_label.setText(f"  {source}")

    def _on_logcat_failed(self, message):
        self._set_title_connection_status(f"ADB: {message[:80]}", error=True)

    def _on_logcat_notice(self, message):
        self.footer_label.setText(message)

    def stop_live(self):
        self.live_stop.set()
        # Si la captura acabó sola (móvil desconectado), Qt ya ha borrado el hilo.
        if self.live_thread and isValid(self.live_thread) and self.live_thread.isRunning():
            self.live_thread.quit()
            self.live_thread.wait(1000)
        self.live_thread = None
        self.live_worker = None

    def open_device_screen(self, embed=True):
        scrcpy = find_scrcpy()
        if not scrcpy:
            QMessageBox.warning(
                self,
                "scrcpy no encontrado",
                "No encuentro scrcpy.exe.\n\n"
                "Instala scrcpy o copia su carpeta en una de estas rutas del proyecto:\n"
                "  tools\\scrcpy\\scrcpy.exe\n"
                "  scrcpy\\scrcpy.exe\n\n"
                "También sirve si scrcpy.exe está en el PATH de Windows."
            )
            return

        adb = getattr(self, "_cached_adb_path", "") or find_adb()
        if adb:
            self._cached_adb_path = adb
        self.scrcpy_title = f"{APP_NAME} - Pantalla {os.getpid()}"
        # --max-size 1920: el encoder de algunos dispositivos (Xiaomi/POCO) falla a
        # resolución completa con "Capture/encoding error" y scrcpy RECREA la ventana al
        # reintentar con -m1920, lo que rompe el embed (la pantalla se queda gris). Lanzar
        # ya con 1920 evita el error y la recreación de ventana.
        args = [scrcpy, "--window-title", self.scrcpy_title, "--max-size", "1920"]
        # Modo control: ratón/teclado nativos (sdk) NO inyectan en Xiaomi/HyperOS 2 (bug de
        # Xiaomi). Si el usuario fuerza la captura, usamos UHID (HID virtual) que sí controla,
        # a costa de capturar el ratón (relativo; se suelta con Alt).
        if getattr(self, "scrcpy_force_capture", False):
            args += ["--mouse=uhid", "--keyboard=uhid"]
        embed_host_rect = None
        if embed and os.name == "nt":
            self._show_screen_panel()
            self._fit_screen_panel_width(force=True)
            QApplication.processEvents()
            embed_host_rect = self._screen_host_native_rect()
            host_x, host_y, _host_w, _host_h = embed_host_rect
            args.extend([
                "--window-borderless",
                "--window-x", str(host_x),
                "--window-y", str(host_y),
            ])
        selected_serial = ""
        if adb:
            devices = connected_adb_devices(adb)
            selected_serial, device_error = pick_device_serial(devices, self.selected_device_serial)
            if selected_serial:
                args.extend(["--serial", selected_serial])
            elif len(devices) > 1:
                QMessageBox.warning(self, "Varios dispositivos", device_error)
                return
        if embed and os.name == "nt":
            aspect = adb_device_screen_aspect(adb, selected_serial)
            if aspect and 0.2 < aspect < 2.4:
                self.scrcpy_aspect = aspect
            if embed_host_rect:
                _host_x, _host_y, host_w, host_h = embed_host_rect
                fit_w, fit_h = self._fit_scrcpy_size(host_w, host_h)
                args.extend([
                    "--window-width", str(fit_w),
                    "--window-height", str(fit_h),
                ])

        if self.scrcpy_process and self.scrcpy_process.poll() is None:
            if embed:
                self._show_screen_panel()
                self._fit_screen_panel_width(force=True)
                QApplication.processEvents()
                if self.scrcpy_process is None:
                    # scrcpy se cerró mientras se atendían esos eventos.
                    self.footer_label.setText("La pantalla se ha cerrado. Vuelve a abrirla.")
                    return
                hwnd = self.scrcpy_hwnd or find_window_by_pid(self.scrcpy_process.pid, self.scrcpy_title)
                if hwnd:
                    self.scrcpy_hwnd = hwnd
                    self._embed_scrcpy_window(hwnd)
                    self.footer_label.setText("Pantalla del movil integrada.")
                else:
                    self._start_attach_scrcpy_window()
                return
            if self.scrcpy_embedded:
                self._stop_scrcpy_process()
                # Ocultar el panel de pantalla: scrcpy pasa a ser ventana externa.
                self.screen_panel.setVisible(False)
                self._sync_side_container_visibility()
                self._update_activity_states()
                # Reparar el chrome nativo: mientras scrcpy estaba embebido,
                # ActivationChange y WindowStateChange omitían _schedule_chrome_repair.
                # Si durante ese tiempo Qt quitó WS_THICKFRAME, el drag/resize
                # queda roto hasta la siguiente reparación; la forzamos aquí.
                self._schedule_chrome_repair()
            else:
                hwnd = self.scrcpy_hwnd or find_window_by_pid(self.scrcpy_process.pid, self.scrcpy_title)
                if hwnd:
                    self._restore_external_scrcpy_window(hwnd)
                    self._apply_window_icon(hwnd)
                self.footer_label.setText("scrcpy ya está abierto como ventana externa.")
                return

        try:
            creationflags = 0
            if os.name == "nt":
                creationflags = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
            self.scrcpy_process = subprocess.Popen(
                args,
                cwd=os.path.dirname(scrcpy),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            if embed and os.name == "nt":
                self.scrcpy_attach_attempts = 0
                self._show_loading_overlay()
                self._position_scrcpy_window_over_host_later()
                QTimer.singleShot(250, self._attach_scrcpy_window)
                QTimer.singleShot(900, self._attach_scrcpy_window)
                self.footer_label.setText("Abriendo pantalla integrada con scrcpy.")
                return
            self.scrcpy_embedded = False
            self.scrcpy_hwnd = 0
            if os.name == "nt":
                self._apply_scrcpy_window_icon_later()
            self.footer_label.setText("Pantalla del móvil abierta con scrcpy.")
        except Exception as exc:
            QMessageBox.critical(self, "Error abriendo scrcpy", str(exc))

    def _show_loading_overlay(self):
        """Crea (o reactiva) el overlay de carga sobre screen_host."""
        existing = getattr(self, "_scrcpy_loading_overlay", None)
        if existing is not None:
            try:
                existing.stop()
            except RuntimeError:
                pass
        overlay = ScrcpyLoadingOverlay(self.screen_host)
        overlay.setGeometry(self.screen_host.rect())
        overlay.show()
        overlay.raise_()
        self._scrcpy_loading_overlay = overlay

    def _hide_loading_overlay(self):
        """Oculta y destruye el overlay de carga."""
        overlay = getattr(self, "_scrcpy_loading_overlay", None)
        if overlay is not None:
            try:
                overlay.stop()
            except RuntimeError:
                pass
            self._scrcpy_loading_overlay = None

    def _show_screen_panel(self):
        self._dbg_style("_show_screen_panel  INICIO")
        keep_bottom = self._should_preserve_log_bottom()
        self.screen_panel.setVisible(True)
        self._sync_side_container_visibility()
        self._update_activity_states()
        if hasattr(self, "main_splitter"):
            sizes = self.main_splitter.sizes()
            if len(sizes) >= 4 and sizes[3] < 260:
                total = max(sum(sizes), 1)
                side = sizes[2]
                calls = max(sizes[0], 300)
                screen = min(420, max(320, total // 4))
                log = max(total - calls - side - screen, 420)
                self.main_splitter.setSizes([calls, log, side, screen])
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)
        self._dbg_style("_show_screen_panel  antes processEvents")
        QApplication.processEvents()
        self._dbg_style("_show_screen_panel  tras  processEvents")
        # processEvents puede provocar que Qt restablezca WS_THICKFRAME (ventana
        # sin marco con resize nativo). Reparar el chrome aquí para que el
        # drag/resize funcione aunque scrcpy esté a punto de embeberse.
        self._repair_window_chrome()
        self._dbg_style("_show_screen_panel  tras  repair_chrome")
        self._schedule_screen_refit(force=True)

    def _schedule_screen_refit(self, force=False):
        if not getattr(self, "screen_panel", None) or not self.screen_panel.isVisible():
            return
        self._screen_refit_force = self._screen_refit_force or bool(force)
        QTimer.singleShot(0, self._refit_embedded_screen)
        if hasattr(self, "screen_refit_timer"):
            self.screen_refit_timer.start()
        # Qt y el splitter pueden tardar unos ciclos en estabilizarse durante
        # un resize manual; estos asentamientos evitan que scrcpy conserve
        # dimensiones anteriores.
        for delay in (90, 180, 320):
            QTimer.singleShot(delay, self._refit_embedded_screen)

    def _refit_embedded_screen(self):
        if not getattr(self, "screen_panel", None) or not self.screen_panel.isVisible():
            return
        force = bool(getattr(self, "_screen_refit_force", False))
        self._screen_refit_force = False
        self._fit_screen_panel_width(force=force)
        self._resize_embedded_scrcpy()
        # Si _fit_screen_panel_width cambió el ancho del splitter, el layout necesita
        # un ciclo de eventos para asentarse antes de que screen_host.rect() refleje el
        # nuevo tamaño. El timer de 70 ms dispara _resize_embedded_scrcpy una vez más
        # asegurando que el alto (y la posición) del móvil estén correctos.
        if getattr(self, "scrcpy_embedded", False) and hasattr(self, "scrcpy_resize_timer"):
            self.scrcpy_resize_timer.start()

    def _target_screen_panel_width(self):
        if not hasattr(self, "screen_host"):
            return 0
        aspect = self.scrcpy_aspect or (9 / 19.5)
        host_h = max(self.screen_host.height(), 1)
        chrome = max(self.screen_panel.width() - self.screen_host.width(), 18)
        target = int(host_h * aspect) + chrome
        return max(300, target)

    def _fit_screen_panel_width(self, force=False):
        if self._screen_fit_guard:
            return
        if not getattr(self, "screen_panel", None) or not self.screen_panel.isVisible():
            return
        if not getattr(self, "main_splitter", None):
            return
        sizes = self.main_splitter.sizes()
        if len(sizes) < 4:
            return
        target = self._target_screen_panel_width()
        if target <= 0:
            return
        total = max(sum(sizes), 1)
        calls_visible = self.calls_panel.isVisible()
        calls_min = min(max(sizes[0], 0), 300) if calls_visible else 0
        log_min = max(170, min(420, int(total * 0.32)))
        max_target = max(300, total - calls_min - log_min - sizes[2])
        target = min(max(target, 300), max_target)
        current = sizes[3]  # la Pantalla es la sección 3 del splitter
        if abs(current - target) <= 6:
            return
        self._screen_fit_guard = True
        try:
            delta = target - current
            sizes[3] = target
            if delta > 0:
                # Tomar primero del log (1), luego de llamadas (0); el panel lateral (2) intacto.
                from_log = min(delta, max(0, sizes[1] - log_min))
                sizes[1] -= from_log
                delta -= from_log
                if delta > 0 and calls_visible:
                    sizes[0] = max(calls_min, sizes[0] - delta)
            elif delta < 0:
                sizes[1] += -delta
            self.main_splitter.setSizes(sizes)
        finally:
            self._screen_fit_guard = False
        QTimer.singleShot(0, self._resize_embedded_scrcpy)

    def _start_attach_scrcpy_window(self):
        self.scrcpy_attach_attempts = 0
        self._attach_scrcpy_window()

    def _attach_scrcpy_window(self):
        if not self.scrcpy_process or self.scrcpy_process.poll() is not None:
            self._hide_loading_overlay()
            self.footer_label.setText("scrcpy se cerro antes de integrarse.")
            return
        # Guard: el timer de 900 ms puede dispararse después de que el de 250 ms
        # ya haya completado el embed; sin este check se haría un segundo SetParent
        # sobre la ventana ya embebida, dejando el WS_CHILD en estado race-conditioned.
        if self.scrcpy_embedded:
            return
        hwnd = find_window_by_pid(self.scrcpy_process.pid, self.scrcpy_title)
        if not hwnd:
            hwnd = find_window_by_title(self.scrcpy_title)
        if not hwnd:
            self.scrcpy_attach_attempts += 1
            if self.scrcpy_attach_attempts >= 24:
                self._hide_loading_overlay()
                self.footer_label.setText("No se pudo integrar scrcpy. La pantalla puede estar abierta fuera.")
                return
            QTimer.singleShot(250, self._attach_scrcpy_window)
            return
        self._hide_loading_overlay()
        self.scrcpy_hwnd = hwnd
        self._embed_scrcpy_window(hwnd)
        self.footer_label.setText("Pantalla del movil integrada.")
        self._fit_screen_panel_width(force=True)
        # El posicionamiento inicial lo hace _embed_scrcpy_window → _resize_embedded_scrcpy.
        # El QEvent.Resize de screen_host se encargará de todos los ajustes posteriores
        # síncronamente, sin necesidad de timers escalonados.

    def _embed_scrcpy_window(self, hwnd):
        if os.name != "nt" or not hwnd:
            return
        self._dbg_style("_embed_scrcpy_window  INICIO")
        # Usar el HWND de la VENTANA PRINCIPAL, no el de screen_host.
        # Si se llama screen_host.winId() se materializa un HWND nativo que cubre
        # la zona de resize y Windows dirige WM_NCHITTEST al child en vez de al padre,
        # rompiendo drag/resize aunque WS_THICKFRAME siga presente.
        host_hwnd = int(self.winId())
        self._dbg_style("_embed_scrcpy_window  tras winId()")
        self._remember_scrcpy_aspect(hwnd)
        style = get_window_long(hwnd, GWL_STYLE)
        style &= ~(WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)
        style |= WS_CHILD | WS_VISIBLE
        set_window_long(hwnd, GWL_STYLE, style)
        # Notificar a DWM el cambio de estilo ANTES de reparentar.
        # Sin SWP_FRAMECHANGED aquí el frame del child puede quedar en estado stale
        # y romperse tras perder/ganar foco.
        _SWP_NOMOVE = 0x0002
        user32.SetWindowPos(
            hwnd, None, 0, 0, 0, 0,
            _SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        # Reparar chrome del padre de forma sincrónica antes de reparentar:
        # una vez scrcpy_embedded=True, ActivationChange ya no llama a
        # _schedule_chrome_repair, así que hay que asegurar WS_THICKFRAME aquí.
        self._repair_window_chrome()
        self._dbg_style("_embed_scrcpy_window  tras repair_chrome / antes SetParent")
        user32.SetParent(hwnd, host_hwnd)
        self._dbg_style("_embed_scrcpy_window  tras SetParent")
        self.scrcpy_embedded = True
        user32.ShowWindow(hwnd, SW_SHOW)
        self._dbg_style("_embed_scrcpy_window  tras ShowWindow")
        # Dar foco al hijo inmediatamente para que SDL2 reciba WM_SETFOCUS
        # y empiece a procesar eventos de ratón y teclado.
        # WS_EX_NOACTIVATE no se usa aquí: aunque evitaría que SDL2 restableciera
        # sus flags de ventana, también impide que el child reciba WM_SETFOCUS,
        # lo que hace que SDL2 ignore completamente el input (teclado y ratón).
        # Como child window, WS_THICKFRAME es inofensivo y no afecta al padre.
        user32.SetFocus(hwnd)
        self._resize_embedded_scrcpy()
        # Arrancar el watchdog que detecta si scrcpy muere espontáneamente
        self.scrcpy_watchdog_timer.start()

    def _check_scrcpy_alive(self):
        """Watchdog: detecta si scrcpy se cerró por su cuenta mientras estaba embebido.

        Sin esto, scrcpy_embedded queda True indefinidamente y _repair_window_chrome
        nunca vuelve a ejecutarse: el resize/drag de Charmie queda roto para siempre.
        """
        if not getattr(self, "scrcpy_embedded", False):
            self.scrcpy_watchdog_timer.stop()
            return
        if not self.scrcpy_process or self.scrcpy_process.poll() is not None:
            # scrcpy murió por su cuenta
            self.scrcpy_watchdog_timer.stop()
            self.scrcpy_hwnd = 0
            self.scrcpy_embedded = False
            self.scrcpy_process = None
            self.scrcpy_aspect = None
            if hasattr(self, "screen_panel"):
                self.screen_panel.setVisible(False)
            self._sync_side_container_visibility()
            self._update_activity_states()
            self._schedule_chrome_repair()
            self.footer_label.setText("scrcpy se cerró.")

    def _remember_scrcpy_aspect(self, hwnd):
        if os.name != "nt" or not hwnd:
            return
        rect = WINRECT()
        if user32.GetClientRect(hwnd, ctypes.byref(rect)):
            w = max(rect.right - rect.left, 1)
            h = max(rect.bottom - rect.top, 1)
            if w > 20 and h > 20 and self.scrcpy_aspect is None:
                self.scrcpy_aspect = w / h

    def _screen_host_native_size(self):
        return self._screen_host_native_rect()[2:]

    def _fit_scrcpy_size(self, host_w, host_h):
        aspect = self.scrcpy_aspect or (9 / 19.5)
        host_w = max(int(host_w), 1)
        host_h = max(int(host_h), 1)
        host_aspect = host_w / max(host_h, 1)
        if host_aspect > aspect:
            fit_h = host_h
            fit_w = max(1, int(fit_h * aspect))
        else:
            fit_w = host_w
            fit_h = max(1, int(fit_w / aspect))
        return fit_w, fit_h

    def _screen_host_native_rect(self):
        """Devuelve (x, y, w, h) de screen_host en píxeles físicos.

        Cuando scrcpy está embebido (hijo del HWND principal), x e y son
        relativos al origen del área cliente de la ventana principal, que es
        exactamente lo que espera SetWindowPos.

        Cuando scrcpy NO está embebido (ventana flotante), x e y son coordenadas
        absolutas de pantalla, que es lo que necesita _position_scrcpy_window_over_host.

        IMPORTANTE: nunca se llama a screen_host.winId() aquí porque materializar
        un HWND nativo en screen_host hace que Windows dirija WM_NCHITTEST a ese
        child en vez de a la ventana principal, rompiendo drag/resize.
        """
        dpr = self.devicePixelRatioF()
        rect = self.screen_host.rect()
        w = max(int(rect.width() * dpr), 1)
        h = max(int(rect.height() * dpr), 1)
        if getattr(self, "scrcpy_embedded", False):
            # Coordenadas relativas al cliente de la ventana principal
            pos = self.screen_host.mapTo(self, QPoint(0, 0))
            return (int(pos.x() * dpr), int(pos.y() * dpr), w, h)
        # Coordenadas absolutas de pantalla (para _position_scrcpy_window_over_host)
        pos = self.screen_host.mapToGlobal(QPoint(0, 0))
        return (int(pos.x() * dpr), int(pos.y() * dpr), w, h)

    def _position_scrcpy_window_over_host_later(self):
        for delay in (60, 140, 260):
            QTimer.singleShot(delay, self._position_scrcpy_window_over_host)

    def _position_scrcpy_window_over_host(self):
        if os.name != "nt" or not self.scrcpy_process or self.scrcpy_process.poll() is not None:
            return
        hwnd = self.scrcpy_hwnd or find_window_by_pid(self.scrcpy_process.pid, self.scrcpy_title)
        if not hwnd:
            hwnd = find_window_by_title(self.scrcpy_title)
        if not hwnd:
            return
        x, y, w, h = self._screen_host_native_rect()
        fit_w, fit_h = self._fit_scrcpy_size(w, h)
        fit_x = x + max(0, int((w - fit_w) / 2))
        fit_y = y + max(0, int((h - fit_h) / 2))
        user32.SetWindowPos(
            hwnd,
            0,
            fit_x,
            fit_y,
            fit_w,
            fit_h,
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOCOPYBITS,
        )

    def _resize_embedded_scrcpy(self):
        if os.name != "nt" or not self.scrcpy_hwnd or not self.scrcpy_embedded:
            return
        # scrcpy es hijo de la ventana principal (no de screen_host), así que las
        # coordenadas deben ser relativas al origen del cliente de la ventana principal.
        host_x, host_y, host_w, host_h = self._screen_host_native_rect()
        fit_w, fit_h = self._fit_scrcpy_size(host_w, host_h)
        # Centrar dentro del área de screen_host, pero con origen en la ventana principal
        center_x = max(0, int((host_w - fit_w) / 2))
        center_y = max(0, int((host_h - fit_h) / 2))
        fit_x = host_x + center_x
        fit_y = host_y + center_y
        if SCRCPY_DEBUG:
            print(
                f"[DBG RESIZE] host=({host_x},{host_y},{host_w},{host_h})"
                f"  fit=({fit_x},{fit_y},{fit_w},{fit_h})"
                f"  sh_qt=({self.screen_host.x()},{self.screen_host.y()}"
                f",{self.screen_host.width()},{self.screen_host.height()})"
                f"  dpr={self.devicePixelRatioF():.2f}",
                flush=True,
            )
        user32.SetWindowPos(
            self.scrcpy_hwnd,
            0,
            fit_x,
            fit_y,
            fit_w,
            fit_h,
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOCOPYBITS,
        )
        lparam = (fit_h << 16) | (fit_w & 0xFFFF)
        user32.SendMessageW(self.scrcpy_hwnd, WM_SIZE, 0, lparam)
        user32.InvalidateRect(self.scrcpy_hwnd, None, False)

    def capture_screen_to_clipboard(self):
        """Captura la pantalla real del móvil (adb screencap) y la copia al portapapeles."""
        pixmap = self._grab_device_screenshot()
        if pixmap is None:
            return
        QApplication.clipboard().setPixmap(pixmap)
        if hasattr(self, "footer_label"):
            self.footer_label.setText("Captura copiada al portapapeles")
        self._show_copy_toast("captura")

    def capture_and_highlight(self):
        """Captura la pantalla del móvil y abre el resaltador para marcar algo sobre ella."""
        pixmap = self._grab_device_screenshot()
        if pixmap is None:
            return
        dialog = AnnotateDialog(self, pixmap)
        if dialog.exec() == QDialog.Accepted:
            if hasattr(self, "footer_label"):
                self.footer_label.setText("Captura resaltada copiada al portapapeles")
            self._show_copy_toast("captura resaltada")

    def _grab_device_screenshot(self):
        """Pantalla actual del móvil como QPixmap, o None si no se pudo capturar (ya avisado)."""
        adb, serial, error = self._adb_command_base()
        if error:
            QMessageBox.warning(self, "Capturar pantalla", error)
            return None
        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(["exec-out", "screencap", "-p"])
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=15,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Capturar pantalla", str(exc))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        if proc.returncode != 0 or not proc.stdout:
            err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
            QMessageBox.critical(self, "Capturar pantalla", err or "No se pudo capturar la pantalla.")
            return None
        # Algunas ROMs insertan \r\r\n en el flujo PNG; saneamos como en el Inspector.
        data = proc.stdout
        png_start = data.find(b"\x89PNG\r\n\x1a\n")
        if png_start < 0:
            png_start = data.find(b"\x89PNG")
        if png_start > 0:
            data = data[png_start:]
        data = data.replace(b"\r\r\n", b"\r\n")
        pixmap = QPixmap()
        if not pixmap.loadFromData(data, "PNG"):
            QMessageBox.critical(self, "Capturar pantalla", "No se pudo leer la captura PNG.")
            return None
        return pixmap

    # ───────────────────── Panel lateral: Portapapeles + Guardados ──────────────
    def _build_side_tools_panel(self):
        panel = QWidget()
        panel.setObjectName("SideToolsPanel")
        panel.setMinimumWidth(280)
        panel.setMaximumWidth(380)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 12, 8, 8)
        lay.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Herramientas")
        title.setObjectName("PanelTitle")
        header.addWidget(title)
        header.addStretch(1)
        close_btn = self._panel_button("close", "Ocultar panel")
        close_btn.clicked.connect(self._hide_side_tools)
        header.addWidget(close_btn)
        lay.addLayout(header)

        self.side_tools_tabs = QTabWidget()
        self.side_tools_tabs.addTab(self._build_clipboard_tab(), "Portapapeles")
        self.side_tools_tabs.addTab(self._build_saved_tab(), "Guardados")
        self.forms_tab = FormsTab(self)
        self.side_tools_tabs.addTab(self.forms_tab, "Formularios")
        self.macros_tab = MacrosTab(self)
        self.side_tools_tabs.addTab(self.macros_tab, "Macros")
        self.side_tools_tabs.tabBar().setUsesScrollButtons(False)
        self.side_tools_tabs.tabBar().setExpanding(True)
        self.side_tools_tabs.currentChanged.connect(lambda _i: self._update_activity_states())
        lay.addWidget(self.side_tools_tabs, 1)

        hint = QLabel("Doble clic = escribir en el campo enfocado del móvil")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8pt;")
        lay.addWidget(hint)
        panel.setVisible(False)  # oculto hasta que el usuario lo abra con su botón
        return panel

    def _build_clipboard_tab(self):
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(4)
        bar = QHBoxLayout()
        info = QLabel("Texto copiado")
        info.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        bar.addWidget(info)
        bar.addStretch(1)
        clear_btn = self._panel_button("trash", "Borrar el historial del portapapeles")
        clear_btn.clicked.connect(self._clear_clip_history)
        bar.addWidget(clear_btn)
        v.addLayout(bar)

        self.clip_list = QListWidget()
        self.clip_list.setAlternatingRowColors(True)
        self.clip_list.itemDoubleClicked.connect(self._on_clip_double_clicked)
        v.addWidget(self.clip_list, 1)

        self._clip_history = self._load_clip_history()
        self._refresh_clip_list()
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)
        return tab

    def _build_saved_tab(self):
        tab = QWidget()
        v = QVBoxLayout(tab)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(4)
        bar = QHBoxLayout()
        for icon_name, tip, slot in (
            ("folder-plus", "Nueva carpeta", self._saved_add_folder),
            ("file-plus", "Nuevo dato", self._saved_add_entry),
            ("edit", "Editar selección", self._saved_edit),
            ("trash", "Borrar selección", self._saved_delete),
        ):
            b = self._panel_button(icon_name, tip)
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)

        self.saved_tree = QTreeWidget()
        self.saved_tree.setHeaderHidden(True)
        self.saved_tree.setColumnCount(1)
        self.saved_tree.itemDoubleClicked.connect(self._on_saved_double_clicked)
        v.addWidget(self.saved_tree, 1)
        self._load_saved_items_into_tree()
        return tab

    def _hide_side_tools(self):
        if hasattr(self, "side_tools_panel"):
            self.side_tools_panel.setVisible(False)
            self._sync_side_container_visibility()
            self._update_activity_states()

    def toggle_side_tools(self, which=None):
        panel = self.side_tools_panel
        if which in ("clip", "saved"):
            idx = 0 if which == "clip" else 1
            if not panel.isHidden() and self.side_tools_tabs.currentIndex() == idx:
                panel.setVisible(False)
            else:
                panel.setVisible(True)
                self.side_tools_tabs.setCurrentIndex(idx)
        else:
            panel.setVisible(panel.isHidden())  # alternar conservando la pestaña actual
        if not panel.isHidden():
            self._ensure_side_tools_width()
            if not self.screen_panel.isHidden():
                self._schedule_screen_refit(force=True)
        self._update_activity_states()

    def _sync_side_container_visibility(self):
        if not hasattr(self, "screen_side_container"):
            return
        tools = getattr(self, "side_tools_panel", None)
        screen = getattr(self, "screen_panel", None)
        # isHidden() refleja el setVisible explícito sin depender de que el contenedor
        # (ancestro) esté visible — evita la dependencia circular contenedor↔hijo.
        vis = bool((tools and not tools.isHidden()) or (screen and not screen.isHidden()))
        self.screen_side_container.setVisible(vis)

    def _ensure_side_tools_width(self):
        if not getattr(self, "main_splitter", None):
            return
        sizes = self.main_splitter.sizes()
        if len(sizes) < 3:
            return
        need = max(self.side_tools_panel.minimumWidth() + 12, 140)
        if sizes[2] >= need:
            return
        grow = need - sizes[2]
        take = min(grow, max(0, sizes[1] - 320))
        sizes[1] -= take
        sizes[2] += take
        grow -= take
        if grow > 0:
            take2 = min(grow, max(0, sizes[0] - 200))
            sizes[0] -= take2
            sizes[2] += take2
        self.main_splitter.setSizes(sizes)

    # ── Portapapeles ────────────────────────────────────────────────────────
    def _load_clip_history(self):
        raw = self.settings.value("clipboard_history", [])
        if raw is None:
            return []
        if isinstance(raw, str):
            return [raw] if raw else []
        try:
            return [str(x) for x in list(raw) if str(x)]
        except Exception:
            return []

    def _save_clip_history(self):
        self.settings.setValue("clipboard_history", list(self._clip_history))
        self.settings.sync()

    def _on_clipboard_changed(self):
        cb = QApplication.clipboard()
        try:
            md = cb.mimeData()
        except Exception:
            return
        if md is not None and md.hasImage() and not md.hasText():
            return  # capturas de imagen (botón 📷): no se guardan como texto
        text = cb.text()
        if not text or not text.strip():
            return
        self._push_clip_text(text)

    def _push_clip_text(self, text):
        if not hasattr(self, "_clip_history"):
            self._clip_history = []
        self._clip_history = [t for t in self._clip_history if t != text]
        self._clip_history.insert(0, text)
        del self._clip_history[50:]
        self._save_clip_history()
        self._refresh_clip_list()

    def _refresh_clip_list(self):
        if not hasattr(self, "clip_list"):
            return
        self.clip_list.clear()
        for text in self._clip_history:
            stripped = text.strip()
            label = stripped.splitlines()[0] if stripped else text
            if len(label) > 60:
                label = label[:57] + "…"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, text)
            item.setToolTip(text if len(text) < 400 else text[:400] + "…")
            self.clip_list.addItem(item)

    def _on_clip_double_clicked(self, item):
        text = item.data(Qt.UserRole)
        if text:
            self._send_text_to_device(text)

    def _clear_clip_history(self):
        self._clip_history = []
        self._save_clip_history()
        self._refresh_clip_list()

    # ── Guardados (árbol de carpetas) ───────────────────────────────────────
    def _saved_items_path(self):
        # Ruta fija y predecible (no depende del nombre de la app en QStandardPaths).
        base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_NAME)
        os.makedirs(base, exist_ok=True)
        return os.path.join(base, "saved_items.json")

    def _load_saved_items_into_tree(self):
        self.saved_tree.clear()
        data = {}
        path = self._saved_items_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except Exception:
                data = {}
        for node in (data.get("items") or []):
            self.saved_tree.addTopLevelItem(self._dict_to_saved_item(node))

    def _dict_to_saved_item(self, node):
        name = str(node.get("name", ""))
        ntype = node.get("type", "entry")
        if ntype == "folder":
            it = self._make_saved_item(name, "folder")
            for child in (node.get("children") or []):
                it.addChild(self._dict_to_saved_item(child))
        else:
            it = self._make_saved_item(name, "entry", str(node.get("value", "")))
        return it

    def _make_saved_item(self, name, ntype, value=""):
        it = QTreeWidgetItem([name])
        role = {"type": ntype}
        if ntype == "entry":
            role["value"] = value
            it.setToolTip(0, "Doble clic: escribir en el móvil")
            it.setIcon(0, self.style().standardIcon(QStyle.SP_FileIcon))
            # Una entrada nunca acepta hijos: no es contenedor.
            it.setFlags(it.flags() & ~Qt.ItemIsDropEnabled)
        else:
            it.setToolTip(0, "Carpeta (doble clic para desplegar; los datos van dentro)")
            it.setIcon(0, self.style().standardIcon(QStyle.SP_DirIcon))
            # Mostrar siempre la flecha de despliegue, aunque la carpeta esté vacía,
            # para que se vea claramente que es un contenedor.
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        it.setData(0, Qt.UserRole, role)
        return it

    def _saved_item_to_dict(self, item):
        role = item.data(0, Qt.UserRole) or {}
        ntype = role.get("type", "entry")
        node = {"name": item.text(0), "type": ntype}
        if ntype == "entry":
            node["value"] = role.get("value", "")
        else:
            node["children"] = [
                self._saved_item_to_dict(item.child(i)) for i in range(item.childCount())
            ]
        return node

    def _save_saved_items(self):
        items = [
            self._saved_item_to_dict(self.saved_tree.topLevelItem(i))
            for i in range(self.saved_tree.topLevelItemCount())
        ]
        try:
            with open(self._saved_items_path(), "w", encoding="utf-8") as fh:
                json.dump({"items": items}, fh, ensure_ascii=False, indent=2)
        except Exception as exc:
            QMessageBox.warning(self, "Guardados", f"No se pudo guardar:\n{exc}")

    def _saved_target_parent(self):
        item = self.saved_tree.currentItem()
        if item is None:
            return None
        role = item.data(0, Qt.UserRole) or {}
        if role.get("type") == "folder":
            return item
        return item.parent()

    def _saved_add_folder(self):
        name, ok = QInputDialog.getText(self, "Nueva carpeta", "Nombre de la carpeta:")
        if not ok or not name.strip():
            return
        it = self._make_saved_item(name.strip(), "folder")
        parent = self._saved_target_parent()
        if parent is None:
            self.saved_tree.addTopLevelItem(it)
        else:
            parent.addChild(it)
            parent.setExpanded(True)
        # Dejar la carpeta nueva seleccionada para que el siguiente dato caiga dentro.
        self.saved_tree.setCurrentItem(it)
        it.setExpanded(True)
        self._save_saved_items()

    def _saved_add_entry(self):
        res = self._prompt_saved_entry()
        if res is None:
            return
        name, value = res
        it = self._make_saved_item(name, "entry", value)
        parent = self._saved_target_parent()
        if parent is None:
            self.saved_tree.addTopLevelItem(it)
        else:
            parent.addChild(it)
            parent.setExpanded(True)
        # Mantener seleccionada la entrada: el siguiente dato cae en su misma carpeta.
        self.saved_tree.setCurrentItem(it)
        self._save_saved_items()

    def _saved_edit(self):
        item = self.saved_tree.currentItem()
        if item is None:
            return
        role = item.data(0, Qt.UserRole) or {}
        if role.get("type") == "folder":
            name, ok = QInputDialog.getText(self, "Renombrar carpeta", "Nombre:", text=item.text(0))
            if ok and name.strip():
                item.setText(0, name.strip())
                self._save_saved_items()
        else:
            res = self._prompt_saved_entry(item.text(0), role.get("value", ""))
            if res is None:
                return
            name, value = res
            item.setText(0, name)
            item.setData(0, Qt.UserRole, {"type": "entry", "value": value})
            self._save_saved_items()

    def _saved_delete(self):
        item = self.saved_tree.currentItem()
        if item is None:
            return
        role = item.data(0, Qt.UserRole) or {}
        kind = "la carpeta y todo su contenido" if role.get("type") == "folder" else "el dato"
        if QMessageBox.question(self, "Borrar", f"¿Borrar {kind} «{item.text(0)}»?") != QMessageBox.Yes:
            return
        parent = item.parent()
        if parent is None:
            self.saved_tree.takeTopLevelItem(self.saved_tree.indexOfTopLevelItem(item))
        else:
            parent.removeChild(item)
        self._save_saved_items()

    def _on_saved_double_clicked(self, item, _col=0):
        role = item.data(0, Qt.UserRole) or {}
        if role.get("type") == "entry":
            self._send_text_to_device(role.get("value", ""))

    def _prompt_saved_entry(self, name="", value=""):
        dlg = QDialog(self)
        dlg.setWindowTitle("Dato guardado")
        form = QFormLayout(dlg)
        name_edit = QLineEdit(name)
        name_edit.setPlaceholderText("Ej.: PIN almacén, DNI de ejemplo…")
        value_edit = QPlainTextEdit(value)
        value_edit.setPlaceholderText("El texto que se escribirá en el móvil")
        value_edit.setFixedHeight(80)
        form.addRow("Etiqueta:", name_edit)
        form.addRow("Valor:", value_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() != QDialog.Accepted:
            return None
        n = name_edit.text().strip()
        val = value_edit.toPlainText()
        if not n:
            n = (val.strip().splitlines()[0] if val.strip() else "Dato")[:40]
        return (n, val)

    # ── Escribir texto en el móvil (adb input) ──────────────────────────────
    def _adb_escape_text(self, text):
        # `input text`: el espacio se codifica como %s; el resto de metacaracteres del
        # shell de Android se escapan con backslash para que se escriban literalmente.
        out = []
        for ch in text:
            if ch == " ":
                out.append("%s")
            elif ch in "\\\"'`$&|;<>()*?~![]{}#":
                out.append("\\" + ch)
            else:
                out.append(ch)
        return "".join(out)

    def _send_text_to_device(self, text):
        text = text or ""
        if not text:
            return
        adb, serial, error = self._adb_command_base()
        if error:
            QMessageBox.warning(self, "Escribir en el móvil", error)
            return
        base = [adb] + (["-s", serial] if serial else [])
        lines = text.split("\n")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for i, line in enumerate(lines):
                if line:
                    subprocess.run(
                        base + ["shell", "input", "text", self._adb_escape_text(line)],
                        capture_output=True, timeout=10, **hidden_subprocess_kwargs(),
                    )
                if i < len(lines) - 1:
                    subprocess.run(
                        base + ["shell", "input", "keyevent", "66"],
                        capture_output=True, timeout=5, **hidden_subprocess_kwargs(),
                    )
        except Exception as exc:
            QMessageBox.critical(self, "Escribir en el móvil", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if hasattr(self, "footer_label"):
            self.footer_label.setText("Texto enviado al móvil")
        self._show_copy_toast("enviado al móvil")

    def set_force_capture(self, enabled):
        """Activa/desactiva el control por UHID (ratón+teclado capturados)."""
        enabled = bool(enabled)
        self.scrcpy_force_capture = enabled
        self.settings.setValue("scrcpy_force_capture", enabled)
        if hasattr(self, "force_capture_btn") and self.force_capture_btn.isChecked() != enabled:
            self.force_capture_btn.blockSignals(True)
            self.force_capture_btn.setChecked(enabled)
            self.force_capture_btn.blockSignals(False)
        # Si la pantalla está abierta, relanzar scrcpy para aplicar el nuevo modo.
        running = getattr(self, "scrcpy_embedded", False) or bool(
            getattr(self, "scrcpy_process", None) and self.scrcpy_process.poll() is None
        )
        if running:
            self.close_device_screen()
            QTimer.singleShot(250, lambda: self.open_device_screen(embed=True))
        if enabled:
            self.footer_label.setText("Captura UHID activa — pulsa Alt para soltar el ratón.")
            self._show_copy_toast("captura ratón+teclado")
        else:
            self.footer_label.setText("Captura desactivada — ratón nativo (sin control de clics en HyperOS 2).")

    # ── Instalar APK ────────────────────────────────────────────────────────────
    def install_apk(self):
        """Selecciona una APK del PC y la instala en el dispositivo conectado vía adb."""
        adb, serial, error = self._adb_command_base()
        if error:
            QMessageBox.warning(self, "Instalar APK", error)
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar APK", "", "APK de Android (*.apk)"
        )
        if not path:
            return

        cmd = [adb]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(["install", "-r", path])

        self._apk_progress = QProgressDialog(
            f"Instalando {os.path.basename(path)} en el dispositivo…",
            None, 0, 0, self,
        )
        self._apk_progress.setWindowTitle("Instalar APK")
        self._apk_progress.setWindowModality(Qt.WindowModal)
        self._apk_progress.setCancelButton(None)
        self._apk_progress.setMinimumDuration(0)
        self._apk_progress.setAutoClose(False)
        self._apk_progress.setAutoReset(False)
        self._apk_progress.show()

        self._apk_thread = QThread(self)
        self._apk_worker = ApkInstallWorker(cmd)
        self._apk_worker.moveToThread(self._apk_thread)
        self._apk_thread.started.connect(self._apk_worker.run)
        self._apk_worker.finished.connect(self._on_apk_installed)
        self._apk_worker.finished.connect(self._apk_thread.quit)
        self._apk_worker.finished.connect(self._apk_worker.deleteLater)
        self._apk_thread.finished.connect(self._apk_thread.deleteLater)
        self._apk_thread.start()

    def _on_apk_installed(self, success, message):
        progress = getattr(self, "_apk_progress", None)
        if progress is not None:
            progress.close()
            self._apk_progress = None
        if success:
            self.footer_label.setText("APK instalada correctamente.")
            QMessageBox.information(self, "Instalar APK", "APK instalada correctamente.")
        else:
            self.footer_label.setText("Error al instalar la APK.")
            QMessageBox.critical(
                self, "Instalar APK",
                f"No se pudo instalar la APK:\n\n{message}",
            )

    # ── Inspección sobre el fotograma congelado ────────────────────────────────
    def _inspect_capture_frame(self):
        """Captura un fotograma + jerarquía UI. Devuelve (pixmap, elementos, error)."""
        png, error = self._run_adb_for_start("exec-out", "screencap", "-p", timeout=15, binary=True)
        if error:
            return None, None, error
        pixmap = pixmap_from_screencap(png)
        if pixmap.isNull():
            return None, None, "No se pudo leer la captura de pantalla."
        elements = []
        _, dump_error = self._run_adb_for_start(
            "shell", "uiautomator", "dump", "/sdcard/window.xml", timeout=12
        )
        if not dump_error:
            xml, xml_error = self._run_adb_for_start(
                "exec-out", "cat", "/sdcard/window.xml", timeout=12, binary=True
            )
            if not xml_error and xml:
                try:
                    elements = parse_ui_elements(xml.decode("utf-8", errors="replace"))
                except Exception:
                    elements = []
        return pixmap, elements, ""

    def toggle_screen_inspect(self, checked):
        if checked:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                pixmap, elements, error = self._inspect_capture_frame()
            finally:
                QApplication.restoreOverrideCursor()
            if error:
                QMessageBox.warning(self, "Inspeccionar", error)
                self.screen_inspect_btn.blockSignals(True)
                self.screen_inspect_btn.setChecked(False)
                self.screen_inspect_btn.blockSignals(False)
                return
            self._enter_inspect_mode(pixmap, elements)
        else:
            self._exit_inspect_mode()

    def _enter_inspect_mode(self, pixmap, elements):
        # Ocultar la ventana nativa de scrcpy para que la capa quede visible encima.
        if getattr(self, "scrcpy_hwnd", 0):
            try:
                user32.ShowWindow(self.scrcpy_hwnd, 0)  # SW_HIDE
            except Exception:
                pass
        overlay = self._inspect_overlay
        if overlay is None:
            overlay = LiveInspectOverlay(self.screen_host)
            overlay.status.connect(self._on_inspect_status)
            overlay.closeRequested.connect(lambda: self.screen_inspect_btn.setChecked(False))
            overlay.refreshRequested.connect(self._refresh_inspect_frame)
            self._inspect_overlay = overlay
        overlay.setGeometry(self.screen_host.rect())
        overlay.set_data(pixmap, elements)
        overlay.show()
        overlay.raise_()
        overlay.setFocus()
        if elements:
            self.footer_label.setText(
                f"Modo inspección: {len(elements)} elementos. "
                "Doble clic para leer y copiar."
            )
        else:
            self.footer_label.setText(
                "Modo inspección: sin jerarquía UI (pantalla protegida o sin accesibilidad)."
            )

    def _refresh_inspect_frame(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            pixmap, elements, error = self._inspect_capture_frame()
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            QMessageBox.warning(self, "Inspeccionar", error)
            return
        if self._inspect_overlay is not None:
            self._inspect_overlay.set_data(pixmap, elements)
            self.footer_label.setText(f"Fotograma actualizado: {len(elements)} elementos.")

    def _exit_inspect_mode(self):
        if self._inspect_overlay is not None:
            self._inspect_overlay.hide()
        # Restaurar la ventana de scrcpy y reposicionarla.
        if getattr(self, "scrcpy_hwnd", 0):
            try:
                user32.ShowWindow(self.scrcpy_hwnd, SW_SHOW)
            except Exception:
                pass
            if getattr(self, "scrcpy_embedded", False):
                self._resize_embedded_scrcpy()
                # Forzar que scrcpy (SDL) re-presente el último frame; si no, en una
                # pantalla estática la ventana se queda en gris hasta el siguiente frame.
                self._force_scrcpy_repaint()

    def _force_scrcpy_repaint(self):
        """Fuerza a la ventana embebida de scrcpy a re-dibujar el último fotograma.

        SDL solo repinta ante un frame nuevo o un cambio real de tamaño. Un
        ``InvalidateRect`` no basta (deja la ventana en gris si el móvil no envía
        frame). Un pequeño "nudge" de tamaño (−1 px y de vuelta) sí dispara el
        redibujado.
        """
        if os.name != "nt" or not getattr(self, "scrcpy_hwnd", 0) or not getattr(self, "scrcpy_embedded", False):
            return
        host_x, host_y, host_w, host_h = self._screen_host_native_rect()
        fit_w, fit_h = self._fit_scrcpy_size(host_w, host_h)
        fit_x = host_x + max(0, int((host_w - fit_w) / 2))
        fit_y = host_y + max(0, int((host_h - fit_h) / 2))
        user32.SetWindowPos(
            self.scrcpy_hwnd, 0, fit_x, fit_y, max(1, fit_w - 1), max(1, fit_h - 1),
            SWP_NOZORDER | SWP_NOACTIVATE,
        )
        user32.SetWindowPos(
            self.scrcpy_hwnd, 0, fit_x, fit_y, fit_w, fit_h,
            SWP_NOZORDER | SWP_NOACTIVATE,
        )
        lparam = (fit_h << 16) | (fit_w & 0xFFFF)
        user32.SendMessageW(self.scrcpy_hwnd, WM_SIZE, 0, lparam)
        user32.InvalidateRect(self.scrcpy_hwnd, None, False)

    def _on_inspect_status(self, text):
        self.footer_label.setText(text)

    def close_device_screen(self):
        if getattr(self, "screen_inspect_btn", None) and self.screen_inspect_btn.isChecked():
            self.screen_inspect_btn.setChecked(False)
        keep_bottom = self._should_preserve_log_bottom()
        self._hide_loading_overlay()
        self.screen_panel.setVisible(False)
        self._sync_side_container_visibility()
        self._stop_scrcpy_process()
        self._update_activity_states()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)

    def _stop_scrcpy_process(self):
        if hasattr(self, "scrcpy_watchdog_timer"):
            self.scrcpy_watchdog_timer.stop()
        if self.scrcpy_process and self.scrcpy_process.poll() is None:
            try:
                self.scrcpy_process.terminate()
                self.scrcpy_process.wait(timeout=1.5)
            except Exception:
                try:
                    self.scrcpy_process.kill()
                except Exception:
                    pass
        self.scrcpy_hwnd = 0
        self.scrcpy_process = None
        self.scrcpy_embedded = False
        self.scrcpy_attach_attempts = 0
        self.scrcpy_aspect = None

    def detach_device_screen(self):
        if not self.scrcpy_process or self.scrcpy_process.poll() is not None:
            self.footer_label.setText("No hay pantalla integrada para sacar.")
            return
        self.open_device_screen(embed=False)

    def _restore_external_scrcpy_window(self, hwnd):
        if os.name != "nt" or not hwnd:
            return
        style = get_window_long(hwnd, GWL_STYLE)
        style &= ~WS_CHILD
        style |= WS_OVERLAPPEDWINDOW | WS_VISIBLE
        set_window_long(hwnd, GWL_STYLE, style)
        # Limpiar WS_EX_NOACTIVATE si quedó de un embed anterior
        _GWL_EXSTYLE = -20
        _WS_EX_NOACTIVATE = 0x08000000
        ex_style = get_window_long(hwnd, _GWL_EXSTYLE)
        if ex_style & _WS_EX_NOACTIVATE:
            set_window_long(hwnd, _GWL_EXSTYLE, ex_style & ~_WS_EX_NOACTIVATE)
        user32.SetParent(hwnd, 0)
        # Notificar a DWM que el PADRE (MainWindow) ya no tiene un child window:
        # SWP_FRAMECHANGED sobre el padre fuerza la re-evaluación de hit-test zones.
        # Sin esto, DWM mantiene las zonas de hit-test del child y el resize/drag
        # de Charmie queda roto aunque WS_THICKFRAME siga presente en el padre.
        _SWP_NOMOVE = 0x0002
        parent_hwnd = int(self.winId())
        user32.SetWindowPos(
            parent_hwnd, None, 0, 0, 0, 0,
            _SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        rect = WINRECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            width = max(rect.right - rect.left, 360)
            height = max(rect.bottom - rect.top, 640)
        else:
            width = 420
            height = 820
        user32.SetWindowPos(
            hwnd,
            0,
            120,
            80,
            width,
            height,
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        user32.ShowWindow(hwnd, SW_SHOW)
        self._apply_window_icon(hwnd)
        self.scrcpy_hwnd = hwnd
        self.scrcpy_embedded = False
        self._schedule_chrome_repair()

    def _apply_window_icon(self, hwnd):
        if os.name != "nt" or not hwnd:
            return
        icon_path = resource_path(APP_ICON_PATH)
        if not os.path.exists(icon_path):
            return
        for size, which in ((16, ICON_SMALL), (32, ICON_BIG)):
            hicon = user32.LoadImageW(None, icon_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
            if hicon:
                self._window_icon_handles.append(hicon)
                user32.SendMessageW(hwnd, WM_SETICON, which, hicon)
                set_class_long(hwnd, GCLP_HICONSM if which == ICON_SMALL else GCLP_HICON, hicon)

    def _apply_scrcpy_window_icon_later(self):
        for delay in (150, 500, 1000, 2000, 4000):
            QTimer.singleShot(delay, self._apply_scrcpy_window_icon)

    def _apply_scrcpy_window_icon(self):
        if os.name != "nt" or not self.scrcpy_process or self.scrcpy_process.poll() is not None:
            return
        hwnd = self.scrcpy_hwnd or find_window_by_pid(self.scrcpy_process.pid, self.scrcpy_title)
        if not hwnd:
            hwnd = find_window_by_title(self.scrcpy_title)
        if hwnd:
            self.scrcpy_hwnd = hwnd
            self._apply_window_icon(hwnd)

    def add_live_batch(self, text):
        self.line_buf += text
        lines = self.line_buf.split("\n")
        self.line_buf = lines[-1]
        raw_lines = self._clean_live_lines(lines[:-1])
        if not raw_lines:
            return
        was_at_bottom = self._is_log_at_bottom(margin=8)
        should_auto_follow = (
            self.auto_scroll_enabled
            and (not self.records or self._auto_scroll_pending or was_at_bottom)
        )
        calls_was_at_bottom = self._is_view_at_bottom(self.api_view, margin=8) if hasattr(self, "api_view") else False
        should_follow_calls = self.auto_scroll_enabled and (calls_was_at_bottom or should_auto_follow)
        start = len(self.records)
        if self.log_model.has_filters():
            # Filtro activo (texto, nivel, marcadas u hora): parsear líneas nuevas e insertar solo las que pasen el filtro
            # (append_filtered usa beginInsertRows — O(nuevas líneas), no O(total))
            for raw in raw_lines:
                rec = self.facade.parse_line_into(raw, self.records)
                self.facade.update_device_meta(rec)
            self.log_model.records = self.records
            self.log_model.append_filtered(start, len(self.records))
            self.api_calls = list(self.facade.engine.api_calls)
            self.login_history = list(self.facade.engine.login_history)
            self.current_session_user = self.facade.engine.current_session_user
            self._sync_api_calls()
            if should_follow_calls:
                self._request_calls_auto_scroll_bottom()
            self._update_meta(self.facade.engine.device_meta)
            self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")
            if should_auto_follow:
                self._request_auto_scroll_bottom(sticky=was_at_bottom, duration_ms=220)
            # Búsqueda incremental: solo escanear los registros nuevos que pasaron el filtro
            if hasattr(self, "log_search_overlay") and self.log_search_overlay.edit.text():
                self._extend_search_matches(range(start, len(self.records)))
            return
        self.log_model.beginInsertRows(QModelIndex(), start, start + len(raw_lines) - 1)
        for raw in raw_lines:
            rec = self.facade.parse_line_into(raw, self.records)
            self.facade.update_device_meta(rec)
        self.log_model.records = self.records
        row_start = len(self.log_model.indices)
        new_range = range(start, len(self.records))
        self.log_model.indices.extend(new_range)
        # Actualizar _index_map para que _select_search_match funcione en live mode
        for offset, rec_idx in enumerate(new_range):
            self.log_model._index_map[rec_idx] = row_start + offset
        self.log_model.endInsertRows()
        self.api_calls = list(self.facade.engine.api_calls)
        self.login_history = list(self.facade.engine.login_history)
        self.current_session_user = self.facade.engine.current_session_user
        self._sync_api_calls()
        if should_follow_calls:
            self._request_calls_auto_scroll_bottom()
        self._update_meta(self.facade.engine.device_meta)
        # Búsqueda incremental: solo escanear registros nuevos
        if hasattr(self, "log_search_overlay") and self.log_search_overlay.edit.text():
            self._extend_search_matches(range(start, len(self.records)))
        self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")
        if should_auto_follow:
            self._request_auto_scroll_bottom(sticky=was_at_bottom, duration_ms=220)

    def _clean_live_lines(self, lines):
        clean = []
        line_marker = active_profile().line_start_marker
        for raw in lines:
            raw = (raw or "").strip(LINE_BLANKS)
            if not raw:
                continue
            if not line_marker:
                clean.append(raw)
                continue
            marker = raw.find(line_marker)
            if marker > 0:
                raw = raw[marker:].strip(LINE_BLANKS)
            if raw.startswith(line_marker):
                clean.append(raw)
                continue
            # En tiempo real los registros funcionales siempre vienen con cabecera.
            # Si aparece un trozo suelto, suele ser un fragmento causado por transporte/offset.
            if raw.startswith(("Error leyendo log:", "ADB:", "Archivo no encontrado:", "No se detecta")):
                clean.append(raw)
        return clean

    def _calls_signature(self, calls):
        tail = calls[-24:]
        return (
            len(calls),
            tuple(
                (
                    call.get("method", ""),
                    call.get("endpoint", ""),
                    call.get("status"),
                    call.get("status_reason", ""),
                    call.get("duration", ""),
                    call.get("failed", ""),
                    call.get("param_count", 0),
                )
                for call in tail
            ),
        )

    def _sync_api_calls(self, force=False):
        signature = self._calls_signature(self.api_calls)
        if not force and signature == self._api_calls_signature:
            return
        old_sig = self._api_calls_signature
        self._api_calls_signature = signature
        old_model_count = len(self.api_model.calls)
        new_count = len(self.api_calls)
        # Detectar adición pura: el modelo tiene prefijo idéntico (identidad de objetos)
        # y no hay filtro avanzado activo que necesite re-evaluar calls existentes.
        calls_search_text = self.calls_search_edit.text() if hasattr(self, "calls_search_edit") else ""
        can_append = (
            not force
            and old_model_count > 0
            and new_count > old_model_count
            and self.api_model.calls[-1] is self.api_calls[old_model_count - 1]
        )
        if can_append:
            added = self.api_calls[old_model_count:]
            self.api_model.append_calls(added)
        else:
            self.api_model.set_calls(self.api_calls)
            if calls_search_text:
                self.api_model.set_filter(calls_search_text, **self._calls_search_options())
        self.api_count_label.setText(str(len(self.api_model.indices)))
        self._schedule_fit_calls_panel()

    # ── Open file ─────────────────────────────────────────────────────────────
    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Cargar log externo", "",
                                              "Logs (*.log *.txt);;Todos (*.*)")
        if not path:
            return
        self._loading_source_title = "Log externo"
        self._loading_footer = f"Log externo cargado: {path}"
        self._load_file_path(path, close_start=True)

    def _load_file_path(self, path, close_start=True):
        self._set_header_mode("LOG ANALYSIS", show_clear=False)
        if close_start:
            self.close_start_screen()
        self.stop_live()
        self._set_title_connection_status("Cargando...")
        self.thread = QThread(self)
        self.worker = LoadLogWorker(path)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self._loaded)
        self.worker.failed.connect(self._load_failed)
        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    def _loaded(self, records, calls, meta, login_history, current_user, encoding, path):
        self.records = records
        self.api_calls = calls
        self.login_history = login_history
        self.current_session_user = current_user
        self.facade.engine.all_records = records
        self.facade.engine.api_calls = calls
        self.facade.engine.device_meta = dict(meta)
        self.facade.engine.login_history = list(login_history)
        self.facade.engine.current_session_user = current_user
        self.log_delegate.clear_size_cache()
        self.log_model.set_records(records)
        self._api_calls_signature = ()
        self._sync_api_calls(force=True)
        self._schedule_fit_calls_panel(force=True)
        self.schedule_search()
        self._update_meta(meta)
        self.count_label.setText(f"{len(self.log_model.indices)} / {len(records)} eventos")
        self.api_count_label.setText(str(len(calls)))
        self.file_label.setText(f"  {os.path.basename(path)}")
        source_title = getattr(self, "_loading_source_title", "Log externo")
        footer = getattr(self, "_loading_footer", f"{source_title} cargado: {path}")
        self.footer_label.setText(f"{footer} ({encoding})")
        self._set_title_connection_status(source_title, connected=True)
        self._loading_source_title = "Log externo"
        self._loading_footer = ""
        self._scroll_loaded_log_to_top()

    def _scroll_loaded_log_to_top(self):
        self._clear_auto_scroll_state()

        def go_top():
            self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().minimum())
            self.api_view.verticalScrollBar().setValue(self.api_view.verticalScrollBar().minimum())

        for delay in (0, 30, 120):
            QTimer.singleShot(delay, go_top)

    def _load_failed(self, message):
        self._set_title_connection_status("Error cargando", error=True)
        QMessageBox.critical(self, "Error cargando archivo", message)

    # ── Filter & Search ───────────────────────────────────────────────────────
    def schedule_filter(self, text=None):
        self.count_label.setText("filtrando…")
        if hasattr(self, "log_search_overlay"):
            self.log_search_overlay.set_count("")
        self.filter_timer.start()

    def _apply_filter_now(self):
        text = self.filter_edit.text()
        self.log_model.set_filter(text)
        self.schedule_search()
        self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")

    def apply_filter(self, text):
        self.filter_timer.stop()
        old = self.filter_edit.blockSignals(True)
        self.filter_edit.setText(text or "")
        self.filter_edit.blockSignals(old)
        self._apply_filter_now()

    def schedule_search(self, text=None):
        self.search_matches = []
        self.search_pos = -1
        query = self.log_search_overlay.edit.text() if hasattr(self, "log_search_overlay") else ""
        if not query:
            if hasattr(self, "log_search_overlay"):
                self.log_search_overlay.set_count("")
            self.search_timer.stop()
            return
        self.log_search_overlay.set_count("…")
        self.search_timer.start()

    def update_search(self):
        self.search_timer.stop()
        self._update_search_now()

    def _update_search_now(self):
        needle = self.log_search_overlay.edit.text() if hasattr(self, "log_search_overlay") else ""
        self.search_matches = []
        self.search_pos = -1
        if not needle:
            self.log_search_overlay.set_count("")
            return
        opts = self.log_search_overlay.options()
        for i in self.log_model.indices:
            rec = self.records[i]
            raw = rec.get("raw", "")
            if not any(opts.values()):
                raw_lc = rec.get("_raw_lc")
                if raw_lc is None:
                    raw_lc = raw.lower()
                    rec["_raw_lc"] = raw_lc
                matched = needle.lower() in raw_lc
            else:
                matched = search_matches_text(raw, needle, **opts)
            if matched:
                self.search_matches.append(i)
        n = len(self.search_matches)
        self.log_search_overlay.set_count(f"0/{n}" if n else "0/0")

    def _extend_search_matches(self, record_indices):
        """Extiende los resultados de búsqueda con registros nuevos (búsqueda incremental).

        Solo escanea los índices dados en lugar de relanzar un barrido completo,
        lo que reduce el coste de O(total) a O(nuevos) en cada batch de streaming.
        """
        needle = self.log_search_overlay.edit.text() if hasattr(self, "log_search_overlay") else ""
        if not needle:
            return
        opts = self.log_search_overlay.options()
        added = []
        for i in record_indices:
            rec = self.records[i]
            raw = rec.get("raw", "")
            if not any(opts.values()):
                raw_lc = rec.get("_raw_lc")
                if raw_lc is None:
                    raw_lc = raw.lower()
                    rec["_raw_lc"] = raw_lc
                matched = needle.lower() in raw_lc
            else:
                matched = search_matches_text(raw, needle, **opts)
            if matched:
                added.append(i)
        if added:
            self.search_matches.extend(added)
            n = len(self.search_matches)
            pos_str = f"{self.search_pos + 1}/{n}" if self.search_pos >= 0 else f"0/{n}"
            self.log_search_overlay.set_count(pos_str)

    def _select_search_match(self, direction):
        if self.search_timer.isActive():
            self.search_timer.stop()
            self._update_search_now()
        if not self.search_matches:
            self.update_search()
        if not self.search_matches:
            return
        self.search_pos = (self.search_pos + direction) % len(self.search_matches)
        rec_idx = self.search_matches[self.search_pos]
        # Usar _index_map para O(1) en lugar de list.index() que es O(n)
        row = self.log_model._index_map.get(rec_idx)
        if row is None:
            return
        mi = self.log_model.index(row, 0)
        self.log_view.setCurrentIndex(mi)
        self.log_view.scrollTo(mi, QListView.PositionAtCenter)
        self.log_search_overlay.set_count(f"{self.search_pos + 1}/{len(self.search_matches)}")

    def search_next(self):
        self._select_search_match(1)

    def search_prev(self):
        self._select_search_match(-1)

    def clear_search(self):
        if hasattr(self, "log_search_overlay"):
            self.log_search_overlay.edit.clear()
        self.search_matches = []
        self.search_pos = -1
        if hasattr(self, "log_search_overlay"):
            self.log_search_overlay.set_count("")

    def show_context_search(self):
        focus = QApplication.focusWidget()
        if (
            self.calls_panel.isVisible()
            and focus
            and (focus is self.api_view or focus is self.api_view.viewport() or self.calls_panel.isAncestorOf(focus))
        ):
            self.show_calls_search()
        else:
            self.show_log_search()

    def show_log_search(self):
        self._position_search_overlays()
        self.log_search_overlay.show_and_focus()

    def hide_log_search(self):
        self.clear_search()
        self.log_search_overlay.hide()
        self.log_view.setFocus()

    def show_calls_search(self):
        self.calls_search_edit.setFocus()
        self.calls_search_edit.selectAll()

    def clear_calls_search(self):
        self.calls_search_edit.clear()
        self.apply_calls_search("")
        self.api_view.setFocus()

    def _calls_search_options(self):
        return {
            "match_case": self.calls_match_case_btn.isChecked(),
            "whole_word": self.calls_whole_word_btn.isChecked(),
            "regex": self.calls_regex_btn.isChecked(),
        }

    def _schedule_calls_search(self, text=None):
        """Debounce: espera 150 ms antes de ejecutar el filtro de calls."""
        self.calls_search_timer.start()

    def apply_calls_search(self, text=None):
        if text is None:
            text = self.calls_search_edit.text()
        self.calls_search_matches = []
        self.calls_search_pos = -1
        self.api_model.set_filter(text, **self._calls_search_options())
        self.api_count_label.setText(str(len(self.api_model.indices)))
        self.calls_search_matches = list(range(len(self.api_model.indices))) if text else []
        if not text:
            self.calls_search_count.setText("")
            self.calls_search_count.hide()
        else:
            self.calls_search_count.setText(f"0/{len(self.calls_search_matches)}")
            self.calls_search_count.show()
        self._schedule_fit_calls_panel(force=True)

    def _select_calls_search_match(self, direction):
        if not self.calls_search_matches:
            self.apply_calls_search(self.calls_search_edit.text())
        if not self.calls_search_matches:
            return
        self.calls_search_pos = (self.calls_search_pos + direction) % len(self.calls_search_matches)
        row = self.calls_search_matches[self.calls_search_pos]
        mi = self.api_model.index(row, 0)
        self.api_view.setCurrentIndex(mi)
        self.api_view.scrollTo(mi, QListView.PositionAtCenter)
        self.calls_search_count.setText(f"{self.calls_search_pos + 1}/{len(self.calls_search_matches)}")
        self.calls_search_count.show()

    def calls_search_next(self):
        self._select_calls_search_match(1)

    def calls_search_prev(self):
        self._select_calls_search_match(-1)

    # ── Toggles ───────────────────────────────────────────────────────────────
    def selected_log_records(self):
        selection = self.log_view.selectionModel()
        indexes = selection.selectedRows() if selection else []
        rows = sorted({idx.row() for idx in indexes if idx.isValid()})
        records = []
        for row in rows:
            rec = self.log_model.record_at(row)
            if rec:
                records.append(rec)
        return records

    def copy_selected_logs(self):
        selected = self.selected_log_records()
        if not selected:
            current = self.log_view.currentIndex()
            if current.isValid():
                rec = current.data(Qt.UserRole)
                selected = [rec] if rec else []
        if not selected:
            return
        QApplication.clipboard().setText("\n".join(rec.get("raw", "") for rec in selected))
        self.footer_label.setText(f"Copiadas {len(selected)} lineas del log.")

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Find):
            self.show_context_search()
            event.accept()
            return
        if event.matches(QKeySequence.Copy):
            self.copy_selected_logs()
            event.accept()
            return
        super().keyPressEvent(event)

    def toggle_word_wrap(self, enabled):
        enabled = bool(enabled)
        if self.log_delegate.word_wrap == enabled:
            self._sync_menu_actions()
            return
        keep_bottom = self._should_preserve_log_bottom()
        self.word_wrap_enabled = enabled
        self._set_check_state(self.wrap_check, enabled)
        self.log_delegate.word_wrap = enabled
        self.log_delegate.clear_size_cache()
        self.settings.setValue("word_wrap", enabled)
        self.log_view.setUpdatesEnabled(False)
        self._update_log_scroll_mode()
        self.layout_timer.start()
        self.log_view.setUpdatesEnabled(True)
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)
        self._sync_menu_actions()

    def toggle_raw_json(self, enabled):
        enabled = bool(enabled)
        if self.log_delegate.raw_json_view == enabled:
            self._sync_menu_actions()
            return
        keep_bottom = self._should_preserve_log_bottom()
        self.raw_json_enabled = enabled
        self._set_check_state(self.raw_json_check, enabled)
        self.log_delegate.raw_json_view = enabled
        self.log_delegate.clear_size_cache()
        self.settings.setValue("raw_json_view", enabled)
        self._update_log_scroll_mode()
        self.layout_timer.start()
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)
        self._sync_menu_actions()

    def toggle_meta(self, enabled):
        enabled = bool(enabled)
        if self.log_delegate.show_meta == enabled:
            self._sync_menu_actions()
            return
        keep_bottom = self._should_preserve_log_bottom()
        self.meta_visible = enabled
        self._set_check_state(self.meta_check, enabled)
        self.log_delegate.show_meta = enabled
        self.log_delegate.clear_size_cache()
        self.settings.setValue("show_meta", enabled)
        self.layout_timer.start()
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)
        self._sync_menu_actions()

    def toggle_auto_scroll(self, enabled):
        self.auto_scroll_enabled = bool(enabled)
        self._set_check_state(self.auto_scroll_check, self.auto_scroll_enabled)
        self.settings.setValue("auto_scroll", self.auto_scroll_enabled)
        if not self.auto_scroll_enabled:
            self._clear_auto_scroll_state()
        elif self._is_log_at_bottom(margin=8):
            self._request_auto_scroll_bottom(sticky=True, duration_ms=700)
        self._sync_menu_actions()

    def _set_check_state(self, widget, checked):
        widget.blockSignals(True)
        widget.setChecked(bool(checked))
        widget.blockSignals(False)

    def _smooth_scroll_to(self, view, target, duration=180):
        if not view:
            return
        bar = view.verticalScrollBar()
        if target == "top":
            end = bar.minimum()
        elif target == "bottom":
            end = bar.maximum()
        else:
            end = max(bar.minimum(), min(int(target), bar.maximum()))
        self._animate_scroll_bar(bar, end, duration=duration, remember_target=False)

    def _animate_scroll_bar(self, bar, end, duration=180, remember_target=False):
        end = max(bar.minimum(), min(int(end), bar.maximum()))
        key = id(bar)
        start = bar.value()
        if abs(start - end) <= 2:
            bar.setValue(end)
            self._wheel_scroll_targets.pop(key, None)
            return
        anim = QPropertyAnimation(bar, b"value", self)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setDuration(duration)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        kept = []
        for running in self.scroll_animations:
            if running.targetObject() is bar:
                running.stop()
            elif running.state() == QAbstractAnimation.Running:
                kept.append(running)
        self.scroll_animations = kept
        self.scroll_animations.append(anim)
        if remember_target:
            self._wheel_scroll_targets[key] = end
        else:
            self._wheel_scroll_targets.pop(key, None)
        anim.finished.connect(lambda a=anim, k=key, e=end: self._finish_scroll_animation(a, k, e))
        anim.start()

    def _discard_scroll_animation(self, anim):
        try:
            self.scroll_animations.remove(anim)
        except ValueError:
            pass

    def _finish_scroll_animation(self, anim, key, expected_end=None):
        self._discard_scroll_animation(anim)
        if expected_end is None or self._wheel_scroll_targets.get(key) == expected_end:
            self._wheel_scroll_targets.pop(key, None)

    def _wheel_scroll_step(self, view):
        line = max(view.fontMetrics().lineSpacing(), 16)
        if view is getattr(self, "api_view", None):
            return max(88, line * 5)
        return max(72, line * 4)

    def _handle_smooth_wheel(self, view, event):
        if not view:
            return False
        bar = view.verticalScrollBar()
        if not bar or bar.maximum() <= bar.minimum():
            return False
        horizontal_bar = view.horizontalScrollBar()
        pixel_delta = event.pixelDelta()
        angle_delta = event.angleDelta()
        horizontal_intent = (
            abs(pixel_delta.x()) > abs(pixel_delta.y())
            or abs(angle_delta.x()) > abs(angle_delta.y())
            or bool(event.modifiers() & Qt.ShiftModifier)
        )
        if horizontal_intent and horizontal_bar and horizontal_bar.isVisible() and horizontal_bar.maximum() > horizontal_bar.minimum():
            return False

        delta = pixel_delta.y()
        duration = 115 if delta else 155
        if not delta:
            angle = angle_delta.y()
            if not angle:
                return False
            delta = (angle / 120.0) * self._wheel_scroll_step(view)
        target_base = self._wheel_scroll_targets.get(id(bar), bar.value())
        self._animate_scroll_bar(
            bar,
            target_base - delta,
            duration=duration,
            remember_target=True,
        )
        event.accept()
        return True

    def _smooth_scroll_to_bottom(self, view, duration=180):
        self._smooth_scroll_to(view, "bottom", duration=duration)

    def _stop_scroll_animation_for(self, view):
        if not view:
            return
        bar = view.verticalScrollBar()
        self._wheel_scroll_targets.pop(id(bar), None)
        kept = []
        for running in self.scroll_animations:
            if running.targetObject() is bar:
                running.stop()
            elif running.state() == QAbstractAnimation.Running:
                kept.append(running)
        self.scroll_animations = kept

    def _pin_view_to_bottom(self, view, position_last=False):
        if not view:
            return
        self._stop_scroll_animation_for(view)
        row_count = view.model().rowCount() if view.model() else 0
        if position_last and row_count:
            view.scrollTo(view.model().index(row_count - 1, 0), QListView.PositionAtBottom)
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _force_scroll_to_bottom(self, view):
        self._pin_view_to_bottom(view, position_last=False)

    def _is_log_near_bottom(self, margin=36):
        bar = self.log_view.verticalScrollBar()
        return bar.value() >= bar.maximum() - margin

    def _is_log_at_bottom(self, margin=2):
        bar = self.log_view.verticalScrollBar()
        return bar.value() >= bar.maximum() - margin

    def _is_view_at_bottom(self, view, margin=2):
        if not view:
            return False
        bar = view.verticalScrollBar()
        return bar.value() >= bar.maximum() - margin

    def _should_preserve_log_bottom(self, margin=8):
        if not getattr(self, "auto_scroll_enabled", False):
            return False
        if not getattr(self, "records", None):
            return False
        if not getattr(self, "log_view", None):
            return False
        return self._is_log_at_bottom(margin=margin)

    def _clear_auto_scroll_state(self):
        self._auto_scroll_pending = False
        self._auto_scroll_settle_attempts = 0
        self._auto_scroll_sticky_bottom = False
        self._auto_scroll_follow_until = 0.0
        self._auto_scroll_smooth_started = False
        if hasattr(self, "auto_scroll_timer"):
            self.auto_scroll_timer.stop()

    def _request_auto_scroll_bottom(self, sticky=False, duration_ms=None):
        if not self.auto_scroll_enabled:
            return
        was_pending = self._auto_scroll_pending
        sticky = bool(sticky)
        self._auto_scroll_pending = True
        self._auto_scroll_settle_attempts = 0
        self._auto_scroll_sticky_bottom = self._auto_scroll_sticky_bottom or sticky
        if sticky:
            self._auto_scroll_smooth_started = False
        elif not was_pending:
            self._auto_scroll_smooth_started = False
        duration = 260 if sticky else 520
        if duration_ms is not None:
            duration = max(duration, int(duration_ms))
        self._auto_scroll_follow_until = max(
            self._auto_scroll_follow_until,
            time.monotonic() + (duration / 1000),
        )
        if sticky:
            if not self._is_log_at_bottom(margin=2):
                self._force_scroll_to_bottom(self.log_view)
            delays = (0, 32, 90) if duration <= 350 else (0, 32, 90, 180, 360, 720)
            for delay in delays:
                QTimer.singleShot(delay, self._force_auto_scroll_bottom_if_pending)
            self.auto_scroll_timer.start(40)
        else:
            self.auto_scroll_timer.start(45)

    def _force_auto_scroll_bottom_if_pending(self):
        if self._auto_scroll_pending and self.auto_scroll_enabled and self._auto_scroll_sticky_bottom:
            if not self._is_log_at_bottom(margin=2):
                self._force_scroll_to_bottom(self.log_view)

    def _finish_auto_scroll_bottom(self):
        if not self._auto_scroll_pending or not self.auto_scroll_enabled:
            self._clear_auto_scroll_state()
            return
        now = time.monotonic()
        if self._auto_scroll_sticky_bottom:
            if not self._is_log_at_bottom(margin=2):
                self._force_scroll_to_bottom(self.log_view)
            if now < self._auto_scroll_follow_until:
                self.auto_scroll_timer.start(55)
                return
            if not self._is_log_at_bottom(margin=3):
                self._auto_scroll_follow_until = now + 0.25
                self.auto_scroll_timer.start(55)
                return
            self._clear_auto_scroll_state()
            return

        if not self._auto_scroll_smooth_started:
            self._auto_scroll_smooth_started = True
            self._smooth_scroll_to_bottom(self.log_view, duration=190)
        elif now >= self._auto_scroll_follow_until - 0.16:
            self._force_scroll_to_bottom(self.log_view)

        if now < self._auto_scroll_follow_until:
            self.auto_scroll_timer.start(90)
            return
        if not self._is_log_at_bottom(margin=3):
            self._auto_scroll_settle_attempts += 1
            self._force_scroll_to_bottom(self.log_view)
            if self._auto_scroll_settle_attempts < 4:
                self._auto_scroll_follow_until = time.monotonic() + 0.18
                self.auto_scroll_timer.start(70)
                return
        self._clear_auto_scroll_state()

    def _settle_auto_scroll_bottom(self):
        self._finish_auto_scroll_bottom()

    def _on_log_scroll_range_changed(self, _minimum, _maximum):
        if self._auto_scroll_pending and self.auto_scroll_enabled:
            if self._auto_scroll_sticky_bottom:
                if not self._is_log_at_bottom(margin=2):
                    self._force_scroll_to_bottom(self.log_view)
            else:
                self.auto_scroll_timer.start(45)

    def scroll_log_top(self):
        self._smooth_scroll_to(self.log_view, "top")

    def scroll_log_bottom(self):
        QTimer.singleShot(0, lambda: self._smooth_scroll_to_bottom(self.log_view))

    def scroll_calls_top(self):
        self._smooth_scroll_to(self.api_view, "top")

    def scroll_calls_bottom(self):
        QTimer.singleShot(0, lambda: self._smooth_scroll_to_bottom(self.api_view))

    def _request_calls_auto_scroll_bottom(self):
        if not getattr(self, "api_view", None) or not self.calls_panel.isVisible():
            return
        for delay in (0, 35, 120):
            QTimer.singleShot(delay, lambda view=self.api_view: self._force_scroll_to_bottom(view))

    def _update_log_scroll_mode(self):
        horizontal = not self.log_delegate.word_wrap
        self.log_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if horizontal else Qt.ScrollBarAlwaysOff)
        self.log_view.setTextElideMode(Qt.ElideNone)

    def _refresh_log_layout(self):
        keep_bottom = self._should_preserve_log_bottom() or self._auto_scroll_pending
        # Bloquear el viewport durante scheduleDelayedItemsLayout: Qt limpia el fondo
        # (negro) antes de repintar los items, y ese frame intermedio es visible si no
        # se suprime. Con setUpdatesEnabled(False) en el viewport, el borrado + repintado
        # ocurren en un solo evento de paint cuando se reactiva.
        self.log_view.viewport().setUpdatesEnabled(False)
        self.log_delegate.clear_size_cache()
        self.log_view.scheduleDelayedItemsLayout()
        self.log_view.viewport().setUpdatesEnabled(True)
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1000)

    def _log_width_changed(self, *args):
        if not getattr(self, "log_delegate", None) or not self.log_delegate.word_wrap:
            return
        keep_bottom = self._should_preserve_log_bottom()
        self.layout_timer.start()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)

    def _on_splitter_moved(self, *args):
        self._log_width_changed()
        if getattr(self, "scrcpy_embedded", False):
            self._resize_embedded_scrcpy()
            if hasattr(self, "scrcpy_resize_timer"):
                self.scrcpy_resize_timer.start()
        self._position_scroll_overlays()
        self._position_search_overlays()

    def _schedule_fit_calls_panel(self, force=False):
        if force:
            self.calls_auto_width  = 0
            self._calls_longest_px = 0
            self._calls_fit_count  = 0
        if hasattr(self, "calls_fit_timer"):
            self.calls_fit_timer.start()
            return
        self.calls_fit_timer = QTimer(self)
        self.calls_fit_timer.setSingleShot(True)
        self.calls_fit_timer.setInterval(0)
        self.calls_fit_timer.timeout.connect(self._fit_calls_panel_width)
        self.calls_fit_timer.start()

    def _fit_calls_panel_width(self):
        if not self.api_calls or not self.calls_panel.isVisible():
            return
        keep_bottom = self._should_preserve_log_bottom()
        # Crear QFontMetrics una sola vez (si no existe aún como atributo de instancia)
        if not hasattr(self, "_fit_calls_metrics"):
            self._fit_calls_metrics = QFontMetrics(QFont("Segoe UI", 9, QFont.Bold))
        metrics = self._fit_calls_metrics
        # Solo escanear las calls que no se han evaluado aún (O(nuevas) en lugar de O(total))
        for call in self.api_calls[self._calls_fit_count:]:
            w = metrics.horizontalAdvance(endpoint_display(call.get("endpoint", "")))
            if w > self._calls_longest_px:
                self._calls_longest_px = w
        self._calls_fit_count = len(self.api_calls)
        longest = self._calls_longest_px
        if longest <= 0:
            return

        method_width = 78
        chrome_width = 10 + method_width + 8 + 10 + 18 + 8 + 10
        target = longest + chrome_width
        max_width = max(360, int(self.width() * 0.58))
        target = max(250, min(target, max_width))
        if target <= self.calls_auto_width + 6 and self.calls_auto_width:
            target = self.calls_auto_width
        else:
            self.calls_auto_width = target

        sizes = self.main_splitter.sizes()
        if len(sizes) < 2:
            return
        current = sizes[0]
        if abs(current - target) <= 8:
            return
        delta = target - current
        sizes[0] = target
        if len(sizes) > 1:
            sizes[1] = max(360, sizes[1] - delta)
        # Suprimir repaint del viewport durante el ajuste de ancho del splitter
        self.log_view.viewport().setUpdatesEnabled(False)
        self.main_splitter.setSizes(sizes)
        self.log_view.viewport().setUpdatesEnabled(True)
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)

    def toggle_calls(self, _checked=None):
        self.set_calls_panel_visible(not self.calls_panel.isVisible())

    def set_calls_panel_visible(self, visible):
        keep_bottom = self._should_preserve_log_bottom()
        visible = bool(visible)
        if self.calls_panel.isVisible() == visible:
            self._sync_menu_actions()
            return
        # Suprimir repaints del viewport durante el cambio de layout del splitter.
        # log_view.setUpdatesEnabled no afecta al viewport (widget hijo separado),
        # por eso hay que bloquearlo directamente en el viewport.
        self.log_view.viewport().setUpdatesEnabled(False)
        self.calls_panel.setVisible(visible)
        self._update_activity_states()
        self._sync_menu_actions()
        self.settings.setValue("calls_panel_visible", visible)
        if visible:
            sizes = self.main_splitter.sizes()
            if sizes and sizes[0] < CALLS_PANEL_MIN_WIDTH:
                missing = CALLS_PANEL_DEFAULT_WIDTH - sizes[0]
                sizes[0] = CALLS_PANEL_DEFAULT_WIDTH
                sizes[1] = max(sizes[1] - missing, 200)
                self.main_splitter.setSizes(sizes)
            self._schedule_fit_calls_panel(force=True)
        self._log_width_changed()
        self.log_view.viewport().setUpdatesEnabled(True)
        self.log_view.viewport().update()
        if keep_bottom:
            self._request_auto_scroll_bottom(sticky=True, duration_ms=1200)

    # ── Clear / Save ──────────────────────────────────────────────────────────
    def open_inspector(self):
        InspectorDialog(self).exec()

    def open_barcode_generator(self):
        BarcodeDialog(self).exec()

    def open_codesnap(self, code=None):
        if code is None:
            recs = self.selected_log_records()
            code = "\n".join(rec.get("raw", "") for rec in recs) if recs else ""
        CodeSnapDialog(self, code=code).exec()

    def open_evidence(self):
        records = self.selected_log_records()
        if not records:
            current = self.log_view.currentIndex()
            rec = current.data(Qt.UserRole) if current.isValid() else None
            records = [rec] if rec else []
        EvidenceDialog(
            self, records, self.api_calls,
            profile_name=active_profile().name,
            device_meta=self.facade.engine.device_meta,
            session_user=self.current_session_user,
            grab_screenshot=self._grab_device_screenshot,
        ).exec()

    def open_macros_tab(self):
        if self.side_tools_panel.isHidden():
            self.toggle_side_tools()
        self.side_tools_tabs.setCurrentWidget(self.macros_tab)

    def open_login_history(self):
        self.facade.engine.all_records = self.records
        self.facade.engine.login_history = list(self.login_history)
        self.facade.engine.current_session_user = self.current_session_user
        LoginHistoryDialog(
            self,
            self.facade,
            self.login_history,
            self.current_session_user,
        ).exec()

    def clear(self):
        self.filter_timer.stop()
        self.search_timer.stop()
        self.layout_timer.stop()
        self._clear_auto_scroll_state()
        self.stop_live()
        self.records = []
        self.api_calls = []
        self.login_history = []
        self.current_session_user = ""
        self.line_buf = ""
        self.facade.reset()
        self.log_delegate.clear_size_cache()
        self.log_model.set_records([])
        self._api_calls_signature = ()
        self.api_model.set_calls([])
        self.calls_auto_width = 0
        self.search_matches = []
        self.search_pos = -1
        if hasattr(self, "log_search_overlay"):
            self.log_search_overlay.set_count("")
        self.count_label.setText("0 eventos")
        self.api_count_label.setText("0")
        self.file_label.setText("—")
        self.footer_label.setText("Listo")
        self._set_title_connection_status("Listo")

    def save_log(self):
        if not self.records:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar log",
            f"log_{datetime.datetime.now().strftime('%Y-%m-%d')}.log",
            "Logs (*.log);;Texto (*.txt);;Todos (*.*)",
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            for rec in self.records:
                f.write((rec.get("raw") or "") + "\n")
        self.footer_label.setText(f"Guardado: {path}")

    # ── Context menus / double click ──────────────────────────────────────────
    def open_api_detail(self, index):
        call = index.data(Qt.UserRole)
        if call:
            ApiDialog(self, call, on_go_log=self.go_to_call_log).exec()
        selection = self.api_view.selectionModel()
        if selection:
            selection.clearSelection()
        self.api_view.setCurrentIndex(QModelIndex())

    def open_api_menu(self, pos):
        index = self.api_view.indexAt(pos)
        if not index.isValid():
            return
        call = index.data(Qt.UserRole)
        if not call:
            return
        menu = QMenu(self)
        menu.addAction("Ir al log", lambda: self.go_to_call_log(call))
        menu.addAction("Abrir detalle", lambda: ApiDialog(self, call, on_go_log=self.go_to_call_log).exec())
        menu.addAction("Copiar cURL", lambda: QApplication.clipboard().setText(ApiDialog(self, call)._curl_text()))
        menu.exec(self.api_view.viewport().mapToGlobal(pos))

    def go_to_call_log(self, call):
        idx = call.get("start_idx")
        if idx is None:
            idx = call.get("end_idx")
        self.go_to_log_record_idx(idx)

    def go_to_log_record_idx(self, record_idx):
        try:
            record_idx = int(record_idx)
        except (TypeError, ValueError):
            return
        # Usar _index_map para O(1) en vez de list.index() O(n)
        if record_idx not in self.log_model._index_map:
            self.filter_edit.clear()
            self.log_model.set_filter("")
        if record_idx not in self.log_model._index_map and self.log_model.has_filters():
            self._clear_quick_filters()
        row = self.log_model._index_map.get(record_idx)
        if row is None:
            return
        mi = self.log_model.index(row, 0)
        self.log_view.setCurrentIndex(mi)
        self.log_view.scrollTo(mi, QListView.PositionAtCenter)
        self.log_view.setFocus()

    def call_for_record_idx(self, record_idx):
        try:
            record_idx = int(record_idx)
        except (TypeError, ValueError):
            return None
        for call in self.api_calls:
            start = call.get("start_idx")
            end = call.get("end_idx", start)
            if start is not None and end is not None and int(start) <= record_idx <= int(end):
                return call
            for key in ("request_json", "response_json"):
                payload = call.get(key) or {}
                if payload.get("idx") == record_idx:
                    return call
        return None

    def go_to_call(self, call):
        if not call:
            return
        if not self.calls_panel.isVisible():
            self.set_calls_panel_visible(True)
        if call not in self.api_calls:
            return
        call_idx = self.api_calls.index(call)
        if call_idx not in self.api_model.indices:
            self.calls_search_edit.clear()
            self.api_model.set_filter("")
        try:
            row = self.api_model.indices.index(call_idx)
        except ValueError:
            return
        mi = self.api_model.index(row, 0)
        self.api_view.setCurrentIndex(mi)
        self.api_view.scrollTo(mi, QListView.PositionAtCenter)
        self.api_view.setFocus()

    def open_json_from_index(self, index):
        rec = index.data(Qt.UserRole)
        if not rec:
            return
        json_info = rec.get("json")
        if not json_info or json_info.get("value") is None:
            return
        value = json_info["value"]
        is_error = json_info.get("is_error", False)
        if isinstance(value, list):
            title = "JSON · Array"
        elif is_error:
            title = "JSON · Error"
        else:
            title = "JSON · Objeto"
        JsonDialog(self, title, value).exec()

    # ── Resaltado del bloque de llamada API al pasar el ratón ───────────────
    def toggle_hover_highlight(self, checked):
        self.hover_highlight_enabled = bool(checked)
        self.settings.setValue("hover_highlight_api", self.hover_highlight_enabled)
        if not checked:
            self._clear_hover_highlight()

    def _call_row_range(self, call):
        start = call.get("start_idx")
        end = call.get("end_idx", start)
        if start is None:
            return None
        imap = self.log_model._index_map
        rows = [imap[i] for i in range(int(start), int(end) + 1) if i in imap]
        if not rows:
            return None
        return (min(rows), max(rows))

    def _update_hover_highlight(self, event):
        try:
            gp = event.globalPosition().toPoint()
        except AttributeError:
            gp = event.globalPos()
        pos = self.log_view.viewport().mapFromGlobal(gp)
        index = self.log_view.indexAt(pos)
        rng = None
        if index.isValid():
            rec = index.data(Qt.UserRole)
            if rec:
                call = self.call_for_record_idx(rec.get("idx"))
                if call:
                    rng = self._call_row_range(call)
        if rng != getattr(self, "_hover_range", None):
            self._hover_range = rng
            self.log_delegate.highlight_range = rng
            self.log_view.viewport().update()

    def _clear_hover_highlight(self):
        if getattr(self, "_hover_range", None) is not None:
            self._hover_range = None
            self.log_delegate.highlight_range = None
            self.log_view.viewport().update()

    # ── Filtro por rango de hora ────────────────────────────────────────────
    def toggle_time_filter(self, checked):
        for w in (self.time_start_edit, self.time_dash_label, self.time_end_edit):
            w.setVisible(bool(checked))
        self._apply_time_window()

    def _on_time_filter_changed(self):
        if self.time_filter_btn.isChecked():
            self._apply_time_window()

    def _apply_time_window(self):
        if not self.time_filter_btn.isChecked():
            self.log_model.set_time_window(None, None)
        else:
            st = self.time_start_edit.time()
            en = self.time_end_edit.time()
            lo = st.hour() * 3600 + st.minute() * 60 + st.second()
            hi = en.hour() * 3600 + en.minute() * 60 + en.second()
            self.log_model.set_time_window(lo, hi)
        self.count_label.setText(
            f"{len(self.log_model.indices)} / {len(self.records)} eventos"
        )

    # ── Filtros rápidos (nivel, marcadas) y marcadores ──────────────────────
    _LEVEL_FILTERS = {"warn": ("WARN", "ERROR"), "error": ("ERROR",)}

    def _on_level_filter_toggled(self, kind, checked):
        # «Avisos» y «Errores» se excluyen: activar uno apaga el otro
        other = self.error_filter_btn if kind == "warn" else self.warn_filter_btn
        if checked and other.isChecked():
            old = other.blockSignals(True)
            other.setChecked(False)
            other.blockSignals(old)
        if self.warn_filter_btn.isChecked():
            levels = self._LEVEL_FILTERS["warn"]
        elif self.error_filter_btn.isChecked():
            levels = self._LEVEL_FILTERS["error"]
        else:
            levels = None
        self.log_model.set_level_filter(levels)
        self._after_quick_filter_change()

    def _on_marked_filter_toggled(self, checked):
        self.log_model.set_only_marked(checked)
        self._after_quick_filter_change()

    def _after_quick_filter_change(self):
        self.schedule_search()
        self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")

    def _clear_quick_filters(self):
        """Quita los filtros de nivel y de marcadas (para poder saltar a una línea oculta)."""
        for btn in (self.warn_filter_btn, self.error_filter_btn, self.marked_filter_btn):
            old = btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(old)
        self.log_model.levels = None
        self.log_model.only_marked = False
        self.log_model.refresh_filters()
        self._after_quick_filter_change()

    def _target_log_records(self):
        records = self.selected_log_records()
        if not records:
            cur = self.log_view.currentIndex()
            rec = cur.data(Qt.UserRole) if cur.isValid() else None
            records = [rec] if rec else []
        return records

    def toggle_log_mark(self, records=None):
        records = records or self._target_log_records()
        if not records:
            self.footer_label.setText("Selecciona una línea del log para marcarla.")
            return
        marked = log_tools.toggle_marks(records)
        n = len(records)
        self.footer_label.setText(
            (f"Marcada{'s' if n > 1 else ''}" if marked else f"Desmarcada{'s' if n > 1 else ''}")
            + (f" {n} líneas." if n > 1 else " la línea.")
        )
        self._log_marks_changed()

    def edit_log_note(self, rec):
        if log_tools.edit_note(self, rec):
            self._log_marks_changed()

    def _log_marks_changed(self):
        if self.log_model.only_marked:
            self.log_model.refresh_filters()
            self.count_label.setText(f"{len(self.log_model.indices)} / {len(self.records)} eventos")
        self.log_view.viewport().update()

    def next_log_mark(self):
        self._goto_log_mark(1)

    def prev_log_mark(self):
        self._goto_log_mark(-1)

    def _goto_log_mark(self, step):
        cur = self.log_view.currentIndex()
        start = cur.row() if cur.isValid() else (-1 if step > 0 else 0)
        row = log_tools.find_marked_row(self.log_model, start, step)
        if row is None:
            self.footer_label.setText("No hay líneas marcadas a la vista.")
            return
        mi = self.log_model.index(row, 0)
        self.log_view.setCurrentIndex(mi)
        self.log_view.scrollTo(mi, QListView.PositionAtCenter)
        self.log_view.setFocus()

    # ── Exportar llamadas ────────────────────────────────────────────────────
    def _open_export_calls_menu(self):
        menu = QMenu(self)
        menu.addAction("Exportar a HAR…", lambda: self.export_visible_calls("har"))
        menu.addAction("Exportar a colección Postman…", lambda: self.export_visible_calls("postman"))
        btn = self.export_calls_btn
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def export_visible_calls(self, fmt):
        model = self.api_model
        calls = [model.calls[i] for i in model.indices]
        path = log_tools.export_calls_to_file(
            self, calls, fmt, parse_date=self.facade.engine._parse_log_datetime,
            creator_version=__version__,
        )
        if path:
            self.footer_label.setText(f"Exportadas {len(calls)} llamadas: {path}")

    # ── Snapshot (imagen "bonita" de parte del log para reportes) ────────────
    # Colores (paleta del visor)
    _SNAP_LEVEL = {"ERROR": "#F44747", "WARN": "#CE9178", "INFO": "#31E6C3",
                   "DEBUG": "#9CDCFE", "VERBOSE": "#9CDCFE"}
    _SNAP_METHOD_BG = {"GET": "#4990E2", "POST": "#2FBF7A", "PUT": "#FCA130",
                       "PATCH": "#B58900", "DELETE": "#F93E3E", "OPTIONS": "#6B7280", "HEAD": "#6B7280"}
    _SNAP_METHOD_RE = re.compile(r"^(-->)\s+(GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD)\s+(.*)$")
    _SNAP_STATUS_RE = re.compile(r"^(<--)\s+(\d{3})\b(.*)$")

    def _snap_json_html(self, val, indent=0):
        """JSON formateado e indentado con colores (claves, strings, números…)."""
        esc = html.escape
        pad = "&nbsp;" * (indent * 3)
        pad2 = "&nbsp;" * ((indent + 1) * 3)
        if isinstance(val, dict):
            if not val:
                return '<span style="color:#808080">{}</span>'
            items = []
            for k, v in val.items():
                items.append(
                    pad2 + f'<span style="color:#9CDCFE">"{esc(str(k))}"</span>'
                    '<span style="color:#808080">: </span>' + self._snap_json_html(v, indent + 1)
                )
            return ('<span style="color:#808080">{</span><br>'
                    + ',<br>'.join(items) + '<br>' + pad + '<span style="color:#808080">}</span>')
        if isinstance(val, list):
            if not val:
                return '<span style="color:#808080">[]</span>'
            items = [pad2 + self._snap_json_html(v, indent + 1) for v in val]
            return ('<span style="color:#808080">[</span><br>'
                    + ',<br>'.join(items) + '<br>' + pad + '<span style="color:#808080">]</span>')
        if isinstance(val, bool):
            return f'<span style="color:#569CD6">{"true" if val else "false"}</span>'
        if val is None:
            return '<span style="color:#569CD6">null</span>'
        if isinstance(val, (int, float)):
            return f'<span style="color:#B5CEA8">{esc(str(val))}</span>'
        return f'<span style="color:#CE9178">"{esc(visible_controls(str(val)))}"</span>'

    def _snap_message_html(self, rec):
        esc = html.escape
        msg = visible_controls(rec.get("message", "") or rec.get("raw", ""))
        json_info = rec.get("json")
        if json_info and isinstance(json_info.get("value"), (dict, list)):
            start = json_info.get("start", 0)
            end = json_info.get("end", len(msg))
            pre = esc(msg[:start])
            suf = esc(msg[end:])
            out = (f'<span style="color:#D4D4D4">{pre}</span>' if pre.strip() else "")
            out += self._snap_json_html(json_info["value"])
            if suf.strip():
                out += f'<span style="color:#D4D4D4">{suf}</span>'
            return out
        m = self._SNAP_METHOD_RE.match(msg)
        if m:
            meth = m.group(2)
            bg = self._SNAP_METHOD_BG.get(meth, "#6B7280")
            return (f'<span style="color:#7D8590">--&gt;</span> '
                    f'<span style="background-color:{bg};color:#FFFFFF">&nbsp;{meth}&nbsp;</span> '
                    f'<span style="color:#9CDCFE">{esc(m.group(3))}</span>')
        s = self._SNAP_STATUS_RE.match(msg)
        if s:
            code = int(s.group(2))
            col = "#2FBF7A" if 200 <= code < 300 else "#FCA130" if 300 <= code < 400 else "#F93E3E"
            return (f'<span style="color:#7D8590">&lt;--</span> '
                    f'<span style="background-color:{col};color:#101214">&nbsp;{s.group(2)}&nbsp;</span>'
                    f'<span style="color:#D4D4D4">{esc(s.group(3))}</span>')
        mc = self._SNAP_LEVEL.get(rec.get("level", ""), "#D4D4D4")
        if json_info and json_info.get("is_error"):
            mc = "#F44747"
        return f'<span style="color:{mc}">{esc(msg)}</span>'

    def _snapshot_html(self, records):
        esc = html.escape
        rows = []
        for rec in records:
            fecha = esc(rec.get("fecha", ""))
            event = esc(rec.get("event", ""))
            level = rec.get("level", "")
            ts = f'<span style="color:#56D4FF">{fecha}</span>&nbsp;&nbsp;' if fecha else ""
            lvl = ""
            if level in ("ERROR", "WARN"):
                lvl = f'<span style="background-color:{self._SNAP_LEVEL[level]};color:#101214">&nbsp;{level}&nbsp;</span>&nbsp;'
            ev = (f'<span style="color:#C586C0">{event}</span> <span style="color:#555A65">|</span> '
                  if event else "")
            rows.append(
                '<div style="white-space:pre-wrap;margin:3px 0">'
                + ts + lvl + ev + self._snap_message_html(rec) + "</div>"
            )
        header = (
            f'<div style="color:#7D8590;border-bottom:1px solid #2A2F36;'
            f'padding-bottom:4px;margin-bottom:6px">Charmie · {len(records)} '
            f'línea{"s" if len(records) != 1 else ""} de log</div>'
        )
        return (
            '<body style="background:#101214;font-family:Consolas,monospace;'
            'font-size:12px;color:#D4D4D4">' + header + "".join(rows) + "</body>"
        )

    def snapshot_records(self, records=None):
        from PySide6.QtGui import QImage, QTextDocument
        if records is None:
            records = self.selected_log_records()
        if not records:
            cur = self.log_view.currentIndex()
            if cur.isValid():
                r = cur.data(Qt.UserRole)
                records = [r] if r else []
        if not records:
            QMessageBox.information(self, "Snapshot", "Selecciona una o varias líneas del log primero.")
            return
        doc = QTextDocument()
        doc.setDocumentMargin(12)
        doc.setHtml(self._snapshot_html(records))
        doc.setTextWidth(1400)
        # Ajustar el ancho al contenido real (sin relleno sobrante a la derecha).
        doc.setTextWidth(min(1400.0, max(360.0, doc.idealWidth() + 16)))
        size = doc.size().toSize()
        size.setWidth(max(size.width(), 320))
        size.setHeight(max(size.height(), 24))
        img = QImage(size, QImage.Format_ARGB32)
        img.fill(QColor("#101214"))
        painter = QPainter(img)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        doc.drawContents(painter)
        painter.end()
        # Copiar al portapapeles y guardar PNG en Documentos\Charmie\snapshots.
        QApplication.clipboard().setImage(img)
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
        folder = os.path.join(docs, "Charmie", "snapshots")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "snapshot_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".png")
        img.save(path, "PNG")
        self.footer_label.setText(f"Snapshot de {len(records)} líneas → portapapeles y {path}")
        self._show_copy_toast("snapshot")

    def open_log_menu(self, pos):
        index = self.log_view.indexAt(pos)
        if not index.isValid():
            return
        rec = index.data(Qt.UserRole)
        if not rec:
            return
        selected_indices = self.log_view.selectedIndexes()
        selected_count = len(selected_indices)
        menu = QMenu(self)

        # Opción "Ir a llamada" — solo si este registro pertenece a una API call
        associated_call = self.call_for_record_idx(rec.get("idx"))
        if associated_call:
            ep = associated_call.get("_display") or associated_call.get("endpoint", "")
            method = (associated_call.get("method") or "").upper()
            label = f"Ir a llamada  {method} {ep}".strip() if method else f"Ir a llamada  {ep}"
            go_action = menu.addAction(label)
            go_action.triggered.connect(lambda: self.go_to_call(associated_call))
            menu.addSeparator()

        menu.addAction("Explicar", lambda: self.explain_record(rec))
        menu.addSeparator()
        mark_targets = self.selected_log_records() or [rec]
        all_marked = all(r.get("_mark") for r in mark_targets)
        mark_label = "Desmarcar" if all_marked else "Marcar"
        if len(mark_targets) > 1:
            mark_label += f" ({len(mark_targets)} líneas)"
        mark_action = menu.addAction(mark_label, lambda: self.toggle_log_mark(mark_targets))
        mark_action.setShortcut(QKeySequence("Ctrl+B"))
        menu.addAction("Editar nota…" if rec.get("_note") else "Añadir nota…",
                       lambda: self.edit_log_note(rec))
        menu.addSeparator()
        if selected_count > 1:
            menu.addAction(f"Copiar mensaje ({selected_count} lineas seleccionadas)",
                           lambda: self.copy_selected_logs())
        else:
            menu.addAction("Copiar mensaje",
                           lambda: QApplication.clipboard().setText(rec.get("message", "") or rec.get("raw", "")))
            menu.addAction("Copiar linea completa",
                           lambda: QApplication.clipboard().setText(rec.get("raw", "")))

        menu.addSeparator()
        snapshot_label = ("Snapshot (imagen para reporte)" if selected_count <= 1
                          else f"Snapshot ({selected_count} líneas) para reporte")
        menu.addAction(snapshot_label, lambda: self.snapshot_records())
        snap_recs = self.selected_log_records() or [rec]
        codesnap_label = (f"Crear imagen de código ({len(snap_recs)} lineas)"
                          if len(snap_recs) > 1 else "Crear imagen de código (CodeSnap)")
        menu.addAction(codesnap_label, lambda: self.open_codesnap(
            "\n".join(r.get("raw", "") for r in snap_recs)))
        menu.addSeparator()
        evidence_action = menu.addAction("Generar evidencia…", self.open_evidence)
        evidence_action.setShortcut(QKeySequence("Ctrl+E"))

        menu.exec(self.log_view.viewport().mapToGlobal(pos))

    def explain_record(self, rec):
        summary, details = self.facade.explain(self.records, rec)
        ExplainDialog(self, rec, summary, details).exec()

    def _wait_device_checks(self):
        """Espera a las consultas a adb en curso: destruir su hilo en marcha tumba el cierre."""
        self.adb_status_timer.stop()
        self.start_device_timer.stop()
        for thread in (getattr(self, "_adb_status_thread", None), self.start_device_thread):
            if thread is not None and isValid(thread) and thread.isRunning():
                thread.quit()
                thread.wait(3000)

    def closeEvent(self, event):
        self.screen_recorder.shutdown()
        self.stop_live()
        self._wait_device_checks()
        if hasattr(self, "macros_tab"):
            self.macros_tab.shutdown()
        self._save_persistent_ui()
        super().closeEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self._update_maximize_button()
            if not getattr(self, "scrcpy_embedded", False):
                self._schedule_chrome_repair()


_crash_log = None


def _install_crash_log():
    """Deja en un fichero los errores no controlados, para poder diagnosticar un cierre inesperado."""
    global _crash_log
    import faulthandler
    import traceback
    from PySide6.QtCore import qInstallMessageHandler

    folder = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_NAME)
    try:
        os.makedirs(folder, exist_ok=True)
        _crash_log = open(os.path.join(folder, "charmie.log"), "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    _crash_log.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} arranque de la {__version__} ===\n")
    faulthandler.enable(_crash_log)

    def on_exception(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb, file=_crash_log)
        sys.__excepthook__(exc_type, exc, tb)

    def on_qt_message(_mode, _context, message):
        _crash_log.write(f"[Qt] {message}\n")

    sys.excepthook = on_exception
    qInstallMessageHandler(on_qt_message)


def _install_spanish_qt_texts(app):
    """Botones y diálogos estándar de Qt (Guardar, Cancelar, Sí, No…) en español."""
    from PySide6.QtCore import QLibraryInfo, QTranslator

    translator = QTranslator(app)
    if translator.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
        app._qt_translator = translator  # mantener la referencia viva


def main():
    _install_crash_log()
    app = QApplication(sys.argv)
    _install_spanish_qt_texts(app)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

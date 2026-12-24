# -*- coding: utf-8 -*-
"""Pantalla de inicio.

Construye la portada de la app: cabecera con marca, perfil y controles de
ventana, y tres columnas (perfiles de aplicación, dispositivo conectado y
accesos a log externo y pantalla del móvil).

Las medidas están en píxeles lógicos y salen del diseño de referencia.
"""
import os

from PySide6.QtCore import QByteArray, QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from charmie.engine.profile import active_profile, profile_file, profile_summary
from charmie.resources import APP_MASCOT_PATH, resource_path
from charmie.ui.device_tools import fill_device_menu

HEADER_HEIGHT = 100
SHELL_MAX_WIDTH = 1418
COLUMN_GAP = 22

# Paleta del diseño (tema oscuro).
DARK_PALETTE = {
    "bg": "#17191A",
    "header_line": "#242627",
    "card": "#1F2125",
    "card_border": "#292B2F",
    "row": "#1C1E22",
    "row_border": "#2B2D31",
    "tile": "#282B2F",
    "text": "#F3F5F7",
    "muted": "#A9AEB4",
    "faint": "#8B9197",
    "accent": "#54DDC1",
    "accent_hover": "#6BE7CD",
    "on_accent": "#001108",
    "badge_bg": "#1F3431",
    "chip_bg": "#202224",
    "chip_border": "#303236",
    "button": "#1E1F23",
    "button_border": "#2F3133",
    "tint_bg": "#1F3232",
    "tint_border": "#47756F",
    "status_dot": "#858F95",
    "phone_frame": "#344144",
    "phone_edge": "#4A595C",
    "phone_screen": "#131B22",
    "close_hover": "#C42B1C",
}


def start_palette(theme):
    """Paleta de la portada: la del diseño en oscuro; derivada del tema en el resto."""
    if theme.key == "dark":
        return dict(DARK_PALETTE)
    c = theme.color
    palette = dict(DARK_PALETTE)
    palette.update({
        "bg": c("window"), "header_line": c("border"), "card": c("panel"), "card_border": c("border"),
        "row": c("card"), "row_border": c("border"), "tile": c("panel"), "text": c("text"),
        "muted": c("muted"), "faint": c("muted"), "accent": c("accent"), "accent_hover": c("accent"),
        "on_accent": c("window"), "badge_bg": c("panel"), "chip_bg": c("card"), "chip_border": c("border"),
        "button": c("card"), "button_border": c("border"), "tint_bg": c("card"), "tint_border": c("accent"),
        "status_dot": c("muted"),
    })
    return palette


# ── Iconos de línea ───────────────────────────────────────────────────────────
_ICON_BODIES = {
    "layers": '<path d="M12 3 3 7.5l9 4.5 9-4.5L12 3z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    "settings": (
        '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73'
        'l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38'
        'a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18'
        'a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08'
        'a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08'
        'a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>'
    ),
    "plus": '<path d="M5 12h14M12 5v14"/>',
    "file": '<path d="M14 3H7.5A1.5 1.5 0 0 0 6 4.5v15A1.5 1.5 0 0 0 7.5 21h9a1.5 1.5 0 0 0 1.5-1.5V7z"/>'
            '<path d="M14 3v4h4"/><path d="M9.5 12.5h5M9.5 16h5"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.6"/>',
    "user": '<circle cx="12" cy="8" r="3.6"/><path d="M5 20.5a7 7 0 0 1 14 0"/>',
    "link": '<path d="M10 13.5a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.3 1.3"/>'
            '<path d="M14 10.5a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.3-1.3"/>',
    "upload": '<path d="M7 18.5a4.5 4.5 0 0 1-.7-8.95A6 6 0 0 1 18 10a4.2 4.2 0 0 1 .6 8.3"/>'
              '<path d="M12 12.5v8"/><path d="m8.8 15.5 3.2-3.2 3.2 3.2"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.4"/><path d="M10.6 18.4h2.8"/>',
    "record": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.6" fill="{color}"/>',
    "monitor": '<rect x="3" y="4.5" width="18" height="11.5" rx="1.8"/><path d="M8.5 20h7M12 16v4"/>',
    "more": '<circle cx="12" cy="5.5" r="1.4" fill="{color}"/><circle cx="12" cy="12" r="1.4" fill="{color}"/>'
            '<circle cx="12" cy="18.5" r="1.4" fill="{color}"/>',
    "minimize": '<path d="M5 12h14"/>',
    "restore": '<rect x="4.5" y="8" width="11.5" height="11.5" rx="1.6"/>'
               '<path d="M8 8V6.1A1.6 1.6 0 0 1 9.6 4.5h8.3a1.6 1.6 0 0 1 1.6 1.6v8.3A1.6 1.6 0 0 1 17.9 16H16"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1.6"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "home": '<path d="M4 11.5 12 4.5l8 7"/><path d="M6.2 10v9.5h4.3v-5.2h3v5.2h4.3V10"/>',
    "inspect": '<path d="M4 8V5.6A1.6 1.6 0 0 1 5.6 4H8M16 4h2.4A1.6 1.6 0 0 1 20 5.6V8M20 16v2.4a1.6 1.6 0 0 1-1.6 1.6H16'
               'M8 20H5.6A1.6 1.6 0 0 1 4 18.4V16"/><circle cx="12" cy="12" r="3"/>',
    "calls": '<path d="M4 8.5h14.5M15 5l3.5 3.5L15 12"/><path d="M20 15.5H5.5M9 12l-3.5 3.5L9 19"/>',
    "clipboard": '<rect x="5.5" y="5" width="13" height="16" rx="2"/>'
                 '<path d="M9 5.2V4.3A1.3 1.3 0 0 1 10.3 3h3.4A1.3 1.3 0 0 1 15 4.3v.9"/><path d="M9 11.5h6M9 15.5h4"/>',
    "search": '<circle cx="11" cy="11" r="6.3"/><path d="m15.8 15.8 4.2 4.2"/>',
    "warning": '<path d="M12 4 21 19.5H3z"/><path d="M12 10v4.2M12 16.8v.2"/>',
    "error": '<circle cx="12" cy="12" r="8.5"/><path d="m9 9 6 6M15 9l-6 6"/>',
    "bookmark": '<path d="M7 4h10v16l-5-3.8L7 20z"/>',
    "export": '<path d="M12 15V4M8 8l4-4 4 4"/><path d="M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14"/>',
    "filter": '<path d="M4 5.5h16l-6.2 7.4v5.3l-3.6 1.6v-6.9z"/>',
    "camera": '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7H8l1.4-2h5.2L16 7h2.5A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13'
              'A1.5 1.5 0 0 1 4 17.5z"/><circle cx="12" cy="13" r="3.2"/>',
    "pointer": '<path d="M5.5 4.5 18 10.2l-5.3 1.6-1.9 5.4z"/><path d="m13.2 13.2 5 5"/>',
    "external": '<path d="M13 5h6v6"/><path d="M19 5 11 13"/><path d="M17 14v4.5A1.5 1.5 0 0 1 15.5 20h-10A1.5 1.5 0 0 1 4 18.5v-10'
                'A1.5 1.5 0 0 1 5.5 7H10"/>',
    "embed": '<path d="M11 19H5v-6"/><path d="M5 19l8-8"/><path d="M7 10V5.5A1.5 1.5 0 0 1 8.5 4h10A1.5 1.5 0 0 1 20 5.5v10'
             'a1.5 1.5 0 0 1-1.5 1.5H14"/>',
    "folder-plus": '<path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2h8A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5'
                   'a1.5 1.5 0 0 1-1.5-1.5z"/><path d="M12 11v5M9.5 13.5h5"/>',
    "file-plus": '<path d="M14 3H7.5A1.5 1.5 0 0 0 6 4.5v15A1.5 1.5 0 0 0 7.5 21h9a1.5 1.5 0 0 0 1.5-1.5V7z"/>'
                 '<path d="M14 3v4h4"/><path d="M12 11.5v5M9.5 14h5"/>',
    "edit": '<path d="M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17z"/><path d="m14 8 3 3"/>',
    "play": '<path d="M8 5.5v13l10.5-6.5z"/>',
    "highlight": '<path d="m14.5 4.5 5 5L10 19H5v-5z"/><path d="m12.5 6.5 5 5"/><path d="M4 21.5h16"/>',
    "chevron-up": '<path d="m6 15 6-6 6 6"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "trash": '<path d="M4.5 7h15"/><path d="M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2"/>'
             '<path d="M6.6 7l.8 11.6A1.5 1.5 0 0 0 8.9 20h6.2a1.5 1.5 0 0 0 1.5-1.4L17.4 7"/>',
}


def line_pixmap(name, color, size=22, stroke=1.8, dpr=2.0):
    """Icono de línea como QPixmap nítido en pantallas de alta densidad."""
    body = _ICON_BODIES[name].replace("{color}", color)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(int(size * dpr), int(size * dpr))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def line_icon(name, color, size=22, stroke=1.8):
    return QIcon(line_pixmap(name, color, size, stroke))


def toggle_icon(name, color, active_color, size=22, stroke=1.8):
    """Icono con un color en reposo y otro cuando el botón está marcado."""
    icon = QIcon()
    icon.addPixmap(line_pixmap(name, color, size, stroke), QIcon.Normal, QIcon.Off)
    icon.addPixmap(line_pixmap(name, active_color, size, stroke), QIcon.Normal, QIcon.On)
    icon.addPixmap(line_pixmap(name, active_color, size, stroke), QIcon.Active, QIcon.On)
    return icon


_MASCOT_CACHE = {}


def mascot_pixmap(size=1024):
    """Logo vectorial pintado a ``size`` px; quien lo usa lo reduce al tamaño que necesite."""
    if size not in _MASCOT_CACHE:
        pixmap = QPixmap()
        path = resource_path(APP_MASCOT_PATH)
        renderer = QSvgRenderer(path) if os.path.exists(path) else None
        if renderer is not None and renderer.isValid():
            pixmap = QPixmap(size, size)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing, True)
            renderer.render(painter, QRectF(0, 0, size, size))
            painter.end()
        _MASCOT_CACHE[size] = pixmap
    return _MASCOT_CACHE[size]


def _icon_label(name, color, size):
    label = QLabel()
    label.setPixmap(line_pixmap(name, color, size))
    label.setFixedSize(size, size)
    return label


def start_stylesheet(p):
    font = "font-family: 'Segoe UI';"
    return f"""
    QFrame#HomeOverlay {{ background: {p['bg']}; }}
    QFrame#HomeHeader {{ background: {p['bg']}; border: 0; border-bottom: 1px solid {p['header_line']}; }}
    QLabel {{ background: transparent; border: 0; }}
    QWidget#HomeBare {{ background: transparent; border: 0; }}
    QLabel#HomeBrandTitle {{ {font} font-size: 36px; font-weight: 700; }}
    QLabel#HomeBrandSub {{ {font} font-size: 15px; color: {p['muted']}; }}
    QFrame#HomeCard {{
        background: {p['card']}; border: 1px solid {p['card_border']}; border-radius: 14px;
    }}
    QFrame#HomeCard[clickable="true"]:hover {{ border-color: {p['tint_border']}; }}
    QLabel#HomeTitle {{ {font} font-size: 21px; font-weight: 600; color: {p['text']}; }}
    QLabel#HomeDeviceTitle {{ {font} font-size: 18px; font-weight: 600; color: {p['text']}; }}
    QLabel#HomeSubTitle {{ {font} font-size: 17px; font-weight: 600; color: {p['text']}; }}
    QLabel#HomeDesc {{ {font} font-size: 16px; color: {p['muted']}; }}
    QFrame#HomeSeparator {{ background: {p['row_border']}; border: 0; }}
    QPushButton#HomePrimary {{
        {font} font-size: 15px; font-weight: 600; color: {p['on_accent']};
        background: {p['accent']}; border: 1px solid {p['accent']}; border-radius: 8px; padding: 0 22px;
    }}
    QPushButton#HomePrimary:hover {{ background: {p['accent_hover']}; border-color: {p['accent_hover']}; }}
    QPushButton#HomeSecondary {{
        {font} font-size: 15px; font-weight: 600; color: {p['text']};
        background: {p['button']}; border: 1px solid {p['button_border']}; border-radius: 8px; padding: 0 22px;
    }}
    QPushButton#HomeSecondary:hover {{ border-color: {p['tint_border']}; }}
    QPushButton#HomeSquare {{
        background: {p['button']}; border: 1px solid {p['button_border']}; border-radius: 8px; padding: 0;
    }}
    QPushButton#HomeSquare:hover {{ border-color: {p['tint_border']}; }}
    QPushButton#HomeLink {{
        {font} font-size: 14px; font-weight: 600; color: {p['accent']};
        background: transparent; border: 0; padding: 2px 6px;
    }}
    QPushButton#HomeLink:hover {{ color: {p['accent_hover']}; text-decoration: underline; }}
    QLabel#HomeStatus {{ {font} font-size: 14px; color: {p['text']}; }}
    QPushButton#HomeWindowButton {{ background: transparent; border: 0; border-radius: 6px; padding: 0; }}
    QPushButton#HomeWindowButton:hover {{ background: {p['tile']}; }}
    QPushButton#HomeWindowButton[kind="close"]:hover {{ background: {p['close_hover']}; }}
    QFrame#HomeRow {{ background: {p['row']}; border: 1px solid {p['row_border']}; border-radius: 10px; }}
    QFrame#HomeRow[clickable="true"]:hover {{ border-color: {p['tint_border']}; }}
    QLabel#HomeTile {{ background: {p['tile']}; border-radius: 8px; }}
    QLabel#HomeRowName {{ {font} font-size: 16px; font-weight: 600; color: {p['text']}; }}
    QLabel#HomeRowSub {{ {font} font-size: 14px; color: {p['faint']}; }}
    QLabel#HomeBadge {{
        {font} font-size: 13px; font-weight: 600; color: {p['accent']};
        background: {p['badge_bg']}; border-radius: 8px; padding: 6px 13px;
    }}
    QLabel#HomeChip {{
        {font} font-size: 13px; color: {p['muted']};
        background: {p['chip_bg']}; border: 1px solid {p['chip_border']}; border-radius: 8px; padding: 6px 13px;
    }}
    QLabel#HomeWarning {{
        {font} font-size: 13px; color: {p['text']};
        background: {p['chip_bg']}; border: 1px solid {p['chip_border']}; border-radius: 8px; padding: 7px 10px;
    }}
    QPushButton#HomeKebab {{ background: transparent; border: 0; border-radius: 6px; padding: 0; }}
    QPushButton#HomeKebab:hover {{ background: {p['tile']}; }}
    """


class StartOverlay(QFrame):
    """Fondo de la portada: pinta la marca de agua y avisa cuando cambia de tamaño."""

    def __init__(self, parent, palette, on_layout):
        super().__init__(parent)
        self.setObjectName("HomeOverlay")
        self.palette_colors = palette
        self._on_layout = on_layout
        self._mascot = mascot_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._on_layout()
        QTimer.singleShot(0, self._on_layout)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._on_layout)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self.palette_colors["bg"]))
        if not self._mascot.isNull():
            size = int(min(self.width() * 0.44, self.height() * 0.86))
            scaled = self._mascot.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.setOpacity(0.07)
            painter.drawPixmap(
                self.width() - int(scaled.width() * 0.80),
                self.height() - int(scaled.height() * 0.72),
                scaled,
            )
        painter.end()


def _card(clickable=False):
    card = QFrame()
    card.setObjectName("HomeCard")
    if clickable:
        card.setProperty("clickable", "true")
        card.setCursor(Qt.PointingHandCursor)
    return card


def _button(text, object_name, height, icon=None, icon_size=20):
    button = QPushButton(f"  {text}" if icon is not None else text)
    button.setObjectName(object_name)
    button.setFixedHeight(height)
    button.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)  # nunca recorta su texto
    button.setCursor(Qt.PointingHandCursor)
    if icon is not None:
        button.setIcon(icon)
        button.setIconSize(QSize(icon_size, icon_size))
    return button


def _title_row(icon_name, text, palette, icon_size=32, object_name="HomeTitle", spacing=14):
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.addWidget(_icon_label(icon_name, palette["accent"], icon_size))
    title = QLabel(text)
    title.setObjectName(object_name)
    row.addWidget(title)
    row.addStretch(1)
    return row


def _popup_below(menu, button):
    menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))


def _profile_row(window, palette, path, is_current):
    name, subtitle = profile_summary(path)
    row = QFrame()
    row.setObjectName("HomeRow")
    row.setFixedHeight(68)
    row.setToolTip(path)
    if not is_current:
        row.setProperty("clickable", "true")
        row.setCursor(Qt.PointingHandCursor)
    box = QHBoxLayout(row)
    box.setContentsMargins(9, 0, 10, 0)
    box.setSpacing(14)

    tile = QLabel()
    tile.setObjectName("HomeTile")
    tile.setFixedSize(50, 50)
    tile.setAlignment(Qt.AlignCenter)
    tile.setPixmap(line_pixmap("settings", palette["accent"], 26, stroke=1.6))
    box.addWidget(tile)

    text_box = QVBoxLayout()
    text_box.setSpacing(1)
    text_box.addStretch(1)
    name_label = QLabel(name)
    name_label.setObjectName("HomeRowName")
    text_box.addWidget(name_label)
    if subtitle:
        sub_label = QLabel(subtitle)
        sub_label.setObjectName("HomeRowSub")
        text_box.addWidget(sub_label)
    text_box.addStretch(1)
    box.addLayout(text_box, 1)

    if is_current:
        badge = QLabel("Actual")
        badge.setObjectName("HomeBadge")
        box.addWidget(badge, 0, Qt.AlignVCenter)
        box.addSpacing(18)

    menu = QMenu(row)
    use_action = menu.addAction("Usar este perfil", lambda: window.apply_profile(path))
    use_action.setEnabled(not is_current)
    menu.addAction("Editar perfil…", lambda: window.edit_profile(path))
    folder = os.path.dirname(os.path.abspath(profile_file(path)))
    menu.addAction("Abrir carpeta del perfil", lambda: window._open_in_explorer(folder))
    saved_keys = {window._profile_key(p) for p in window._saved_recent_profiles()}
    forget_action = menu.addAction("Quitar de recientes", lambda: window._forget_profile(path))
    forget_action.setEnabled(not is_current and window._profile_key(path) in saved_keys)
    kebab = QPushButton()
    kebab.setObjectName("HomeKebab")
    kebab.setIcon(line_icon("more", palette["text"], 22))
    kebab.setIconSize(QSize(22, 22))
    kebab.setFixedSize(30, 36)
    kebab.setCursor(Qt.PointingHandCursor)
    kebab.clicked.connect(lambda: _popup_below(menu, kebab))
    box.addWidget(kebab)

    def mouse_press(event):
        if event.button() == Qt.LeftButton and not is_current:
            window.apply_profile(path)

    row.mousePressEvent = mouse_press
    return row


def _profiles_card(window, palette):
    card = _card()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(24, 26, 22, 24)
    layout.setSpacing(0)
    layout.addLayout(_title_row("layers", "Perfiles de aplicación", palette, icon_size=38))
    layout.addSpacing(14)
    desc = QLabel("Carga un perfil de configuración (.json) o crea uno nuevo para analizar la aplicación.")
    desc.setObjectName("HomeDesc")
    desc.setWordWrap(True)
    layout.addWidget(desc)
    layout.addSpacing(26)

    actions = QHBoxLayout()
    actions.setSpacing(22)
    new_button = _button("Nuevo perfil", "HomePrimary", 53, line_icon("plus", palette["on_accent"], 20, 2.2))
    new_button.clicked.connect(window.create_new_profile)
    actions.addWidget(new_button, 1)
    import_button = _button("Importar .json", "HomeSecondary", 53, line_icon("file", palette["text"], 20))
    import_button.clicked.connect(window.import_profile_file)
    actions.addWidget(import_button, 1)
    layout.addLayout(actions)
    layout.addSpacing(24)

    separator = QFrame()
    separator.setObjectName("HomeSeparator")
    separator.setFixedHeight(1)
    layout.addWidget(separator)
    layout.addSpacing(24)
    layout.addLayout(_title_row("clock", "Perfiles recientes", palette, icon_size=24,
                                object_name="HomeSubTitle", spacing=16))
    layout.addSpacing(18)

    current = active_profile()
    current_key = window._profile_key(current.source_path)
    recents = window._recent_profiles()
    for index, path in enumerate(recents):
        if index:
            layout.addSpacing(9)
        layout.addWidget(_profile_row(window, palette, path, window._profile_key(path) == current_key))
    note = ""
    if current.is_builtin:
        note = (f"Perfil activo: «{current.name}» (integrado). Lee el logcat de cualquier app; "
                "para el formato de log propio de una app, crea un perfil.")
    elif not recents:
        note = "Todavía no hay perfiles. Crea uno o importa su .json."
    elif not current_key:
        note = "Ahora mismo no hay ningún perfil activo."
    if note:
        layout.addSpacing(12)
        note_label = QLabel(note)
        note_label.setObjectName("HomeDesc")
        note_label.setWordWrap(True)
        layout.addWidget(note_label)
    layout.addStretch(1)
    return card


def _device_card(window, palette, phone_widget_class):
    card = _card()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(28, 19, 19, 20)
    layout.setSpacing(0)

    head = QHBoxLayout()
    head.setSpacing(12)
    window.start_device_dot = QLabel()
    window.start_device_dot.setFixedSize(12, 12)
    window.start_device_dot.setStyleSheet(f"background: {palette['accent']}; border-radius: 6px;")
    head.addWidget(window.start_device_dot)
    title = QLabel("Dispositivo conectado")
    title.setObjectName("HomeDeviceTitle")
    head.addWidget(title)
    head.addStretch(1)
    window.start_device_badge = QLabel("Comprobando...")
    window.start_device_badge.setObjectName("HomeChip")
    head.addWidget(window.start_device_badge)
    layout.addLayout(head)

    window.start_device_warning = QLabel("")
    window.start_device_warning.setObjectName("HomeWarning")
    window.start_device_warning.setWordWrap(True)
    window.start_device_warning.hide()
    layout.addSpacing(8)
    layout.addWidget(window.start_device_warning)

    window.start_phone_preview = phone_widget_class()
    window.start_phone_preview.set_idle_style(
        mascot_pixmap(), palette["phone_frame"], palette["phone_edge"], palette["phone_screen"],
        palette["muted"], palette["text"],
    )
    layout.addWidget(window.start_phone_preview, 1)

    # Enlace a la ficha del modelo en la web; solo visible con un dispositivo conectado.
    window.start_device_link = QPushButton()
    window.start_device_link.setObjectName("HomeLink")
    window.start_device_link.setCursor(Qt.PointingHandCursor)
    window.start_device_link.setToolTip("Abre en el navegador la ficha técnica de este modelo")
    window.start_device_link.clicked.connect(window.open_device_web_info)
    window.start_device_link.hide()
    layout.addWidget(window.start_device_link, 0, Qt.AlignHCenter)
    layout.addSpacing(12)

    actions = QHBoxLayout()
    actions.setSpacing(16)
    connect_button = _button("Conectar en directo", "HomePrimary", 44, line_icon("link", palette["on_accent"], 20, 2.0))
    connect_button.clicked.connect(window.start_live)
    actions.addWidget(connect_button)
    logs_button = _button("Logs del dispositivo", "HomeSecondary", 44)
    logs_button.clicked.connect(window.show_remote_logs)
    actions.addWidget(logs_button)
    menu = QMenu(card)
    menu.addAction("Información del dispositivo", window.show_start_device_info)
    menu.addAction("Descargar logs a una carpeta", window.open_logs_folder)
    devices_menu = menu.addMenu("Elegir dispositivo")
    devices_menu.aboutToShow.connect(lambda: fill_device_menu(devices_menu, window))
    fill_device_menu(devices_menu, window)
    more_button = QPushButton()
    more_button.setObjectName("HomeSquare")
    more_button.setIcon(line_icon("more", palette["text"], 22))
    more_button.setIconSize(QSize(22, 22))
    more_button.setFixedSize(44, 44)
    more_button.setCursor(Qt.PointingHandCursor)
    more_button.setToolTip("Más acciones del dispositivo")
    more_button.clicked.connect(lambda: _popup_below(menu, more_button))
    actions.addWidget(more_button)
    actions.addStretch(1)
    layout.addLayout(actions)
    return card


def _action_card(palette, icon_name, title, desc, action_text, action_icon, callback):
    card = _card(clickable=True)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(22, 24, 22, 22)
    layout.setSpacing(0)
    layout.addLayout(_title_row(icon_name, title, palette, icon_size=32, spacing=18))
    layout.addSpacing(14)
    desc_label = QLabel(desc)
    desc_label.setObjectName("HomeDesc")
    desc_label.setWordWrap(True)
    layout.addWidget(desc_label)
    layout.addStretch(1)
    button = _button(action_text, "HomeSecondary", 50, line_icon(action_icon, palette["accent"], 24), icon_size=24)
    button.clicked.connect(callback)
    layout.addWidget(button, alignment=Qt.AlignLeft)
    card.mousePressEvent = lambda _event: callback()
    return card


def _window_button(window, kind, icon_name, tooltip, callback, palette):
    button = QPushButton()
    button.setObjectName("HomeWindowButton")
    button.setProperty("kind", kind)
    button.setIcon(line_icon(icon_name, palette["text"], 22, 1.7))
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(44, 40)
    button.setToolTip(tooltip)
    button.clicked.connect(callback)
    return button


def build_start_overlay(window, phone_widget_class, parent):
    """Crea la portada como hija de ``parent`` y deja en ``window`` los widgets de estado."""
    palette = start_palette(window.current_theme)

    header = None
    body = None
    brand = None
    profiles_card = None
    status = None
    controls = None
    device_card = None
    side_column = None

    def layout_header():
        if header is None or body is None or profiles_card is None:
            return
        # Margen inferior del diseño cuando hay altura; más ajustado en ventanas bajas.
        bottom = 83 if overlay.height() >= 900 else 40
        if body.contentsMargins().bottom() != bottom:
            body.setContentsMargins(28, 52, 28, bottom)
        overlay.layout().activate()
        center_y = HEADER_HEIGHT // 2
        for widget in (brand, status, controls):
            widget.adjustSize()
        # Marca a la izquierda, alineada con la primera tarjeta; estado y controles a la derecha.
        brand_x = max(16, profiles_card.mapTo(overlay, QPoint(0, 0)).x())
        controls_x = overlay.width() - controls.width() - 50
        status_x = controls_x - 40 - status.width()
        brand.move(brand_x, center_y - brand.height() // 2 - 2)
        status.move(status_x, center_y - status.height() // 2 + 1)
        status.setVisible(status_x > brand_x + brand.width() + 20)
        controls.move(controls_x, center_y - controls.height() // 2)

    overlay = StartOverlay(parent, palette, layout_header)
    overlay.header = None
    overlay.setStyleSheet(start_stylesheet(palette))
    outer = QVBoxLayout(overlay)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    # ── Cabecera ──────────────────────────────────────────────────────────
    header = QFrame()
    header.setObjectName("HomeHeader")
    header.setFixedHeight(HEADER_HEIGHT + 1)
    overlay.header = header  # la ventana la usa como barra de título mientras se ve la portada
    outer.addWidget(header)

    brand = QWidget(header)
    brand.setObjectName("HomeBare")
    brand_layout = QHBoxLayout(brand)
    brand_layout.setContentsMargins(0, 0, 0, 0)
    brand_layout.setSpacing(22)
    mascot = mascot_pixmap()
    if not mascot.isNull():
        logo = QLabel()
        dpr = 2.0
        scaled = mascot.scaled(int(78 * dpr), int(78 * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        logo.setPixmap(scaled)
        brand_layout.addWidget(logo)
    title_box = QVBoxLayout()
    title_box.setSpacing(0)
    brand_title = QLabel(
        f"<span style='color:{palette['text']}'>Charm</span><span style='color:{palette['accent']}'>ie</span>"
    )
    brand_title.setObjectName("HomeBrandTitle")
    brand_title.setTextFormat(Qt.RichText)
    title_box.addWidget(brand_title)
    brand_sub = QLabel("Observabilidad de apps Android en tiempo real")
    brand_sub.setObjectName("HomeBrandSub")
    title_box.addWidget(brand_sub)
    brand_layout.addLayout(title_box)
    brand.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    status = QWidget(header)
    status.setObjectName("HomeBare")
    status_layout = QHBoxLayout(status)
    status_layout.setContentsMargins(0, 0, 0, 0)
    status_layout.setSpacing(10)
    window.start_status_dot = QLabel()
    window.start_status_dot.setFixedSize(11, 11)
    status_layout.addWidget(window.start_status_dot)
    window.start_status_label = QLabel()
    window.start_status_label.setObjectName("HomeStatus")
    status_layout.addWidget(window.start_status_label)
    window._start_status_palette = palette
    window._set_start_status(False)

    controls = QWidget(header)
    controls.setObjectName("HomeBare")
    controls_layout = QHBoxLayout(controls)
    controls_layout.setContentsMargins(0, 0, 0, 0)
    controls_layout.setSpacing(13)
    controls_layout.addWidget(_window_button(window, "min", "minimize", "Minimizar", window.showMinimized, palette))
    max_icon = "restore" if window.isMaximized() else "maximize"
    window.start_max_button = _window_button(
        window, "max", max_icon, "Maximizar o restaurar", window._toggle_max_restore, palette
    )
    controls_layout.addWidget(window.start_max_button)
    controls_layout.addWidget(_window_button(window, "close", "close", "Cerrar", window.close, palette))

    # ── Cuerpo: tres columnas ─────────────────────────────────────────────
    body = QHBoxLayout()
    body.setContentsMargins(28, 52, 28, 40)
    body.setSpacing(0)
    shell = QWidget()
    shell.setObjectName("HomeBare")
    shell.setMaximumWidth(SHELL_MAX_WIDTH)
    shell.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    columns = QHBoxLayout(shell)
    columns.setContentsMargins(0, 0, 0, 0)
    columns.setSpacing(COLUMN_GAP)
    profiles_card = _profiles_card(window, palette)
    columns.addWidget(profiles_card, 421)
    device_card = _device_card(window, palette, phone_widget_class)
    columns.addWidget(device_card, 524)
    side_column = QWidget()
    side_column.setObjectName("HomeBare")
    side = QVBoxLayout(side_column)
    side.setContentsMargins(0, 0, 0, 0)
    side.setSpacing(COLUMN_GAP)
    side.addWidget(_action_card(
        palette, "file", "Log externo",
        "Carga o arrastra un log guardado y analízalo: llamadas, JSON y sesión.",
        "Abrir archivo", "upload", window.open_file,
    ), 1)
    side.addWidget(_action_card(
        palette, "phone", "Pantalla del móvil",
        "Abre la pantalla del dispositivo conectado y trabaja junto al log.",
        "Abrir pantalla", "monitor", window.open_activity_screen,
    ), 1)
    columns.addWidget(side_column, 430)
    body.addStretch(1)
    body.addWidget(shell, 100)
    body.addStretch(1)
    outer.addLayout(body, 1)

    # Esc deja la portada y pasa al visor.
    shortcut = QShortcut(QKeySequence(Qt.Key_Escape), overlay)
    shortcut.setContext(Qt.WidgetWithChildrenShortcut)
    shortcut.activated.connect(window.close_start_screen)
    overlay.setFocusPolicy(Qt.StrongFocus)
    return overlay

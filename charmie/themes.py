# -*- coding: utf-8 -*-
import json
import os
import re
from dataclasses import dataclass

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QTextEdit, QWidget


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    colors: dict
    preserve_legacy_colors: bool = False

    def color(self, key, fallback="#000000"):
        return self.colors.get(key, fallback)


DARK = Theme(
    "dark",
    "Oscuro",
    {
        "window": "#17191A",
        "panel": "#1F2125",
        "card": "#1C1E22",
        "input": "#26292D",
        "text": "#E3E6E9",
        "muted": "#8B9197",
        "meta": "#9CDCFE",
        "accent": "#54DDC1",
        "blue": "#61AFFE",
        "red": "#F44747",
        "orange": "#CE9178",
        "purple": "#C586C0",
        "yellow": "#DCDCAA",
        "border": "#2B2D31",
        "selection": "#1F3A37",
        "console": "#131516",
        "screen": "#050607",
    },
    preserve_legacy_colors=True,
)

LIGHT = Theme(
    "light",
    "Claro",
    {
        "window": "#F7FAFD",
        "panel": "#EEF4FA",
        "card": "#FFFFFF",
        "input": "#FFFFFF",
        "text": "#17202A",
        "muted": "#526170",
        "meta": "#16699C",
        "accent": "#00796B",
        "blue": "#1565C0",
        "red": "#C62828",
        "orange": "#B65F00",
        "purple": "#6A1B9A",
        "yellow": "#8A6D00",
        "border": "#CBD5E1",
        "selection": "#DCEBFA",
        "console": "#FFFFFF",
        "screen": "#EEF4FA",
    },
)

BUILTIN_THEMES = {theme.key: theme for theme in (DARK, LIGHT)}
DEFAULT_THEME_KEY = "dark"

_ACTIVE_THEME = DARK
_PATCHED_QT_STYLE = False
_ORIGINAL_SET_STYLE_SHEET = None
_ORIGINAL_LABEL_SET_TEXT = None
_ORIGINAL_TEXT_EDIT_SET_HTML = None
_ORIGINAL_WIDGET_SHOW = None
_ORIGINAL_DIALOG_EXEC = None
_ORIGINAL_DIALOG_OPEN = None
_ORIGINAL_MESSAGEBOX_INFORMATION = None
_ORIGINAL_MESSAGEBOX_WARNING = None
_ORIGINAL_MESSAGEBOX_CRITICAL = None


LEGACY_COLOR_KEYS = {
    # Paleta actual del tema oscuro (portada y visor).
    "#17191A": "window",
    "#131516": "console",
    "#1F2125": "panel",
    "#1C1E22": "card",
    "#1A1C20": "card",
    "#26292D": "input",
    "#2B2D31": "border",
    "#3A4047": "border",
    "#E3E6E9": "text",
    "#D9DDE1": "text",
    "#F3F5F7": "text",
    "#8B9197": "muted",
    "#6F7C88": "muted",
    "#A7B0BA": "muted",
    "#A9AEB4": "muted",
    "#54DDC1": "accent",
    "#A9D8A4": "accent",
    "#1D2F2D": "selection",
    "#1F3A37": "selection",
    "#F2706E": "red",
    "#E3A56A": "orange",
    "#F0A868": "orange",
    "#D0A96C": "yellow",
    "#E6D48A": "yellow",
    "#8EC5F2": "blue",
    "#74B8F5": "blue",
    "#B9A2E8": "purple",
    "#F2A0C6": "purple",
    "#1E1E1E": "window",
    "#17191D": "window",
    "#181818": "window",
    "#1F1F1F": "window",
    "#101214": "console",
    "#050607": "screen",
    "#252526": "panel",
    "#2D2D30": "panel",
    "#2A2D2E": "panel",
    "#202124": "card",
    "#20242A": "panel",
    "#1E2228": "panel",
    "#1A1D22": "card",
    "#242A32": "panel",
    "#222A33": "card",
    "#202832": "card",
    "#24272E": "panel",
    "#2B2C31": "panel",
    "#3C3C3C": "input",
    "#3F3F46": "border",
    "#3A3A3A": "border",
    "#454545": "border",
    "#2B2B2B": "border",
    "#34343A": "border",
    "#303640": "border",
    "#2A3038": "border",
    "#2D3440": "border",
    "#34404D": "border",
    "#252A30": "border",
    "#D4D4D4": "text",
    "#CCCCCC": "text",
    "#DDE6EE": "text",
    "#F2F5F8": "text",
    "#F7FAFC": "text",
    "#F8FBFF": "text",
    "#F4F7FA": "text",
    "#D6DAE2": "text",
    "#E5E7EB": "text",
    "#C9D1D9": "text",
    "#C8C8C8": "text",
    "#B8C7D6": "muted",
    "#AAB4C0": "muted",
    "#9AA4B2": "muted",
    "#98A2AD": "muted",
    "#9DB1C7": "muted",
    "#8B949E": "muted",
    "#808080": "muted",
    "#6A6A6A": "muted",
    "#6B7280": "muted",
    "#555A65": "border",
    "#4B5560": "muted",
    "#6B7785": "meta",
    "#9CDCFE": "meta",
    "#8FD7FF": "meta",
    "#56D4FF": "meta",
    "#61AFFE": "blue",
    "#4990E2": "blue",
    "#569CD6": "blue",
    "#4EC9B0": "accent",
    "#48D6C8": "accent",
    "#50E3C2": "accent",
    "#31E6C3": "accent",
    "#20EFA3": "accent",
    "#2FBF7A": "accent",
    "#65D8C4": "accent",
    "#F44747": "red",
    "#F93E3E": "red",
    "#CE9178": "orange",
    "#FCA130": "orange",
    "#C7A477": "orange",
    "#C586C0": "purple",
    "#FF80BF": "purple",
    "#DCDCAA": "yellow",
    "#F0E442": "yellow",
    "#B89568": "orange",
    "#B5CEA8": "accent",
    "#264F78": "selection",
    "#263A4F": "selection",
    "#1B2A32": "selection",
    "#172A31": "selection",
    "#2A6F8F": "selection",
}

RGBA_COLOR_KEYS = {
    (78, 201, 176): "accent",
    (38, 40, 44): "panel",
    (32, 33, 36): "card",
    (35, 45, 52): "panel",
}

HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
RGBA_RE = re.compile(r"rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)")


def theme_dir(base_dir):
    return os.path.join(base_dir, "themes")


def ensure_theme_dir(base_dir):
    path = theme_dir(base_dir)
    os.makedirs(path, exist_ok=True)
    sample_path = os.path.join(path, "custom.sample.json")
    if not os.path.exists(sample_path):
        with open(sample_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "key": "mi-tema",
                    "name": "Mi tema",
                    "colors": DARK.colors,
                },
                handle,
                indent=2,
                ensure_ascii=False,
            )
    return path


def load_custom_themes(base_dir):
    path = ensure_theme_dir(base_dir)
    loaded = {}
    for name in os.listdir(path):
        if not name.lower().endswith(".json") or name.endswith(".sample.json"):
            continue
        full_path = os.path.join(path, name)
        try:
            with open(full_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            key = str(data.get("key") or os.path.splitext(name)[0]).strip()
            display_name = str(data.get("name") or key).strip()
            colors = dict(DARK.colors)
            colors.update(data.get("colors") or {})
            if key:
                loaded[key] = Theme(key, display_name, colors)
        except Exception:
            continue
    return loaded


def available_themes(base_dir):
    themes = dict(BUILTIN_THEMES)
    themes.update(load_custom_themes(base_dir))
    return themes


def get_theme(key, base_dir):
    return available_themes(base_dir).get(key) or BUILTIN_THEMES[DEFAULT_THEME_KEY]


def active_theme():
    return _ACTIVE_THEME


def set_active_theme(theme):
    global _ACTIVE_THEME
    _ACTIVE_THEME = theme or BUILTIN_THEMES[DEFAULT_THEME_KEY]


def resolve_color(value, theme=None):
    theme = theme or _ACTIVE_THEME
    if not isinstance(value, str):
        return value
    raw = value.strip()
    if theme.preserve_legacy_colors and raw.upper() in LEGACY_COLOR_KEYS:
        return raw
    key = LEGACY_COLOR_KEYS.get(raw.upper())
    if key:
        return theme.color(key, raw)
    return raw


def theme_qcolor(value, theme=None):
    return QColor(resolve_color(value, theme))


def _rgba_repl(match):
    rgb = tuple(int(match.group(i)) for i in range(1, 4))
    alpha = int(match.group(4))
    key = RGBA_COLOR_KEYS.get(rgb)
    if not key:
        return match.group(0)
    color = QColor(_ACTIVE_THEME.color(key))
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def translate_colors(text):
    if not isinstance(text, str) or not text:
        return text
    translated = HEX_RE.sub(lambda m: resolve_color(m.group(0)), text)
    return RGBA_RE.sub(_rgba_repl, translated)


def _apply_native_theme_safe(widget):
    if widget is None or not widget.isWindow():
        return
    try:
        from charmie.platform import apply_native_window_theme

        apply_native_window_theme(widget, _ACTIVE_THEME)
    except Exception:
        pass


def install_qt_style_translation():
    global _PATCHED_QT_STYLE, _ORIGINAL_SET_STYLE_SHEET, _ORIGINAL_LABEL_SET_TEXT, _ORIGINAL_TEXT_EDIT_SET_HTML
    global _ORIGINAL_WIDGET_SHOW, _ORIGINAL_DIALOG_EXEC, _ORIGINAL_DIALOG_OPEN
    global _ORIGINAL_MESSAGEBOX_INFORMATION, _ORIGINAL_MESSAGEBOX_WARNING, _ORIGINAL_MESSAGEBOX_CRITICAL
    if _PATCHED_QT_STYLE:
        return
    _PATCHED_QT_STYLE = True

    _ORIGINAL_SET_STYLE_SHEET = QWidget.setStyleSheet
    _ORIGINAL_LABEL_SET_TEXT = QLabel.setText
    _ORIGINAL_TEXT_EDIT_SET_HTML = QTextEdit.setHtml
    _ORIGINAL_WIDGET_SHOW = QWidget.show
    _ORIGINAL_DIALOG_EXEC = QDialog.exec
    _ORIGINAL_DIALOG_OPEN = QDialog.open
    _ORIGINAL_MESSAGEBOX_INFORMATION = QMessageBox.information
    _ORIGINAL_MESSAGEBOX_WARNING = QMessageBox.warning
    _ORIGINAL_MESSAGEBOX_CRITICAL = QMessageBox.critical

    def themed_set_style_sheet(self, style_sheet):
        self.setProperty("_charmie_raw_stylesheet", style_sheet)
        return _ORIGINAL_SET_STYLE_SHEET(self, translate_colors(style_sheet))

    def themed_label_set_text(self, text):
        self.setProperty("_charmie_raw_text", text)
        return _ORIGINAL_LABEL_SET_TEXT(self, translate_colors(text))

    def themed_text_edit_set_html(self, html):
        self.setProperty("_charmie_raw_html", html)
        return _ORIGINAL_TEXT_EDIT_SET_HTML(self, translate_colors(html))

    def themed_widget_show(self):
        result = _ORIGINAL_WIDGET_SHOW(self)
        _apply_native_theme_safe(self)
        return result

    def themed_dialog_exec(self):
        self.ensurePolished()
        _apply_native_theme_safe(self)
        QTimer.singleShot(0, lambda: _apply_native_theme_safe(self))
        return _ORIGINAL_DIALOG_EXEC(self)

    def themed_dialog_open(self):
        self.ensurePolished()
        result = _ORIGINAL_DIALOG_OPEN(self)
        _apply_native_theme_safe(self)
        QTimer.singleShot(0, lambda: _apply_native_theme_safe(self))
        return result

    def themed_message_box(icon, parent, title, text, buttons=QMessageBox.StandardButton.Ok,
                           default_button=QMessageBox.StandardButton.NoButton):
        box = QMessageBox(parent)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(buttons)
        if default_button != QMessageBox.StandardButton.NoButton:
            box.setDefaultButton(default_button)
        return box.exec()

    QWidget.setStyleSheet = themed_set_style_sheet
    QLabel.setText = themed_label_set_text
    QTextEdit.setHtml = themed_text_edit_set_html
    QWidget.show = themed_widget_show
    QDialog.exec = themed_dialog_exec
    QDialog.open = themed_dialog_open
    QMessageBox.information = staticmethod(
        lambda parent, title, text, buttons=QMessageBox.StandardButton.Ok,
        defaultButton=QMessageBox.StandardButton.NoButton:
        themed_message_box(QMessageBox.Icon.Information, parent, title, text, buttons, defaultButton)
    )
    QMessageBox.warning = staticmethod(
        lambda parent, title, text, buttons=QMessageBox.StandardButton.Ok,
        defaultButton=QMessageBox.StandardButton.NoButton:
        themed_message_box(QMessageBox.Icon.Warning, parent, title, text, buttons, defaultButton)
    )
    QMessageBox.critical = staticmethod(
        lambda parent, title, text, buttons=QMessageBox.StandardButton.Ok,
        defaultButton=QMessageBox.StandardButton.NoButton:
        themed_message_box(QMessageBox.Icon.Critical, parent, title, text, buttons, defaultButton)
    )


def refresh_translated_widgets(root=None):
    widgets = []
    if root is not None:
        widgets = [root] + root.findChildren(QWidget)
    else:
        app = QApplication.instance()
        widgets = app.allWidgets() if app is not None else []

    for widget in widgets:
        raw_style = widget.property("_charmie_raw_stylesheet")
        if isinstance(raw_style, str) and _ORIGINAL_SET_STYLE_SHEET is not None:
            _ORIGINAL_SET_STYLE_SHEET(widget, translate_colors(raw_style))
        if isinstance(widget, QLabel):
            raw_text = widget.property("_charmie_raw_text")
            if isinstance(raw_text, str) and _ORIGINAL_LABEL_SET_TEXT is not None:
                _ORIGINAL_LABEL_SET_TEXT(widget, translate_colors(raw_text))
        if isinstance(widget, QTextEdit):
            raw_html = widget.property("_charmie_raw_html")
            if isinstance(raw_html, str) and _ORIGINAL_TEXT_EDIT_SET_HTML is not None:
                _ORIGINAL_TEXT_EDIT_SET_HTML(widget, translate_colors(raw_html))


def app_palette(theme):
    c = theme.color
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(c("window")))
    palette.setColor(QPalette.WindowText, QColor(c("text")))
    palette.setColor(QPalette.Base, QColor(c("window")))
    palette.setColor(QPalette.AlternateBase, QColor(c("panel")))
    palette.setColor(QPalette.Text, QColor(c("text")))
    palette.setColor(QPalette.Button, QColor(c("panel")))
    palette.setColor(QPalette.ButtonText, QColor(c("text")))
    palette.setColor(QPalette.Highlight, QColor(c("selection")))
    palette.setColor(QPalette.HighlightedText, QColor(c("text")))
    return palette


def global_qss(theme):
    c = theme.color
    return f"""
    QMainWindow, QWidget {{ background: {c("window")}; color: {c("text")}; font-family: Segoe UI; }}
    QLabel {{ background: transparent; }}
    QWidget#BrandBox, QWidget#BrandBox QLabel, QWidget#MetaRowContainer {{
        background: transparent;
        border: 0;
    }}
    QListView {{ background: {c("window")}; color: {c("text")}; border: 0; outline: 0; padding: 0; }}
    QListView::item {{ border: 0; padding: 0; margin: 0; color: {c("text")}; }}
    QListView::item:hover {{ background: {c("panel")}; color: {c("text")}; }}
    QListView::item:selected {{ background: {c("selection")}; color: {c("text")}; }}
    QListView#LogConsole {{ background: {c("console")}; }}
    QLineEdit {{
        background: {c("input")}; border: 1px solid {c("border")}; border-radius: 2px;
        padding: 4px 7px; color: {c("text")}; selection-background-color: {c("selection")};
        font-family: Consolas; font-size: 10pt;
    }}
    QLineEdit:focus {{ border-color: {c("accent")}; }}
    QPushButton {{
        background: transparent; border: 0; padding: 3px 7px;
        color: {c("muted")}; font-family: Segoe UI; font-size: 9pt;
    }}
    QPushButton:hover {{ color: {c("accent")}; }}
    QPushButton#PanelButton {{
        background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 0 6px;
        color: {c("muted")}; font-family: Segoe UI; font-size: 9pt; font-weight: 600;
    }}
    QPushButton#PanelButton:hover {{ background: {c("window")}; color: {c("text")}; }}
    QPushButton#PanelButton:checked {{ background: {c("selection")}; color: {c("accent")}; }}
    QLabel#PanelTitle {{
        color: {c("text")}; font-family: Segoe UI; font-size: 10.5pt; font-weight: 600;
    }}
    QLabel#PanelCount {{
        color: {c("muted")}; background: {c("window")}; border-radius: 8px; padding: 1px 8px;
        font-family: Segoe UI; font-size: 8.5pt; font-weight: 600;
    }}
    QPushButton:pressed {{ color: {c("text")}; }}
    QFrame#WindowTitleBar {{
        background: {c("window")};
        border-bottom: 1px solid {c("border")};
    }}
    QPushButton#WindowIconButton {{
        background: transparent;
        border: 0;
        border-radius: 6px;
        padding: 0;
    }}
    QPushButton#WindowIconButton:hover {{
        background: {c("panel")};
    }}
    QMenuBar {{
        background: transparent;
        color: {c("text")};
        border: 0;
        font-family: Segoe UI;
        font-size: 9pt;
    }}
    QMenuBar::item {{
        background: transparent;
        color: {c("text")};
        padding: 5px 10px;
        border-radius: 6px;
    }}
    QMenuBar::item:selected {{
        background: {c("panel")};
        color: {c("text")};
    }}
    QFrame#ActivityBar {{
        background: {c("panel")};
        border-right: 1px solid {c("border")};
    }}
    QPushButton#ActivityButton {{
        background: transparent;
        border: 0;
        border-left: 3px solid transparent;
        border-radius: 0;
        padding: 0;
        color: {c("muted")};
    }}
    QPushButton#ActivityButton:hover {{
        background: {c("selection")};
        border-left-color: {c("muted")};
    }}
    QPushButton#ActivityButton:checked {{
        background: {c("selection")};
        border-left-color: {c("accent")};
        color: {c("text")};
    }}
    QPushButton#ActivityLogo {{
        background: transparent;
        border: 0;
        border-radius: 0;
        padding: 0;
    }}
    QPushButton#ActivityLogo:hover {{
        background: {c("selection")};
    }}
    QFrame#MainHeader {{
        background: {c("panel")};
        border-bottom: 1px solid {c("border")};
    }}
    QFrame#MainToolbar {{
        background: {c("panel")};
        border-top: 1px solid {c("border")};
        border-bottom: 1px solid {c("border")};
    }}
    QWidget#CallsPanel, QWidget#ScreenPanel {{
        background: {c("panel")};
    }}
    QFrame#ScreenHost {{
        background: {c("input")};
        border: 1px solid {c("border")};
    }}
    QFrame#FooterBar {{
        background: {c("panel")};
        border-top: 1px solid {c("border")};
    }}
    QLabel#AppBrandSubtitle {{
        color: {c("muted")};
    }}
    QFrame#StartOverlay {{
        background: {c("window")};
    }}
    QFrame#StartHeroCard, QFrame#StartCard {{
        background: {c("panel")};
        border: 1px solid {c("border")};
        border-radius: 8px;
    }}
    QFrame#StartHeroCard:hover, QFrame#StartCard:hover {{
        border-color: {c("accent")};
        background: {c("card")};
    }}
    QLabel#StartSectionTitle, QLabel#StartCardTitle {{
        color: {c("text")};
        font-family: Segoe UI;
        font-size: 15pt;
        font-weight: 750;
    }}
    QLabel#StartCardDesc {{
        color: {c("muted")};
        font-family: Segoe UI;
        font-size: 10pt;
    }}
    QLabel#StartBadge {{
        color: {c("accent")};
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 10px;
        padding: 3px 10px;
        font-family: Segoe UI;
        font-size: 8.5pt;
        font-weight: 700;
    }}
    QLabel#StartWarning {{
        color: {c("orange")};
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 6px;
        padding: 7px 9px;
        font-family: Segoe UI;
        font-size: 9pt;
        font-weight: 650;
    }}
    QFrame#StartProfileRow {{
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 8px;
    }}
    QFrame#StartProfileRow:hover {{
        border-color: {c("accent")};
    }}
    QLabel#StartProfileIcon {{
        color: {c("accent")};
        background: {c("panel")};
        border-radius: 6px;
        font-size: 13pt;
    }}
    QLabel#StartProfileName {{
        color: {c("text")};
        font-family: Segoe UI;
        font-size: 10.5pt;
        font-weight: 700;
    }}
    QLabel#StartProfileSub {{
        color: {c("muted")};
        font-family: Segoe UI;
        font-size: 8.5pt;
    }}
    QLabel#StartSubTitle {{
        color: {c("text")};
        font-family: Segoe UI;
        font-size: 11pt;
        font-weight: 700;
    }}
    QFrame#StartSeparator {{
        background: {c("border")};
        border: 0;
        max-height: 1px;
    }}
    QPushButton#StartKebab {{
        background: transparent;
        color: {c("muted")};
        border: 0;
        padding: 0;
        font-size: 13pt;
        font-weight: 800;
    }}
    QPushButton#StartKebab:hover {{
        color: {c("accent")};
    }}
    QPushButton#StartHeaderAction {{
        background: {c("card")};
        color: {c("text")};
        border: 1px solid {c("accent")};
        border-radius: 6px;
        padding: 8px 16px;
        font-family: Segoe UI;
        font-size: 9.5pt;
        font-weight: 700;
    }}
    QPushButton#StartHeaderAction:hover {{
        background: {c("accent")};
        color: {c("window")};
    }}
    QLabel#StartStatus {{
        color: {c("muted")};
        font-family: Segoe UI;
        font-size: 9pt;
        padding: 0 8px;
    }}
    QPushButton#StartPrimaryAction {{
        background: {c("accent")};
        color: {c("window")};
        border: 1px solid {c("accent")};
        border-radius: 6px;
        padding: 8px 14px;
        font-family: Segoe UI;
        font-size: 9.5pt;
        font-weight: 750;
    }}
    QPushButton#StartPrimaryAction:hover {{
        background: {c("meta")};
        border-color: {c("meta")};
        color: {c("window")};
    }}
    QPushButton#StartSecondaryAction, QPushButton#StartTopAction, QPushButton#StartInfoAction {{
        background: {c("card")};
        color: {c("text")};
        border: 1px solid {c("border")};
        border-radius: 6px;
        padding: 8px 13px;
        font-family: Segoe UI;
        font-size: 9.5pt;
        font-weight: 650;
    }}
    QPushButton#StartInfoAction {{
        border-radius: 17px;
        padding: 0;
        font-family: Segoe UI;
        font-weight: 850;
        font-size: 12pt;
    }}
    QPushButton#StartSecondaryAction:hover, QPushButton#StartTopAction:hover, QPushButton#StartInfoAction:hover {{
        border-color: {c("accent")};
        color: {c("accent")};
    }}
    QFrame#DeviceInfoHero {{
        background: {c("panel")};
        border: 1px solid {c("border")};
        border-radius: 8px;
    }}
    QFrame#DeviceInfoPhotoPanel {{
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 8px;
    }}
    QLabel#DeviceInfoEyebrow {{
        color: {c("accent")};
        font-family: Segoe UI;
        font-size: 8.5pt;
        font-weight: 850;
        letter-spacing: 0;
    }}
    QLabel#DeviceInfoTitle {{
        color: {c("text")};
        font-family: Segoe UI;
        font-size: 20pt;
        font-weight: 800;
    }}
    QLabel#DeviceInfoSubtitle, QLabel#DeviceInfoDescription, QLabel#DeviceInfoHint {{
        color: {c("muted")};
        font-family: Segoe UI;
        font-size: 9.5pt;
    }}
    QFrame#DeviceInfoDescriptionPanel {{
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 7px;
    }}
    QLabel#DeviceInfoDescriptionLabel {{
        color: {c("accent")};
        font-family: Segoe UI;
        font-size: 8pt;
        font-weight: 850;
        text-transform: uppercase;
    }}
    QLabel#DeviceInfoChip {{
        color: {c("text")};
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 11px;
        padding: 4px 10px;
        font-family: Segoe UI;
        font-size: 8.5pt;
        font-weight: 650;
    }}
    QLabel#DeviceInfoMissingImage {{
        color: {c("muted")};
        font-family: Segoe UI;
        font-size: 10pt;
    }}
    QTableWidget#DeviceInfoTable {{
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 6px;
        gridline-color: {c("border")};
        font-family: Segoe UI;
        font-size: 9pt;
    }}
    QTabWidget#DeviceInfoTabs::pane {{
        background: transparent;
        border: 0;
        margin: 0;
    }}
    QTabWidget#DeviceInfoTabs QTabBar {{
        background: transparent;
        border: 0;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab {{
        background: transparent;
        color: {c("muted")};
        padding: 9px 14px;
        border: 0;
        border-bottom: 2px solid transparent;
        font-family: Segoe UI;
        font-size: 9pt;
        font-weight: 650;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab:hover {{
        color: {c("text")};
        background: transparent;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab:selected {{
        color: {c("accent")};
        background: transparent;
        border-bottom: 2px solid {c("accent")};
    }}
    QScrollArea#DeviceInfoScroll {{
        background: transparent;
        border: 0;
    }}
    QScrollArea#DeviceInfoScroll QWidget {{
        background: transparent;
    }}
    QFrame#DeviceInfoValueCard {{
        background: {c("card")};
        border: 1px solid {c("border")};
        border-radius: 8px;
    }}
    QFrame#DeviceInfoValueCard:hover {{
        border-color: {c("accent")};
        background: {c("panel")};
    }}
    QLabel#DeviceInfoValueIcon {{
        color: {c("accent")};
        background: transparent;
        border: 0;
        font-family: Segoe UI;
        font-size: 8.5pt;
        font-weight: 850;
        qproperty-alignment: AlignCenter;
    }}
    QLabel#DeviceInfoValueKey {{
        color: {c("meta")};
        font-family: Segoe UI;
        font-size: 8pt;
        font-weight: 850;
    }}
    QLabel#DeviceInfoValueText {{
        color: {c("text")};
        font-family: Segoe UI;
        font-size: 9.5pt;
        font-weight: 600;
    }}
    QLabel#DeviceCopyToast {{
        color: {c("text")};
        background: {c("panel")};
        border: 1px solid {c("border")};
        border-radius: 18px;
        padding: 8px 14px;
        font-family: Segoe UI;
        font-size: 9.5pt;
        font-weight: 750;
    }}
    QListWidget {{
        background: {c("card")};
        alternate-background-color: {c("card")};
        color: {c("text")};
        border: 1px solid {c("border")};
        border-radius: 8px;
        padding: 4px;
        outline: 0;
        font-family: Segoe UI;
        font-size: 9pt;
    }}
    QListWidget::item {{
        padding: 7px 8px;
        border-radius: 6px;
    }}
    QListWidget::item:hover {{
        background: {c("window")};
    }}
    QListWidget::item:selected {{
        background: {c("selection")};
        color: {c("text")};
    }}
    QComboBox {{
        background: {c("input")}; color: {c("text")}; border: 1px solid {c("border")};
        border-radius: 5px; padding: 4px 24px 4px 8px; font-family: Segoe UI; font-size: 9pt;
    }}
    QComboBox:hover {{ background: {c("card")}; border-color: {c("accent")}; color: {c("text")}; }}
    QComboBox:focus {{ border-color: {c("accent")}; }}
    QComboBox::drop-down {{ border: 0; width: 20px; }}
    QComboBox QAbstractItemView {{
        background: {c("card")};
        color: {c("text")};
        selection-background-color: {c("selection")};
        selection-color: {c("text")};
        border: 1px solid {c("border")};
        outline: 0;
        padding: 4px;
    }}
    QPlainTextEdit, QTextEdit, QTableWidget, QTabWidget::pane {{
        background: {c("window")}; color: {c("text")}; border: 1px solid {c("border")};
        selection-background-color: {c("selection")};
    }}
    QTabBar::tab {{
        background: {c("panel")}; color: {c("muted")};
        padding: 6px 12px; border: none; font-family: Segoe UI; font-size: 9pt; font-weight: 600;
    }}
    QTabBar::tab:selected {{ color: {c("accent")}; border-bottom: 2px solid {c("accent")}; }}
    QTabWidget#DeviceInfoTabs::pane {{
        background: transparent;
        border: 0;
        margin: 0;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab {{
        background: transparent;
        color: {c("muted")};
        padding: 9px 14px;
        border: 0;
        border-bottom: 2px solid transparent;
        font-family: Segoe UI;
        font-size: 9pt;
        font-weight: 650;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab:hover {{
        color: {c("text")};
        background: transparent;
    }}
    QTabWidget#DeviceInfoTabs QTabBar::tab:selected {{
        color: {c("accent")};
        background: transparent;
        border-bottom: 2px solid {c("accent")};
    }}
    QTabWidget#DeviceInfoTabs QTabBar {{
        background: transparent;
        border: 0;
    }}
    QSplitter::handle {{ background: {c("panel")}; width: 1px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; border: 0; }}
    QScrollBar::handle:vertical {{ background: {c("border")}; min-height: 28px; border-radius: 3px; }}
    QScrollBar::handle:vertical:hover {{ background: {c("muted")}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; border: 0; }}
    QScrollBar::handle:horizontal {{ background: {c("border")}; min-width: 28px; border-radius: 3px; }}
    QScrollBar::handle:horizontal:hover {{ background: {c("muted")}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QMenu {{
        background: {c("card")}; color: {c("text")}; border: 1px solid {c("border")};
        border-radius: 8px; padding: 6px; font-family: Segoe UI; font-size: 9pt;
    }}
    QMenu::separator {{ height: 1px; background: {c("border")}; margin: 6px 4px; }}
    QMenu::item {{ padding: 5px 92px 5px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {c("selection")}; color: {c("text")}; }}
    QMenu::item:checked {{ background: {c("selection")}; color: {c("text")}; }}
    QMenu::item:disabled {{ color: {c("muted")}; }}
    QCheckBox {{ color: {c("muted")}; font-family: Consolas; font-size: 8pt; spacing: 5px; }}
    QCheckBox:hover {{ color: {c("text")}; }}
    QCheckBox::indicator {{ width: 12px; height: 12px; border: 1px solid {c("border")}; background: {c("panel")}; }}
    QCheckBox::indicator:checked {{ background: {c("accent")}; border-color: {c("accent")}; }}
    QHeaderView::section {{ background: {c("panel")}; color: {c("muted")}; border: none; padding: 4px; }}
    QTableWidget {{ gridline-color: {c("border")}; }}
    QDialog {{ background: {c("window")}; }}
    QToolTip {{ background: {c("panel")}; color: {c("text")}; border: 1px solid {c("border")}; }}
    """


def apply_theme(app, widget, theme):
    install_qt_style_translation()
    set_active_theme(theme)
    app.setPalette(app_palette(theme))
    app.setStyleSheet(global_qss(theme))
    if widget is not None:
        widget.setStyleSheet(global_qss(theme))
    refresh_translated_widgets(widget)
    try:
        from charmie.platform import apply_native_window_theme

        targets = app.topLevelWidgets() if app is not None else []
        if widget is not None and widget not in targets:
            targets = list(targets) + [widget]
        for target in targets:
            apply_native_window_theme(target, theme)
    except Exception:
        pass

# -*- coding: utf-8 -*-
"""CodeSnap — convierte texto/código seleccionado en una imagen bonita.

Genera una tarjeta estilo "ventana" (al estilo de Carbon / Polacode) con:
fondo degradado, sombra suave, barra de título con botones de semáforo,
números de línea opcionales y resaltado de sintaxis mediante Pygments.

El resaltado es opcional: si Pygments no está instalado se dibuja el código
en monospace sin colores, con un tema oscuro por defecto.
"""

import html as _html
import math

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPalette,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


# ── Presets ──────────────────────────────────────────────────────────────────
# Degradados de fondo (color superior-izq, color inferior-der). None = sólido.
BACKGROUNDS = [
    ("Púrpura", ("#667EEA", "#764BA2")),
    ("Océano", ("#2193B0", "#6DD5ED")),
    ("Atardecer", ("#FF9A9E", "#FAD0C4")),
    ("Menta", ("#43E97B", "#38F9D7")),
    ("Coral", ("#FF6E7F", "#BFE9FF")),
    ("Melocotón", ("#FFB347", "#FFCC80")),
    ("Grafito", ("#434343", "#1A1A1A")),
    ("Sólido oscuro", ("#1E1E2E", "#1E1E2E")),
    ("Transparente", None),
]

# Etiqueta visible -> nombre de estilo Pygments.
THEMES = [
    ("Monokai", "monokai"),
    ("Dracula", "dracula"),
    ("One Dark", "one-dark"),
    ("GitHub Dark", "github-dark"),
    ("Nord", "nord"),
    ("Claro (friendly)", "friendly"),
    ("Claro (VS)", "vs"),
]

# Etiqueta visible -> nombre de lexer Pygments ("" = autodetección).
LANGUAGES = [
    ("Auto", ""),
    ("JSON", "json"),
    ("Python", "python"),
    ("Java", "java"),
    ("JavaScript", "javascript"),
    ("SQL", "sql"),
    ("XML / HTML", "xml"),
    ("Bash / Shell", "bash"),
    ("Texto plano", "text"),
]

_FALLBACK_BG = "#1E1E2E"
_FALLBACK_FG = "#D4D4D4"
_TRAFFIC = ("#FF5F56", "#FFBD2E", "#27C93F")


def _resolve_font():
    """Devuelve la mejor fuente monospace disponible."""
    font = QFont()
    font.setStyleHint(QFont.Monospace)
    font.setFamilies(["Cascadia Code", "Cascadia Mono", "Consolas", "Courier New", "monospace"])
    font.setPointSize(11)
    return font


def maybe_prettify(code, language):
    """Reformatea JSON (o XML) en varias líneas si el contenido lo permite.

    Resuelve el caso típico de un log/respuesta que llega todo en una línea.
    Devuelve ``(texto, lenguaje_detectado)``; si no se puede formatear devuelve
    el texto original y ``""`` como lenguaje.
    """
    stripped = code.strip()
    if not stripped:
        return code, ""

    looks_json = stripped[0] in "{[" or language == "json"
    if language in ("", "json") and looks_json:
        try:
            import json
            return json.dumps(json.loads(code), indent=2, ensure_ascii=False), "json"
        except Exception:
            pass

    looks_xml = stripped.startswith("<")
    if language in ("xml", "") and looks_xml:
        try:
            import xml.dom.minidom as minidom
            pretty = minidom.parseString(code).toprettyxml(indent="  ")
            # minidom deja líneas en blanco; las quitamos.
            return "\n".join(line for line in pretty.splitlines() if line.strip()), "xml"
        except Exception:
            pass

    return code, ""


def _highlight_html(code, language, style_name, wrap=False):
    """Resalta *code* y devuelve (html_pre, bg_color, fg_color).

    Si Pygments no está disponible devuelve un <pre> en texto plano con el
    tema oscuro por defecto.
    """
    white_space = "pre-wrap" if wrap else "pre"
    escaped = _html.escape(code)
    try:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import TextLexer, get_lexer_by_name, guess_lexer
        from pygments.styles import get_style_by_name
        from pygments.token import Token
    except ImportError:
        pre = f"<pre style='margin:0; white-space:{white_space};'>{escaped}</pre>"
        return pre, _FALLBACK_BG, _FALLBACK_FG

    try:
        style = get_style_by_name(style_name)
    except Exception:
        style = get_style_by_name("monokai")
    bg = style.background_color or _FALLBACK_BG
    text_style = style.style_for_token(Token.Text)
    fg = "#" + text_style["color"] if text_style.get("color") else _FALLBACK_FG

    if language:
        try:
            lexer = get_lexer_by_name(language)
        except Exception:
            lexer = TextLexer()
    else:
        try:
            lexer = guess_lexer(code)
        except Exception:
            lexer = TextLexer()

    formatter = HtmlFormatter(style=style_name, noclasses=True, nowrap=True)
    try:
        inner = highlight(code, lexer, formatter)
    except Exception:
        inner = escaped
    pre = f"<pre style='margin:0; white-space:{white_space};'>{inner}</pre>"
    return pre, bg, fg


def render_code_card(
    code,
    language="",
    style_name="monokai",
    background=("#667EEA", "#764BA2"),
    line_numbers=True,
    title="",
    pretty=True,
    wrap=True,
    wrap_columns=92,
    scale=2,
):
    """Renderiza *code* como una tarjeta bonita y devuelve un QImage."""
    if not code:
        code = ""
    if pretty:
        code, detected = maybe_prettify(code, language)
        if not language and detected:
            language = detected

    font = _resolve_font()
    fm = QFontMetricsF(font)
    ascent = fm.ascent()

    pre_html, bg_color, fg_color = _highlight_html(code, language, style_name, wrap=wrap)

    # Documento de código.
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    doc.setHtml(pre_html)
    if wrap:
        wrap_px = fm.horizontalAdvance("0") * wrap_columns
        doc.setTextWidth(wrap_px)
        doc_w = math.ceil(min(doc.idealWidth(), wrap_px))
        doc_h = math.ceil(doc.size().height())
    else:
        doc.setTextWidth(-1)
        doc_w = math.ceil(doc.idealWidth())
        doc_h = math.ceil(doc.size().height())

    nlines = doc.blockCount()

    # Métricas de disposición.
    gutter_w = int(fm.horizontalAdvance(str(nlines)) + 18) if line_numbers else 0
    pad_x = 26
    pad_code_top = 16
    pad_bottom = 26
    titlebar_h = 44
    margin = 56  # zona del fondo alrededor de la tarjeta
    radius = 12

    card_w = pad_x + gutter_w + doc_w + pad_x
    card_w = max(card_w, 380)
    card_h = titlebar_h + pad_code_top + doc_h + pad_bottom

    out_w = card_w + margin * 2
    out_h = card_h + margin * 2

    image = QImage(int(out_w * scale), int(out_h * scale), QImage.Format_ARGB32)
    image.fill(Qt.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)
    painter.scale(scale, scale)

    # Fondo (degradado / sólido / transparente).
    if background is not None:
        c1, c2 = background
        grad = QLinearGradient(0, 0, out_w, out_h)
        grad.setColorAt(0.0, QColor(c1))
        grad.setColorAt(1.0, QColor(c2))
        painter.fillRect(QRectF(0, 0, out_w, out_h), grad)

    card_x = margin
    card_y = margin
    card_rect = QRectF(card_x, card_y, card_w, card_h)

    # Sombra suave (varias capas translúcidas).
    painter.setPen(Qt.NoPen)
    for i in range(18, 0, -1):
        spread = i * 1.5
        alpha = int(46 * (1 - i / 18.0) ** 2) + 2
        painter.setBrush(QColor(0, 0, 0, alpha))
        shadow_rect = QRectF(
            card_x - spread,
            card_y - spread + 16,
            card_w + spread * 2,
            card_h + spread * 2,
        )
        painter.drawRoundedRect(shadow_rect, radius + spread, radius + spread)

    # Cuerpo de la tarjeta.
    painter.setBrush(QColor(bg_color))
    painter.drawRoundedRect(card_rect, radius, radius)

    # Botones de semáforo.
    dot_y = card_y + titlebar_h / 2
    dot_r = 6.0
    for idx, color in enumerate(_TRAFFIC):
        cx = card_x + 22 + idx * 20
        painter.setBrush(QColor(color))
        painter.drawEllipse(QRectF(cx - dot_r, dot_y - dot_r, dot_r * 2, dot_r * 2))

    # Título centrado (opcional).
    if title:
        painter.setPen(QColor(fg_color))
        title_font = QFont(font)
        title_font.setPointSize(9)
        painter.setFont(title_font)
        painter.setOpacity(0.65)
        painter.drawText(
            QRectF(card_x + 90, card_y, card_w - 180, titlebar_h),
            Qt.AlignCenter,
            title,
        )
        painter.setOpacity(1.0)

    # Números de línea.
    code_x = card_x + pad_x + gutter_w
    code_y = card_y + titlebar_h + pad_code_top
    if line_numbers:
        painter.setFont(font)
        painter.setPen(QColor(fg_color))
        painter.setOpacity(0.4)
        layout = doc.documentLayout()
        block = doc.begin()
        index = 0
        while block.isValid():
            top = layout.blockBoundingRect(block).top()
            num = str(index + 1)
            tx = code_x - 12 - fm.horizontalAdvance(num)
            ty = code_y + top + ascent
            painter.drawText(int(tx), int(ty), num)
            block = block.next()
            index += 1
        painter.setOpacity(1.0)

    # Código resaltado.
    painter.save()
    painter.translate(code_x, code_y)
    ctx = QAbstractTextDocumentLayout.PaintContext()
    pal = QPalette()
    pal.setColor(QPalette.Text, QColor(fg_color))
    ctx.palette = pal
    doc.documentLayout().draw(painter, ctx)
    painter.restore()

    painter.end()
    return image


# ── Vista previa ──────────────────────────────────────────────────────────────
class _SnapPreview(QWidget):
    """Lienzo con tablero de ajedrez (para ver transparencias) y la imagen centrada."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = None
        self.setMinimumSize(420, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image(self, image):
        self._image = image
        self.update()

    def image(self):
        return self._image

    def paintEvent(self, event):
        painter = QPainter(self)
        # Tablero de ajedrez tenue.
        tile = 12
        light = QColor("#2A2E35")
        dark = QColor("#23272E")
        painter.fillRect(self.rect(), dark)
        for y in range(0, self.height(), tile):
            for x in range(0, self.width(), tile):
                if ((x // tile) + (y // tile)) % 2 == 0:
                    painter.fillRect(x, y, tile, tile, light)

        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#9AA4B2"))
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "Escribe o pega código para ver la vista previa")
            painter.end()
            return

        margin = 16
        avail_w = max(1, self.width() - 2 * margin)
        avail_h = max(1, self.height() - 2 * margin)
        scaled = self._image.scaled(
            avail_w, avail_h, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        painter.drawImage(x, y, scaled)
        painter.end()


# ── Diálogo ──────────────────────────────────────────────────────────────────
class CodeSnapDialog(QDialog):
    def __init__(self, parent=None, code=""):
        super().__init__(parent)
        self.setWindowTitle("CodeSnap — imagen bonita de código")
        self.resize(1040, 640)
        self.setMinimumSize(860, 540)
        self.setStyleSheet("""
            QDialog { background: #17191D; }
            QLabel { color: #DDE6EE; font-family: "Segoe UI"; font-size: 9pt; }
            QLabel#FieldLabel { color: #9AA4B2; font-size: 8pt; font-weight: 700; }
            QPlainTextEdit, QLineEdit {
                background: #1E2228; color: #F2F5F8; border: 1px solid #303640;
                border-radius: 6px; padding: 8px;
                font-family: "Cascadia Mono","Consolas",monospace; font-size: 10pt;
                selection-background-color: #264F78;
            }
            QLineEdit { font-family: "Segoe UI"; }
            QComboBox {
                background: #1E2228; color: #F2F5F8; border: 1px solid #303640;
                border-radius: 6px; padding: 5px 8px; min-height: 22px;
                font-family: "Segoe UI"; font-size: 9pt;
            }
            QComboBox QAbstractItemView {
                background: #1E2228; color: #F2F5F8;
                selection-background-color: #263A4F; border: 1px solid #303640;
            }
            QCheckBox { color: #DDE6EE; font-family: "Segoe UI"; font-size: 9pt; }
            QPushButton {
                background: #263A4F; color: #F2F5F8; border: 0; border-radius: 6px;
                padding: 8px 16px; font-family: "Segoe UI"; font-size: 9pt;
                font-weight: 600;
            }
            QPushButton:hover { background: #2E4861; }
            QPushButton:disabled { background: #23272E; color: #6B7480; }
            QFrame#Card { background: #1E2228; border: 1px solid #303640; border-radius: 8px; }
        """)

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # ── Panel izquierdo ──
        left = QVBoxLayout()
        left.setSpacing(10)

        code_label = QLabel("CÓDIGO")
        code_label.setObjectName("FieldLabel")
        self.code_edit = QPlainTextEdit()
        self.code_edit.setPlaceholderText("Pega aquí el código o texto…")
        self.code_edit.setPlainText(code or "")
        left.addWidget(code_label)
        left.addWidget(self.code_edit, 1)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        lang_box = QVBoxLayout()
        lang_label = QLabel("LENGUAJE")
        lang_label.setObjectName("FieldLabel")
        self.lang_combo = QComboBox()
        for label, value in LANGUAGES:
            self.lang_combo.addItem(label, value)
        lang_box.addWidget(lang_label)
        lang_box.addWidget(self.lang_combo)
        theme_box = QVBoxLayout()
        theme_label = QLabel("TEMA")
        theme_label.setObjectName("FieldLabel")
        self.theme_combo = QComboBox()
        for label, value in THEMES:
            self.theme_combo.addItem(label, value)
        theme_box.addWidget(theme_label)
        theme_box.addWidget(self.theme_combo)
        row1.addLayout(lang_box)
        row1.addLayout(theme_box)
        left.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        bg_box = QVBoxLayout()
        bg_label = QLabel("FONDO")
        bg_label.setObjectName("FieldLabel")
        self.bg_combo = QComboBox()
        for label, value in BACKGROUNDS:
            self.bg_combo.addItem(label, value)
        bg_box.addWidget(bg_label)
        bg_box.addWidget(self.bg_combo)
        title_box = QVBoxLayout()
        title_label = QLabel("TÍTULO (OPCIONAL)")
        title_label.setObjectName("FieldLabel")
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("p. ej. respuesta.json")
        title_box.addWidget(title_label)
        title_box.addWidget(self.title_edit)
        row2.addLayout(bg_box)
        row2.addLayout(title_box)
        left.addLayout(row2)

        checks = QHBoxLayout()
        checks.setSpacing(14)
        self.linenos_check = QCheckBox("Números de línea")
        self.linenos_check.setChecked(True)
        self.pretty_check = QCheckBox("Formatear (JSON/XML)")
        self.pretty_check.setChecked(True)
        self.wrap_check = QCheckBox("Ajustar líneas largas")
        self.wrap_check.setChecked(True)
        checks.addWidget(self.linenos_check)
        checks.addWidget(self.pretty_check)
        checks.addWidget(self.wrap_check)
        checks.addStretch(1)
        left.addLayout(checks)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.copy_btn = QPushButton("Copiar imagen")
        self.save_btn = QPushButton("Guardar PNG…")
        buttons.addWidget(self.copy_btn)
        buttons.addWidget(self.save_btn)
        buttons.addStretch(1)
        left.addLayout(buttons)

        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setFixedWidth(360)
        root.addWidget(left_widget)

        # ── Panel derecho (vista previa) ──
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(4, 4, 4, 4)
        self.preview = _SnapPreview()
        card_layout.addWidget(self.preview)
        root.addWidget(card, 1)

        # Debounce de regeneración.
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(180)
        self._debounce.timeout.connect(self._render)

        self.code_edit.textChanged.connect(self._schedule)
        self.title_edit.textChanged.connect(self._schedule)
        self.lang_combo.currentIndexChanged.connect(self._render)
        self.theme_combo.currentIndexChanged.connect(self._render)
        self.bg_combo.currentIndexChanged.connect(self._render)
        self.linenos_check.toggled.connect(self._render)
        self.pretty_check.toggled.connect(self._render)
        self.wrap_check.toggled.connect(self._render)
        self.copy_btn.clicked.connect(self._copy_image)
        self.save_btn.clicked.connect(self._save_image)

        self._render()

    # ── Lógica ──────────────────────────────────────────────────────────────
    def _schedule(self):
        self._debounce.start()

    def _render(self):
        code = self.code_edit.toPlainText()
        if not code.strip():
            self.preview.set_image(None)
            self.copy_btn.setEnabled(False)
            self.save_btn.setEnabled(False)
            return
        image = render_code_card(
            code,
            language=self.lang_combo.currentData(),
            style_name=self.theme_combo.currentData(),
            background=self.bg_combo.currentData(),
            line_numbers=self.linenos_check.isChecked(),
            title=self.title_edit.text().strip(),
            pretty=self.pretty_check.isChecked(),
            wrap=self.wrap_check.isChecked(),
        )
        self.preview.set_image(image)
        self.copy_btn.setEnabled(True)
        self.save_btn.setEnabled(True)

    def _copy_image(self):
        image = self.preview.image()
        if image is None or image.isNull():
            return
        QGuiApplication.clipboard().setImage(image)

    def _save_image(self):
        image = self.preview.image()
        if image is None or image.isNull():
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar imagen", "codigo.png", "Imagen PNG (*.png)"
        )
        if not path:
            return
        if not image.save(path, "PNG"):
            QMessageBox.warning(self, "Guardar imagen",
                                "No se pudo guardar la imagen en la ruta indicada.")

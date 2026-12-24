# -*- coding: utf-8 -*-
"""Generador de códigos QR y de barras (Code128) a partir de texto plano.

- El código de barras (Code128) se codifica en Python puro, sin dependencias
  externas, y se dibuja con QPainter.
- El código QR usa la librería ``qrcode`` (Python puro). Si no está instalada
  se muestra un mensaje indicando cómo instalarla.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from charmie.engine.barcodes import (
    FNC1_VALUE,
    GS,
    code128_checksum,
    code128_values,
    fnc1_checksum_values,
    readable_code,
)


# ── Code128 ────────────────────────────────────────────────────────────────────
# Patrones de anchos de cada valor (0..106). Cada patrón alterna barra/espacio
# empezando por barra. El último (valor 106) es el patrón de parada.
_CODE128_PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213",
    "122312", "132212", "221213", "221312", "231212", "112232", "122132",
    "122231", "113222", "123122", "123221", "223211", "221132", "221231",
    "213212", "223112", "312131", "311222", "321122", "321221", "312212",
    "322112", "322211", "212123", "212321", "232121", "111323", "131123",
    "131321", "112313", "132113", "132311", "211313", "231113", "231311",
    "112133", "112331", "132131", "113123", "113321", "133121", "313121",
    "211331", "231131", "213113", "213311", "213131", "311123", "311321",
    "331121", "312113", "312311", "332111", "314111", "221411", "431111",
    "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114",
    "413111", "241112", "134111", "111242", "121142", "121241", "114212",
    "124112", "124211", "411212", "421112", "421211", "212141", "214121",
    "412121", "111143", "111341", "131141", "114113", "114311", "411113",
    "411311", "113141", "114131", "311141", "411131", "211412", "211214",
    "211232", "2331112",
]

_CODE128_STOP = 106


def code128_encode(data, values=None):
    """Cadena de anchos de *data* en Code128; *values* fija una codificación concreta.

    Soporta ASCII imprimible (32..126). Lanza ``ValueError`` si hay otros caracteres.
    """
    values = list(values or code128_values(data))
    values += [code128_checksum(values), _CODE128_STOP]
    return "".join(_CODE128_PATTERNS[value] for value in values)


def render_barcode_image(text, module=2, bar_height=120, quiet_zone=10, values=None):
    """Dibuja un código de barras Code128 de *text* en un QImage."""
    widths = code128_encode(text, values)
    modules = sum(int(c) for c in widths) + 2 * quiet_zone

    width = modules * module
    height = bar_height
    image = QImage(width, height, QImage.Format_RGB32)
    image.fill(QColor("white"))

    painter = QPainter(image)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("black"))
    x = quiet_zone * module
    is_bar = True
    for ch in widths:
        run = int(ch) * module
        if is_bar:
            painter.drawRect(x, 0, run, height)
        x += run
        is_bar = not is_bar
    painter.end()
    return image


# ── QR ──────────────────────────────────────────────────────────────────────────
def render_qr_image(text, ec_level="M", module=10, border=4):
    """Dibuja un código QR de *text* en un QImage usando la librería ``qrcode``."""
    try:
        import qrcode
        from qrcode.constants import (
            ERROR_CORRECT_H,
            ERROR_CORRECT_L,
            ERROR_CORRECT_M,
            ERROR_CORRECT_Q,
        )
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise RuntimeError(
            "Falta la librería 'qrcode'. Instálala con:  pip install qrcode"
        ) from exc

    levels = {
        "L": ERROR_CORRECT_L,
        "M": ERROR_CORRECT_M,
        "Q": ERROR_CORRECT_Q,
        "H": ERROR_CORRECT_H,
    }
    qr = qrcode.QRCode(
        error_correction=levels.get(ec_level, ERROR_CORRECT_M),
        box_size=1,
        border=border,
    )
    qr.add_data(text)
    qr.make(fit=True)
    matrix = qr.get_matrix()

    size = len(matrix) * module
    image = QImage(size, size, QImage.Format_RGB32)
    image.fill(QColor("white"))

    painter = QPainter(image)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("black"))
    for row, cells in enumerate(matrix):
        for col, filled in enumerate(cells):
            if filled:
                painter.drawRect(col * module, row * module, module, module)
    painter.end()
    return image


# ── Vista previa ──────────────────────────────────────────────────────────────
class _CodePreview(QWidget):
    """Lienzo que muestra el QImage generado, escalado al tamaño disponible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = None
        self._placeholder = "Introduce texto para ver la vista previa"
        self.setMinimumSize(360, 320)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image(self, image):
        self._image = image
        self.update()

    def set_placeholder(self, text):
        self._image = None
        self._placeholder = text
        self.update()

    def image(self):
        return self._image

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1A1D22"))
        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#9AA4B2"))
            painter.drawText(self.rect(), Qt.AlignCenter, self._placeholder)
            painter.end()
            return

        margin = 18
        avail_w = max(1, self.width() - 2 * margin)
        avail_h = max(1, self.height() - 2 * margin)
        scaled = self._image.scaled(
            avail_w, avail_h, Qt.KeepAspectRatio, Qt.FastTransformation
        )
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        # Marco blanco para mejorar el contraste y el escaneo.
        painter.fillRect(x - 8, y - 8, scaled.width() + 16, scaled.height() + 16,
                         QColor("white"))
        painter.drawImage(x, y, scaled)
        painter.end()


# ── Diálogo ──────────────────────────────────────────────────────────────────
class BarcodeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Generador de QR / código de barras")
        self.resize(880, 560)
        self.setMinimumSize(720, 480)
        self.setStyleSheet("""
            QDialog { background: #17191D; }
            QLabel { color: #DDE6EE; font-family: "Segoe UI"; font-size: 9pt; }
            QLabel#FieldLabel { color: #9AA4B2; font-size: 8pt; font-weight: 700; }
            QLabel#StatusError { color: #F2A0A0; font-size: 9pt; }
            QLabel#Hint { color: #E3C08A; font-size: 9pt; }
            QCheckBox { color: #DDE6EE; font-family: "Segoe UI"; font-size: 9pt; spacing: 8px; }
            QPlainTextEdit {
                background: #1E2228; color: #F2F5F8; border: 1px solid #303640;
                border-radius: 6px; padding: 8px;
                font-family: "Segoe UI"; font-size: 10pt;
                selection-background-color: #264F78;
            }
            QComboBox {
                background: #1E2228; color: #F2F5F8; border: 1px solid #303640;
                border-radius: 6px; padding: 5px 8px; min-height: 22px;
                font-family: "Segoe UI"; font-size: 9pt;
            }
            QComboBox QAbstractItemView {
                background: #1E2228; color: #F2F5F8;
                selection-background-color: #263A4F; border: 1px solid #303640;
            }
            QPushButton {
                background: #263A4F; color: #F2F5F8; border: 0; border-radius: 6px;
                padding: 8px 16px; font-family: "Segoe UI"; font-size: 9pt;
                font-weight: 600;
            }
            QPushButton:hover { background: #2E4861; }
            QPushButton:disabled { background: #23272E; color: #6B7480; }
            QFrame#Card {
                background: #1E2228; border: 1px solid #303640; border-radius: 8px;
            }
        """)

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # Panel izquierdo: opciones de entrada.
        left = QVBoxLayout()
        left.setSpacing(10)

        type_label = QLabel("TIPO DE CÓDIGO")
        type_label.setObjectName("FieldLabel")
        self.type_combo = QComboBox()
        self.type_combo.addItem("Código QR", "qr")
        self.type_combo.addItem("Código de barras (Code128)", "barcode")
        left.addWidget(type_label)
        left.addWidget(self.type_combo)

        self.ec_label = QLabel("CORRECCIÓN DE ERRORES (QR)")
        self.ec_label.setObjectName("FieldLabel")
        self.ec_combo = QComboBox()
        self.ec_combo.addItem("L — 7%", "L")
        self.ec_combo.addItem("M — 15%", "M")
        self.ec_combo.addItem("Q — 25%", "Q")
        self.ec_combo.addItem("H — 30%", "H")
        self.ec_combo.setCurrentIndex(1)
        left.addWidget(self.ec_label)
        left.addWidget(self.ec_combo)

        self.fnc1_check = QCheckBox("Provocar el fallo de cámara de ML Kit (GS)")
        self.fnc1_check.setToolTip(
            "Imprime el mismo código de forma que su dígito de control valga 102 (FNC1).\n"
            "ML Kit anterior a la 17.0.2 añade entonces un carácter invisible al leerlo con la cámara."
        )
        left.addWidget(self.fnc1_check)

        text_label = QLabel("TEXTO")
        text_label.setObjectName("FieldLabel")
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText("Escribe o pega aquí el texto plano…")
        left.addWidget(text_label)
        left.addWidget(self.text_edit, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("StatusError")
        self.status_label.setWordWrap(True)
        left.addWidget(self.status_label)

        self.hint_label = QLabel("")
        self.hint_label.setObjectName("Hint")
        self.hint_label.setWordWrap(True)
        left.addWidget(self.hint_label)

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
        left_widget.setFixedWidth(320)
        root.addWidget(left_widget)

        # Panel derecho: vista previa.
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(4, 4, 4, 4)
        self.preview = _CodePreview()
        card_layout.addWidget(self.preview)
        root.addWidget(card, 1)

        # Conexiones.
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self.ec_combo.currentIndexChanged.connect(self._regenerate)
        self.fnc1_check.toggled.connect(self._regenerate)
        self.text_edit.textChanged.connect(self._regenerate)
        self.copy_btn.clicked.connect(self._copy_image)
        self.save_btn.clicked.connect(self._save_image)

        self._on_type_changed()

    # ── Lógica ──────────────────────────────────────────────────────────────
    def _on_type_changed(self):
        is_qr = self.type_combo.currentData() == "qr"
        self.ec_label.setVisible(is_qr)
        self.ec_combo.setVisible(is_qr)
        self.fnc1_check.setVisible(not is_qr)
        self._regenerate()

    def _barcode_values(self, text):
        """Codificación que se va a dibujar; con la casilla marcada, una con dígito de control 102."""
        if not self.fnc1_check.isChecked():
            return code128_values(text)
        values = fnc1_checksum_values(text)
        if values is None:
            raise ValueError(
                "Este texto no se puede imprimir de forma que provoque el fallo. "
                "Prueba con uno que tenga más dígitos."
            )
        return values

    def _regenerate(self):
        text = self.text_edit.toPlainText()
        self.hint_label.setText("")
        if not text:
            self.preview.set_placeholder("Introduce texto para ver la vista previa")
            self.status_label.setText("")
            self._set_outputs_enabled(False)
            return

        try:
            if self.type_combo.currentData() == "qr":
                image = render_qr_image(text, self.ec_combo.currentData())
            else:
                values = self._barcode_values(text)
                image = render_barcode_image(text, values=values)
                if code128_checksum(values) == FNC1_VALUE:
                    self.hint_label.setText(
                        "Dígito de control 102 (FNC1): leído con la cámara en una app con ML Kit "
                        f"anterior a la 17.0.2 debería llegar como «{readable_code(text + GS)}»."
                    )
        except (ValueError, RuntimeError) as exc:
            self.preview.set_placeholder("—")
            self.status_label.setText(str(exc))
            self._set_outputs_enabled(False)
            return

        self.status_label.setText("")
        self.preview.set_image(image)
        self._set_outputs_enabled(True)

    def _set_outputs_enabled(self, enabled):
        self.copy_btn.setEnabled(enabled)
        self.save_btn.setEnabled(enabled)

    def _copy_image(self):
        image = self.preview.image()
        if image is None or image.isNull():
            return
        QGuiApplication.clipboard().setImage(image)
        self.status_label.setText("")

    def _save_image(self):
        image = self.preview.image()
        if image is None or image.isNull():
            return
        default = "qr.png" if self.type_combo.currentData() == "qr" else "codigo_barras.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar imagen", default, "Imagen PNG (*.png)"
        )
        if not path:
            return
        if not image.save(path, "PNG"):
            QMessageBox.warning(self, "Guardar imagen",
                                "No se pudo guardar la imagen en la ruta indicada.")

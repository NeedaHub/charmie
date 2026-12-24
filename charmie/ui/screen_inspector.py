# -*- coding: utf-8 -*-
import re
import subprocess
import xml.etree.ElementTree as ET

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from charmie.engine.adb import find_adb
from charmie.platform import connected_adb_devices
from charmie.resources import hidden_subprocess_kwargs
from charmie.themes import theme_qcolor


# ── Helpers reutilizables (capturas y jerarquía UI) ───────────────────────────
def clean_png_bytes(data):
    """Algunas ROMs insertan \\r\\r\\n en el flujo PNG de screencap; lo saneamos."""
    png_start = data.find(b"\x89PNG\r\n\x1a\n")
    if png_start < 0:
        png_start = data.find(b"\x89PNG")
    if png_start > 0:
        data = data[png_start:]
    return data.replace(b"\r\r\n", b"\r\n")


def pixmap_from_screencap(data):
    """Convierte la salida binaria de ``adb screencap -p`` en un QPixmap."""
    pixmap = QPixmap()
    if not data or not pixmap.loadFromData(clean_png_bytes(data), "PNG"):
        return QPixmap()
    return pixmap


def parse_bounds(text):
    """Parsea ``[l,t][r,b]`` y devuelve (left, top, width, height) o None."""
    match = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", text or "")
    if not match:
        return None
    left, top, right, bottom = map(int, match.groups())
    if right <= left or bottom <= top:
        return None
    return left, top, right - left, bottom - top


def parse_ui_elements(xml_text):
    """Parsea el volcado de ``uiautomator dump`` y devuelve la lista de nodos.

    Cada nodo es un dict con sus atributos más ``bounds_rect`` (QRect).
    """
    xml_start = xml_text.find("<hierarchy")
    prolog_start = xml_text.find("<?xml")
    if prolog_start >= 0 and (xml_start < 0 or prolog_start < xml_start):
        xml_start = prolog_start
    if xml_start > 0:
        xml_text = xml_text[xml_start:]
    root = ET.fromstring(xml_text)
    elements = []
    for node in root.iter("node"):
        bounds = parse_bounds(node.attrib.get("bounds", ""))
        if not bounds:
            continue
        element = dict(node.attrib)
        element["bounds_rect"] = QRect(*bounds)
        elements.append(element)
    return elements


def element_content(element):
    """Texto legible de un nodo: ``text`` o, en su defecto, ``content-desc``."""
    return (element.get("text") or "").strip() or (element.get("content-desc") or "").strip()


class ScreenshotCanvas(QWidget):
    selectedChanged = Signal(dict)
    elementActivated = Signal(dict)            # doble clic
    contextRequested = Signal(dict, object)    # clic derecho: (elemento, pos global)
    emptyInteraction = Signal()               # interacción sin elementos detectados

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap()
        self.elements = []
        self.selected = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)

    def set_data(self, pixmap, elements):
        self.pixmap = pixmap or QPixmap()
        self.elements = elements or []
        self.selected = -1
        if not self.pixmap.isNull():
            self.setFixedSize(self.pixmap.size())
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme_qcolor("#050607"))
        if self.pixmap.isNull():
            painter.setPen(theme_qcolor("#8B949E"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Sin captura")
            return
        painter.drawPixmap(0, 0, self.pixmap)
        painter.setRenderHint(QPainter.Antialiasing, False)
        for idx, element in enumerate(self.elements):
            bounds = element.get("bounds_rect")
            if not bounds:
                continue
            color = theme_qcolor("#F44747") if idx == self.selected else theme_qcolor("#4EC9B0")
            pen = QPen(color, 3 if idx == self.selected else 1)
            painter.setPen(pen)
            painter.drawRect(bounds)

    def _hits(self, pos):
        """Índices de los elementos que contienen *pos*, del más pequeño al mayor."""
        hits = []
        for idx, element in enumerate(self.elements):
            bounds = element.get("bounds_rect")
            if bounds and bounds.contains(pos):
                hits.append((bounds.width() * bounds.height(), idx))
        hits.sort()
        return [idx for _, idx in hits]

    def _pick(self, pos, prefer_content=False):
        """Elige el elemento bajo el cursor.

        Con *prefer_content* devuelve el más pequeño que tenga texto o
        descripción; si ninguno tiene, devuelve el más pequeño.
        """
        order = self._hits(pos)
        if not order:
            return -1
        if prefer_content:
            for idx in order:
                el = self.elements[idx]
                if (el.get("text") or "").strip() or (el.get("content-desc") or "").strip():
                    return idx
        return order[0]

    def _select(self, idx):
        self.selected = idx
        self.update()

    def mousePressEvent(self, event):
        if not self.elements:
            self.emptyInteraction.emit()
            return
        pos = event.position().toPoint()
        if event.button() == Qt.RightButton:
            idx = self._pick(pos, prefer_content=True)
            if idx < 0:
                return
            self._select(idx)
            self.selectedChanged.emit(self.elements[idx])
            self.contextRequested.emit(self.elements[idx], event.globalPosition().toPoint())
            return
        if event.button() == Qt.LeftButton:
            idx = self._pick(pos)
            if idx < 0:
                return
            self._select(idx)
            self.selectedChanged.emit(self.elements[idx])

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if not self.elements:
            self.emptyInteraction.emit()
            return
        idx = self._pick(event.position().toPoint(), prefer_content=True)
        if idx < 0:
            return
        self._select(idx)
        self.selectedChanged.emit(self.elements[idx])
        self.elementActivated.emit(self.elements[idx])


class InspectorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Inspector de pantalla")
        self.resize(1120, 760)
        self.pixmap = QPixmap()
        self.elements = []
        self.selected = None
        self.adb = find_adb()
        self.device_id = ""
        # Con la ventana principal como padre, se usa el dispositivo elegido en ella.
        base = getattr(parent, "_adb_command_base", None)
        if callable(base):
            adb, serial, _error = base()
            self.adb = adb or self.adb
            self.device_id = serial or ""
        elif self.adb:
            devices = connected_adb_devices(self.adb)
            if len(devices) == 1:
                self.device_id = devices[0]

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        left = QVBoxLayout()
        actions = QHBoxLayout()
        capture_btn = QPushButton("Capturar")
        capture_btn.clicked.connect(self.capture_screen)
        actions.addWidget(capture_btn)
        detect_btn = QPushButton("Detectar elementos")
        detect_btn.clicked.connect(self.detect_elements)
        actions.addWidget(detect_btn)
        save_btn = QPushButton("Guardar elemento")
        save_btn.clicked.connect(self.save_selected_element)
        actions.addWidget(save_btn)
        actions.addStretch(1)
        left.addLayout(actions)

        self.canvas = ScreenshotCanvas()
        self.canvas.selectedChanged.connect(self.show_element)
        self.canvas.elementActivated.connect(self.activate_element)
        self.canvas.contextRequested.connect(self.show_element_menu)
        self.canvas.emptyInteraction.connect(self.on_empty_interaction)
        scroll = QScrollArea()
        scroll.setWidget(self.canvas)
        scroll.setWidgetResizable(False)
        left.addWidget(scroll, 1)
        root.addLayout(left, 1)

        right = QVBoxLayout()
        self.summary = QLabel(
            "Captura la pantalla y pulsa «Detectar elementos».\n"
            "Después: doble clic para leer y copiar el contenido, "
            "o clic derecho para más opciones."
        )
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-family: Segoe UI; font-size: 10pt; color: #D4D4D4;")
        right.addWidget(self.summary)

        value_label = QLabel("CONTENIDO DETECTADO")
        value_label.setStyleSheet(
            "font-family: Segoe UI; font-size: 8pt; font-weight: 700; color: #9AA4B2;"
        )
        right.addWidget(value_label)
        value_row = QHBoxLayout()
        value_row.setSpacing(6)
        self.value_field = QLineEdit()
        self.value_field.setReadOnly(True)
        self.value_field.setPlaceholderText("Doble clic sobre un texto o botón…")
        self.value_field.setStyleSheet(
            "QLineEdit { background: #1E2228; color: #F2F5F8; border: 1px solid #303640;"
            " border-radius: 6px; padding: 6px 8px; font-family: Consolas; font-size: 10pt; }"
        )
        copy_value_btn = QPushButton("Copiar")
        copy_value_btn.clicked.connect(self._copy_value_field)
        value_row.addWidget(self.value_field, 1)
        value_row.addWidget(copy_value_btn)
        right.addLayout(value_row)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setFont(QFont("Consolas", 9))
        right.addWidget(self.detail, 1)
        root.addLayout(right, 0)

    def _adb_args(self, *args):
        base = [self.adb]
        if self.device_id:
            base.extend(["-s", self.device_id])
        base.extend(args)
        return base

    def capture_screen(self):
        if not self.adb:
            QMessageBox.warning(self, "ADB", "ADB no encontrado.")
            return
        try:
            proc = subprocess.run(
                self._adb_args("exec-out", "screencap", "-p"),
                capture_output=True,
                timeout=15,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Captura", str(exc))
            return
        if proc.returncode != 0 or not proc.stdout:
            QMessageBox.critical(self, "Captura", (proc.stderr or b"Error capturando pantalla").decode("utf-8", errors="replace"))
            return
        pixmap = pixmap_from_screencap(proc.stdout)
        if pixmap.isNull():
            QMessageBox.critical(self, "Captura", "No se pudo leer la captura PNG.")
            return
        self.pixmap = pixmap
        self.elements = []
        self.selected = None
        self.canvas.set_data(self.pixmap, [])
        self.summary.setText(f"Captura: {pixmap.width()}x{pixmap.height()} px")
        self.detail.clear()

    def detect_elements(self):
        if self.pixmap.isNull():
            self.capture_screen()
            if self.pixmap.isNull():
                return
        if not self.adb:
            QMessageBox.warning(self, "ADB", "ADB no encontrado.")
            return
        try:
            subprocess.run(
                self._adb_args("shell", "uiautomator", "dump", "/sdcard/window.xml"),
                capture_output=True,
                timeout=12,
                **hidden_subprocess_kwargs(),
            )
            proc = subprocess.run(
                self._adb_args("exec-out", "cat", "/sdcard/window.xml"),
                capture_output=True,
                timeout=12,
                **hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Inspector", str(exc))
            return
        if proc.returncode != 0 or not proc.stdout:
            QMessageBox.critical(self, "Inspector", "No se pudo obtener la jerarquía UI.")
            return
        try:
            self.elements = parse_ui_elements(proc.stdout.decode("utf-8", errors="replace"))
        except Exception as exc:
            QMessageBox.critical(self, "Inspector", f"XML inválido: {exc}")
            return
        self.canvas.set_data(self.pixmap, self.elements)
        self.summary.setText(
            f"{len(self.elements)} elementos detectados. "
            "Doble clic para leer y copiar el contenido, o clic derecho para más opciones."
        )

    @staticmethod
    def _element_content(element):
        return element_content(element)

    def show_element(self, element):
        self.selected = element
        keys = ["text", "resource-id", "class", "package", "content-desc", "clickable", "enabled", "focusable", "bounds"]
        lines = [f"{key}: {element.get(key, '')}" for key in keys]
        self.detail.setPlainText("\n".join(lines))
        self.value_field.setText(self._element_content(element))

    def activate_element(self, element):
        """Doble clic: muestra el contenido y lo copia al portapapeles."""
        self.show_element(element)
        content = self._element_content(element)
        if content:
            QGuiApplication.clipboard().setText(content)
            preview = content if len(content) <= 60 else content[:57] + "…"
            self.summary.setText(f"Contenido copiado: {preview}")
        else:
            self.summary.setText("Ese elemento no tiene texto ni descripción legible.")

    def show_element_menu(self, element, global_pos):
        """Clic derecho: menú para copiar campos concretos o guardar la imagen."""
        menu = QMenu(self)
        clip = QGuiApplication.clipboard()

        text = (element.get("text") or "").strip()
        desc = (element.get("content-desc") or "").strip()
        res_id = (element.get("resource-id") or "").strip()

        act_text = menu.addAction("Copiar texto")
        act_text.setEnabled(bool(text))
        act_text.triggered.connect(lambda: clip.setText(text))

        act_desc = menu.addAction("Copiar descripción (content-desc)")
        act_desc.setEnabled(bool(desc))
        act_desc.triggered.connect(lambda: clip.setText(desc))

        act_id = menu.addAction("Copiar resource-id")
        act_id.setEnabled(bool(res_id))
        act_id.triggered.connect(lambda: clip.setText(res_id))

        menu.addSeparator()
        act_all = menu.addAction("Copiar todos los datos")
        act_all.triggered.connect(lambda: clip.setText(self.detail.toPlainText()))
        act_img = menu.addAction("Guardar imagen del elemento…")
        act_img.triggered.connect(self.save_selected_element)

        menu.exec(global_pos)

    def on_empty_interaction(self):
        """El usuario interactuó sin elementos detectados: detectarlos al vuelo."""
        if self.pixmap.isNull():
            self.summary.setText("Primero captura la pantalla.")
            return
        self.summary.setText("Detectando elementos…")
        self.detect_elements()
        if self.elements:
            self.summary.setText(
                f"{len(self.elements)} elementos detectados. "
                "Doble clic para leer el contenido o clic derecho para opciones."
            )

    def _copy_value_field(self):
        value = self.value_field.text()
        if value:
            QGuiApplication.clipboard().setText(value)
            self.summary.setText("Contenido copiado al portapapeles.")

    def save_selected_element(self):
        if self.pixmap.isNull() or not self.selected:
            QMessageBox.information(self, "Guardar elemento", "Selecciona primero un elemento.")
            return
        rect = self.selected.get("bounds_rect")
        if not rect:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar captura del elemento", "elemento.png", "PNG (*.png)")
        if not path:
            return
        self.pixmap.copy(rect).save(path, "PNG")


class LiveInspectOverlay(QWidget):
    """Capa interactiva que se superpone al espejado para inspeccionar un fotograma.

    Muestra una captura congelada escalada a su tamaño, dibuja las cajas de los
    elementos detectados y permite:
      - doble clic → lee y copia el contenido del elemento bajo el cursor;
      - clic derecho → menú para copiar texto / descripción / resource-id.
    """

    status = Signal(str)
    closeRequested = Signal()
    refreshRequested = Signal()

    _BTN_STYLE = (
        "QPushButton { background:#263A4F; color:#F2F5F8; border:0; border-radius:6px;"
        " padding:6px 12px; font-family:'Segoe UI'; font-size:9pt; font-weight:600; }"
        " QPushButton:hover { background:#2E4861; }"
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap()
        self.elements = []
        self.selected = -1
        self._scale = 1.0
        self._offx = 0.0
        self._offy = 0.0
        self._last_content = ""
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)

        self._refresh_btn = QPushButton("Actualizar", self)
        self._refresh_btn.setCursor(Qt.PointingHandCursor)
        self._refresh_btn.setStyleSheet(self._BTN_STYLE)
        self._refresh_btn.clicked.connect(self.refreshRequested.emit)
        self._close_btn = QPushButton("Salir", self)
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.setStyleSheet(self._BTN_STYLE)
        self._close_btn.clicked.connect(self.closeRequested.emit)

        if parent is not None:
            parent.installEventFilter(self)
            self.setGeometry(parent.rect())
        self._reposition_buttons()

    # ── Datos y geometría ────────────────────────────────────────────────────
    def set_data(self, pixmap, elements):
        self.pixmap = pixmap or QPixmap()
        self.elements = elements or []
        self.selected = -1
        self._last_content = ""
        self._compute_layout()
        self.update()

    def eventFilter(self, obj, event):
        if obj is self.parent() and event.type() == QEvent.Resize:
            self.setGeometry(self.parent().rect())
            self._compute_layout()
            self._reposition_buttons()
            self.update()
        return False

    def resizeEvent(self, event):
        self._compute_layout()
        self._reposition_buttons()

    def _reposition_buttons(self):
        margin = 10
        gap = 8
        cw = self._close_btn.sizeHint().width()
        rw = self._refresh_btn.sizeHint().width()
        self._close_btn.move(self.width() - margin - cw, margin)
        self._refresh_btn.move(self.width() - margin - cw - gap - rw, margin)

    def _compute_layout(self):
        if self.pixmap.isNull() or self.width() <= 0 or self.height() <= 0:
            self._scale, self._offx, self._offy = 1.0, 0.0, 0.0
            return
        pw, ph = self.pixmap.width(), self.pixmap.height()
        self._scale = min(self.width() / pw, self.height() / ph)
        self._offx = (self.width() - pw * self._scale) / 2.0
        self._offy = (self.height() - ph * self._scale) / 2.0

    def _to_image(self, point):
        if self._scale <= 0:
            return None
        return QPoint(
            int((point.x() - self._offx) / self._scale),
            int((point.y() - self._offy) / self._scale),
        )

    # ── Selección ─────────────────────────────────────────────────────────────
    def _hits(self, image_point):
        hits = []
        for idx, element in enumerate(self.elements):
            bounds = element.get("bounds_rect")
            if bounds and bounds.contains(image_point):
                hits.append((bounds.width() * bounds.height(), idx))
        hits.sort()
        return [idx for _, idx in hits]

    def _pick(self, image_point, prefer_content=False):
        order = self._hits(image_point)
        if not order:
            return -1
        if prefer_content:
            for idx in order:
                if element_content(self.elements[idx]):
                    return idx
        return order[0]

    # ── Eventos de ratón / teclado ────────────────────────────────────────────
    def mousePressEvent(self, event):
        if not self.elements:
            return
        image_point = self._to_image(event.position().toPoint())
        if image_point is None:
            return
        if event.button() == Qt.RightButton:
            idx = self._pick(image_point, prefer_content=True)
            if idx < 0:
                return
            self.selected = idx
            self.update()
            self._show_menu(self.elements[idx], event.globalPosition().toPoint())
        elif event.button() == Qt.LeftButton:
            idx = self._pick(image_point)
            if idx < 0:
                return
            self.selected = idx
            self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton or not self.elements:
            return
        image_point = self._to_image(event.position().toPoint())
        if image_point is None:
            return
        idx = self._pick(image_point, prefer_content=True)
        if idx < 0:
            return
        self.selected = idx
        content = element_content(self.elements[idx])
        if content:
            self._set_copied(content)
        else:
            self._last_content = ""
            self.status.emit("Ese elemento no tiene texto ni descripción legible.")
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.closeRequested.emit()
        else:
            super().keyPressEvent(event)

    def _show_menu(self, element, global_pos):
        menu = QMenu(self)
        text = (element.get("text") or "").strip()
        desc = (element.get("content-desc") or "").strip()
        res_id = (element.get("resource-id") or "").strip()

        act_text = menu.addAction("Copiar texto")
        act_text.setEnabled(bool(text))
        act_text.triggered.connect(lambda: self._set_copied(text))
        act_desc = menu.addAction("Copiar descripción (content-desc)")
        act_desc.setEnabled(bool(desc))
        act_desc.triggered.connect(lambda: self._set_copied(desc))
        act_id = menu.addAction("Copiar resource-id")
        act_id.setEnabled(bool(res_id))
        act_id.triggered.connect(lambda: self._set_copied(res_id))
        menu.exec(global_pos)

    def _set_copied(self, value):
        if not value:
            return
        QGuiApplication.clipboard().setText(value)
        self._last_content = value
        preview = value if len(value) <= 60 else value[:57] + "…"
        self.status.emit(f"Contenido copiado: {preview}")
        self.update()

    # ── Pintado ────────────────────────────────────────────────────────────────
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0A0C0E"))
        if self.pixmap.isNull():
            painter.setPen(QColor("#8B949E"))
            painter.drawText(self.rect(), Qt.AlignCenter, "Sin captura")
            painter.end()
            return

        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        target = QRectF(
            self._offx, self._offy,
            self.pixmap.width() * self._scale, self.pixmap.height() * self._scale,
        )
        painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))

        painter.setRenderHint(QPainter.Antialiasing, False)
        for idx, element in enumerate(self.elements):
            bounds = element.get("bounds_rect")
            if not bounds:
                continue
            rect = QRectF(
                self._offx + bounds.x() * self._scale,
                self._offy + bounds.y() * self._scale,
                bounds.width() * self._scale,
                bounds.height() * self._scale,
            )
            if idx == self.selected:
                painter.setPen(QPen(QColor("#F44747"), 2))
                painter.setBrush(QColor(244, 71, 71, 45))
            else:
                painter.setPen(QPen(QColor(78, 201, 176, 90), 1))
                painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect)

        painter.setBrush(Qt.NoBrush)
        self._draw_banner(
            painter,
            "Doble clic: leer y copiar · Clic derecho: opciones · Esc o «Salir» vuelve al vivo",
            top=True,
        )
        if self._last_content:
            self._draw_banner(painter, f"Copiado: {self._last_content}", top=False)
        painter.end()

    def _draw_banner(self, painter, text, top=True):
        painter.setRenderHint(QPainter.Antialiasing, True)
        fm = painter.fontMetrics()
        margin, padding = 10, 8
        # En la banda superior dejamos hueco a la derecha para los botones.
        reserved = 200 if top else 0
        max_w = max(60, self.width() - 2 * margin - reserved)
        elided = fm.elidedText(text, Qt.ElideRight, max_w)
        tw = min(fm.horizontalAdvance(elided) + 2 * padding, self.width() - 2 * margin)
        th = fm.height() + 2 * padding
        x = margin
        y = margin if top else self.height() - margin - th
        rect = QRectF(x, y, tw, th)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 160))
        painter.drawRoundedRect(rect, 6, 6)
        painter.setPen(QColor("#E6EDF3"))
        painter.drawText(rect.adjusted(padding, 0, -padding, 0),
                         Qt.AlignVCenter | Qt.AlignLeft, elided)

# -*- coding: utf-8 -*-
"""Resaltador de capturas: marca zonas de una captura antes de copiarla o guardarla."""
import datetime
import math
import os

from PySide6.QtCore import QPointF, QRectF, QSize, QStandardPaths, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from charmie.resources import APP_NAME

TOOLS = (
    ("rect", "Recuadro", "Rodea una zona con un recuadro"),
    ("arrow", "Flecha", "Señala algo con una flecha"),
    ("pen", "Lápiz", "Dibuja a mano alzada"),
    ("cover", "Tapar", "Tapa datos que no deben verse"),
)
COLORS = (("#54DDC1", "Verde"), ("#F2545B", "Rojo"), ("#FFD23F", "Amarillo"))


class AnnotateCanvas(QWidget):
    """Muestra la captura ajustada al espacio y recoge las marcas en coordenadas de la imagen."""

    def __init__(self, pixmap):
        super().__init__()
        self.base = pixmap
        self.shapes = []      # (herramienta, color, [puntos en coordenadas de imagen])
        self.tool = "rect"
        self.color = QColor(COLORS[0][0])
        self._drawing = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(280, 360)
        self.setCursor(Qt.CrossCursor)

    def sizeHint(self):
        return QSize(460, 760)

    # ── geometría ────────────────────────────────────────────────────────────
    def _view(self):
        """(escala, x, y) con que se pinta la imagen centrada dentro del widget."""
        if self.base.isNull():
            return 1.0, 0.0, 0.0
        scale = min(self.width() / self.base.width(), self.height() / self.base.height())
        return scale, (self.width() - self.base.width() * scale) / 2, (self.height() - self.base.height() * scale) / 2

    def _to_image(self, pos):
        scale, dx, dy = self._view()
        x = min(max((pos.x() - dx) / scale, 0), self.base.width())
        y = min(max((pos.y() - dy) / scale, 0), self.base.height())
        return QPointF(x, y)

    # ── ratón ────────────────────────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            point = self._to_image(event.position())
            self._drawing = (self.tool, QColor(self.color), [point, point])
            self.update()

    def mouseMoveEvent(self, event):
        if self._drawing is None:
            return
        tool, _color, points = self._drawing
        point = self._to_image(event.position())
        if tool == "pen":
            points.append(point)
        else:
            points[1] = point
        self.update()

    def mouseReleaseEvent(self, event):
        if self._drawing is None or event.button() != Qt.LeftButton:
            return
        tool, _color, points = self._drawing
        moved = (points[0] - points[-1]).manhattanLength() > 4 or len(points) > 2
        if moved:
            self.shapes.append(self._drawing)
        self._drawing = None
        self.update()

    def undo(self):
        if self.shapes:
            self.shapes.pop()
            self.update()

    # ── pintado ──────────────────────────────────────────────────────────────
    def _stroke(self):
        """Grosor de trazo proporcional a la captura, para que se vea igual en cualquier móvil."""
        return max(4.0, self.base.width() / 150.0)

    def _paint_shape(self, painter, shape):
        tool, color, points = shape
        stroke = self._stroke()
        pen = QPen(color, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        start, end = points[0], points[-1]
        if tool == "rect":
            fill = QColor(color)
            fill.setAlpha(46)
            painter.setBrush(fill)
            radius = stroke * 2.5
            painter.drawRoundedRect(QRectF(start, end).normalized(), radius, radius)
        elif tool == "cover":
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#111315"))
            painter.drawRect(QRectF(start, end).normalized())
        elif tool == "pen":
            path = QPainterPath(points[0])
            for point in points[1:]:
                path.lineTo(point)
            painter.drawPath(path)
        elif tool == "arrow":
            painter.drawLine(start, end)
            angle = math.atan2(end.y() - start.y(), end.x() - start.x())
            head = stroke * 4.5
            left = QPointF(end.x() - head * math.cos(angle - 0.45), end.y() - head * math.sin(angle - 0.45))
            right = QPointF(end.x() - head * math.cos(angle + 0.45), end.y() - head * math.sin(angle + 0.45))
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([end, left, right]))

    def _paint_all(self, painter):
        painter.setRenderHint(QPainter.Antialiasing, True)
        for shape in self.shapes + ([self._drawing] if self._drawing else []):
            self._paint_shape(painter, shape)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        scale, dx, dy = self._view()
        painter.translate(dx, dy)
        painter.scale(scale, scale)
        painter.drawPixmap(0, 0, self.base)
        self._paint_all(painter)
        painter.end()

    def rendered(self):
        """La captura con las marcas, a su resolución original."""
        result = QPixmap(self.base)
        painter = QPainter(result)
        self._paint_all(painter)
        painter.end()
        return result


class AnnotateDialog(QDialog):
    def __init__(self, parent, pixmap):
        super().__init__(parent)
        self.setWindowTitle("Resaltar captura")
        self.canvas = AnnotateCanvas(pixmap)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._tool_group = QButtonGroup(self)
        for key, label, tip in TOOLS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setToolTip(tip)
            button.setObjectName("PanelButton")
            button.setFixedHeight(30)
            button.setChecked(key == "rect")
            button.clicked.connect(lambda _checked=False, tool=key: setattr(self.canvas, "tool", tool))
            self._tool_group.addButton(button)
            bar.addWidget(button)
        bar.addSpacing(12)
        self._color_group = QButtonGroup(self)
        for index, (color, name) in enumerate(COLORS):
            swatch = QPushButton()
            swatch.setCheckable(True)
            swatch.setChecked(index == 0)
            swatch.setToolTip(name)
            swatch.setFixedSize(24, 24)
            swatch.setStyleSheet(
                f"QPushButton {{ background: {color}; border: 2px solid transparent; border-radius: 12px; }}"
                "QPushButton:checked { border-color: #FFFFFF; }"
            )
            swatch.clicked.connect(lambda _checked=False, value=color: setattr(self.canvas, "color", QColor(value)))
            self._color_group.addButton(swatch)
            bar.addWidget(swatch)
        bar.addStretch(1)
        undo = QPushButton("Deshacer")
        undo.setObjectName("PanelButton")
        undo.setFixedHeight(30)
        undo.setShortcut("Ctrl+Z")
        undo.clicked.connect(self.canvas.undo)
        bar.addWidget(undo)
        layout.addLayout(bar)

        layout.addWidget(self.canvas, 1)

        actions = QHBoxLayout()
        self.hint = QLabel("Arrastra sobre la captura para marcar.")
        self.hint.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        actions.addWidget(self.hint, 1)
        save = QPushButton("Guardar…")
        save.setObjectName("StartSecondaryAction")
        save.clicked.connect(self.save)
        copy = QPushButton("Copiar")
        copy.setObjectName("StartPrimaryAction")
        copy.setDefault(True)
        copy.clicked.connect(self.copy)
        actions.addWidget(save)
        actions.addWidget(copy)
        layout.addLayout(actions)

    def copy(self):
        QApplication.clipboard().setPixmap(self.canvas.rendered())
        self.accept()

    def save(self):
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
        folder = os.path.join(documents, APP_NAME, "snapshots")
        os.makedirs(folder, exist_ok=True)
        default = os.path.join(folder, "captura_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".png")
        path, _ = QFileDialog.getSaveFileName(self, "Guardar captura", default, "Imagen PNG (*.png)")
        if path and self.canvas.rendered().save(path, "PNG"):
            self.hint.setText(f"Guardada en {path}")

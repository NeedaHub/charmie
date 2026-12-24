# -*- coding: utf-8 -*-
"""Lista del log: filas de alto variable que se miden una sola vez.

``QListView`` vuelve a medir todas las filas cada vez que se añade una. En directo eso
hace que cada tanda cueste según lo acumulado, no según lo nuevo, y con unos miles de
líneas la ventana se queda sin tiempo para nada más. Aquí se guarda dónde acaba cada
fila y al añadir solo se miden las nuevas.

Lo que obliga a medirlo todo (otro ancho, otro ajuste de línea, un archivo recién
cargado) se hace a trozos, dejando respirar a la ventana entre uno y otro.
"""
import time
from bisect import bisect_right

from PySide6.QtCore import QItemSelection, QModelIndex, QRect, QTimer
from PySide6.QtGui import QPainter, QRegion
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyleOptionViewItem

SLICE_S = 0.025          # tiempo máximo midiendo filas sin devolver el control
CHECK_EVERY = 32         # filas entre dos miradas al reloj
RESIZE_DELAY_MS = 60
MIN_ROW_HEIGHT = 20     # solo para estimar cuántas filas caben en una pantalla


class LogListView(QListView):
    # Valores de clase: Qt puede llamar a los métodos virtuales antes de acabar __init__.
    _ends = ()            # _ends[i] = píxel donde acaba la fila i
    _next = None          # medidas nuevas en curso; las viejas siguen en pantalla hasta acabar
    _content_width = 0
    _next_width = 0
    _measured_width = -1
    _slice_timer = None
    _resize_timer = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ends = []
        self._slice_timer = QTimer(self)
        self._slice_timer.setSingleShot(True)
        self._slice_timer.setInterval(0)
        self._slice_timer.timeout.connect(self._continue_measuring)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_DELAY_MS)
        self._resize_timer.timeout.connect(self.doItemsLayout)

    # ── Medida de las filas ───────────────────────────────────────────────────
    def _row_count(self):
        model = self.model()
        return model.rowCount() if model is not None else 0

    def _wraps(self):
        return bool(getattr(self.itemDelegate(), "word_wrap", True))

    def _measure(self, ends, width, until, deadline=None):
        """Añade a ``ends`` las filas que faltan hasta ``until``; devuelve el ancho máximo."""
        model, delegate = self.model(), self.itemDelegate()
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, self.viewport().width(), 0)
        y = ends[-1] if ends else 0
        for row in range(len(ends), until):
            size = delegate.sizeHint(option, model.index(row, 0))
            y += max(size.height(), 1)
            ends.append(y)
            if size.width() > width:
                width = size.width()
            if deadline is not None and row % CHECK_EVERY == 0 and time.perf_counter() >= deadline:
                break
        return width

    def doItemsLayout(self):
        """Vuelve a medir todo, conservando lo que se está viendo hasta tener lo nuevo."""
        if self._slice_timer is None:
            return
        self._resize_timer.stop()
        self._measured_width = self.viewport().width()
        if len(self._ends) > self._row_count():
            self._ends = []
        self._next, self._next_width = ([], 0) if self._ends else (None, 0)
        if self._next is None:
            self._content_width = 0
        self._continue_measuring()
        # La clase base cancela con esto el recálculo que tuviera pendiente.
        QAbstractItemView.doItemsLayout(self)

    def _continue_measuring(self):
        self._slice_timer.stop()
        deadline = time.perf_counter() + SLICE_S
        total = self._row_count()
        if len(self._ends) < total:
            self._content_width = self._measure(self._ends, self._content_width, total, deadline)
        if self._next is not None:
            self._next_width = self._measure(self._next, self._next_width, total, deadline)
            if len(self._next) >= total:
                self._swap_measures()
        if len(self._ends) < total or self._next is not None:
            self._slice_timer.start()
        self.updateGeometries()
        self.viewport().update()

    def _swap_measures(self):
        """Estrena las medidas nuevas sin mover la fila que está arriba (o el final)."""
        bar = self.verticalScrollBar()
        # Con las medidas viejas a medias, el final de la barra no es el final del log.
        at_bottom = bar.value() >= bar.maximum() - 2 and len(self._ends) >= self._row_count()
        row = self._row_at(bar.value())
        shift = bar.value() - self._top(row) if row >= 0 else 0
        self._ends, self._content_width = self._next, self._next_width
        self._next = None
        self.updateGeometries()
        if at_bottom:
            bar.setValue(bar.maximum())
        elif 0 <= row < len(self._ends):
            bar.setValue(self._top(row) + min(shift, self._ends[row] - self._top(row) - 1))

    def _ensure_row(self, row):
        """Mide ya hasta ``row`` y una pantalla más, para poder dejarla centrada."""
        if row >= len(self._ends):
            until = row + 1 + self.viewport().height() // MIN_ROW_HEIGHT
            self._content_width = self._measure(self._ends, self._content_width, min(until, self._row_count()))
            self.updateGeometries()

    def _top(self, row):
        return self._ends[row - 1] if row > 0 else 0

    def _row_at(self, y):
        """Fila que ocupa el píxel ``y`` del contenido, o -1."""
        if y < 0 or not self._ends or y >= self._ends[-1]:
            return -1
        return bisect_right(self._ends, y)

    def _row_rect(self, row):
        width = self.viewport().width()
        if not self._wraps():
            width = max(width, self._content_width)
        top = self._top(row)
        return QRect(-self.horizontalOffset(), top - self.verticalOffset(), width, self._ends[row] - top)

    # ── Cambios del modelo ────────────────────────────────────────────────────
    def reset(self):
        if self._slice_timer is not None:
            self._slice_timer.stop()
            self._ends, self._next, self._content_width = [], None, 0
        super().reset()

    def rowsInserted(self, parent, start, end):
        if self._slice_timer is None:
            return
        if start < len(self._ends):
            # Inserción en medio: no ocurre en el log, pero las medidas dejarían de valer.
            self._ends = []
            self.doItemsLayout()
        else:
            self._continue_measuring()

    # ── Geometría ─────────────────────────────────────────────────────────────
    def updateGeometries(self):
        if self._slice_timer is None:
            return
        height, width = self.viewport().height(), self.viewport().width()
        vertical, horizontal = self.verticalScrollBar(), self.horizontalScrollBar()
        vertical.setSingleStep(22)
        vertical.setPageStep(height)
        vertical.setRange(0, max(0, (self._ends[-1] if self._ends else 0) - height))
        horizontal.setSingleStep(22)
        horizontal.setPageStep(width)
        horizontal.setRange(0, 0 if self._wraps() else max(0, self._content_width - width))

    def resizeEvent(self, event):
        QAbstractItemView.resizeEvent(self, event)
        if self._resize_timer is not None and self._wraps() and self.viewport().width() != self._measured_width:
            self._resize_timer.start()

    def verticalOffset(self):
        return self.verticalScrollBar().value()

    def horizontalOffset(self):
        return self.horizontalScrollBar().value()

    def scrollContentsBy(self, dx, dy):
        self.viewport().scroll(dx, dy)

    def visualRect(self, index):
        if not index.isValid() or index.row() >= len(self._ends):
            return QRect()
        return self._row_rect(index.row())

    def indexAt(self, point):
        row = self._row_at(point.y() + self.verticalOffset())
        return self.model().index(row, 0) if row >= 0 else QModelIndex()

    def scrollTo(self, index, hint=QAbstractItemView.EnsureVisible):
        if not index.isValid():
            return
        self._ensure_row(index.row())
        if index.row() >= len(self._ends):
            return
        bar, height = self.verticalScrollBar(), self.viewport().height()
        top, bottom = self._top(index.row()), self._ends[index.row()]
        if hint == QAbstractItemView.PositionAtTop:
            bar.setValue(top)
        elif hint == QAbstractItemView.PositionAtBottom:
            bar.setValue(bottom - height)
        elif hint == QAbstractItemView.PositionAtCenter:
            bar.setValue((top + bottom - height) // 2)
        elif top < bar.value() or bottom - top > height:
            bar.setValue(top)
        elif bottom > bar.value() + height:
            bar.setValue(bottom - height)

    # ── Selección y teclado ───────────────────────────────────────────────────
    def setSelection(self, rect, command):
        rect = rect.normalized()
        selection = QItemSelection()
        first_y = max(rect.top() + self.verticalOffset(), 0)
        last_y = rect.bottom() + self.verticalOffset()
        if self._ends and last_y >= 0 and first_y < self._ends[-1]:
            first = self._row_at(first_y)
            last = self._row_at(min(last_y, self._ends[-1] - 1))
            selection = QItemSelection(self.model().index(first, 0), self.model().index(last, 0))
        self.selectionModel().select(selection, command)

    def visualRegionForSelection(self, selection):
        region = QRegion()
        for block in selection:
            last = min(block.bottom(), len(self._ends) - 1)
            if 0 <= block.top() <= last:
                region += self._row_rect(block.top()).united(self._row_rect(last))
        return region.intersected(self.viewport().rect())

    def moveCursor(self, action, modifiers):
        total = self._row_count()
        if not total:
            return QModelIndex()
        current = self.currentIndex()
        if not current.isValid():
            return self.model().index(0, 0)
        row = current.row()
        self._ensure_row(row)
        page = self.viewport().height()
        if action in (QAbstractItemView.MoveUp, QAbstractItemView.MovePrevious, QAbstractItemView.MoveLeft):
            row -= 1
        elif action in (QAbstractItemView.MoveDown, QAbstractItemView.MoveNext, QAbstractItemView.MoveRight):
            row += 1
        elif action == QAbstractItemView.MoveHome:
            row = 0
        elif action == QAbstractItemView.MoveEnd:
            row = total - 1
        elif action == QAbstractItemView.MovePageUp:
            row = min(row - 1, max(self._row_at(max(self._top(row) - page, 0)), 0))
        elif action == QAbstractItemView.MovePageDown:
            target = self._row_at(self._top(row) + page)
            row = max(row + 1, target if target >= 0 else len(self._ends) - 1)
        return self.model().index(max(0, min(row, total - 1)), 0)

    # ── Pintado ───────────────────────────────────────────────────────────────
    def paintEvent(self, event):
        if not self._ends:
            return
        painter = QPainter(self.viewport())
        area = event.rect()
        row = self._row_at(area.top() + self.verticalOffset())
        # Entre un cambio del modelo y su medida puede haber menos filas que medidas.
        total = min(len(self._ends), self._row_count())
        model, delegate, selection = self.model(), self.itemDelegate(), self.selectionModel()
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        base_state = option.state & ~(QStyle.State_Selected | QStyle.State_MouseOver | QStyle.State_HasFocus)
        while 0 <= row < total:
            rect = self._row_rect(row)
            if rect.top() > area.bottom():
                break
            index = model.index(row, 0)
            option.rect = rect
            option.state = base_state | (
                QStyle.State_Selected if selection.isSelected(index) else QStyle.State_None)
            delegate.paint(painter, option, index)
            row += 1
        painter.end()

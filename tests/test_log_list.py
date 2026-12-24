# -*- coding: utf-8 -*-
"""Lista del log: en directo solo se miden las filas nuevas, y la geometría cuadra."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtCore import QItemSelectionModel, QPoint, QRect, QSize
from PySide6.QtWidgets import QAbstractItemView, QApplication, QStyledItemDelegate

from charmie.models import LogListModel
from charmie.ui.log_list import LogListView

app = QApplication.instance() or QApplication([])


class CountingDelegate(QStyledItemDelegate):
    """Altura conocida por fila (20, 21 o 22) y, en ventanas estrechas, el doble."""

    word_wrap = True
    measured = 0

    def sizeHint(self, option, index):
        self.measured += 1
        height = 20 + index.row() % 3
        return QSize(option.rect.width() if self.word_wrap else 3000, height * (2 if option.rect.width() < 400 else 1))

    def paint(self, painter, option, index):
        pass


def records(start, count):
    return [{"raw": f"línea {i}", "level": "ERROR" if i % 10 == 0 else "INFO"} for i in range(start, start + count)]


def settle(view, limit=8.0):
    """Espera a que la lista lleve un rato quieta (la barra de scroll, al salir, cambia el ancho)."""
    end = quiet_since = time.monotonic()
    end += limit
    while time.monotonic() - quiet_since < 0.05:
        assert time.monotonic() < end, "la lista no termina de medirse"
        app.processEvents()
        if (view._slice_timer.isActive() or view._resize_timer.isActive()
                or len(view._ends) < view.model().rowCount()):
            quiet_since = time.monotonic()
        time.sleep(0.001)


def make(count):
    view, model = LogListView(), LogListModel()
    view.setModel(model)
    delegate = CountingDelegate(view)
    view.setItemDelegate(delegate)
    view.resize(800, 400)
    view.show()
    model.set_records(records(0, count))
    settle(view)
    return view, model, delegate


def add(model, count):
    start = len(model.records)
    model.records.extend(records(start, count))
    model.append_filtered(start, start + count)


def total_height(count, factor=1):
    return sum(20 + i % 3 for i in range(count)) * factor


def test_append_only_measures_new_rows():
    view, model, delegate = make(6000)
    delegate.measured = 0
    for _ in range(10):
        add(model, 20)
        app.processEvents()
    settle(view)
    assert delegate.measured == 200, f"se han medido {delegate.measured} filas para 200 nuevas"
    assert view._ends[-1] == total_height(6200)
    assert view.verticalScrollBar().maximum() == total_height(6200) - view.viewport().height()


def test_geometry():
    view, model, _ = make(500)
    for row in (0, 1, 250, 499):
        index = model.index(row, 0)
        view.scrollTo(index, QAbstractItemView.PositionAtCenter)
        rect = view.visualRect(index)
        assert view.viewport().rect().contains(rect), row
        assert view.indexAt(rect.topLeft()).row() == row
        assert view.indexAt(QPoint(5, rect.bottom())).row() == row
    view.scrollTo(model.index(499, 0))
    assert view.verticalScrollBar().value() == view.verticalScrollBar().maximum()


def test_filter_and_clear():
    view, model, _ = make(500)
    model.set_level_filter(["ERROR"])
    settle(view)
    assert len(view._ends) == 50
    model.set_level_filter(None)
    settle(view)
    assert len(view._ends) == 500
    model.set_records([])
    settle(view)
    assert view.verticalScrollBar().maximum() == 0
    assert not view.indexAt(QPoint(5, 5)).isValid()


def test_scroll_to_row_not_measured_yet():
    view, model, _ = make(0)
    model.set_records(records(0, 5000))
    view.scrollTo(model.index(4000, 0), QAbstractItemView.PositionAtCenter)
    app.processEvents()
    assert view.viewport().rect().contains(view.visualRect(model.index(4000, 0)))
    settle(view)
    assert view.viewport().rect().contains(view.visualRect(model.index(4000, 0)))


def test_resize_keeps_place():
    view, model, _ = make(3000)
    view.scrollTo(model.index(1500, 0), QAbstractItemView.PositionAtTop)
    view.resize(300, 400)
    settle(view)
    assert view._ends[-1] == total_height(3000, 2)
    assert view.indexAt(QPoint(5, 0)).row() == 1500
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    view.resize(800, 400)
    settle(view)
    assert view._ends[-1] == total_height(3000)
    assert view.verticalScrollBar().value() == view.verticalScrollBar().maximum()


def test_append_during_resize():
    view, model, _ = make(4000)
    view.doItemsLayout()
    add(model, 50)
    settle(view)
    assert len(view._ends) == 4050 and view._ends[-1] == total_height(4050)


def test_selection_and_keyboard():
    view, model, _ = make(300)
    view.setSelection(QRect(QPoint(5, 5), QPoint(9, 70)), QItemSelectionModel.ClearAndSelect)
    assert sorted(i.row() for i in view.selectedIndexes()) == [0, 1, 2, 3]
    view.setSelection(QRect(QPoint(5, 70), QPoint(9, 5)), QItemSelectionModel.ClearAndSelect)
    assert sorted(i.row() for i in view.selectedIndexes()) == [0, 1, 2, 3]
    view.setCurrentIndex(model.index(10, 0))
    keys = lambda action: view.moveCursor(action, None).row()
    assert keys(QAbstractItemView.MoveDown) == 11
    assert keys(QAbstractItemView.MoveUp) == 9
    assert keys(QAbstractItemView.MoveHome) == 0
    assert keys(QAbstractItemView.MoveEnd) == 299
    assert keys(QAbstractItemView.MovePageDown) > 20
    assert keys(QAbstractItemView.MovePageUp) == 0


def test_without_word_wrap():
    view, model, delegate = make(200)
    delegate.word_wrap = False
    view.scheduleDelayedItemsLayout()
    app.processEvents()
    settle(view)
    assert view.horizontalScrollBar().maximum() == 3000 - view.viewport().width()


def test_live_thread_already_deleted():
    """La captura que acaba sola no debe impedir volver a conectar ni cerrar la ventana."""
    import log_viewer_qt
    from PySide6.QtCore import QThread
    from shiboken6 import delete

    window = log_viewer_qt.MainWindow()
    window.live_thread = QThread(window)
    delete(window.live_thread)
    window.stop_live()
    assert window.live_thread is None

    # Cerrar con una consulta a adb en marcha espera a que termine.
    window._adb_status_thread = QThread(window)
    window._adb_status_thread.start()
    window.close()
    assert not window._adb_status_thread.isRunning()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok", name)

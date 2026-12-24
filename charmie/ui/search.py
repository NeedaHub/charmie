# -*- coding: utf-8 -*-
import re

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QKeySequence, QPainter, QPen, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton

from charmie.formatting import search_count_text
from charmie.themes import theme_qcolor


class SearchGlyph(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(theme_qcolor("#8FD7FF"), 1.8)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRect(3, 3, 8, 8))
        painter.drawLine(10, 10, 14, 14)


class FloatingSearchBar(QFrame):
    def __init__(self, parent, placeholder="Buscar...", on_text=None, on_prev=None, on_next=None, on_close=None):
        super().__init__(parent)
        self.setObjectName("FloatingSearchBar")
        self.setStyleSheet(
            "QFrame#FloatingSearchBar { background: rgba(38, 40, 44, 218); border: none; border-radius: 18px; }"
            "QLineEdit { background: rgba(255, 255, 255, 18); border: none; border-radius: 12px; "
            "padding: 5px 10px; color: #F4F7FA; font-family: Segoe UI Variable, Segoe UI; font-size: 10pt; "
            "selection-background-color: #2A6F8F; }"
            "QPushButton { background: rgba(255, 255, 255, 18); border: none; border-radius: 11px; "
            "color: #C9D1D9; font-family: Segoe UI; font-size: 10pt; font-weight: 700; padding: 0; }"
            "QPushButton:hover { background: rgba(78, 201, 176, 70); color: #FFFFFF; }"
            "QLabel { color: #8B949E; font-family: Segoe UI; font-size: 8pt; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(4)
        layout.addWidget(SearchGlyph())
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setMinimumWidth(155)
        self.edit.setMaximumWidth(230)
        self.edit.textChanged.connect(lambda text: on_text(text) if on_text else None)
        self.edit.returnPressed.connect(lambda: on_next() if on_next else None)
        layout.addWidget(self.edit)
        self.count_label = QLabel("")
        self.count_label.setMinimumWidth(34)
        layout.addWidget(self.count_label)
        self.match_case_btn = self._option_button("Aa", "Distinguir mayúsculas/minúsculas")
        self.whole_word_btn = self._option_button("W", "Solo palabra completa")
        self.regex_btn = self._option_button(".*", "Expresión regular")
        for btn in (self.match_case_btn, self.whole_word_btn, self.regex_btn):
            btn.toggled.connect(lambda _checked=False: on_text(self.edit.text()) if on_text else None)
            layout.addWidget(btn)
        for text, cb, tip in (("↑", on_prev, "Anterior"), ("↓", on_next, "Siguiente"), ("×", on_close, "Cerrar")):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setFixedSize(22, 22)
            btn.clicked.connect(lambda _checked=False, fn=cb: fn() if fn else self.hide())
            layout.addWidget(btn)
        self.hide()

    def _option_button(self, text, tip):
        btn = QPushButton(text)
        btn.setToolTip(tip)
        btn.setCheckable(True)
        btn.setFixedHeight(22)
        btn.setMinimumWidth(24)
        btn.setStyleSheet(
            "QPushButton { font-size: 8pt; font-weight: 700; }"
            "QPushButton:checked { background: rgba(78, 201, 176, 95); color: #FFFFFF; }"
        )
        return btn

    def options(self):
        return {
            "match_case": self.match_case_btn.isChecked(),
            "whole_word": self.whole_word_btn.isChecked(),
            "regex": self.regex_btn.isChecked(),
        }

    def show_and_focus(self):
        self.show()
        self.raise_()
        self.edit.setFocus()
        self.edit.selectAll()

    def set_count(self, text):
        self.count_label.setText(text or "")


def install_text_search(owner, text_edit, placeholder="buscar..."):
    state = {"matches": 0, "pos": 0}

    def count_matches(query):
        if not query:
            return 0
        return search_count_text(text_edit.toPlainText(), query, **bar.options())

    def find_next(backward=False):
        query = bar.edit.text()
        if not query:
            bar.set_count("")
            return
        opts = bar.options()
        flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlags()
        if opts["match_case"]:
            flags |= QTextDocument.FindCaseSensitively
        if opts["whole_word"] and not opts["regex"]:
            flags |= QTextDocument.FindWholeWords
        if opts["regex"]:
            try:
                matches = list(re.finditer(query, text_edit.toPlainText(), 0 if opts["match_case"] else re.IGNORECASE))
            except re.error:
                bar.set_count("regex")
                return
            if not matches:
                bar.set_count("0/0")
                return
            state["pos"] = (state["pos"] - 1 if backward else state["pos"] + 1) % len(matches)
            m = matches[state["pos"]]
            cursor = text_edit.textCursor()
            cursor.setPosition(m.start())
            cursor.setPosition(m.end(), QTextCursor.KeepAnchor)
            text_edit.setTextCursor(cursor)
            text_edit.ensureCursorVisible()
            bar.set_count(f"{state['pos'] + 1}/{len(matches)}")
            return
        if not text_edit.find(query, flags):
            cursor = text_edit.textCursor()
            cursor.movePosition(QTextCursor.End if backward else QTextCursor.Start)
            text_edit.setTextCursor(cursor)
            text_edit.find(query, flags)
        state["matches"] = count_matches(query)
        if state["matches"]:
            state["pos"] = max(1, min(state["matches"], state["pos"] + (-1 if backward else 1)))
            bar.set_count(f"{state['pos']}/{state['matches']}")
        else:
            bar.set_count("0/0")

    def changed(query):
        state["matches"] = count_matches(query)
        state["pos"] = 0
        bar.set_count(f"0/{state['matches']}" if query else "")

    def close():
        bar.edit.clear()
        bar.hide()
        text_edit.setFocus()

    bar = FloatingSearchBar(
        text_edit,
        placeholder,
        on_text=changed,
        on_prev=lambda: find_next(True),
        on_next=lambda: find_next(False),
        on_close=close,
    )

    def position():
        bar.adjustSize()
        bar.move(max(10, int((text_edit.width() - bar.width()) / 2)), 10)
        bar.raise_()

    def show():
        position()
        bar.show_and_focus()

    text_edit.installEventFilter(owner)
    owner._text_search_bars = getattr(owner, "_text_search_bars", [])
    owner._text_search_bars.append((text_edit, bar, position))
    QShortcut(QKeySequence.Find, text_edit, activated=show)
    return bar, show

# -*- coding: utf-8 -*-
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QPlainTextEdit, QVBoxLayout

from charmie.engine.barcodes import visible_controls


class ExplainDialog(QDialog):
    def __init__(self, parent, rec, summary, details):
        super().__init__(parent)
        self.setWindowTitle("Explicar log")
        self.resize(680, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        event_label = QLabel(rec.get("event") or "Sin evento")
        event_label.setStyleSheet("font-family: Consolas; font-size: 14pt; font-weight: 700; color: #C586C0;")
        layout.addWidget(event_label)

        fecha = rec.get("fecha", "")
        level = rec.get("level", "")
        level_color = {"ERROR": "#F44747", "WARN": "#CE9178", "INFO": "#4EC9B0",
                       "DEBUG": "#569CD6"}.get(level, "#808080")
        meta_label = QLabel(f"<span style='color:#808080'>{fecha}</span>"
                            f"  <span style='color:{level_color}'>{level}</span>")
        meta_label.setStyleSheet("font-family: Consolas; font-size: 9pt;")
        layout.addWidget(meta_label)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setStyleSheet("color: #3F3F46;")
        layout.addWidget(separator)

        layout.addWidget(self._section("¿Qué es?"))
        summary_label = QLabel(summary or "Sin descripción disponible.")
        summary_label.setStyleSheet("font-family: Segoe UI; font-size: 10pt; color: #D4D4D4;")
        summary_label.setWordWrap(True)
        layout.addWidget(summary_label)

        if details:
            layout.addWidget(self._section("¿Qué está pasando?"))
            for detail in details:
                detail_label = QLabel(f"• {detail}")
                detail_label.setStyleSheet("font-family: Segoe UI; font-size: 9pt; color: #C8C8C8;")
                detail_label.setWordWrap(True)
                layout.addWidget(detail_label)

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setStyleSheet("color: #3F3F46;")
        layout.addWidget(separator)
        layout.addWidget(self._section("Mensaje original"))

        message = QPlainTextEdit()
        message.setReadOnly(True)
        message.setFont(QFont("Consolas", 9))
        message.setMaximumHeight(120)
        message.setPlainText(visible_controls(rec.get("message") or rec.get("raw", "")))
        layout.addWidget(message)
        layout.addStretch(1)
        # Con explicaciones largas la altura fija recortaba los textos.
        needed = layout.totalHeightForWidth(self.width())
        if needed > self.height():
            self.resize(self.width(), min(needed, 860))

    def _section(self, text):
        label = QLabel(text)
        label.setStyleSheet("font-family: Consolas; font-size: 9pt; font-weight: 700; color: #9CDCFE;")
        return label

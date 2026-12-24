# -*- coding: utf-8 -*-
import json
import re

from PySide6.QtGui import QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from charmie.themes import theme_qcolor
from charmie.ui.search import install_text_search


def json_status(obj):
    if not isinstance(obj, dict):
        return "neutral"
    error_val = obj.get("error")
    msg_error = obj.get("msgError", "")
    if msg_error and str(msg_error).strip().lower() not in ("null", "none", "", "0"):
        return "error"
    if error_val is not None:
        try:
            if float(error_val) != 0:
                return "error"
        except (TypeError, ValueError):
            if str(error_val).strip() not in ("", "0", "null", "none", "false"):
                return "error"
    return "ok"


class JsonHighlighter(QSyntaxHighlighter):
    TOKEN_RE = re.compile(
        r'"(?:[^"\\]|\\.)*"'
        r'|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
        r'|(true|false|null)'
        r'|([{}\[\],:])'
    )

    def __init__(self, parent):
        super().__init__(parent)

        def fmt(color, bold=False):
            text_format = QTextCharFormat()
            text_format.setForeground(color)
            if bold:
                text_format.setFontWeight(700)
            return text_format

        self._key_fmt = fmt(theme_qcolor("#9CDCFE"))
        self._str_fmt = fmt(theme_qcolor("#CE9178"))
        self._num_fmt = fmt(theme_qcolor("#B5CEA8"))
        self._bool_fmt = fmt(theme_qcolor("#569CD6"))
        self._null_fmt = fmt(theme_qcolor("#808080"))
        self._punct_fmt = fmt(theme_qcolor("#808080"))

    def highlightBlock(self, text):
        for match in self.TOKEN_RE.finditer(text):
            token = match.group(0)
            start = match.start()
            length = len(token)
            if token.startswith('"'):
                rest = text[match.end():].lstrip()
                text_format = self._key_fmt if rest.startswith(":") else self._str_fmt
            elif match.group(1) is not None:
                text_format = self._num_fmt
            elif match.group(2) is not None:
                text_format = self._null_fmt if token == "null" else self._bool_fmt
            else:
                text_format = self._punct_fmt
            self.setFormat(start, length, text_format)


class JsonDialog(QDialog):
    def __init__(self, parent, title, value):
        super().__init__(parent)
        self.setWindowTitle(title or "JSON")
        self.resize(820, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        pretty = json.dumps(value, indent=2, ensure_ascii=False) if value is not None else ""

        # ── Header ────────────────────────────────────────────────────────────
        header = QFrame()
        header.setStyleSheet("background: #2D2D30; padding: 0;")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 8, 14, 8)

        if isinstance(value, list):
            status_txt = f"[ ]  Array · {len(value)} elemento{'s' if len(value) != 1 else ''}"
            status_col = "#DCDCAA"
        else:
            status = json_status(value) if isinstance(value, dict) else "neutral"
            status_txt = {"ok": "✓  OK", "error": "✗  ERROR", "neutral": "{ }  Objeto"}[status]
            status_col = {"ok": "#4EC9B0", "error": "#F44747", "neutral": "#DCDCAA"}[status]

        status_label = QLabel(status_txt)
        status_label.setStyleSheet(
            f"color: {status_col}; font-family: Consolas; font-size: 11pt; font-weight: 700;"
        )
        header_layout.addWidget(status_label)

        if isinstance(value, dict):
            msg_err = value.get("msgError", "")
            error_val = value.get("error", "")
            if msg_err != "" or error_val != "":
                info_label = QLabel(f"   msgError: {msg_err!r}   error: {error_val}")
                info_label.setStyleSheet("color: #808080; font-family: Consolas; font-size: 8pt;")
                header_layout.addWidget(info_label)

        header_layout.addStretch(1)

        copy_btn = QPushButton("⎘ Copiar")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(pretty))
        header_layout.addWidget(copy_btn)
        layout.addWidget(header)

        # ── Editor ────────────────────────────────────────────────────────────
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setFont(QFont("Consolas", 10))
        text.setPlainText(pretty)
        JsonHighlighter(text.document())
        self.json_search_bar, self.show_json_search = install_text_search(self, text, "buscar en JSON...")
        layout.addWidget(text)

        # ── Footer (solo para objetos con campos de estado conocidos) ─────────
        if isinstance(value, dict):
            keys_of_interest = ["error", "msgError", "erroresValidacion", "codErr", "msgErr"]
            footer_items = [(k, value[k]) for k in keys_of_interest if k in value]
            if footer_items:
                footer = QFrame()
                footer.setStyleSheet("background: #252526;")
                footer_layout = QHBoxLayout(footer)
                footer_layout.setContentsMargins(10, 4, 10, 4)
                for key, val in footer_items:
                    lbl = QLabel(f"<span style='color:#808080'>{key}:</span> <b style='color:#9CDCFE'>{val}</b>")
                    lbl.setStyleSheet("font-family: Consolas; font-size: 8pt;")
                    footer_layout.addWidget(lbl)
                footer_layout.addStretch(1)
                layout.addWidget(footer)

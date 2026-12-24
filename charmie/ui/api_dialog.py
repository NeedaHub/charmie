# -*- coding: utf-8 -*-
import json
import shlex

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QGraphicsDropShadowEffect,
    QSizePolicy,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from charmie.formatting import api_time_label, endpoint_display, endpoint_params, status_text_and_color
from charmie.ui.json_view import JsonHighlighter
from charmie.ui.search import install_text_search
from charmie.ui.window_chrome import WindowControlButton, enable_native_resize, native_hit_test


class CopyIconButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FloatingCopy")
        self.setFixedSize(34, 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setText("")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self.underMouse() or self.isDown():
            rect = self.rect().adjusted(3, 3, -3, -3)
            bg = QColor(255, 255, 255, 28 if not self.isDown() else 42)
            border = QColor(255, 255, 255, 58 if not self.isDown() else 82)
            painter.setPen(QPen(border, 1))
            painter.setBrush(bg)
            painter.drawRoundedRect(QRectF(rect), 7, 7)

        icon_pen = QPen(QColor("#AAB4C0"), 1.45)
        icon_pen.setJoinStyle(Qt.RoundJoin)
        icon_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(icon_pen)
        painter.setBrush(QColor(255, 255, 255, 8))

        # Icono copy tipo "dos hojas" sin depender de fuentes ni emojis.
        painter.drawRoundedRect(QRectF(13.0, 10.0, 10.5, 13.5), 1.8, 1.8)
        painter.drawRoundedRect(QRectF(10.0, 7.0, 10.5, 13.5), 1.8, 1.8)


class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.line_number_area = LineNumberArea(self)
        self.copy_button = None
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.update_line_number_area_width()

    def set_copy_button(self, button):
        self.copy_button = button
        button.setParent(self)
        button.raise_()
        self._position_copy_button()

    def _position_copy_button(self):
        if self.copy_button is None:
            return
        margin = 14
        self.copy_button.move(
            self.width() - self.copy_button.width() - margin,
            margin,
        )

    def line_number_area_width(self):
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 18 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_number_area_width(self):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect, dy):
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))
        self._position_copy_button()

    def line_number_area_paint_event(self, event):
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#101214"))
        painter.setFont(QFont("Cascadia Mono", 9))
        painter.setPen(QColor("#6B7280"))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 8,
                    self.fontMetrics().height(),
                    Qt.AlignRight,
                    number,
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1


class ApiDialog(QDialog):
    def __init__(self, parent, call, on_go_log=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.call = call
        self.on_go_log = on_go_log
        self._chrome_title_bar = None
        self.setWindowTitle(self._dialog_title(call))
        self.resize(1040, 740)
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_title_bar(call))
        layout.addWidget(self._build_header(call))

        params = endpoint_params(call.get("endpoint", ""))
        if params:
            layout.addWidget(self._build_params(params))

        tabs = QTabWidget()
        tabs.setObjectName("ApiTabs")
        tabs.addTab(self._payload_tab(call, "request"), "Request")
        tabs.addTab(self._payload_tab(call, "response"), "Response")
        layout.addWidget(tabs, 1)
        enable_native_resize(self)

    def _apply_style(self):
        self.setStyleSheet("""
            QDialog { background: #1E1E1E; }
            QFrame#ApiTitleBar {
                background: #181818;
                border-bottom: 1px solid #2B2B2B;
            }
            QFrame#ApiHeader {
                background: #202124;
                border-bottom: 1px solid #3F3F46;
            }
            QLabel#Endpoint {
                color: #D4D4D4;
                font-family: Cascadia Mono, Consolas;
                font-size: 12pt;
                font-weight: 700;
            }
            QLabel#ApiMeta {
                color: #8B949E;
                font-family: Consolas;
                font-size: 8pt;
            }
            QLabel#TitleEndpoint {
                color: #D4D4D4;
                font-family: Cascadia Mono, Consolas;
                font-size: 10pt;
                font-weight: 700;
            }
            QLabel#SectionTitle {
                color: #9CDCFE;
                font-family: Segoe UI;
                font-size: 8pt;
                font-weight: 700;
            }
            QFrame#ParamsFrame {
                background: #1E1E1E;
                border-bottom: 1px solid #34343A;
            }
            QTabWidget::pane {
                border: 0;
                background: #1E1E1E;
            }
            QTabBar::tab {
                background: #1E1E1E;
                color: #8B949E;
                padding: 10px 24px;
                border: 0;
                font-family: Segoe UI;
                font-weight: 700;
            }
            QTabBar::tab:selected {
                color: #4EC9B0;
                border-bottom: 2px solid #4EC9B0;
            }
            QTabBar::tab:hover {
                color: #D4D4D4;
                background: #202124;
            }
            QTableWidget {
                background: #1E1E1E;
                color: #D4D4D4;
                border: 1px solid #34343A;
                gridline-color: #34343A;
                selection-background-color: #264F78;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QHeaderView::section {
                background: #202124;
                color: #8B949E;
                border: 0;
                border-bottom: 1px solid #34343A;
                padding: 8px;
                font-family: Segoe UI;
                font-weight: 700;
            }
            QPlainTextEdit#BodyEditor {
                background: #101214;
                color: #D4D4D4;
                border: 1px solid #2A3038;
                border-radius: 9px;
                padding: 16px 16px 16px 8px;
                selection-background-color: #264F78;
                font-family: Cascadia Mono, JetBrains Mono, Consolas;
                font-size: 10pt;
                line-height: 135%;
            }
            QPushButton#PrimaryButton,
            QPushButton#SecondaryButton,
            QPushButton#FloatingCopy {
                border-radius: 6px;
                padding: 7px 12px;
                font-family: Segoe UI;
                font-weight: 700;
            }
            QPushButton#PrimaryButton {
                background: #4EC9B0;
                color: #101214;
                border: 0;
            }
            QPushButton#PrimaryButton:hover { background: #9CDCFE; }
            QPushButton#SecondaryButton {
                background: #202124;
                color: #D4D4D4;
                border: 1px solid #34343A;
            }
            QPushButton#SecondaryButton:hover {
                border-color: #4EC9B0;
                color: #4EC9B0;
            }
            QPushButton#FloatingCopy {
                background: transparent;
                border: 0;
                padding: 0;
            }
            QPushButton#FloatingCopy:hover {
                background: transparent;
            }
        """)

    def _dialog_title(self, call):
        method = (call.get("method") or "?").upper()
        endpoint = endpoint_display(call.get("endpoint", ""))
        status, _ = status_text_and_color(call)
        return f"{method} {endpoint} · {status}"

    def _build_title_bar(self, call):
        bar = QFrame()
        bar.setObjectName("ApiTitleBar")
        bar.setFixedHeight(34)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 0, 0, 0)
        layout.setSpacing(8)

        status, status_color = status_text_and_color(call)
        method = (call.get("method") or "?").upper()
        endpoint = call.get("endpoint", "")
        duration = call.get("duration", "")
        method_colors = {"GET": "#61AFFE", "POST": "#4EC9B0", "PUT": "#CE9178", "DELETE": "#F44747", "PATCH": "#DCDCAA"}

        method_label = QLabel(method)
        method_label.setStyleSheet(
            f"color: {method_colors.get(method, '#808080')}; "
            "font-family: Cascadia Mono, Consolas; font-size: 10pt; font-weight: 800;"
        )
        layout.addWidget(method_label)

        endpoint_label = QLabel(endpoint_display(endpoint))
        endpoint_label.setObjectName("TitleEndpoint")
        endpoint_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(endpoint_label, 1)

        status_label = QLabel(status)
        status_label.setStyleSheet(f"color: {status_color.name()}; font-family: Cascadia Mono, Consolas; font-size: 10pt; font-weight: 800;")
        layout.addWidget(status_label)
        if duration:
            duration_label = QLabel(duration)
            duration_label.setObjectName("ApiMeta")
            layout.addWidget(duration_label)

        self.max_btn = WindowControlButton("max", "Maximizar", self)
        self.max_btn.clicked.connect(self._toggle_max_restore)
        close_btn = WindowControlButton("close", "Cerrar", self)
        close_btn.clicked.connect(self.close)
        layout.addWidget(self.max_btn)
        layout.addWidget(close_btn)

        self._chrome_title_bar = bar
        return bar

    def _toggle_max_restore(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_maximize_button()

    def _update_maximize_button(self):
        if hasattr(self, "max_btn"):
            maximized = self.isMaximized()
            self.max_btn.kind = "restore" if maximized else "max"
            self.max_btn.setToolTip("Restaurar" if maximized else "Maximizar")
            self.max_btn.update()

    def nativeEvent(self, event_type, message):
        result = native_hit_test(self, message, self._chrome_title_bar)
        if result is not None:
            return True, result
        return super().nativeEvent(event_type, message)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self._update_maximize_button()

    def _build_header(self, call):
        header = QFrame()
        header.setObjectName("ApiHeader")
        actions = QHBoxLayout(header)
        actions.setContentsMargins(16, 8, 16, 8)
        actions.setSpacing(8)
        start_fecha = call.get("start_fecha", "")
        time_label = QLabel(f"Hora: {api_time_label(start_fecha)}" if start_fecha else "")
        time_label.setObjectName("ApiMeta")
        actions.addWidget(time_label)
        actions.addStretch(1)

        go_log_btn = QPushButton("Ir al log")
        go_log_btn.setObjectName("SecondaryButton")
        go_log_btn.setEnabled(call.get("start_idx") is not None and self.on_go_log is not None)
        go_log_btn.clicked.connect(self._go_to_log)
        actions.addWidget(go_log_btn)

        curl_btn = QPushButton("Copiar cURL")
        curl_btn.setObjectName("PrimaryButton")
        curl_btn.clicked.connect(self.copy_curl)
        actions.addWidget(curl_btn)
        return header

    def _build_params(self, params):
        frame = QFrame()
        frame.setObjectName("ParamsFrame")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(6)
        title = QLabel(f"Parámetros URL ({len(params)})")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)
        table = QTableWidget(len(params), 2)
        table.setHorizontalHeaderLabels(["Parámetro", "Valor"])
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        table.setMaximumHeight(min(len(params) * 28 + 36, 150))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for row, (key, value) in enumerate(params):
            table.setItem(row, 0, QTableWidgetItem(key))
            table.setItem(row, 1, QTableWidgetItem(value))
        layout.addWidget(table)
        return frame

    def _payload_tab(self, call, side):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)

        if side == "request":
            headers = call.get("request_headers", [])
            payload = call.get("request_json")
            payload_text = ""
        else:
            headers = call.get("response_headers", [])
            payload = call.get("response_json")
            payload_text = call.get("response_text", "")

        headers_label = QLabel("Headers")
        headers_label.setObjectName("SectionTitle")
        layout.addWidget(headers_label)
        if headers:
            headers_table = QTableWidget(len(headers), 2)
            headers_table.setHorizontalHeaderLabels(["Header", "Valor"])
            headers_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
            headers_table.setMaximumHeight(min(len(headers) * 28 + 36, 170))
            headers_table.verticalHeader().setVisible(False)
            headers_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            for row, (key, value) in enumerate(headers):
                headers_table.setItem(row, 0, QTableWidgetItem(key))
                headers_table.setItem(row, 1, QTableWidgetItem(value))
            layout.addWidget(headers_table)
        else:
            no_headers = QLabel("Sin headers registrados")
            no_headers.setObjectName("ApiMeta")
            layout.addWidget(no_headers)

        body_label = QLabel("Body")
        body_label.setObjectName("SectionTitle")
        layout.addWidget(body_label)

        text = CodeEditor()
        text.setObjectName("BodyEditor")
        text.setReadOnly(True)
        text.setFont(QFont("Cascadia Mono", 10))
        text.setTabStopDistance(text.fontMetrics().horizontalAdvance(" ") * 4)
        if payload and payload.get("value") is not None:
            text.setPlainText(json.dumps(payload["value"], indent=2, ensure_ascii=False))
            JsonHighlighter(text.document())
        elif payload and payload.get("text"):
            text.setPlainText(payload["text"])
        elif payload_text:
            text.setPlainText(payload_text)
        else:
            text.setPlainText("Sin body registrado")
        install_text_search(self, text, f"buscar en {side}...")

        copy_btn = CopyIconButton()
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(text.toPlainText()))
        shadow = QGraphicsDropShadowEffect(copy_btn)
        shadow.setBlurRadius(10)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 75))
        copy_btn.setGraphicsEffect(shadow)
        text.set_copy_button(copy_btn)
        layout.addWidget(text, 1)
        return widget

    def _go_to_log(self):
        if self.on_go_log is not None:
            self.on_go_log(self.call)

    def copy_curl(self):
        QApplication.clipboard().setText(self._curl_text())

    def _curl_text(self):
        method = (self.call.get("method") or "GET").upper()
        endpoint = self.call.get("endpoint") or ""
        url = endpoint if endpoint.startswith(("http://", "https://")) else f"https://{endpoint}"
        parts = ["curl", "-X", method, shlex.quote(url)]
        for key, value in self.call.get("request_headers", []) or []:
            parts.extend(["-H", shlex.quote(f"{key}: {value}")])
        payload = self.call.get("request_json") or {}
        body = ""
        if payload.get("value") is not None:
            body = json.dumps(payload["value"], ensure_ascii=False)
        elif payload.get("text"):
            body = payload.get("text", "")
        if body:
            parts.extend(["--data-raw", shlex.quote(body)])
        return " \\\n  ".join(parts)

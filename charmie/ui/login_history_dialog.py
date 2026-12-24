# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from charmie.themes import theme_qcolor


class SessionStateHelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Estados de sesión")
        self.resize(620, 440)
        self.setMinimumSize(520, 360)
        self._apply_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        body = QVBoxLayout()
        body.setContentsMargins(18, 16, 18, 18)
        body.setSpacing(10)
        root.addLayout(body, 1)

        states = [
            ("Activa", "Login correcto detectado y la sesión sigue abierta.", "active"),
            ("Activa recuperada", "No aparece el login inicial en este log, pero la app ya estaba autenticada y el usuario se ha inferido por llamadas operativas o datos enviados al backend.", "recovered"),
            ("Vuelta a login", "La app volvió a una pantalla de acceso. Suele marcar fin de sesión operativo.", "neutral"),
            ("Sesión no válida", "Se detectó una señal de sesión caducada, rechazada o sin autorización válida.", "warning"),
            ("Logout confirmado", "El backend confirmó el cierre de sesión.", "neutral"),
        ]
        for title, description, kind in states:
            body.addWidget(self._state_row(title, description, kind))
        body.addStretch(1)

        footer = QHBoxLayout()
        footer.setContentsMargins(18, 0, 18, 18)
        footer.addStretch(1)
        close_btn = QPushButton("Cerrar")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _apply_style(self):
        self.setStyleSheet("""
            QDialog {
                background: #1E1E1E;
            }
            QFrame#StateHelpHeader {
                background: #2D2D30;
                border-bottom: 1px solid #3F3F46;
            }
            QLabel#StateHelpTitle {
                color: #F8FBFF;
                font-family: Segoe UI;
                font-size: 15pt;
                font-weight: 700;
            }
            QLabel#StateHelpSubtitle {
                color: #8B949E;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QFrame#StateHelpRow {
                background: #202124;
                border: 1px solid #34343A;
                border-radius: 6px;
            }
            QLabel#StateHelpRowTitle {
                color: #D4D4D4;
                font-family: Segoe UI;
                font-size: 10pt;
                font-weight: 700;
            }
            QLabel#StateHelpRowText {
                color: #AAB4C0;
                font-family: Segoe UI;
                font-size: 9pt;
                line-height: 135%;
            }
            QLabel#StateDotActive {
                background: #4EC9B0;
                border-radius: 5px;
            }
            QLabel#StateDotRecovered {
                background: #CE9178;
                border-radius: 5px;
            }
            QLabel#StateDotWarning {
                background: #F44747;
                border-radius: 5px;
            }
            QLabel#StateDotNeutral {
                background: #8B949E;
                border-radius: 5px;
            }
            QPushButton#PrimaryButton {
                background: #4EC9B0;
                color: #101214;
                border: 0;
                border-radius: 6px;
                padding: 8px 18px;
                font-family: Segoe UI;
                font-weight: 700;
            }
            QPushButton#PrimaryButton:hover {
                background: #9CDCFE;
            }
        """)

    def _build_header(self):
        header = QFrame()
        header.setObjectName("StateHelpHeader")
        layout = QVBoxLayout(header)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(3)
        title = QLabel("Estados de sesión")
        title.setObjectName("StateHelpTitle")
        subtitle = QLabel("Criterios usados para interpretar el ciclo de sesión en los logs.")
        subtitle.setObjectName("StateHelpSubtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)
        return header

    def _state_row(self, title, description, kind):
        row = QFrame()
        row.setObjectName("StateHelpRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(12)

        dot = QLabel()
        dot.setObjectName({
            "active": "StateDotActive",
            "recovered": "StateDotRecovered",
            "warning": "StateDotWarning",
        }.get(kind, "StateDotNeutral"))
        dot.setFixedSize(10, 10)
        layout.addWidget(dot, alignment=Qt.AlignTop)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("StateHelpRowTitle")
        desc_label = QLabel(description)
        desc_label.setObjectName("StateHelpRowText")
        desc_label.setWordWrap(True)
        text_box.addWidget(title_label)
        text_box.addWidget(desc_label)
        layout.addLayout(text_box, 1)
        return row


class LoginHistoryDialog(QDialog):
    def __init__(self, parent, facade, history, current_user):
        super().__init__(parent)
        self.facade = facade
        self.history = list(history or [])
        self.current_user = current_user or ""
        self.metric_values = {}
        self.setWindowTitle("Histórico de inicios de sesión")
        self.resize(900, 560)
        self.setMinimumSize(760, 460)
        self._apply_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QVBoxLayout()
        body.setContentsMargins(18, 16, 18, 18)
        body.setSpacing(14)
        root.addLayout(body, 1)

        self.active_session = self._active_session()
        body.addWidget(self._build_summary())
        body.addWidget(self._build_table(), 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._populate)
        self.timer.start(1000)
        self._populate()

    def _refresh_source_state(self):
        self.history = list(getattr(self.facade.engine, "login_history", []) or [])
        self.current_user = getattr(self.facade.engine, "current_session_user", "") or ""
        self.active_session = self._active_session()

    def _apply_style(self):
        self.setStyleSheet("""
            QDialog {
                background: #1E1E1E;
            }
            QFrame#LoginHeader {
                background: #2D2D30;
                border-bottom: 1px solid #3F3F46;
            }
            QLabel#LoginTitle {
                color: #F8FBFF;
                font-family: Segoe UI;
                font-size: 15pt;
                font-weight: 700;
            }
            QLabel#LoginSubtitle,
            QLabel#LoginMuted {
                color: #8B949E;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QFrame#MetricCard {
                background: #202124;
                border: 1px solid #34343A;
                border-radius: 6px;
            }
            QLabel#MetricLabel {
                color: #8B949E;
                font-family: Segoe UI;
                font-size: 8pt;
            }
            QLabel#MetricValue {
                color: #D4D4D4;
                font-family: Segoe UI;
                font-size: 13pt;
                font-weight: 700;
            }
            QLabel#MetricAccent {
                color: #4EC9B0;
                font-family: Segoe UI;
                font-size: 13pt;
                font-weight: 700;
            }
            QPushButton#HelpButton {
                background: transparent;
                border: 1px solid #34343A;
                border-radius: 12px;
                color: #8B949E;
                font-family: Segoe UI;
                font-weight: 700;
            }
            QPushButton#HelpButton:hover {
                color: #4EC9B0;
                border-color: #4EC9B0;
            }
            QTableWidget#LoginTable {
                background: #202124;
                color: #D4D4D4;
                border: 1px solid #34343A;
                border-radius: 6px;
                gridline-color: #34343A;
                selection-background-color: #264F78;
                selection-color: #D4D4D4;
                alternate-background-color: #252526;
                font-family: Segoe UI;
                font-size: 9pt;
            }
            QTableWidget#LoginTable::item {
                padding: 8px 10px;
                border-bottom: 1px solid #34343A;
            }
            QTableWidget#LoginTable::item:selected {
                background: #264F78;
            }
            QHeaderView::section {
                background: #252526;
                color: #8B949E;
                border: 0;
                border-bottom: 1px solid #34343A;
                padding: 9px 10px;
                font-family: Segoe UI;
                font-size: 8pt;
                font-weight: 700;
            }
        """)

    def _build_header(self):
        header = QFrame()
        header.setObjectName("LoginHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(3)
        title = QLabel("Histórico de inicios de sesión")
        title.setObjectName("LoginTitle")
        subtitle = QLabel("Sesiones detectadas desde llamadas de login, recuperación de contexto y vuelta a acceso.")
        subtitle.setObjectName("LoginSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        layout.addLayout(title_box, 1)

        help_btn = QPushButton("?")
        help_btn.setObjectName("HelpButton")
        help_btn.setToolTip("Qué significa cada estado")
        help_btn.setFixedSize(26, 26)
        help_btn.clicked.connect(self.show_state_help)
        layout.addWidget(help_btn, alignment=Qt.AlignTop)
        return header

    def _build_summary(self):
        panel = QWidget()
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        active = self.active_session
        user = active.get("user") if active else (self.current_user or "Sin sesión")
        state = "Activa" if active else "Sin sesión activa"
        duration = self._active_session_duration(active.get("start", "")) if active else "-"

        layout.addWidget(self._metric_card("user", "Usuario actual", user, accent=bool(active)), 2)
        layout.addWidget(self._metric_card("state", "Estado", state, accent=bool(active)), 1)
        layout.addWidget(self._metric_card("duration", "Duración actual", duration, accent=bool(active)), 1)
        layout.addWidget(self._metric_card("count", "Sesiones", str(len(self.history)), accent=False), 1)
        return panel

    def _metric_card(self, key, label, value, accent=False):
        card = QFrame()
        card.setObjectName("MetricCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)
        label_widget = QLabel(label)
        label_widget.setObjectName("MetricLabel")
        value_widget = QLabel(str(value or "-"))
        value_widget.setObjectName("MetricAccent" if accent else "MetricValue")
        value_widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
        value_widget.setWordWrap(True)
        self.metric_values[key] = value_widget
        layout.addWidget(label_widget)
        layout.addWidget(value_widget)
        return card

    def _update_summary(self):
        active = self.active_session
        values = {
            "user": active.get("user") if active else (self.current_user or "Sin sesión"),
            "state": "Activa" if active else "Sin sesión activa",
            "duration": self._active_session_duration(active.get("start", "")) if active else "-",
            "count": str(len(self.history)),
        }
        for key, value in values.items():
            label = self.metric_values.get(key)
            if label is not None:
                label.setText(str(value or "-"))
                accent = bool(active) and key != "count"
                label.setObjectName("MetricAccent" if accent else "MetricValue")
                label.style().unpolish(label)
                label.style().polish(label)

    def _build_table(self):
        self.table = QTableWidget()
        self.table.setObjectName("LoginTable")
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Usuario", "Inicio", "Fin", "Duración", "Estado"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignCenter)
        self.table.verticalHeader().setDefaultSectionSize(38)
        return self.table

    def _active_session(self):
        return next((item for item in reversed(self.history) if not item.get("end")), None)

    def _populate(self):
        self._refresh_source_state()
        self._update_summary()
        rows = list(reversed(self.history))
        if not rows:
            self.table.setRowCount(1)
            empty = QTableWidgetItem("Aún no se ha detectado ningún login correcto.")
            empty.setForeground(theme_qcolor("#8B949E"))
            self.table.setItem(0, 0, empty)
            for col in range(1, 5):
                self.table.setItem(0, col, QTableWidgetItem(""))
            return

        self.table.setRowCount(len(rows))
        for row, session in enumerate(rows):
            active = not session.get("end")
            inferred = bool(session.get("inferred"))
            failed = (session.get("reason") or "").strip().lower() == "login fallido"
            state = (
                "Sesión recuperada" if inferred else
                "Conectado" if active else
                self._login_state_label(session.get("reason") or "Finalizado")
            )
            values = [
                session.get("user", "") or "-",
                self._format_login_fecha(session.get("start", "")),
                "Activo" if active else self._format_login_fecha(session.get("end", "")),
                self._active_session_duration(session.get("start", "")) if active else (session.get("duration") or "-"),
                state,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col == 4:
                    item.setTextAlignment(Qt.AlignCenter)
                item.setForeground(self._item_color(col, active, inferred, failed))
                self.table.setItem(row, col, item)

    def _item_color(self, col, active, inferred, failed=False):
        if failed and col == 4:
            return theme_qcolor("#F44747")
        if inferred and col == 4:
            return theme_qcolor("#CE9178")
        if active and col in (0, 2, 3, 4):
            return theme_qcolor("#4EC9B0")
        if col == 4:
            return theme_qcolor("#8B949E")
        return theme_qcolor("#D4D4D4")

    def show_state_help(self):
        SessionStateHelpDialog(self).exec()

    def _active_session_duration(self, start):
        seconds = self.facade.engine._active_session_seconds(start)
        return self.facade.engine._format_duration_seconds(seconds)

    def _format_login_fecha(self, fecha):
        return self.facade.engine._format_login_fecha(fecha)

    def _login_state_label(self, reason):
        return self.facade.engine._login_state_label(reason)

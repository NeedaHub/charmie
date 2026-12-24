# -*- coding: utf-8 -*-
"""Asistente para crear o ajustar un perfil de app sin escribir el JSON a mano.

La lógica (vista previa, mezcla con el JSON y guardado) está en
``charmie.engine.profile_editing``; aquí solo vive la interfaz.
"""
import html

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from charmie.engine import profile_editing as pe

NO_FIELD = "(ninguno)"
SAMPLE_LIMIT = 40


def _mono():
    font = QFont("Consolas")
    font.setStyleHint(QFont.Monospace)
    font.setPointSize(9)
    return font


def _theme_color(window, key, fallback):
    getter = getattr(window, "_theme_color", None)
    try:
        return getter(key, fallback) if getter else fallback
    except Exception:
        return fallback


def loaded_log_lines(window, limit=SAMPLE_LIMIT):
    """Primeras líneas del log cargado en el visor, tal como venían."""
    lines = []
    for rec in getattr(window, "records", None) or ():
        raw = (rec.get("raw") or "").strip()
        if raw:
            lines.append(raw)
            if len(lines) >= limit:
                break
    return lines


class ProfileEditorDialog(QDialog):
    def __init__(self, parent, data, title, sample_provider=None, save_text="Guardar"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1180, 760)
        self._original = data
        self._sample_provider = sample_provider
        self._error_color = _theme_color(parent, "error", "#F44747")
        self._muted_color = _theme_color(parent, "muted", "#8B9197")
        self._ok_color = _theme_color(parent, "accent", "#54DDC1")
        values = pe.editor_values(data)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(200)
        self._preview_timer.timeout.connect(self.refresh_preview)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_settings(values))
        splitter.addWidget(self._build_format(values))
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([400, 780])
        root.addWidget(splitter, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(save_text)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._fields = []
        self._header_state = {key: label for key, label in values["header_fields"]}
        self._header_order = [key for key, _label in values["header_fields"]]
        self._on_regex_changed()

    # ── construcción ─────────────────────────────────────────────────────────
    def _build_settings(self, values):
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(10)

        general = QGroupBox("App y logs en el dispositivo")
        form = QFormLayout(general)
        self.name_edit = QLineEdit(values["name"])
        self.package_edit = QLineEdit(values["package"])
        self.package_edit.setPlaceholderText("com.ejemplo.miapp")
        self.remote_edit = QLineEdit(values["remote_dir"])
        self.remote_edit.setPlaceholderText("/sdcard/Android/media/…/logs (vacío: logcat)")
        self.glob_edit = QLineEdit(values["file_glob"])
        self.glob_edit.setPlaceholderText("*.log")
        self.today_edit = QLineEdit(values["today_file"])
        self.today_edit.setPlaceholderText("%Y-%m-%d.log")
        self.marker_edit = QLineEdit(values["line_start_marker"])
        self.marker_edit.setPlaceholderText("Texto con el que empieza cada línea (opcional)")
        self.marker_edit.setToolTip(
            "En directo se descartan las líneas que no lo contienen. Déjalo vacío si no hay un texto fijo."
        )
        form.addRow("Nombre", self.name_edit)
        form.addRow("Paquete", self.package_edit)
        form.addRow("Carpeta de logs", self.remote_edit)
        form.addRow("Ficheros de log", self.glob_edit)
        form.addRow("Fichero del día", self.today_edit)
        form.addRow("Inicio de línea", self.marker_edit)
        layout.addWidget(general)

        timestamp = QGroupBox("Marca de tiempo")
        form = QFormLayout(timestamp)
        self.ts_field_combo = QComboBox()
        self.ts_field_combo.setEditable(True)
        self.ts_field_combo.setEditText(values["timestamp_field"])
        self.ts_formats_edit = QPlainTextEdit("\n".join(values["timestamp_formats"]))
        self.ts_formats_edit.setFont(_mono())
        self.ts_formats_edit.setPlaceholderText("Un formato por línea, p. ej. %Y-%m-%d %H:%M:%S")
        self.ts_formats_edit.setFixedHeight(64)
        form.addRow("Campo", self.ts_field_combo)
        form.addRow("Formatos", self.ts_formats_edit)
        layout.addWidget(timestamp)

        http = QGroupBox("Llamadas HTTP")
        form = QFormLayout(http)
        self.http_events_edit = QLineEdit(", ".join(values["http_events"]))
        self.http_events_edit.setPlaceholderText("Evento o etiqueta; varios separados por comas")
        self.http_regex_edit = QLineEdit(values["http_event_regex"])
        self.http_regex_edit.setFont(_mono())
        self.http_regex_edit.setPlaceholderText("(?i)^okhttp")
        form.addRow("Eventos", self.http_events_edit)
        form.addRow("Patrón", self.http_regex_edit)
        layout.addWidget(http)

        header = QGroupBox("Cabecera del visor")
        box = QVBoxLayout(header)
        hint = QLabel("Marca los campos que se muestran arriba y escribe su etiqueta.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.header_table = QTableWidget(0, 2)
        self.header_table.setHorizontalHeaderLabels(["Campo", "Etiqueta"])
        self.header_table.verticalHeader().hide()
        self.header_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.header_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.header_table.setMinimumHeight(150)
        self.header_table.itemChanged.connect(self._on_header_item_changed)
        box.addWidget(self.header_table)
        user_row = QFormLayout()
        self.user_combo = QComboBox()
        self.user_combo.setToolTip("Campo con el usuario de la sesión; abre el historial de sesiones.")
        self._initial_user_field = values["session_user_field"]
        user_row.addRow("Usuario de sesión", self.user_combo)
        box.addLayout(user_row)
        layout.addWidget(header)
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(content)
        scroll.setMinimumWidth(360)
        return scroll

    def _build_format(self, values):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel(
            "Expresión regular de línea. Cada grupo con nombre <code>(?P&lt;campo&gt;…)</code> es un campo; "
            "el grupo <code>event_message</code> lleva el evento y el mensaje."
        ))
        self.regex_edit = QPlainTextEdit(values["regex"])
        self.regex_edit.setFont(_mono())
        self.regex_edit.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.regex_edit.setWordWrapMode(QTextOption.WrapAnywhere)
        self.regex_edit.setFixedHeight(86)
        self.regex_edit.setPlaceholderText(r"^(?P<fecha>\S+ \S+) (?P<nivel>\w) (?P<event_message>.*)$")
        self.regex_edit.textChanged.connect(self._on_regex_changed)
        layout.addWidget(self.regex_edit)

        split_row = QHBoxLayout()
        split_row.addWidget(QLabel("Separación evento / mensaje"))
        self.split_edit = QLineEdit(values["event_message_regex"])
        self.split_edit.setFont(_mono())
        self.split_edit.setPlaceholderText(r"Por defecto: «evento - mensaje»")
        self.split_edit.textChanged.connect(self._schedule_preview)
        split_row.addWidget(self.split_edit, 1)
        layout.addLayout(split_row)

        samples_head = QHBoxLayout()
        samples_head.addWidget(QLabel("Líneas de muestra"))
        samples_head.addStretch(1)
        self.paste_button = QPushButton("Pegar del log cargado")
        self.paste_button.setToolTip("Copia aquí las primeras líneas del log abierto en el visor")
        self.paste_button.clicked.connect(self.paste_loaded_lines)
        self.paste_button.setEnabled(bool(self._sample_provider))
        samples_head.addWidget(self.paste_button)
        layout.addLayout(samples_head)
        self.samples_edit = QPlainTextEdit()
        self.samples_edit.setFont(_mono())
        self.samples_edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.samples_edit.setPlaceholderText("Pega aquí unas líneas reales del log para probar la expresión.")
        self.samples_edit.setFixedHeight(120)
        self.samples_edit.textChanged.connect(self._schedule_preview)
        layout.addWidget(self.samples_edit)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.RichText)
        layout.addWidget(self.status_label)
        self.preview_table = QTableWidget(0, 0)
        self.preview_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.preview_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.preview_table.setFont(_mono())
        self.preview_table.verticalHeader().setDefaultSectionSize(22)
        self.preview_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.preview_table, 1)

        self.ts_formats_edit.textChanged.connect(self._schedule_preview)
        self.ts_field_combo.editTextChanged.connect(self._schedule_preview)
        return panel

    # ── valores ──────────────────────────────────────────────────────────────
    def regex_text(self):
        # El editor es multilínea solo para leer mejor: la expresión es una línea.
        return "".join(self.regex_edit.toPlainText().splitlines()).strip()

    def sample_lines(self):
        return self.samples_edit.toPlainText().splitlines()

    def timestamp_formats(self):
        return [line.strip() for line in self.ts_formats_edit.toPlainText().splitlines() if line.strip()]

    def header_fields(self):
        result = []
        for row in range(self.header_table.rowCount()):
            key_item = self.header_table.item(row, 0)
            label_item = self.header_table.item(row, 1)
            if key_item and key_item.checkState() == Qt.Checked:
                key = key_item.data(Qt.UserRole)
                result.append((key, (label_item.text().strip() if label_item else "") or key))
        return result

    def values(self):
        user = self.user_combo.currentText()
        return {
            "name": self.name_edit.text(),
            "package": self.package_edit.text(),
            "remote_dir": self.remote_edit.text(),
            "file_glob": self.glob_edit.text(),
            "today_file": self.today_edit.text(),
            "regex": self.regex_text(),
            "event_message_regex": self.split_edit.text(),
            "line_start_marker": self.marker_edit.text(),
            "timestamp_field": self.ts_field_combo.currentText().strip(),
            "timestamp_formats": self.timestamp_formats(),
            "http_events": [part.strip() for part in self.http_events_edit.text().split(",") if part.strip()],
            "http_event_regex": self.http_regex_edit.text(),
            "header_fields": self.header_fields(),
            "session_user_field": "" if user == NO_FIELD else user,
        }

    def merged_data(self):
        return pe.merge_editor_values(self._original, self.values())

    # ── reacciones ───────────────────────────────────────────────────────────
    def _schedule_preview(self, *_args):
        self._preview_timer.start()

    def _on_regex_changed(self):
        fields = pe.fields_from_regex(self.regex_text())
        if fields or not self.regex_text():
            if fields != self._fields:
                self._fields = fields
                self._rebuild_field_choices()
        self._schedule_preview()

    def _rebuild_field_choices(self):
        ts_text = self.ts_field_combo.currentText()
        self.ts_field_combo.blockSignals(True)
        self.ts_field_combo.clear()
        self.ts_field_combo.addItems(self._fields)
        self.ts_field_combo.setEditText(ts_text)
        self.ts_field_combo.blockSignals(False)

        user = self.user_combo.currentText() or self._initial_user_field
        self.user_combo.clear()
        choices = list(self._fields)
        if user and user != NO_FIELD and user not in choices:
            choices.append(user)
        self.user_combo.addItems([NO_FIELD] + choices)
        self.user_combo.setCurrentText(user if user in choices else NO_FIELD)

        # Primero los campos que ya están en la cabecera, en su orden; luego el resto.
        keys = [key for key in self._header_order if key in self._header_state]
        keys += [key for key in self._fields if key not in keys]
        self.header_table.blockSignals(True)
        self.header_table.setRowCount(len(keys))
        for row, key in enumerate(keys):
            name = key if key in self._fields else f"{key} (no está en la expresión)"
            key_item = QTableWidgetItem(name)
            key_item.setData(Qt.UserRole, key)
            key_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            key_item.setCheckState(Qt.Checked if key in self._header_state else Qt.Unchecked)
            self.header_table.setItem(row, 0, key_item)
            self.header_table.setItem(row, 1, QTableWidgetItem(self._header_state.get(key, "")))
        self.header_table.blockSignals(False)

    def _on_header_item_changed(self, item):
        key_item = self.header_table.item(item.row(), 0)
        if key_item is None:
            return
        key = key_item.data(Qt.UserRole)
        label_item = self.header_table.item(item.row(), 1)
        if key_item.checkState() == Qt.Checked:
            label = (label_item.text().strip() if label_item else "") or key
            self._header_state[key] = label
            if key not in self._header_order:
                self._header_order.append(key)
            if label_item is not None and not label_item.text().strip():
                self.header_table.blockSignals(True)
                label_item.setText(label)
                self.header_table.blockSignals(False)
        else:
            self._header_state.pop(key, None)

    def paste_loaded_lines(self):
        lines = self._sample_provider() if self._sample_provider else []
        if not lines:
            self.status_label.setText(
                f"<span style='color:{self._muted_color}'>No hay ningún log cargado en el visor.</span>"
            )
            return
        self.samples_edit.setPlainText("\n".join(lines))

    def refresh_preview(self):
        values = self.values()
        result = pe.preview_lines(
            values["regex"], self.sample_lines(),
            event_message_regex=values["event_message_regex"],
            timestamp_field=values["timestamp_field"],
            timestamp_formats=values["timestamp_formats"],
        )
        self._show_status(result)
        self._fill_table(result)
        return result

    def _show_status(self, result):
        parts = []
        if result.error:
            parts.append(
                f"<span style='color:{self._error_color}'><b>La expresión no es válida:</b> "
                f"{html.escape(result.error)}</span>"
            )
        elif result.rows:
            color = self._ok_color if result.matched == len(result.rows) else self._error_color
            parts.append(
                f"<span style='color:{color}'><b>{result.matched} de {len(result.rows)}</b> líneas casan.</span>"
            )
        elif self.regex_text():
            parts.append(f"<span style='color:{self._muted_color}'>Añade líneas de muestra para ver la vista previa.</span>")
        for warning in result.warnings:
            parts.append(f"<span style='color:{self._muted_color}'>{html.escape(warning)}</span>")
        self.status_label.setText("<br>".join(parts))

    def _fill_table(self, result):
        table = self.preview_table
        table.clearSpans()
        headers = ["casa"] + (result.columns or ["línea"])
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(result.rows))
        miss = QBrush(QColor(self._error_color))
        faint = QBrush(QColor(self._muted_color))
        for row, entry in enumerate(result.rows):
            mark = QTableWidgetItem("✓" if entry["matched"] else "✗")
            mark.setTextAlignment(Qt.AlignCenter)
            mark.setToolTip(entry["line"])
            if not entry["matched"]:
                mark.setForeground(miss)
            table.setItem(row, 0, mark)
            if entry["matched"]:
                for col, name in enumerate(result.columns, start=1):
                    item = QTableWidgetItem(entry["values"].get(name, ""))
                    item.setToolTip(entry["values"].get(name, ""))
                    table.setItem(row, col, item)
            else:
                # Línea que no casa: se muestra entera, atenuada, ocupando el resto de la fila.
                item = QTableWidgetItem(entry["line"])
                item.setForeground(faint)
                item.setToolTip(entry["line"])
                table.setItem(row, 1, item)
                if len(headers) > 2:
                    table.setSpan(row, 1, 1, len(headers) - 1)
        table.resizeColumnsToContents()
        header = table.horizontalHeader()
        for col in range(1, len(headers)):
            if header.sectionSize(col) > 320:
                header.resizeSection(col, 320)

    # ── aceptar ──────────────────────────────────────────────────────────────
    def accept(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, self.windowTitle(), "El perfil necesita un nombre.")
            self.name_edit.setFocus()
            return
        _compiled, error = pe.compile_regex(self.regex_text())
        if error:
            QMessageBox.warning(self, self.windowTitle(), f"La expresión de línea no es válida:\n\n{error}")
            self.regex_edit.setFocus()
            return
        for label, pattern in (("La separación de evento y mensaje", self.split_edit.text()),
                               ("El patrón de eventos HTTP", self.http_regex_edit.text())):
            _compiled, error = pe.compile_regex(pattern)
            if error:
                QMessageBox.warning(self, self.windowTitle(), f"{label} no es válido:\n\n{error}")
                return
        super().accept()


def open_profile_editor(window, path=None, template=None):
    """Abre el editor; guarda en ``path`` o, sin él, crea un perfil nuevo. Devuelve la ruta o None.

    Tras guardar reaplica el perfil en la ventana (``window.apply_profile``).
    """
    if path:
        try:
            data = pe.read_profile_data(path)
        except Exception as exc:
            QMessageBox.critical(window, "Editar perfil", f"No se pudo leer el perfil:\n\n{exc}")
            return None
        title = f"Editar perfil · {data.get('name') or data.get('id') or ''}"
        save_text = "Guardar"
    elif template:
        data = template
        title = f"Nuevo perfil a partir de «{template.get('name', '')}»"
        save_text = "Crear perfil"
    else:
        data = pe.new_profile_template()
        title = "Nuevo perfil de app"
        save_text = "Crear perfil"

    provider = (lambda: loaded_log_lines(window)) if loaded_log_lines(window, 1) else None
    dialog = ProfileEditorDialog(window, data, title, sample_provider=provider, save_text=save_text)
    if dialog.exec() != QDialog.Accepted:
        return None
    merged = dialog.merged_data()
    try:
        if path:
            pe.save_profile_data(path, merged)
            target = path
        else:
            target = pe.save_new_profile(merged)
    except Exception as exc:
        QMessageBox.critical(window, "Editar perfil", f"No se pudo guardar el perfil:\n\n{exc}")
        return None
    window.apply_profile(target)
    return target

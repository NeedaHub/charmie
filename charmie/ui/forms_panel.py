# -*- coding: utf-8 -*-
"""Pestaña "Formularios": capturar, guardar y rellenar formularios del dispositivo."""
import subprocess

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from charmie.engine import forms
from charmie.engine.profile import active_profile
from charmie.resources import hidden_subprocess_kwargs

SECRET_NOTE = (
    "Los valores marcados como secretos se guardan cifrados con tu cuenta de Windows, "
    "solo en este equipo, y nunca dentro del perfil."
)


def make_adb(adb_path, serial):
    """Función ``adb(*args)`` para el motor de formularios, ligada a un dispositivo."""

    def run(*args, timeout=10, binary=False):
        proc = subprocess.run(
            [adb_path, "-s", serial, *args],
            capture_output=True,
            timeout=timeout,
            **hidden_subprocess_kwargs(),
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace").strip()
            raise forms.FormError(detail or f"adb {' '.join(args[:3])} ha fallado")
        return proc.stdout if binary else proc.stdout.decode("utf-8", errors="replace")

    return run


class _Job(QObject):
    """Ejecuta una función en un hilo aparte para no congelar la ventana."""

    progress = Signal(str)
    finished = Signal(object, str)  # (resultado, error)

    def __init__(self, function):
        super().__init__()
        self._function = function

    def run(self):
        try:
            self.finished.emit(self._function(self.progress.emit), "")
        except Exception as exc:
            self.finished.emit(None, str(exc) or exc.__class__.__name__)


class FormEditorDialog(QDialog):
    """Editor de un formulario: nombre, campos con su valor y botón final."""

    def __init__(self, parent, form, buttons=()):
        super().__init__(parent)
        self.setWindowTitle("Formulario")
        self.setMinimumSize(560, 420)
        self.form = form
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Nombre"))
        self.name_edit = QLineEdit(form.get("name", ""))
        self.name_edit.setPlaceholderText("Por ejemplo: Login de pruebas")
        name_row.addWidget(self.name_edit, 1)
        layout.addLayout(name_row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Campo", "Valor", "Secreto"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        layout.addWidget(self.table, 1)
        for field in form.get("fields", []):
            self._add_row(field)

        row_buttons = QHBoxLayout()
        add_btn = QPushButton("Añadir campo")
        add_btn.clicked.connect(lambda: self._add_row(forms.new_field()))
        remove_btn = QPushButton("Quitar campo")
        remove_btn.clicked.connect(self._remove_row)
        row_buttons.addWidget(add_btn)
        row_buttons.addWidget(remove_btn)
        row_buttons.addStretch(1)
        layout.addLayout(row_buttons)

        submit_row = QHBoxLayout()
        submit_row.addWidget(QLabel("Botón final"))
        self.submit_combo = QComboBox()
        self.submit_combo.setEditable(True)
        self.submit_combo.addItem("")
        for label in buttons:
            self.submit_combo.addItem(label)
        self.submit_combo.setCurrentText(form.get("submit", ""))
        self.submit_combo.lineEdit().setPlaceholderText("Opcional: texto del botón que envía el formulario")
        submit_row.addWidget(self.submit_combo, 1)
        layout.addLayout(submit_row)

        note = QLabel(SECRET_NOTE if forms.secrets_supported() else
                      "En este sistema no se pueden cifrar contraseñas: los valores secretos no se guardan.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        layout.addWidget(note)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _add_row(self, field):
        row = self.table.rowCount()
        self.table.insertRow(row)
        label_item = QTableWidgetItem(field.get("label", ""))
        # Datos con los que se localiza el campo en pantalla, además de su etiqueta.
        label_item.setData(Qt.UserRole, (field.get("resource_id", ""), field.get("index", -1)))
        self.table.setItem(row, 0, label_item)
        value_edit = QLineEdit(field.get("value", ""))
        self.table.setCellWidget(row, 1, value_edit)
        secret_check = QCheckBox()
        secret_check.setChecked(bool(field.get("secret")))
        secret_check.toggled.connect(
            lambda checked, edit=value_edit: edit.setEchoMode(QLineEdit.Password if checked else QLineEdit.Normal)
        )
        value_edit.setEchoMode(QLineEdit.Password if field.get("secret") else QLineEdit.Normal)
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setAlignment(Qt.AlignCenter)
        holder_layout.addWidget(secret_check)
        holder.check = secret_check
        self.table.setCellWidget(row, 2, holder)

    def _remove_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def _fields(self):
        fields = []
        for row in range(self.table.rowCount()):
            label_item = self.table.item(row, 0)
            label = (label_item.text() if label_item else "").strip()
            resource_id, index = (label_item.data(Qt.UserRole) if label_item else None) or ("", -1)
            if not label:
                continue
            fields.append(forms.new_field(
                label,
                self.table.cellWidget(row, 1).text(),
                self.table.cellWidget(row, 2).check.isChecked(),
                resource_id,
                index,
            ))
        return fields

    def _accept(self):
        name = self.name_edit.text().strip()
        fields = self._fields()
        if not name:
            QMessageBox.warning(self, "Formulario", "Ponle un nombre al formulario.")
            return
        if not fields:
            QMessageBox.warning(self, "Formulario", "El formulario necesita al menos un campo.")
            return
        odd = sorted({ch for field in fields for ch in forms.untypable_characters(field["value"])})
        if odd:
            answer = QMessageBox.question(
                self, "Formulario",
                "Android no sabe escribir por adb estos caracteres: " + " ".join(odd) + "\n\n"
                "Los campos que los lleven pueden quedar incompletos. ¿Guardar igualmente?",
            )
            if answer != QMessageBox.Yes:
                return
        self.form["name"] = name
        self.form["fields"] = fields
        self.form["submit"] = self.submit_combo.currentText().strip()
        self.accept()


class FormsTab(QWidget):
    """Lista de formularios del perfil activo, con capturar, editar, borrar y rellenar."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.forms = forms.load_forms()
        self._busy = False
        self._on_done = None
        self._thread = None
        self._job = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        self.capture_btn = window._panel_button("plus", "Nuevo formulario a partir de la pantalla del móvil")
        self.capture_btn.clicked.connect(self.capture_form)
        self.edit_btn = window._panel_button("edit", "Editar el formulario seleccionado")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn = window._panel_button("trash", "Borrar el formulario seleccionado")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.fill_btn = window._panel_button("play", "Rellenar el formulario en el móvil")
        self.fill_btn.clicked.connect(self.fill_selected)
        for button in (self.capture_btn, self.edit_btn, self.delete_btn):
            bar.addWidget(button)
        bar.addStretch(1)
        bar.addWidget(self.fill_btn)
        layout.addLayout(bar)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.fill_selected())
        layout.addWidget(self.list, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;")
        layout.addWidget(self.status)
        self.refresh()

    # ── datos ────────────────────────────────────────────────────────────────
    def _visible_forms(self):
        profile_id = active_profile().id
        return [f for f in self.forms if not f.get("profile") or f.get("profile") == profile_id]

    def refresh(self):
        """Vuelve a pintar la lista para el perfil activo."""
        self.list.clear()
        for form in self._visible_forms():
            count = len(form.get("fields", []))
            item = QListWidgetItem(f"{form.get('name', '')}\n{count} campo{'s' if count != 1 else ''}")
            item.setData(Qt.UserRole, form["id"])
            item.setToolTip(", ".join(f.get("label", "") for f in form.get("fields", [])))
            self.list.addItem(item)
        if not self.list.count():
            self.status.setText("Abre el formulario en el móvil y pulsa + para guardarlo.")
        else:
            self.status.setText("Doble clic para rellenarlo en el móvil.")

    def _selected(self):
        item = self.list.currentItem()
        form_id = item.data(Qt.UserRole) if item else None
        return next((f for f in self.forms if f["id"] == form_id), None)

    def _save(self):
        try:
            forms.save_forms(self.forms)
        except Exception as exc:
            QMessageBox.critical(self, "Formularios", f"No se pudieron guardar los formularios:\n\n{exc}")

    # ── trabajo en segundo plano ─────────────────────────────────────────────
    def _device_adb(self, title):
        adb_path, serial, error = self.window._adb_command_base()
        if error:
            QMessageBox.warning(self, title, error)
            return None
        return make_adb(adb_path, serial)

    def _run(self, function, on_done):
        """Lanza ``function`` en un hilo aparte y entrega su resultado a ``on_done`` en el hilo de la interfaz."""
        if self._busy:
            return False
        self._busy = True
        self._on_done = on_done
        thread = QThread(self)
        job = _Job(function)
        job.moveToThread(thread)
        thread.started.connect(job.run)
        job.progress.connect(self._set_status)
        # Importante: el receptor es un método de este widget, no una lambda. Así Qt entrega
        # la señal en el hilo de la interfaz; con una lambda se ejecutaría en el hilo de trabajo
        # y abrir un diálogo desde ahí cierra la aplicación.
        job.finished.connect(self._job_finished, Qt.QueuedConnection)
        job.finished.connect(thread.quit)
        job.finished.connect(job.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread, self._job = thread, job
        for button in (self.capture_btn, self.fill_btn):
            button.setEnabled(False)
        thread.start()
        return True

    @Slot(object, str)
    def _job_finished(self, result, error):
        self._busy = False
        for button in (self.capture_btn, self.fill_btn):
            button.setEnabled(True)
        on_done, self._on_done = self._on_done, None
        if on_done is not None:
            on_done(result, error)

    def _set_status(self, text):
        self.status.setText(text)
        if hasattr(self.window, "footer_label"):
            self.window.footer_label.setText(text)

    # ── acciones ─────────────────────────────────────────────────────────────
    def capture_form(self):
        adb = self._device_adb("Nuevo formulario")
        if adb is None:
            return
        self._set_status("Leyendo la pantalla del móvil…")
        self._run(lambda _progress: forms.detect_form(forms.FormFiller(adb).read_screen()), self._captured)

    def _captured(self, detected, error):
        if error:
            self._set_status("No se pudo leer la pantalla.")
            QMessageBox.critical(self, "Nuevo formulario", f"No se pudo leer la pantalla del móvil:\n\n{error}")
            return
        if not detected["fields"]:
            self._set_status("No hay campos de texto en la pantalla.")
            QMessageBox.information(
                self, "Nuevo formulario",
                "No he encontrado campos de texto en la pantalla del móvil.\n"
                "Abre el formulario en el dispositivo y vuelve a intentarlo.",
            )
            return
        form = forms.new_form("", active_profile().id)
        form["fields"] = detected["fields"]
        if len(detected["buttons"]) == 1:
            form["submit"] = detected["buttons"][0]
        self._set_status(f"{len(form['fields'])} campos detectados.")
        if FormEditorDialog(self, form, detected["buttons"]).exec() == QDialog.Accepted:
            self.forms.append(form)
            self._save()
            self.refresh()

    def edit_selected(self):
        form = self._selected()
        if form is None:
            return
        if FormEditorDialog(self, form).exec() == QDialog.Accepted:
            self._save()
            self.refresh()

    def delete_selected(self):
        form = self._selected()
        if form is None:
            return
        answer = QMessageBox.question(self, "Formularios", f"¿Borrar el formulario «{form.get('name', '')}»?")
        if answer == QMessageBox.Yes:
            self.forms = [f for f in self.forms if f["id"] != form["id"]]
            self._save()
            self.refresh()

    def fill_selected(self):
        form = self._selected()
        if form is None:
            return
        adb = self._device_adb("Rellenar formulario")
        if adb is None:
            return
        self._set_status(f"Rellenando «{form.get('name', '')}»…")
        self._run(lambda progress: forms.FormFiller(adb).fill(form, progress), self._filled)

    def _filled(self, report, error):
        if error:
            self._set_status("No se pudo rellenar el formulario.")
            QMessageBox.critical(self, "Rellenar formulario", f"No se pudo rellenar el formulario:\n\n{error}")
            return
        failed = [step for step in report if not step["ok"]]
        if failed:
            self._set_status("Formulario rellenado a medias.")
            QMessageBox.warning(
                self, "Rellenar formulario",
                "No se ha podido completar todo:\n\n" + "\n".join(f"· {s['label']}: {s['detail']}" for s in failed),
            )
        else:
            self._set_status("Formulario rellenado.")

# -*- coding: utf-8 -*-
"""Pestaña "Macros": crear, editar y ejecutar listas de pasos sobre el dispositivo."""
import copy

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout,
    QWidget,
)

from charmie.engine import forms, macros
from charmie.engine.profile import active_profile
from charmie.ui.forms_panel import SECRET_NOTE, _Job, make_adb

_NOTE_STYLE = "color: #8B9197; font-family: Segoe UI; font-size: 8.5pt;"


class BackgroundRunner(QObject):
    """Lanza trabajos de uno en uno y entrega el resultado en el hilo de la interfaz.

    El receptor de ``finished`` es un método de este objeto, que vive en el hilo de la
    interfaz: así Qt encola la entrega. Con una lambda se ejecutaría en el hilo de
    trabajo y abrir un diálogo desde ahí cierra la aplicación.
    """

    progress = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.busy = False
        self._on_done = None
        self._thread = None
        self._job = None

    def start(self, function, on_done):
        if self.busy:
            return False
        self.busy = True
        self._on_done = on_done
        thread = QThread(self)
        job = _Job(function)
        job.moveToThread(thread)
        thread.started.connect(job.run)
        job.progress.connect(self._relay_progress, Qt.QueuedConnection)
        job.finished.connect(self._finished, Qt.QueuedConnection)
        job.finished.connect(thread.quit)
        job.finished.connect(job.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread, self._job = thread, job
        thread.start()
        return True

    @Slot(str)
    def _relay_progress(self, text):
        self.progress.emit(text)

    @Slot(object, str)
    def _finished(self, result, error):
        self.busy = False
        on_done, self._on_done = self._on_done, None
        if on_done is not None:
            on_done(result, error)

    def wait(self, msecs=5000):
        thread = self._thread
        try:
            if thread is not None and thread.isRunning():
                thread.wait(msecs)
        except RuntimeError:
            pass  # el hilo ya se borró


# ── Editor de un paso ─────────────────────────────────────────────────────────
class StepDialog(QDialog):
    """Elige el tipo de paso y sus datos."""

    def __init__(self, parent, step=None, saved_forms=()):
        super().__init__(parent)
        self.setWindowTitle("Paso")
        self.setMinimumWidth(420)
        self.step = None
        self.saved_forms = list(saved_forms)
        step = step or macros.new_step("tap")
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.type_combo = QComboBox()
        for kind, label in macros.STEP_TYPES:
            self.type_combo.addItem(label, kind)
        layout.addWidget(self.type_combo)

        self.stack = QStackedWidget()
        self.pages = {}
        # Tocar
        page, form = self._page()
        self.tap_text = QLineEdit(step.get("text", "") if step["type"] == "tap" else "")
        self.tap_text.setPlaceholderText("Texto del botón o elemento, tal como se ve")
        form.addRow("Texto", self.tap_text)
        self._add_page("tap", page)
        # Escribir
        page, form = self._page()
        self.text_value = QLineEdit(step.get("value", "") if step["type"] == "text" else "")
        self.text_secret = QCheckBox("Secreto (se guarda cifrado)")
        self.text_secret.toggled.connect(self._secret_toggled)
        self.text_secret.setChecked(bool(step.get("secret")) if step["type"] == "text" else False)
        self._secret_toggled(self.text_secret.isChecked())
        form.addRow("Texto", self.text_value)
        form.addRow("", self.text_secret)
        note = QLabel("Se escribe en el campo que tenga el foco. "
                      + (SECRET_NOTE if forms.secrets_supported() else
                         "En este sistema no se pueden cifrar contraseñas: los textos secretos no se guardan."))
        note.setWordWrap(True)
        note.setStyleSheet(_NOTE_STYLE)
        form.addRow(note)
        self._add_page("text", page)
        # Tecla
        page, form = self._page()
        self.key_combo = QComboBox()
        for key, (label, _code) in macros.KEYS.items():
            self.key_combo.addItem(label, key)
        if step["type"] == "key":
            self.key_combo.setCurrentIndex(max(0, self.key_combo.findData(step.get("key"))))
        form.addRow("Tecla", self.key_combo)
        self._add_page("key", page)
        # Esperar
        page, form = self._page()
        self.wait_ms = self._ms_spin(step.get("ms", macros.DEFAULT_WAIT_MS) if step["type"] == "wait"
                                     else macros.DEFAULT_WAIT_MS)
        form.addRow("Tiempo", self.wait_ms)
        self._add_page("wait", page)
        # Esperar texto
        page, form = self._page()
        self.wait_text = QLineEdit(step.get("text", "") if step["type"] == "wait_text" else "")
        self.wait_text.setPlaceholderText("Texto que tiene que aparecer en la pantalla")
        self.wait_timeout = self._ms_spin(step.get("timeout_ms", macros.DEFAULT_TIMEOUT_MS)
                                          if step["type"] == "wait_text" else macros.DEFAULT_TIMEOUT_MS)
        form.addRow("Texto", self.wait_text)
        form.addRow("Máximo", self.wait_timeout)
        self._add_page("wait_text", page)
        # Formulario
        page, form = self._page()
        self.form_combo = QComboBox()
        for saved in self.saved_forms:
            self.form_combo.addItem(saved.get("name", ""), saved["id"])
        if step["type"] == "form":
            found = self.form_combo.findData(step.get("form_id"))
            if found < 0 and step.get("form_id"):
                self.form_combo.addItem("(formulario borrado)", step.get("form_id"))
                found = self.form_combo.count() - 1
            self.form_combo.setCurrentIndex(max(0, found))
        form.addRow("Formulario", self.form_combo)
        if not self.saved_forms:
            empty = QLabel("No hay formularios guardados en este perfil. Créalos en la pestaña Formularios.")
            empty.setWordWrap(True)
            empty.setStyleSheet(_NOTE_STYLE)
            form.addRow(empty)
        self._add_page("form", page)

        layout.addWidget(self.stack)
        self.type_combo.currentIndexChanged.connect(
            lambda _index: self.stack.setCurrentWidget(self.pages[self.type_combo.currentData()])
        )
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(step["type"])))
        self.stack.setCurrentWidget(self.pages[step["type"]])

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    @staticmethod
    def _page():
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        return page, form

    def _add_page(self, kind, page):
        self.pages[kind] = page
        self.stack.addWidget(page)

    @staticmethod
    def _ms_spin(value):
        spin = QSpinBox()
        spin.setRange(0, 600000)
        spin.setSingleStep(250)
        spin.setSuffix(" ms")
        spin.setValue(int(value))
        return spin

    def _secret_toggled(self, checked):
        self.text_value.setEchoMode(QLineEdit.Password if checked else QLineEdit.Normal)

    def _accept(self):
        kind = self.type_combo.currentData()
        if kind == "tap":
            if not self.tap_text.text().strip():
                QMessageBox.warning(self, "Paso", "Escribe el texto del elemento que hay que tocar.")
                return
            step = macros.new_step("tap", text=self.tap_text.text().strip())
        elif kind == "text":
            value = self.text_value.text()
            if not value:
                QMessageBox.warning(self, "Paso", "Escribe el texto.")
                return
            odd = forms.untypable_characters(value)
            if odd:
                answer = QMessageBox.question(
                    self, "Paso",
                    "Android no sabe escribir por adb estos caracteres: " + " ".join(odd) + "\n\n¿Guardar igualmente?",
                )
                if answer != QMessageBox.Yes:
                    return
            step = macros.new_step("text", value=value, secret=self.text_secret.isChecked())
        elif kind == "key":
            step = macros.new_step("key", key=self.key_combo.currentData())
        elif kind == "wait":
            step = macros.new_step("wait", ms=self.wait_ms.value())
        elif kind == "wait_text":
            if not self.wait_text.text().strip():
                QMessageBox.warning(self, "Paso", "Escribe el texto que hay que esperar.")
                return
            step = macros.new_step("wait_text", text=self.wait_text.text().strip(), timeout_ms=self.wait_timeout.value())
        else:
            if self.form_combo.currentData() is None:
                QMessageBox.warning(self, "Paso", "No hay ningún formulario que elegir.")
                return
            step = macros.new_step("form", form_id=self.form_combo.currentData())
        self.step = step
        self.accept()


class ScreenPickDialog(QDialog):
    """Lista los textos de la pantalla del móvil para elegir qué tocar."""

    def __init__(self, parent, texts):
        super().__init__(parent)
        self.setWindowTitle("Añadir desde la pantalla")
        self.setMinimumSize(380, 420)
        self.choice = ""
        layout = QVBoxLayout(self)
        hint = QLabel("Elige el elemento que hay que tocar. Primero salen los que se pueden pulsar.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrar")
        self.filter_edit.textChanged.connect(self._filter)
        layout.addWidget(self.filter_edit)
        self.list = QListWidget()
        for text in texts:
            self.list.addItem(text)
        self.list.itemDoubleClicked.connect(lambda _item: self._accept())
        if self.list.count():
            self.list.setCurrentRow(0)
        layout.addWidget(self.list, 1)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _filter(self, text):
        wanted = text.strip().lower()
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(bool(wanted) and wanted not in item.text().lower())

    def _accept(self):
        item = self.list.currentItem()
        if item is None or item.isHidden():
            return
        self.choice = item.text()
        self.accept()


# ── Editor de una macro ───────────────────────────────────────────────────────
class MacroEditorDialog(QDialog):
    """Nombre y lista ordenada de pasos: añadir, editar, quitar, subir y bajar."""

    def __init__(self, parent, macro, saved_forms=(), adb_factory=None):
        super().__init__(parent)
        self.setWindowTitle("Macro")
        self.setMinimumSize(520, 460)
        self.macro = macro
        self.steps = copy.deepcopy(macro.get("steps", []))
        self.saved_forms = list(saved_forms)
        self.form_names = {f["id"]: f.get("name", "") for f in self.saved_forms}
        self.adb_factory = adb_factory
        self.background = BackgroundRunner(self)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Nombre"))
        self.name_edit = QLineEdit(macro.get("name", ""))
        self.name_edit.setPlaceholderText("Por ejemplo: Entrar y abrir la lista")
        name_row.addWidget(self.name_edit, 1)
        layout.addLayout(name_row)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.edit_step())
        layout.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        self.add_btn = QPushButton("Añadir paso")
        self.add_btn.clicked.connect(self.add_step)
        self.screen_btn = QPushButton("Añadir desde la pantalla")
        self.screen_btn.setToolTip("Lee la pantalla del móvil y crea un paso «tocar» con el elemento que elijas")
        self.screen_btn.clicked.connect(self.add_from_screen)
        self.screen_btn.setEnabled(adb_factory is not None)
        self.edit_btn = QPushButton("Editar")
        self.edit_btn.clicked.connect(self.edit_step)
        self.remove_btn = QPushButton("Quitar")
        self.remove_btn.clicked.connect(self.remove_step)
        self.up_btn = QPushButton("Subir")
        self.up_btn.clicked.connect(lambda: self.move_step(-1))
        self.down_btn = QPushButton("Bajar")
        self.down_btn.clicked.connect(lambda: self.move_step(1))
        for button in (self.add_btn, self.screen_btn, self.edit_btn, self.remove_btn, self.up_btn, self.down_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(_NOTE_STYLE)
        layout.addWidget(self.status)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self._accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self.refresh()

    def refresh(self, select=None):
        current = self.list.currentRow() if select is None else select
        self.list.clear()
        for number, step in enumerate(self.steps, 1):
            self.list.addItem(f"{number}. {macros.describe_step(step, self.form_names)}")
        if self.steps:
            self.list.setCurrentRow(min(max(current, 0), len(self.steps) - 1))
        has = bool(self.steps)
        for button in (self.edit_btn, self.remove_btn, self.up_btn, self.down_btn):
            button.setEnabled(has)

    def _insert(self, step):
        row = self.list.currentRow()
        position = row + 1 if row >= 0 else len(self.steps)
        self.steps.insert(position, step)
        self.refresh(position)

    def add_step(self):
        dialog = StepDialog(self, None, self.saved_forms)
        if dialog.exec() == QDialog.Accepted and dialog.step:
            self._insert(dialog.step)

    def edit_step(self):
        row = self.list.currentRow()
        if not (0 <= row < len(self.steps)):
            return
        dialog = StepDialog(self, self.steps[row], self.saved_forms)
        if dialog.exec() == QDialog.Accepted and dialog.step:
            self.steps[row] = dialog.step
            self.refresh(row)

    def remove_step(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.steps):
            del self.steps[row]
            self.refresh(row)

    def move_step(self, offset):
        row = self.list.currentRow()
        target = row + offset
        if 0 <= row < len(self.steps) and 0 <= target < len(self.steps):
            self.steps[row], self.steps[target] = self.steps[target], self.steps[row]
            self.refresh(target)

    def add_from_screen(self):
        adb = self.adb_factory() if self.adb_factory else None
        if adb is None:
            return
        self.status.setText("Leyendo la pantalla del móvil…")
        self.screen_btn.setEnabled(False)
        self.background.start(lambda _progress: macros.screen_texts(forms.FormFiller(adb).read_screen()),
                              self._screen_read)

    def _screen_read(self, texts, error):
        self.screen_btn.setEnabled(True)
        if error:
            self.status.setText("No se pudo leer la pantalla.")
            QMessageBox.critical(self, "Añadir desde la pantalla", f"No se pudo leer la pantalla del móvil:\n\n{error}")
            return
        if not texts:
            self.status.setText("No hay elementos con texto en la pantalla.")
            return
        self.status.setText("")
        dialog = ScreenPickDialog(self, texts)
        if dialog.exec() == QDialog.Accepted and dialog.choice:
            self._insert(macros.new_step("tap", text=dialog.choice))

    def _accept(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Macro", "Ponle un nombre a la macro.")
            return
        if not self.steps:
            QMessageBox.warning(self, "Macro", "La macro necesita al menos un paso.")
            return
        self.macro["name"] = name
        self.macro["steps"] = self.steps
        self.accept()

    def done(self, result):
        # No cerrar dejando un hilo vivo que luego entregue su resultado a un diálogo borrado.
        self.background.wait()
        super().done(result)


# ── Pestaña ───────────────────────────────────────────────────────────────────
class MacrosTab(QWidget):
    """Lista de macros del perfil activo, con nueva, editar, borrar, ejecutar y detener."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.macros = macros.load_macros()
        self._runner = None
        self.background = BackgroundRunner(self)
        self.background.progress.connect(self._set_status)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        self.new_btn = window._panel_button("plus", "Nueva macro")
        self.new_btn.clicked.connect(self.new_macro)
        self.edit_btn = window._panel_button("edit", "Editar la macro seleccionada")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn = window._panel_button("trash", "Borrar la macro seleccionada")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.run_btn = window._panel_button("play", "Ejecutar la macro en el móvil")
        self.run_btn.clicked.connect(self.run_selected)
        self.stop_btn = window._panel_button("stop", "Detener la macro")
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.setEnabled(False)
        for button in (self.new_btn, self.edit_btn, self.delete_btn):
            bar.addWidget(button)
        bar.addStretch(1)
        bar.addWidget(self.run_btn)
        bar.addWidget(self.stop_btn)
        layout.addLayout(bar)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.run_selected())
        layout.addWidget(self.list, 1)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(_NOTE_STYLE)
        layout.addWidget(self.status)
        self.refresh()

    # ── datos ────────────────────────────────────────────────────────────────
    def _visible_macros(self):
        profile_id = active_profile().id
        return [m for m in self.macros if not m.get("profile") or m.get("profile") == profile_id]

    def _saved_forms(self):
        forms_tab = getattr(self.window, "forms_tab", None)
        if forms_tab is not None:
            return forms_tab._visible_forms()
        profile_id = active_profile().id
        return [f for f in forms.load_forms() if not f.get("profile") or f.get("profile") == profile_id]

    def refresh(self):
        """Vuelve a pintar la lista para el perfil activo."""
        self.list.clear()
        form_names = {f["id"]: f.get("name", "") for f in self._saved_forms()}
        for macro in self._visible_macros():
            count = len(macro.get("steps", []))
            item = QListWidgetItem(f"{macro.get('name', '')}\n{count} paso{'s' if count != 1 else ''}")
            item.setData(Qt.UserRole, macro["id"])
            item.setToolTip("\n".join(
                f"{n}. {macros.describe_step(s, form_names)}" for n, s in enumerate(macro.get("steps", []), 1)
            ))
            self.list.addItem(item)
        if not self.background.busy:
            if not self.list.count():
                self.status.setText("Pulsa + para crear una macro con los pasos que repites en el móvil.")
            else:
                self.status.setText("Doble clic para ejecutarla en el móvil.")

    def _selected(self):
        item = self.list.currentItem()
        macro_id = item.data(Qt.UserRole) if item else None
        return next((m for m in self.macros if m["id"] == macro_id), None)

    def _save(self):
        try:
            macros.save_macros(self.macros)
        except Exception as exc:
            QMessageBox.critical(self, "Macros", f"No se pudieron guardar las macros:\n\n{exc}")

    def _device_adb(self, title="Macros"):
        adb_path, serial, error = self.window._adb_command_base()
        if error:
            QMessageBox.warning(self, title, error)
            return None
        return make_adb(adb_path, serial)

    @Slot(str)
    def _set_status(self, text):
        self.status.setText(text)
        if hasattr(self.window, "footer_label"):
            self.window.footer_label.setText(text)

    def _set_running(self, running):
        for button in (self.new_btn, self.edit_btn, self.delete_btn, self.run_btn):
            button.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    # ── acciones ─────────────────────────────────────────────────────────────
    def _edit(self, macro):
        dialog = MacroEditorDialog(self, macro, self._saved_forms(), lambda: self._device_adb("Añadir desde la pantalla"))
        return dialog.exec() == QDialog.Accepted

    def new_macro(self):
        macro = macros.new_macro("", active_profile().id)
        if self._edit(macro):
            self.macros.append(macro)
            self._save()
            self.refresh()

    def edit_selected(self):
        macro = self._selected()
        if macro is not None and self._edit(macro):
            self._save()
            self.refresh()

    def delete_selected(self):
        macro = self._selected()
        if macro is None:
            return
        answer = QMessageBox.question(self, "Macros", f"¿Borrar la macro «{macro.get('name', '')}»?")
        if answer == QMessageBox.Yes:
            self.macros = [m for m in self.macros if m["id"] != macro["id"]]
            self._save()
            self.refresh()

    def run_selected(self):
        macro = self._selected()
        if macro is None or self.background.busy:
            return
        adb = self._device_adb("Ejecutar macro")
        if adb is None:
            return
        forms_by_id = {f["id"]: copy.deepcopy(f) for f in self._saved_forms()}
        runner = macros.MacroRunner(adb, forms_by_id)
        snapshot = copy.deepcopy(macro)
        self._runner = runner
        self._set_running(True)
        self._set_status(f"Ejecutando «{macro.get('name', '')}»…")
        self.background.start(lambda progress: runner.run(snapshot, progress), self._finished)

    def stop(self):
        if self._runner is not None:
            self._runner.cancel()
            self._set_status("Deteniendo la macro…")

    def _finished(self, result, error):
        self._runner = None
        self._set_running(False)
        if error:
            self._set_status("No se pudo ejecutar la macro.")
            QMessageBox.critical(self, "Ejecutar macro", f"No se pudo ejecutar la macro:\n\n{error}")
            return
        steps = result.get("steps", [])
        if result.get("cancelled"):
            self._set_status(f"Macro detenida tras {len(steps)} paso{'s' if len(steps) != 1 else ''}.")
        elif not result.get("ok"):
            failed = steps[-1] if steps else {"number": 0, "label": "", "detail": ""}
            self._set_status(f"La macro ha fallado en el paso {failed['number']}.")
            QMessageBox.warning(
                self, "Ejecutar macro",
                f"La macro se ha parado en el paso {failed['number']}:\n\n"
                f"{failed['label']}\n{failed['detail']}",
            )
        else:
            self._set_status(f"Macro terminada: {len(steps)} paso{'s' if len(steps) != 1 else ''}.")

    def shutdown(self):
        """Detiene una macro en curso (al cerrar la ventana)."""
        if self._runner is not None:
            self._runner.cancel()
        self.background.wait(3000)

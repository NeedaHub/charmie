# -*- coding: utf-8 -*-
"""Diálogo "Generar evidencia": junta líneas, llamadas, contexto y capturas en un documento."""
import datetime
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QSize, QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QPageLayout, QPageSize, QPdfWriter, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from charmie.engine import evidence
from charmie.resources import APP_NAME
from charmie.ui.annotate_dialog import AnnotateDialog

FORMATS = (
    ("both", "HTML y PDF"),
    ("html", "Solo HTML"),
    ("pdf", "Solo PDF"),
)


def evidence_folder():
    documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
    return os.path.join(documents, APP_NAME, "evidencias")


def pixmap_png(pixmap):
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def write_html(path, data):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(evidence.build_html(data))


def write_pdf(path, data, pixmaps):
    """PDF A4 a partir del HTML de impresión; las capturas van como recursos del documento."""
    document = QTextDocument()
    font = QFont("Segoe UI")
    font.setPointSizeF(10)
    document.setDefaultFont(font)
    document.setHtml(evidence.build_html(data, for_print=True))
    for index, pixmap in enumerate(pixmaps):
        document.addResource(QTextDocument.ImageResource, QUrl(evidence.image_resource_name(index)), pixmap.toImage())
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(16, 16, 16, 16), QPageLayout.Millimeter)
    writer.setTitle((data.get("title") or "").strip() or "Evidencia")
    document.print_(writer)
    if not os.path.exists(path):
        raise OSError("No se pudo escribir el PDF.")


class EvidenceDialog(QDialog):
    """Título, descripción, qué incluir y capturas; guarda HTML autocontenido y/o PDF."""

    def __init__(self, parent, records, api_calls, profile_name="", device_meta=None, session_user="",
                 grab_screenshot=None):
        super().__init__(parent)
        self.setWindowTitle("Generar evidencia")
        self.setMinimumSize(620, 640)
        self.records = list(records or [])
        self.calls = evidence.related_calls(api_calls or [], self.records)
        self.profile_name = profile_name
        self.device_meta = dict(device_meta or {})
        self.session_user = session_user
        self.grab_screenshot = grab_screenshot
        self.images = []          # [{"pixmap": QPixmap, "caption": str}]
        self.written = []

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        layout.addWidget(QLabel("Título"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Por ejemplo: Error al confirmar la entrega")
        layout.addWidget(self.title_edit)

        layout.addWidget(QLabel("Descripción"))
        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText("Qué pasó, pasos para reproducirlo, qué se esperaba…")
        self.description_edit.setFixedHeight(96)
        layout.addWidget(self.description_edit)

        layout.addWidget(QLabel("Incluir"))
        count = len(self.records)
        self.lines_check = QCheckBox(f"Líneas seleccionadas del log ({count})")
        self.lines_check.setChecked(count > 0)
        self.lines_check.setEnabled(count > 0)
        calls = len(self.calls)
        self.calls_check = QCheckBox(f"Llamadas HTTP relacionadas ({calls})")
        self.calls_check.setChecked(calls > 0)
        self.calls_check.setEnabled(calls > 0)
        self.context_check = QCheckBox("Datos de contexto: perfil, dispositivo, usuario de sesión y fecha")
        self.context_check.setChecked(True)
        self.images_check = QCheckBox("Capturas")
        self.images_check.setChecked(True)
        for check in (self.lines_check, self.calls_check, self.context_check, self.images_check):
            layout.addWidget(check)

        self.image_list = QListWidget()
        self.image_list.setIconSize(QSize(54, 96))
        self.image_list.setMinimumHeight(130)
        self.image_list.setEditTriggers(QListWidget.DoubleClicked | QListWidget.EditKeyPressed)
        self.image_list.setToolTip("Doble clic para escribir un pie a la captura")
        self.image_list.itemChanged.connect(self._caption_changed)
        layout.addWidget(self.image_list, 1)

        image_bar = QHBoxLayout()
        self.grab_btn = QPushButton("Capturar el móvil")
        self.grab_btn.setToolTip("Captura ahora la pantalla del dispositivo")
        self.grab_btn.clicked.connect(self.grab_device)
        self.grab_btn.setEnabled(grab_screenshot is not None)
        self.annotate_btn = QPushButton("Resaltar…")
        self.annotate_btn.setToolTip("Marca zonas de la captura seleccionada; al cerrar el resaltador se guardan las marcas")
        self.annotate_btn.clicked.connect(self.annotate_selected)
        self.file_btn = QPushButton("Desde fichero…")
        self.file_btn.clicked.connect(self.add_from_files)
        self.remove_btn = QPushButton("Quitar")
        self.remove_btn.clicked.connect(self.remove_selected)
        for button in (self.grab_btn, self.annotate_btn, self.file_btn, self.remove_btn):
            image_bar.addWidget(button)
        image_bar.addStretch(1)
        layout.addLayout(image_bar)

        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("Formato"))
        self.format_combo = QComboBox()
        for key, label in FORMATS:
            self.format_combo.addItem(label, key)
        format_row.addWidget(self.format_combo)
        format_row.addStretch(1)
        layout.addLayout(format_row)

        box = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.generate_btn = box.addButton("Generar…", QDialogButtonBox.AcceptRole)
        box.accepted.connect(self.generate)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self._refresh_image_buttons()

    # ── capturas ─────────────────────────────────────────────────────────────
    def add_image(self, pixmap, caption=""):
        if pixmap is None or pixmap.isNull():
            return
        self.images.append({"pixmap": pixmap, "caption": caption})
        self._refresh_images(len(self.images) - 1)

    def _refresh_images(self, select=-1):
        self.image_list.blockSignals(True)
        self.image_list.clear()
        for number, image in enumerate(self.images, 1):
            item = QListWidgetItem(QIcon(image["pixmap"]), image["caption"] or f"Captura {number}")
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            item.setData(Qt.UserRole, number - 1)
            self.image_list.addItem(item)
        self.image_list.blockSignals(False)
        if 0 <= select < self.image_list.count():
            self.image_list.setCurrentRow(select)
        self._refresh_image_buttons()

    def _refresh_image_buttons(self):
        has = bool(self.images)
        self.annotate_btn.setEnabled(has)
        self.remove_btn.setEnabled(has)

    def _caption_changed(self, item):
        index = item.data(Qt.UserRole)
        if index is not None and 0 <= index < len(self.images):
            text = item.text().strip()
            self.images[index]["caption"] = "" if text == f"Captura {index + 1}" else text

    def grab_device(self):
        if self.grab_screenshot is None:
            return
        pixmap = self.grab_screenshot()
        if pixmap is not None:
            self.add_image(pixmap, "")
            self.images_check.setChecked(True)

    def annotate_selected(self):
        row = self.image_list.currentRow()
        if not (0 <= row < len(self.images)):
            return
        dialog = AnnotateDialog(self, self.images[row]["pixmap"])
        dialog.exec()
        # Las marcas valen aunque se cierre el resaltador sin copiar: es lo que el usuario ha dibujado.
        if dialog.canvas.shapes:
            self.images[row]["pixmap"] = dialog.canvas.rendered()
            self._refresh_images(row)

    def add_from_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Añadir capturas", "", "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"
        )
        failed = []
        for path in paths:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                failed.append(os.path.basename(path))
            else:
                self.add_image(pixmap, "")
        if failed:
            QMessageBox.warning(self, "Añadir capturas", "No se pudieron abrir:\n\n" + "\n".join(failed))

    def remove_selected(self):
        row = self.image_list.currentRow()
        if 0 <= row < len(self.images):
            del self.images[row]
            self._refresh_images(min(row, len(self.images) - 1))

    # ── documento ────────────────────────────────────────────────────────────
    def evidence_data(self, generated_at=None):
        """Datos planos del documento según lo marcado en el diálogo."""
        generated_at = generated_at or datetime.datetime.now()
        images = self.images if self.images_check.isChecked() else []
        return {
            "title": self.title_edit.text().strip(),
            "description": self.description_edit.toPlainText(),
            "generated_at": generated_at,
            "context": (evidence.context_items(self.profile_name, self.device_meta, self.session_user, generated_at)
                        if self.context_check.isChecked() else []),
            "lines": ([evidence.log_line_item(r) for r in self.records] if self.lines_check.isChecked() else []),
            "calls": ([evidence.call_item(c) for c in self.calls] if self.calls_check.isChecked() else []),
            "images": [{
                "data": pixmap_png(image["pixmap"]),
                "mime": "image/png",
                "width": image["pixmap"].width(),
                "height": image["pixmap"].height(),
                "caption": image["caption"],
            } for image in images],
        }

    def export(self, path, fmt):
        """Escribe el documento. ``path`` sin extensión o con ella; devuelve las rutas escritas."""
        base = os.path.splitext(path)[0]
        data = self.evidence_data()
        pixmaps = [image["pixmap"] for image in self.images] if self.images_check.isChecked() else []
        os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)
        written = []
        if fmt in ("both", "html"):
            write_html(base + ".html", data)
            written.append(base + ".html")
        if fmt in ("both", "pdf"):
            write_pdf(base + ".pdf", data, pixmaps)
            written.append(base + ".pdf")
        return written

    def _ask_path(self, fmt):
        folder = evidence_folder()
        os.makedirs(folder, exist_ok=True)
        extension = ".pdf" if fmt == "pdf" else ".html"
        default = os.path.join(folder, evidence.default_file_name(self.title_edit.text()) + extension)
        file_filter = "Documento PDF (*.pdf)" if fmt == "pdf" else "Página HTML (*.html)"
        path, _ = QFileDialog.getSaveFileName(self, "Guardar evidencia", default, file_filter)
        return path

    def generate(self):
        if not any((self.lines_check.isChecked() and self.records,
                    self.calls_check.isChecked() and self.calls,
                    self.images_check.isChecked() and self.images,
                    self.description_edit.toPlainText().strip())):
            QMessageBox.warning(self, "Generar evidencia",
                                "No hay nada que incluir: selecciona líneas del log, añade una captura o escribe una descripción.")
            return
        fmt = self.format_combo.currentData()
        path = self._ask_path(fmt)
        if not path:
            return
        try:
            self.written = self.export(path, fmt)
        except Exception as exc:
            QMessageBox.critical(self, "Generar evidencia", f"No se pudo guardar la evidencia:\n\n{exc}")
            return
        self.accept()
        self._offer_open(self.written)

    def _offer_open(self, written):
        box = QMessageBox(self.parentWidget() or self)
        box.setWindowTitle("Evidencia generada")
        box.setText("Evidencia guardada en:\n\n" + "\n".join(written))
        open_btn = box.addButton("Abrir", QMessageBox.AcceptRole)
        folder_btn = box.addButton("Abrir carpeta", QMessageBox.ActionRole)
        box.addButton("Cerrar", QMessageBox.RejectRole)
        box.setDefaultButton(open_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(written[0]))
        elif clicked is folder_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(written[0])))

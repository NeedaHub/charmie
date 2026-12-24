# -*- coding: utf-8 -*-
"""Marcadores y notas en líneas del log, y exportación de llamadas desde la ventana.

Marca y nota se guardan en el propio dict del registro (``rec["_mark"]``,
``rec["_note"]``): viven mientras el log está cargado y se van al vaciarlo.
"""
import datetime
import os

from PySide6.QtWidgets import QFileDialog, QInputDialog, QLineEdit, QMessageBox

from charmie.engine import export_calls

EXPORT_FORMATS = {
    "har": ("HAR", "HAR (*.har);;JSON (*.json);;Todos (*.*)", ".har"),
    "postman": ("Postman", "Colección Postman (*.postman_collection.json *.json);;Todos (*.*)",
                ".postman_collection.json"),
}


def toggle_marks(records):
    """Marca todas si alguna estaba sin marcar; si todas lo estaban, las desmarca.

    Devuelve el estado final (True = marcadas).
    """
    records = [r for r in records if r is not None]
    if not records:
        return False
    mark = not all(r.get("_mark") for r in records)
    for rec in records:
        if mark:
            rec["_mark"] = True
        else:
            rec.pop("_mark", None)
    return mark


def edit_note(parent, rec):
    """Pide la nota de una línea. Devuelve True si cambió (vacía = borrar la nota)."""
    if rec is None:
        return False
    current = rec.get("_note", "")
    text, ok = QInputDialog.getText(
        parent,
        "Editar nota" if current else "Añadir nota",
        "Nota para esta línea (vacía para quitarla):",
        QLineEdit.Normal,
        current,
    )
    if not ok:
        return False
    text = " ".join((text or "").split())
    if text == current:
        return False
    if text:
        rec["_note"] = text
        # Una línea con nota se marca también, para encontrarla con F2
        rec["_mark"] = True
    else:
        rec.pop("_note", None)
    return True


def find_marked_row(model, start_row, step):
    """Fila visible de la siguiente (step=1) o anterior (step=-1) línea marcada, dando la vuelta."""
    total = len(model.indices)
    if not total:
        return None
    records = model.records
    for offset in range(1, total + 1):
        row = (start_row + step * offset) % total
        if records[model.indices[row]].get("_mark"):
            return row
    return None


def export_calls_to_file(parent, calls, fmt, parse_date=None, creator_version=""):
    """Pide destino y guarda las llamadas en HAR o Postman. Devuelve la ruta o None."""
    label, file_filter, ext = EXPORT_FORMATS[fmt]
    calls = list(calls or ())
    if not calls:
        QMessageBox.information(parent, f"Exportar a {label}", "No hay llamadas visibles que exportar.")
        return None
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path, _ = QFileDialog.getSaveFileName(parent, f"Exportar llamadas a {label}",
                                          f"llamadas_{stamp}{ext}", file_filter)
    if not path:
        return None
    if fmt == "har":
        data = export_calls.to_har(calls, parse_date=parse_date, creator_version=creator_version)
    else:
        name = os.path.basename(path).split(".")[0] or "Llamadas"
        data = export_calls.to_postman(calls, name)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(export_calls.dumps(data))
    except OSError as exc:
        QMessageBox.critical(parent, f"Exportar a {label}", f"No se pudo guardar el fichero:\n{exc}")
        return None
    return path

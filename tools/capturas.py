# -*- coding: utf-8 -*-
"""Genera las capturas del README en docs/capturas con el perfil y el log inventados de docs/ejemplo.

    python tools/capturas.py

No abre ventanas, no busca dispositivos y usa ajustes y datos temporales, no los del usuario.
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "docs", "ejemplo")
OUTPUT = os.path.join(ROOT, "docs", "capturas")

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
os.environ["CHARMIE_PROFILE"] = EXAMPLE
sys.path.insert(0, ROOT)


def main():
    from PySide6 import QtCore

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        native = QtCore.QSettings

        class TemporarySettings(native):
            def __init__(self, organization, application):
                super().__init__(os.path.join(tmp, f"{organization}-{application}.ini"), native.IniFormat)

        QtCore.QSettings = TemporarySettings
        take_all()


def take_all():
    from PySide6.QtWidgets import QApplication, QTabWidget

    import log_viewer_qt as app_module
    from charmie.engine import profile_editing
    from charmie.ui.profile_editor import ProfileEditorDialog, loaded_log_lines

    # Como si hubiera adb pero ningún móvil conectado, sin llegar a llamarlo.
    app_module.find_adb = lambda: "adb-de-las-capturas"
    app_module.connected_adb_devices = lambda *_args, **_kwargs: []
    app = QApplication([])
    app.setStyle("Fusion")
    app_module._install_spanish_qt_texts(app)

    def settle(seconds=0.6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def shoot(widget, name):
        widget.show()
        settle()
        path = os.path.join(OUTPUT, name)
        if not widget.grab().save(path):
            raise SystemExit(f"No se pudo guardar {path}")
        print(name)

    os.makedirs(OUTPUT, exist_ok=True)
    window = app_module.MainWindow()
    window.resize(1360, 800)
    shoot(window, "portada.png")

    window._load_file_path(os.path.join(EXAMPLE, "tienda.log"))
    end = time.monotonic() + 15
    while not window.records:
        if time.monotonic() > end:
            raise SystemExit("El log de ejemplo no se ha cargado.")
        settle(0.05)
    window.footer_label.setText("Log externo cargado: tienda.log")
    shoot(window, "visor.png")

    failed = next(call for call in window.api_calls if call["response_json"]["is_error"])
    dialog = app_module.ApiDialog(window, failed)
    dialog.findChild(QTabWidget).setCurrentIndex(1)
    shoot(dialog, "llamada.png")
    dialog.close()

    data = profile_editing.read_profile_data(EXAMPLE)
    editor = ProfileEditorDialog(window, data, "Editar perfil · Mi Tienda",
                                 sample_provider=lambda: loaded_log_lines(window))
    editor.samples_edit.setPlainText("\n".join(loaded_log_lines(window, 12)))
    shoot(editor, "editor-perfil.png")
    editor.close()

    window.apply_theme("light")
    shoot(window, "visor-claro.png")
    window.close()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

import log_viewer_qt as app_module
from charmie.ui.login_history_dialog import SessionStateHelpDialog


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    window = app_module.MainWindow()
    assert hasattr(window, "activity_screen_btn")
    assert hasattr(window, "activity_inspector_btn")
    assert hasattr(window, "activity_calls_btn")
    menu_titles = [action.text() for action in window.title_menu_bar.actions()]
    assert menu_titles == ["Archivo", "Ver", "Herramientas", "Ayuda"], menu_titles

    themes = [window.theme_combo.itemData(i) for i in range(window.theme_combo.count())]
    assert themes == ["dark", "light"], themes

    window.apply_theme("light")
    assert window.theme_key == "light"
    expected_light = window.current_theme.color("window").lower()
    assert window.palette().color(window.backgroundRole()).name().lower() == expected_light

    window.apply_theme("dark")
    assert window.theme_key == "dark"
    expected_dark = window.current_theme.color("window").lower()
    assert window.palette().color(window.backgroundRole()).name().lower() == expected_dark

    api_dialog = app_module.ApiDialog(window, {
        "method": "POST",
        "endpoint": "api.ejemplo.test/productos?pagina=1",
        "status": 200,
        "request_headers": [("Content-Type", "application/json")],
        "request_json": {"value": {"ok": True}},
        "response_json": {"value": {"error": 0}},
    })
    curl = api_dialog._curl_text()
    assert "curl" in curl and "-X" in curl and "POST" in curl and "--data-raw" in curl
    app_module.JsonDialog(window, "JSON", {"error": 0, "msgError": None})
    app_module.ExplainDialog(
        window,
        {"event": "SERVICE", "level": "INFO", "fecha": "19/05", "message": "mensaje"},
        "Resumen",
        ["Detalle"],
    )
    app_module.LoginHistoryDialog(window, window.facade, [], "")
    SessionStateHelpDialog(window)
    app_module.InspectorDialog(window)

    window.close()
    print("smoke ok")


if __name__ == "__main__":
    main()

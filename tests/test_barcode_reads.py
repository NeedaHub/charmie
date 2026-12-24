# -*- coding: utf-8 -*-
"""Lecturas con un GS invisible al final (googlesamples/mlkit#348): que se vea y que se pueda provocar."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from charmie.engine.barcodes import (
    FNC1_VALUE, GS, START_B, START_C, SWITCH_B, SWITCH_C, code128_checksum, code128_values,
    fnc1_checksum_values, has_trailing_gs, may_trigger_fnc1, split_lines, visible_controls,
)
from charmie.engine.builtin_profiles import logcat_profile
from charmie.engine.profile import Profile
from charmie.facade import EngineFacade

PROFILE = {
    "id": "demo",
    "line_format": {
        "regex": r"^(?P<fecha>\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \| (?P<event_message>.*)$",
        "fields": ["fecha"],
    },
    "barcode_reads": {
        "code_regex": r"CODE: (?P<code>.*)$",
        "mode_regex": r"MODO LECTURA SELECCIONADO: (?P<mode>.*)$",
        "camera_modes": ["Camara"],
    },
}


def line(second, event, message):
    return f"15/12 08:00:{second:02d} | {event} - {message}"


def read(code):
    return f"SUCCESS onBarcodeRead canScan = TRUE CODE: {code}"


def mode(name):
    return f"SUCCESS MODO LECTURA SELECCIONADO: {name}"


def parse(*messages):
    facade = EngineFacade(Profile(PROFILE))
    text = "\r\n".join(line(i, "Scanner", m) for i, m in enumerate(messages)) + "\r\n"
    return facade, facade.parse_text(text)[0]


def decode(values):
    """Texto que representa una lista de valores Code 128 (inicio + datos)."""
    current = {START_B: "B", START_C: "C"}[values[0]]
    out = ""
    for value in values[1:]:
        if current == "B" and value == SWITCH_C:
            current = "C"
        elif current == "C" and value == SWITCH_B:
            current = "B"
        else:
            out += chr(value + 32) if current == "B" else f"{value:02d}"
    return out


def test_codes_from_the_issue():
    # Código del autor: falla impreso en Code 128B y no con la codificación automática.
    all_b = [START_B] + [ord(c) - 32 for c in "KGMIK000072"]
    assert code128_checksum(all_b) == FNC1_VALUE != code128_checksum(code128_values("KGMIK000072"))
    # Valores leídos de las dos imágenes de otro comentario: la primera va bien y la segunda falla.
    assert code128_checksum([105, 0, 101, 34, 99, 12, 32, 101, 22]) == 86
    assert code128_checksum([105, 0, 101, 34, 99, 12, 32, 101, 24]) == FNC1_VALUE
    assert may_trigger_fnc1("KGMIK000072") and not may_trigger_fnc1("KGMIK000073")
    assert not may_trigger_fnc1("") and not may_trigger_fnc1("añ")


def test_forced_encoding_keeps_the_text():
    for text in ("KGMIK000072", "12345678901234567890123", "1234567890123456", "AB12CD3456789012345678E"):
        assert decode(code128_values(text)) == text
        values = fnc1_checksum_values(text)
        assert values and code128_checksum(values) == FNC1_VALUE, text
        assert decode(values) == text, (text, values)
    assert fnc1_checksum_values("XY") is None


def test_gs_survives_parsing():
    _facade, records = parse(mode("Camara"), read("KGMIK000072" + GS), "SUCCESS onBarcodeRead terminado")
    assert len(records) == 3
    assert records[1]["message"].endswith("KGMIK000072" + GS) and records[1]["raw"].endswith(GS)
    assert records[1]["level"] == "WARN"
    assert records[1]["_scan"] == {
        "code": "KGMIK000072" + GS, "mode": "Camara", "camera": True, "trailing_gs": True, "fnc1": True,
    }
    assert "_scan" not in records[0] and "_scan" not in records[2]
    assert split_lines("a\r\nb\nc\x1dd\re") == ["a", "b", "c\x1dd", "e"]


def test_explanations():
    facade, records = parse(
        mode("Camara"), read("KGMIK000072" + GS), read("KGMIK000072"), read("KGMIK000073"), mode("Laser"), read("KGMIK000072" + GS),
        read("KGMIK000072"),
    )
    summary, details = facade.explain(records, records[1])
    assert "carácter invisible" in summary and "KGMIK000072[GS]" in details[0] and "17.0.2" in " ".join(details)
    assert "Ojo" not in " ".join(details)
    # Sin el carácter pero con una etiqueta que puede fallar: se avisa sin cambiar el nivel.
    _summary, details = facade.explain(records, records[2])
    assert "candidata" in details[0] and records[2]["level"] == "INFO"
    assert "candidata" not in " ".join(facade.explain(records, records[3])[1])
    # Con láser se sigue marcando, pero se dice que no fue la cámara.
    assert records[5]["_scan"]["camera"] is False
    assert "«Laser»" in " ".join(facade.explain(records, records[5])[1])
    assert "candidata" not in " ".join(facade.explain(records, records[6])[1])


def test_gs_inside_json_request():
    _facade, records = parse('{"codigo":"KGMIK000072\\u001d","ruta":"1"}', '{"codigo":"KGMIK000072","ruta":"1"}')
    assert records[0]["json"]["value"]["codigo"] == "KGMIK000072" + GS
    assert records[0]["_scan"]["trailing_gs"] and records[0]["level"] == "WARN"
    assert "_scan" not in records[1]


def test_gs1_separator_is_not_flagged():
    assert not has_trailing_gs("0108412345678905" + GS + "10LOTE1")
    assert has_trailing_gs("code=KGMIK000072" + GS + ", ok") and has_trailing_gs("KGMIK000072" + GS)
    assert visible_controls("a" + GS + "b\tc\n") == "a␝b\tc\n"


def test_works_without_scan_rules():
    text = f"12-15 10:15:02.230  4321  4321 D Scanner: leido KGMIK000072{GS}\n"
    facade = EngineFacade(logcat_profile())
    rec = facade.parse_text(text)[0][0]
    assert rec["message"] == "leido KGMIK000072" + GS and rec["level"] == "WARN"
    summary, details = facade.explain([rec], rec)
    assert "carácter invisible" in summary and details


def test_viewer_shows_it():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from charmie.ui.barcode_dialog import BarcodeDialog
    from charmie.ui.delegates import TRAILING_GS_NOTICE, LogItemDelegate

    _facade, records = parse(mode("Camara"), read("KGMIK000072" + GS), read("KGMIK000073"))
    delegate = LogItemDelegate()
    assert delegate._message_parts(records[1])[0].endswith("KGMIK000072␝" + TRAILING_GS_NOTICE)
    assert delegate._message_parts(records[2])[0].endswith("KGMIK000073")

    dialog = BarcodeDialog()
    dialog.type_combo.setCurrentIndex(1)
    dialog.text_edit.setPlainText("1234567890123456")
    assert dialog.save_btn.isEnabled() and not dialog.hint_label.text()
    normal = dialog.preview.image()
    dialog.fnc1_check.setChecked(True)
    assert "1234567890123456[GS]" in dialog.hint_label.text() and dialog.preview.image() != normal
    dialog.text_edit.setPlainText("XY")
    assert not dialog.save_btn.isEnabled() and dialog.status_label.text()
    dialog.deleteLater()
    app.processEvents()


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"{len(tests)} pruebas correctas")


if __name__ == "__main__":
    main()

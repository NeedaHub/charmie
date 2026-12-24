# -*- coding: utf-8 -*-
"""Lógica del editor de perfiles: vista previa y guardado sin perder claves."""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import profile_editing as pe
from charmie.engine.builtin_profiles import LOGCAT_LINE_REGEX, LOGCAT_TAG_MESSAGE_REGEX, logcat_profile_data
from charmie.engine.profile import load_profile

CORE_DIR = os.path.join(ROOT, "profiles", "core")


def test_preview_matches_and_columns():
    lines = [
        "11-24 10:15:02.230  4321  4321 D MainActivity: onCreate",
        "--------- beginning of main",
        "",
        "11-24 10:15:03.000  4321  4380 I okhttp.OkHttpClient: --> POST https://x.test/a",
    ]
    result = pe.preview_lines(
        LOGCAT_LINE_REGEX, lines, event_message_regex=LOGCAT_TAG_MESSAGE_REGEX,
        timestamp_field="timestamp", timestamp_formats=["%m-%d %H:%M:%S.%f"],
    )
    assert not result.error
    assert result.columns == [
        "timestamp", "pid", "tid", "prio", "event_message", "evento", "mensaje", "fecha válida",
    ]
    assert len(result.rows) == 3 and result.matched == 2  # la línea vacía no cuenta
    first, header, last = result.rows
    assert first["matched"] and first["values"]["evento"] == "MainActivity"
    assert first["values"]["mensaje"] == "onCreate" and first["values"]["fecha válida"] == "sí"
    assert not header["matched"] and header["values"] == {}
    assert last["values"]["evento"] == "okhttp.OkHttpClient"
    assert last["values"]["mensaje"] == "--> POST https://x.test/a"


def test_preview_errors_and_warnings():
    broken = pe.preview_lines(r"^(?P<a>\d+", ["12"])
    assert broken.error and "posición" in broken.error and not broken.columns
    assert broken.rows[0]["matched"] is False

    empty = pe.preview_lines("", ["algo"])
    assert not empty.error and empty.warnings and empty.matched == 0

    no_event = pe.preview_lines(r"^(?P<n>\d+) (?P<rest>.*)$", ["1 hola"])
    assert no_event.columns == ["n", "rest"] and no_event.matched == 1
    assert any("event_message" in w for w in no_event.warnings)

    bad_time = pe.preview_lines(
        r"^(?P<t>\S+) (?P<event_message>.*)$", ["ayer Ev - msg"],
        timestamp_field="t", timestamp_formats=["%Y-%m-%d"],
    )
    assert bad_time.rows[0]["values"]["fecha válida"] == "no"
    assert any("marca de tiempo" in w for w in bad_time.warnings)
    # Separación por defecto (" - ") igual que el motor.
    assert bad_time.rows[0]["values"]["evento"] == "Ev" and bad_time.rows[0]["values"]["mensaje"] == "msg"


def test_fields_from_regex():
    assert pe.fields_from_regex(LOGCAT_LINE_REGEX) == ["timestamp", "pid", "tid", "prio"]
    assert pe.fields_from_regex("(") == []


def test_core_roundtrip_is_identical():
    path = os.path.join(CORE_DIR, "profile.json")
    with open(path, "rb") as f:
        original_bytes = f.read()
    data = json.loads(original_bytes.decode("utf-8"))
    merged = pe.merge_editor_values(data, pe.editor_values(data))
    assert merged == data
    assert list(merged) == list(data)
    newline = "\r\n" if b"\r\n" in original_bytes else "\n"
    assert pe.dump_profile_json(merged, newline).encode("utf-8") == original_bytes


def test_save_keeps_unmanaged_keys_and_order():
    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "core")
        shutil.copytree(CORE_DIR, folder)
        json_path = os.path.join(folder, "profile.json")
        with open(json_path, "rb") as f:
            crlf = b"\r\n" in f.read()
        data = pe.read_profile_data(folder)
        values = pe.editor_values(data)
        values["package"] = "com.ejemplo.core"
        values["http_events"] = ["Service", "Http"]
        values["header_fields"] = values["header_fields"][:2]
        values["timestamp_formats"] = ["%d/%m/%Y %H:%M:%S"]
        values["regex"] = data["line_format"]["regex"].replace("(?P<signal>.*?)", "(?P<senal>.*?)")
        merged = pe.merge_editor_values(data, values)
        pe.save_profile_data(folder, merged)

        with open(json_path, "rb") as f:
            raw = f.read()
        assert (b"\r\n" in raw) == crlf
        saved = json.loads(raw.decode("utf-8"))
        # Claves no gestionadas: intactas y en el mismo orden.
        for key in ("explanations", "texts", "event_colors", "automatic_processes", "json_errors",
                    "inline_meta", "traces_file", "plugin"):
            assert saved[key] == data[key], key
        assert saved["session"]["login"] == data["session"]["login"]
        assert list(saved["session"]) == list(data["session"])
        assert list(saved["line_format"]) == list(data["line_format"])
        assert saved["line_format"]["partial_fields"] == data["line_format"]["partial_fields"]
        assert [k for k in saved if k != "package"] == list(data)
        assert saved["package"] == "com.ejemplo.core"
        assert saved["http"] == {"events": ["Service", "Http"]}
        assert saved["line_format"]["fields"][-1] == "senal"
        assert saved["timestamp"]["formats"] == ["%d/%m/%Y %H:%M:%S"] and saved["timestamp"]["length"] == 19
        assert len(saved["header_fields"]) == 2
        profile = load_profile(folder)
        assert profile.is_http_event("Http") and profile.traces  # sigue cargando glosario y trazas


def test_new_profile_from_template_and_from_logcat():
    previous = os.environ.get("LOCALAPPDATA")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        try:
            values = pe.editor_values(pe.new_profile_template())
            values.update({
                "name": "Mi App", "package": "com.ejemplo.miapp",
                "regex": r"^\[(?P<ts>[^\]]+)\] (?P<user>\S+) (?P<event_message>.*)$",
                "timestamp_field": "ts", "timestamp_formats": ["%Y-%m-%d %H:%M:%S"],
                "http_events": ["NET"], "header_fields": [("user", "Usuario")], "session_user_field": "user",
            })
            folder = pe.save_new_profile(pe.merge_editor_values(pe.new_profile_template(), values))
            profile = load_profile(folder)
            assert profile.id == "mi-app" and profile.fields == ("ts", "user")
            assert profile.http_event == "NET" and profile.session_user_field == "user"
            assert profile.header_fields == [("user", "Usuario")] and profile.timestamp_length == 19
            assert list(pe.read_profile_data(folder))[:3] == ["schema_version", "id", "name"]

            values = pe.editor_values(logcat_profile_data())
            values["name"] = "Logcat de mi app"
            values["package"] = "com.ejemplo.miapp"
            copy_folder = pe.save_new_profile(pe.merge_editor_values(logcat_profile_data(), values))
            copied = load_profile(copy_folder)
            assert not copied.is_builtin and copied.level_field == "prio" and copied.http_only_events
            assert copied.id == "logcat-de-mi-app" and copied.package == "com.ejemplo.miapp"
        finally:
            if previous is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = previous


def main():
    test_preview_matches_and_columns()
    test_preview_errors_and_warnings()
    test_fields_from_regex()
    if os.path.isfile(os.path.join(CORE_DIR, "profile.json")):
        test_core_roundtrip_is_identical()
        test_save_keeps_unmanaged_keys_and_order()
    else:
        print("OMITIDAS dos pruebas: el perfil privado core no está en el repositorio")
    test_new_profile_from_template_and_from_logcat()
    print("profile editing ok")


if __name__ == "__main__":
    main()

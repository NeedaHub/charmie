# -*- coding: utf-8 -*-
"""El motor no conoce ninguna app: todo lo específico lo aporta el perfil."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine.profile import (
    Profile, create_profile, discover_profiles, load_profile, profile_exists, profile_summary,
)
from charmie.facade import EngineFacade

DEMO_PROFILE = {
    "id": "demo",
    "name": "Demo",
    "log_source": {"remote_dir": "/sdcard/demo/logs/", "file_glob": "*.txt", "today_file": "app-%Y%m%d.txt"},
    "line_format": {
        "regex": r"^\[(?P<ts>[^\]]+)\] user=(?P<user>\S*) (?P<event_message>.*)$",
        "fields": ["ts", "user"],
        "line_start_marker": "[",
        "meta_marker_field": "ts",
    },
    "http": {"event": "NET"},
    "json_errors": {"code_keys": ["code"]},
    "session": {
        "user_field": "user",
        "user_placeholders": ["-"],
        "logout_signals": {"events": [{"event": "SCREEN", "messages": ["Login"]}]},
    },
    "explanations": {
        "page_event": "SCREEN",
        "specific_rules": [
            {"match": {"event_in": ["BOOT"]}, "summary": "Arranque de la app demo.", "details": ["Detalle demo."]},
        ],
    },
    "event_colors": [{"contains_any": ["net"], "color": "#112233"}],
}


def test_empty_profile():
    facade = EngineFacade(Profile())
    records, calls, meta, history, user = facade.parse_text('una línea cualquiera\n{"a": 1}\n')
    assert len(records) == 2 and not calls and not meta and not history and user == ""
    assert records[0]["message"] == "una línea cualquiera"
    assert records[1]["json"]["value"] == {"a": 1}
    summary, details = facade.explain(records, records[0])
    assert summary and details


def test_custom_profile():
    profile = Profile(DEMO_PROFILE)
    assert profile.remote_dir == "/sdcard/demo/logs"
    assert profile.event_color("net") == "#112233"
    facade = EngineFacade(profile)
    text = "\n".join([
        "[2026-01-01 10:00:00] user=ana BOOT - init",
        "[2026-01-01 10:00:01] user=ana NET - --> GET https://example.test/items",
        "[2026-01-01 10:00:01] user=ana NET - --> END GET",
        "[2026-01-01 10:00:02] user=ana NET - <-- 200 OK https://example.test/items (12ms)",
        '[2026-01-01 10:00:02] user=ana NET - {"code": 3}',
        "[2026-01-01 10:00:02] user=ana NET - <-- END HTTP",
        "[2026-01-01 10:00:03] user=ana SCREEN - Login",
    ])
    records, calls, meta, history, user = facade.parse_text(text)
    assert [r["event"] for r in records][:2] == ["BOOT", "NET"]
    assert records[0]["ts"] == "2026-01-01 10:00:00" and records[0]["user"] == "ana"
    assert meta["user"] == "ana"
    assert len(calls) == 1 and calls[0]["status"] == 200 and calls[0]["complete"]
    assert calls[0]["response_json"]["is_error"] is True
    assert history[0]["user"] == "ana" and history[0]["reason"] == "Vuelta a login"
    assert user == ""
    summary, details = facade.explain(records, records[0])
    assert summary == "Arranque de la app demo." and details == ["Detalle demo."]


def test_installed_profiles_load():
    for path in discover_profiles():
        profile = load_profile(path)
        assert profile.id, path
        facade = EngineFacade(profile)
        facade.parse_text("línea de prueba\n")
        for rule in profile.specific_rules:
            handler = rule.get("handler")
            if handler:
                assert hasattr(profile._plugin_module(), handler), (path, handler)


def test_create_and_import_profile():
    previous = os.environ.get("LOCALAPPDATA")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        try:
            folder = create_profile("Mi App", "com.ejemplo.miapp", "/sdcard/miapp/logs", "", "%Y-%m-%d.log")
            again = create_profile("Mi App")
            assert folder != again and os.path.basename(folder) == "mi-app"
            assert profile_exists(folder) and folder in discover_profiles()
            assert profile_summary(folder) == ("Mi App", "com.ejemplo.miapp")
            profile = load_profile(folder)
            assert profile.name == "Mi App" and profile.package == "com.ejemplo.miapp"
            assert profile.remote_dir == "/sdcard/miapp/logs" and profile.file_glob == "*.log"
            assert profile.source_path == folder

            loose = os.path.join(tmp, "demo.json")
            with open(loose, "w", encoding="utf-8") as f:
                json.dump(DEMO_PROFILE, f)
            imported = load_profile(loose)
            assert imported.id == "demo" and imported.source_path == loose
            assert profile_summary(loose) == ("Demo", "demo")

            not_a_profile = os.path.join(tmp, "otro.json")
            with open(not_a_profile, "w", encoding="utf-8") as f:
                json.dump([1, 2, 3], f)
            try:
                load_profile(not_a_profile)
            except ValueError:
                pass
            else:
                raise AssertionError("un JSON que no es perfil debe rechazarse")
        finally:
            if previous is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = previous


def main():
    test_empty_profile()
    test_custom_profile()
    test_installed_profiles_load()
    test_create_and_import_profile()
    print("engine profiles ok")


if __name__ == "__main__":
    main()

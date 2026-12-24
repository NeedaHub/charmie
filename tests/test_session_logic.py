# -*- coding: utf-8 -*-
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine.profile import Profile
from charmie.facade import EngineFacade

PROFILE = {
    "id": "demo",
    "line_format": {
        "regex": r"^(?P<fecha>\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \| (?P<usuario>\S+) \| (?P<event_message>.*)$",
        "fields": ["fecha", "usuario"],
    },
    "timestamp": {"formats": ["%d/%m %H:%M:%S"], "length": 14},
    "session": {
        "user_field": "usuario",
        "login": {
            "endpoint_contains": "auth.login",
            "request_user_key": "user",
            "error_code_key": "error",
            "result_key": "loginResult",
            "result_error_code_key": "codErr",
        },
        "logout_signals": {"events": [{"event": "Page", "messages": ["Login"]}]},
    },
}


def line(fecha, usuario, event, message):
    return f"{fecha} | {usuario} | {event} - {message}"


def main():
    facade = EngineFacade(Profile(PROFILE))
    records = []

    facade.parse_line_into(
        line("19/05 08:00:00", "ana", "Service", "Lista abierta"),
        records,
    )
    assert facade.engine.current_session_user == "ana"
    assert len(facade.engine.login_history) == 1
    assert facade.engine.login_history[-1].get("inferred") is True

    facade.parse_line_into(
        line("19/05 08:10:00", "ana", "Page", "Login"),
        records,
    )
    assert facade.engine.current_session_user == ""
    assert facade.engine.login_history[-1]["reason"] == "Vuelta a login"

    facade.parse_line_into(
        line("19/05 08:10:05", "ana", "Service", "texto posterior con usuario cacheado"),
        records,
    )
    assert facade.engine.current_session_user == ""
    assert len(facade.engine.login_history) == 1

    failed_login_call = {
        "endpoint": "api.ejemplo.test/auth/login",
        "request_json": {"value": {"user": "ana"}},
        "response_json": {"value": {"error": 1, "loginResult": {"codErr": 1}}},
    }
    facade.engine._track_session_from_api_call(
        failed_login_call,
        {"fecha": "19/05 08:10:10"},
    )
    assert facade.engine.current_session_user == ""
    assert len(facade.engine.login_history) == 2
    failed = facade.engine.login_history[-1]
    assert failed["user"] == "ana"
    assert failed["start"] == "19/05 08:10:10"
    assert failed["end"] == "19/05 08:10:10"
    assert failed["duration"] == "00:00:00"
    assert failed["reason"] == "login fallido"
    assert not failed.get("inferred")

    print("session logic ok")


if __name__ == "__main__":
    main()

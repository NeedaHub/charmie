# -*- coding: utf-8 -*-
"""Perfiles integrados en la app.

No dependen de ninguna app concreta: describen formatos comunes a cualquier
dispositivo Android. Se construyen como datos de ``Profile`` (el mismo esquema
que un ``profile.json``), así que el motor los trata igual que a los demás.
"""
import copy

from charmie.engine.profile import Profile

LOGCAT_PROFILE_ID = "logcat"

# Salida de ``adb logcat -v threadtime``:
#   MM-DD HH:MM:SS.mmm  PID  TID L TAG: mensaje
# Con ``-v year`` la fecha lleva delante el año. La etiqueta puede llevar
# espacios o dos puntos; termina en el primer ":" seguido de espacio o de fin.
LOGCAT_LINE_REGEX = (
    r"^(?P<timestamp>(?:\d{4}-)?\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d{3})\s+"
    r"(?P<pid>\d+)\s+(?P<tid>\d+)\s+(?P<prio>[VDIWEFAS])\s+(?P<event_message>.*)$"
)
LOGCAT_TAG_MESSAGE_REGEX = r"^(?P<event>.*?)\s*:(?:\s(?P<message>.*))?$"

LOGCAT_PROFILE_DATA = {
    "schema_version": 1,
    "id": LOGCAT_PROFILE_ID,
    "name": "Logcat de Android",
    "description": "Salida de adb logcat -v threadtime de cualquier app; la etiqueta hace de evento.",
    "builtin": True,
    "line_format": {
        "regex": LOGCAT_LINE_REGEX,
        "fields": ["timestamp", "pid", "tid", "prio"],
        "event_message_group": "event_message",
        "event_message_regex": LOGCAT_TAG_MESSAGE_REGEX,
    },
    "timestamp": {
        "field": "timestamp",
        "formats": ["%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S.%f"],
        "length": 23,
    },
    "level": {
        "field": "prio",
        "map": {
            "V": "VERBOSE",
            "D": "DEBUG",
            "I": "INFO",
            "W": "WARN",
            "E": "ERROR",
            "F": "ERROR",
            "A": "ERROR",
        },
    },
    # OkHttp escribe en logcat con etiquetas como "okhttp.OkHttpClient" u "OkHttp".
    "http": {"event_regex": r"(?i)^okhttp", "only_events": True},
    "header_fields": [],
    "session": {},
    "explanations": {},
    "event_colors": [{"contains_any": ["OKHTTP"], "color": "#B9A2E8"}],
}


def logcat_profile_data():
    """Copia de los datos del perfil de logcat (para usarla de plantilla)."""
    return copy.deepcopy(LOGCAT_PROFILE_DATA)


def logcat_profile():
    return Profile(logcat_profile_data())

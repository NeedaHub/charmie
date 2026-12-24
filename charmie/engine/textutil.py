# -*- coding: utf-8 -*-
"""Utilidades de texto independientes de la app observada."""
import json

# Límites de texto que la vista de log pinta en línea.
MAX_INLINE_MESSAGE_CHARS = 12000
MAX_INLINE_JSON_CHARS = 8000


# JSON embebido en mensajes de log. Se busca un objeto/array válido dentro
# del mensaje para soportar prefijos tipo "WS response: {...}".
def decode_log_bytes(data):
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replace"

def find_json_payload(text):
    stripped_start = len(text) - len(text.lstrip())
    if stripped_start < len(text) and text[stripped_start] == "[":
        arr_end = _find_balanced_json_end(text, stripped_start)
        if arr_end is not None:
            candidate = text[stripped_start:arr_end]
            try:
                return {
                    "value": json.loads(candidate),
                    "text": candidate,
                    "start": stripped_start,
                    "end": arr_end,
                }
            except json.JSONDecodeError:
                return None

    start = text.find("{")
    attempts = 0
    while start >= 0 and attempts < 64:
        attempts += 1
        obj_start = start
        obj_end = _find_balanced_json_end(text, obj_start)
        if obj_end is not None:
            candidate = text[obj_start:obj_end]
            try:
                return {
                    "value": json.loads(candidate),
                    "text": candidate,
                    "start": obj_start,
                    "end": obj_end,
                }
            except json.JSONDecodeError:
                start = text.find("{", obj_start + 1)
                continue
        start = text.find("{", obj_start + 1)

    return None

def _find_balanced_json_end(text, start):
    opening = text[start]
    closing = "}" if opening == "{" else "]"
    stack = [closing]
    in_string = False
    escaped = False
    for pos in range(start + 1, len(text)):
        ch = text[pos]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if not stack or ch != stack[-1]:
                return None
            stack.pop()
            if not stack:
                return pos + 1
    return None


# Nivel según el evento o mensaje
def detect_level(event, message, json_info=None):
    if json_info:
        if json_info.get("is_error"):
            return "ERROR"
        # Evita que claves como "error" o "msgError" conviertan una
        # respuesta JSON correcta en error por busqueda textual.
        message = message.replace(json_info.get("text", ""), "")

    combined = (event + " " + message).upper()
    if "ERROR" in combined or "WTF" in combined:   return "ERROR"
    if "WARN" in combined:                          return "WARN"
    if "SUCCESS" in combined:                       return "INFO"
    if "DEBUG" in combined:                         return "DEBUG"
    if "VERBOSE" in combined:                       return "VERBOSE"
    return ""

def level_tag(level):
    l = level.upper()
    if l == "ERROR":   return "ERROR"
    if l == "WARN":    return "WARN"
    if l == "INFO":    return "INFO"
    if l == "DEBUG":   return "DEBUG"
    if l == "VERBOSE": return "VERBOSE"
    return "MSG"

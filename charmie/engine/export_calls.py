# -*- coding: utf-8 -*-
"""Exportación de las llamadas HTTP reconstruidas a HAR 1.2 y a colección Postman v2.1.

Las llamadas son los dicts que crea ``LogEngine._process_api_record``. El log no siempre
trae todo lo que piden estos formatos, y aquí no se inventa nada:

- ``endpoint`` con esquema (``https://…``) se usa tal cual. Si es una ruta relativa o
  tiene otro formato, en HAR se deja la URL como viene (con un ``comment`` que lo avisa)
  y en Postman se antepone la variable de colección ``{{baseUrl}}``, vacía, para que la
  rellene quien importe la colección.
- ``start_fecha`` se convierte con ``parse_date`` (normalmente el parser de fechas del
  perfil activo). Si no se puede, HAR —que exige ``startedDateTime``— lleva la época
  Unix y un ``comment`` con la fecha original.
- La fecha del log no trae zona horaria: se escribe sin desfase (hora local del móvil).
- ``duration`` ("123ms", "1.5s") se pasa a milisegundos; si no se entiende, ``time`` = 0.
- Llamada fallida o sin respuesta en el log: en HAR, ``status`` 0 y ``_error`` con el
  motivo; en Postman, sin respuesta guardada y el motivo en la descripción.
- ``mimeType`` sale de la cabecera Content-Type; si falta y el cuerpo es JSON reconocido,
  ``application/json``; si no, vacío.
"""
import datetime
import json
import re
from urllib.parse import parse_qsl, urlsplit

HAR_VERSION = "1.2"
POSTMAN_SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
CREATOR_NAME = "Charmie"

_DURATION_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(ms|s)?\s*$", re.IGNORECASE)
_EPOCH = "1970-01-01T00:00:00.000Z"


def _headers(call, key):
    """Lista de (clave, valor) de la llamada, tolerando None o elementos mal formados."""
    out = []
    for item in call.get(key) or ():
        try:
            name, value = item
        except (TypeError, ValueError):
            continue
        out.append((str(name), "" if value is None else str(value)))
    return out


def _header_value(headers, name):
    name = name.lower()
    for key, value in headers:
        if key.lower() == name:
            return value
    return ""


def _request_body(call):
    payload = call.get("request_json") or {}
    return payload.get("text") or "", bool(payload)


def _response_body(call):
    payload = call.get("response_json") or {}
    if payload.get("text"):
        return payload["text"], True
    return call.get("response_text") or "", False


def _mime_type(headers, is_json):
    ctype = _header_value(headers, "Content-Type")
    if ctype:
        return ctype
    return "application/json" if is_json else ""


def _is_absolute(endpoint):
    return "://" in endpoint


def _duration_ms(text):
    m = _DURATION_RE.match(str(text or ""))
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    if (m.group(2) or "ms").lower() == "s":
        value *= 1000
    return value


def _failure_reason(call):
    """Motivo si la llamada no tiene respuesta utilizable; "" si la tiene."""
    if call.get("failed"):
        return str(call["failed"])
    if call.get("status") is None:
        return "sin respuesta en el log"
    return ""


def _iso_date(value, parse_date):
    parsed = None
    if parse_date and value:
        try:
            parsed = parse_date(value)
        except Exception:
            parsed = None
    if parsed is None and value:
        try:
            parsed = datetime.datetime.fromisoformat(str(value))
        except ValueError:
            parsed = None
    if not isinstance(parsed, datetime.datetime):
        return None
    return parsed.isoformat(timespec="milliseconds")


def _query_pairs(endpoint):
    query = urlsplit(endpoint).query if "?" in endpoint else ""
    return parse_qsl(query, keep_blank_values=True)


# ── HAR ───────────────────────────────────────────────────────────────────────
def _har_entry(call, parse_date):
    method = (call.get("method") or "").upper()
    endpoint = (call.get("endpoint") or "").strip()
    comments = []

    started = _iso_date(call.get("start_fecha"), parse_date)
    if started is None:
        started = _EPOCH
        original = call.get("start_fecha") or "desconocida"
        comments.append(f"Fecha original no convertible: {original}")
    if not _is_absolute(endpoint):
        comments.append("El log no trae esquema ni host: URL tal como aparece")

    req_headers = _headers(call, "request_headers")
    resp_headers = _headers(call, "response_headers")

    request = {
        "method": method,
        "url": endpoint,
        "httpVersion": "HTTP/1.1",
        "cookies": [],
        "headers": [{"name": k, "value": v} for k, v in req_headers],
        "queryString": [{"name": k, "value": v} for k, v in _query_pairs(endpoint)],
        "headersSize": -1,
        "bodySize": 0,
    }
    body, is_json = _request_body(call)
    if body:
        request["postData"] = {"mimeType": _mime_type(req_headers, is_json), "text": body}
        request["bodySize"] = len(body.encode("utf-8"))

    failure = _failure_reason(call)
    resp_body, resp_is_json = _response_body(call)
    content = {
        "size": len(resp_body.encode("utf-8")),
        "mimeType": _mime_type(resp_headers, resp_is_json),
    }
    if resp_body:
        content["text"] = resp_body
    response = {
        "status": int(call["status"]) if call.get("status") is not None else 0,
        "statusText": call.get("status_reason") or "",
        "httpVersion": "HTTP/1.1" if call.get("status") is not None else "",
        "cookies": [],
        "headers": [{"name": k, "value": v} for k, v in resp_headers],
        "content": content,
        "redirectURL": _header_value(resp_headers, "Location"),
        "headersSize": -1,
        "bodySize": len(resp_body.encode("utf-8")) if resp_body else (0 if call.get("status") is not None else -1),
    }
    if failure:
        response["_error"] = failure

    ms = _duration_ms(call.get("duration"))
    if ms is None:
        ms = 0
        if call.get("status") is not None:
            comments.append("Duración desconocida")
    entry = {
        "startedDateTime": started,
        "time": ms,
        "request": request,
        "response": response,
        "cache": {},
        # Solo se conoce el total: se imputa a la espera del servidor.
        "timings": {"send": 0, "wait": ms, "receive": 0},
    }
    if comments:
        entry["comment"] = ". ".join(comments)
    return entry


def to_har(calls, parse_date=None, creator_version=""):
    """Devuelve un dict HAR 1.2 con una entrada por llamada (en el orden recibido).

    ``parse_date``: función texto → datetime (o None) para ``start_fecha``.
    """
    return {
        "log": {
            "version": HAR_VERSION,
            "creator": {"name": CREATOR_NAME, "version": creator_version or ""},
            "pages": [],
            "entries": [_har_entry(call, parse_date) for call in calls or ()],
        }
    }


# ── Postman ───────────────────────────────────────────────────────────────────
def _postman_url(endpoint):
    if not _is_absolute(endpoint):
        path_part = endpoint.split("?", 1)[0]
        query = _query_pairs(endpoint)
        raw = "{{baseUrl}}" + ("" if endpoint.startswith("/") or not endpoint else "/") + endpoint
        return {
            "raw": raw,
            "host": ["{{baseUrl}}"],
            "path": [p for p in path_part.split("/") if p],
            "query": [{"key": k, "value": v} for k, v in query],
        }
    parts = urlsplit(endpoint)
    url = {
        "raw": endpoint,
        "protocol": parts.scheme,
        "host": [h for h in (parts.hostname or "").split(".") if h],
        "path": [p for p in parts.path.split("/") if p],
        "query": [{"key": k, "value": v} for k, v in _query_pairs(endpoint)],
    }
    try:
        port = parts.port
    except ValueError:
        port = None
    if port:
        url["port"] = str(port)
    return url


def _postman_request(call):
    endpoint = (call.get("endpoint") or "").strip()
    req_headers = _headers(call, "request_headers")
    request = {
        "method": (call.get("method") or "").upper(),
        "header": [{"key": k, "value": v} for k, v in req_headers],
        "url": _postman_url(endpoint),
    }
    body, is_json = _request_body(call)
    if body:
        request["body"] = {"mode": "raw", "raw": body}
        if is_json or "json" in _header_value(req_headers, "Content-Type").lower():
            request["body"]["options"] = {"raw": {"language": "json"}}
    return request


def _postman_item(call):
    endpoint = (call.get("endpoint") or "").strip()
    method = (call.get("method") or "").upper()
    request = _postman_request(call)
    item = {"name": f"{method} {endpoint}".strip(), "request": request, "response": []}
    notes = []
    if call.get("start_fecha"):
        notes.append(f"Fecha en el log: {call['start_fecha']}")
    failure = _failure_reason(call)
    if failure:
        notes.append(f"Sin respuesta: {failure}")
    else:
        resp_headers = _headers(call, "response_headers")
        resp_body, resp_is_json = _response_body(call)
        response = {
            "name": f"{call.get('status')} {call.get('status_reason') or ''}".strip(),
            "originalRequest": request,
            "status": call.get("status_reason") or "",
            "code": int(call["status"]),
            "header": [{"key": k, "value": v} for k, v in resp_headers],
            "cookie": [],
            "body": resp_body,
        }
        if resp_is_json or "json" in _header_value(resp_headers, "Content-Type").lower():
            response["_postman_previewlanguage"] = "json"
        if call.get("duration"):
            ms = _duration_ms(call.get("duration"))
            if ms is not None:
                response["responseTime"] = ms
        item["response"].append(response)
    if notes:
        request["description"] = "\n".join(notes)
    return item


def to_postman(calls, name):
    """Devuelve un dict de colección Postman v2.1 con un elemento por llamada."""
    calls = list(calls or ())
    collection = {
        "info": {"name": name or "Llamadas", "schema": POSTMAN_SCHEMA},
        "item": [_postman_item(call) for call in calls],
    }
    if any(not _is_absolute((c.get("endpoint") or "").strip()) for c in calls):
        collection["variable"] = [{
            "key": "baseUrl",
            "value": "",
            "type": "string",
            "description": "El log no trae esquema ni host para estas llamadas: rellénalo antes de lanzarlas.",
        }]
    return collection


def dumps(data):
    """JSON legible y en UTF-8 sin escapar (lo que se escribe en disco)."""
    return json.dumps(data, ensure_ascii=False, indent=2)

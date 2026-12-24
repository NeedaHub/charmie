# -*- coding: utf-8 -*-
"""Exportación de llamadas a HAR 1.2 y a colección Postman v2.1."""
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import export_calls


def parse_date(text):
    return datetime.datetime.strptime(text[:23], "%d-%m-%Y-%H:%M:%S:%f")


def _call(**over):
    call = {
        "id": 1,
        "method": "POST",
        "endpoint": "https://api.example.test:8443/v1/items?page=2&q=niño",
        "start_fecha": "05-03-2026-10:11:12:345",
        "request_headers": [("Content-Type", "application/json; charset=UTF-8"), ("Authorization", "Bearer x")],
        "response_headers": [("Content-Type", "application/json"), ("X-Trace", "abc")],
        "request_json": {"text": '{"name":"ñu"}', "value": {"name": "ñu"}},
        "response_json": {"text": '{"ok":true}', "value": {"ok": True}},
        "response_text": "",
        "status": 201,
        "status_reason": "Created",
        "duration": "123ms",
        "failed": "",
    }
    call.update(over)
    return call


OK = _call()
FAILED = _call(id=2, method="get", endpoint="/v1/ping", request_json=None, response_json=None,
               response_headers=[], status=None, status_reason="", duration="",
               failed="java.net.SocketTimeoutException: timeout")
NO_RESPONSE = _call(id=3, method="GET", endpoint="v1/status", request_headers=[], request_json=None,
                    response_json=None, response_headers=[], status=None, status_reason="",
                    duration="", start_fecha="fecha rara")
TEXT_BODY = _call(id=4, method="GET", endpoint="http://h.test/plain", request_json=None, response_json=None,
                  response_headers=[], response_text="hola", status=200, status_reason="OK", duration="1.5s")
CALLS = [OK, FAILED, NO_RESPONSE, TEXT_BODY]


def test_har_structure():
    har = export_calls.to_har(CALLS, parse_date=parse_date, creator_version="1.0")
    json.loads(export_calls.dumps(har))  # serializable
    log = har["log"]
    assert log["version"] == "1.2"
    assert log["creator"] == {"name": "Charmie", "version": "1.0"}
    assert len(log["entries"]) == 4
    for entry in log["entries"]:
        for key in ("startedDateTime", "time", "request", "response", "cache", "timings"):
            assert key in entry, key
        for key in ("method", "url", "httpVersion", "cookies", "headers", "queryString", "headersSize", "bodySize"):
            assert key in entry["request"], key
        for key in ("status", "statusText", "httpVersion", "cookies", "headers", "content",
                    "redirectURL", "headersSize", "bodySize"):
            assert key in entry["response"], key
        assert "size" in entry["response"]["content"] and "mimeType" in entry["response"]["content"]
        for key in ("send", "wait", "receive"):
            assert entry["timings"][key] >= 0
        assert entry["time"] >= 0


def test_har_ok_call():
    entry = export_calls.to_har([OK], parse_date=parse_date)["log"]["entries"][0]
    assert entry["startedDateTime"] == "2026-03-05T10:11:12.345"
    assert entry["time"] == 123 and entry["timings"]["wait"] == 123
    req = entry["request"]
    assert req["method"] == "POST" and req["url"] == OK["endpoint"]
    assert {"name": "Authorization", "value": "Bearer x"} in req["headers"]
    assert {"name": "page", "value": "2"} in req["queryString"]
    assert {"name": "q", "value": "niño"} in req["queryString"]
    assert req["postData"] == {"mimeType": "application/json; charset=UTF-8", "text": '{"name":"ñu"}'}
    assert req["bodySize"] == len('{"name":"ñu"}'.encode("utf-8"))
    resp = entry["response"]
    assert resp["status"] == 201 and resp["statusText"] == "Created"
    assert {"name": "X-Trace", "value": "abc"} in resp["headers"]
    assert resp["content"]["text"] == '{"ok":true}' and resp["content"]["mimeType"] == "application/json"
    assert "_error" not in resp and "comment" not in entry


def test_har_failed_and_missing_response():
    failed, missing = export_calls.to_har([FAILED, NO_RESPONSE], parse_date=parse_date)["log"]["entries"]
    assert failed["request"]["method"] == "GET"
    assert failed["request"]["url"] == "/v1/ping"
    assert "postData" not in failed["request"]
    assert failed["response"]["status"] == 0
    assert failed["response"]["_error"] == FAILED["failed"]
    assert "esquema ni host" in failed["comment"]
    assert missing["response"]["status"] == 0
    assert missing["response"]["_error"] == "sin respuesta en el log"
    assert missing["startedDateTime"] == "1970-01-01T00:00:00.000Z"
    assert "fecha rara" in missing["comment"]
    assert "text" not in missing["response"]["content"]


def test_har_plain_text_response():
    entry = export_calls.to_har([TEXT_BODY])["log"]["entries"][0]
    assert entry["time"] == 1500
    assert entry["response"]["content"]["text"] == "hola"
    assert entry["response"]["content"]["mimeType"] == ""  # sin cabecera: no se inventa


def test_postman_structure():
    col = export_calls.to_postman(CALLS, "Prueba")
    json.loads(export_calls.dumps(col))
    assert col["info"]["name"] == "Prueba"
    assert col["info"]["schema"] == "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
    assert len(col["item"]) == 4
    for item in col["item"]:
        assert item["name"]
        req = item["request"]
        assert req["method"] and isinstance(req["header"], list) and req["url"]["raw"]
        assert isinstance(item["response"], list)
    # Hay rutas relativas: variable baseUrl vacía para que la rellene el usuario
    assert col["variable"][0]["key"] == "baseUrl" and col["variable"][0]["value"] == ""
    assert "variable" not in export_calls.to_postman([OK, TEXT_BODY], "x")


def test_postman_ok_call():
    item = export_calls.to_postman([OK], "x")["item"][0]
    req = item["request"]
    assert req["url"]["protocol"] == "https"
    assert req["url"]["host"] == ["api", "example", "test"]
    assert req["url"]["port"] == "8443"
    assert req["url"]["path"] == ["v1", "items"]
    assert {"key": "q", "value": "niño"} in req["url"]["query"]
    assert {"key": "Content-Type", "value": "application/json; charset=UTF-8"} in req["header"]
    assert req["body"]["mode"] == "raw" and req["body"]["raw"] == '{"name":"ñu"}'
    assert req["body"]["options"]["raw"]["language"] == "json"
    resp = item["response"][0]
    assert resp["code"] == 201 and resp["status"] == "Created"
    assert resp["body"] == '{"ok":true}'
    assert {"key": "X-Trace", "value": "abc"} in resp["header"]
    assert resp["originalRequest"] is req
    assert resp["responseTime"] == 123


def test_postman_failed_and_missing_response():
    failed, missing = export_calls.to_postman([FAILED, NO_RESPONSE], "x")["item"][:2]
    assert failed["response"] == [] and missing["response"] == []
    assert "SocketTimeoutException" in failed["request"]["description"]
    assert "sin respuesta en el log" in missing["request"]["description"]
    assert failed["request"]["url"]["raw"] == "{{baseUrl}}/v1/ping"
    assert missing["request"]["url"]["raw"] == "{{baseUrl}}/v1/status"
    assert missing["request"]["url"]["path"] == ["v1", "status"]
    assert "body" not in failed["request"]


def test_empty():
    assert export_calls.to_har([])["log"]["entries"] == []
    assert export_calls.to_postman([], "")["item"] == []


def main():
    test_har_structure()
    test_har_ok_call()
    test_har_failed_and_missing_response()
    test_har_plain_text_response()
    test_postman_structure()
    test_postman_ok_call()
    test_postman_failed_and_missing_response()
    test_empty()
    print("export calls ok")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Documento de evidencia: selección de llamadas, escapado y secciones."""
import base64
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import evidence

WHEN = datetime.datetime(2026, 3, 14, 9, 26, 53)
PNG = b"\x89PNG\r\n\x1a\nfalso"

CALLS = [
    {"method": "get", "endpoint": "api/antes", "start_idx": 1, "end_idx": 4, "status": 200, "duration": "12ms"},
    {"method": "post", "endpoint": "api/login?x=1&y=<2>", "start_idx": 8, "end_idx": 14, "status": 500,
     "status_reason": "Server Error", "duration": "340ms", "start_fecha": "14/03 09:26:50",
     "request_json": {"value": {"user": "ana", "nota": "<b>hola</b>"}},
     "response_json": {"value": {"error": 1, "msg": "a & b"}}},
    {"method": "get", "endpoint": "api/abierta", "start_idx": 20, "end_idx": None, "status": None},
    {"method": "get", "endpoint": "api/despues", "start_idx": 30, "end_idx": 31, "status": 204,
     "response_text": "texto plano"},
]


def records(*indices):
    return [{"idx": i, "level": "ERROR" if i == 10 else "INFO", "raw": f"linea {i} <script>alert(1)</script> & co"}
            for i in indices]


def sample(images=()):
    recs = records(10, 20)
    return {
        "title": "Fallo <al> entrar",
        "description": "Pasos:\n1. abrir & entrar",
        "generated_at": WHEN,
        "context": evidence.context_items("Demo", {"device": "Pixel <7>", "json": {"x": 1}, "idx": 3, "app": ""},
                                          "ana", WHEN),
        "lines": [evidence.log_line_item(r) for r in recs],
        "calls": [evidence.call_item(c) for c in evidence.related_calls(CALLS, recs)],
        "images": list(images),
    }


def test_related_calls_by_overlap():
    names = lambda recs: [c["endpoint"] for c in evidence.related_calls(CALLS, recs)]
    assert names(records(10)) == ["api/login?x=1&y=<2>"]
    assert names(records(8)) == ["api/login?x=1&y=<2>"]
    assert names(records(14, 31)) == ["api/login?x=1&y=<2>", "api/despues"]
    # Sin fin conocido, la llamada ocupa solo su línea de inicio.
    assert names(records(20)) == ["api/abierta"]
    assert names(records(21)) == []
    assert names(records(5, 6, 7)) == []
    assert evidence.related_calls(CALLS, [{"raw": "sin índice"}]) == []


def test_call_item_formats_payloads():
    item = evidence.call_item(CALLS[1])
    assert item["method"] == "POST" and item["status_text"] == "500 Server Error"
    assert '"nota": "<b>hola</b>"' in item["request"] and "\n  " in item["request"]
    assert evidence.call_item(CALLS[3])["response"] == "texto plano"
    assert evidence.call_item(CALLS[2])["status_text"] == "sin respuesta"
    big = dict(CALLS[1], request_json={"value": "x" * (evidence.MAX_PAYLOAD_CHARS + 50)})
    assert evidence.call_item(big)["request"].endswith("(recortado)")


def test_context_items_skip_internal_fields():
    items = dict(evidence.context_items("Demo", {"device": "Pixel", "json": {}, "idx": 1, "app": ""}, "ana", WHEN))
    assert items["Fecha de generación"] == "14/03/2026 09:26:53"
    assert items["Perfil"] == "Demo" and items["Usuario de sesión"] == "ana" and items["Device"] == "Pixel"
    assert "Json" not in items and "Idx" not in items and "App" not in items


def test_html_escapes_everything():
    for for_print in (False, True):
        doc = evidence.build_html(sample(), for_print=for_print)
        assert "<script>" not in doc and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; co" in doc
        assert "<b>hola</b>" not in doc and "&lt;b&gt;hola&lt;/b&gt;" in doc
        assert "Fallo &lt;al&gt; entrar" in doc and "Pixel &lt;7&gt;" in doc
        assert "api/login?x=1&amp;y=&lt;2&gt;" in doc
        assert "a &amp; b" in doc


def test_html_sections():
    doc = evidence.build_html(sample())
    assert doc.startswith("<!doctype html>")
    assert "Líneas del log (2)" in doc and "Llamadas HTTP (2)" in doc and "Contexto" in doc
    assert "Capturas" not in doc
    assert 'class="line error"' in doc
    assert "status-bad" in doc
    # Autocontenido: ni hojas de estilo ni scripts externos.
    assert "<link" not in doc and "<script" not in doc and "http://" not in doc and "https://" not in doc
    empty = evidence.build_html({"title": "", "generated_at": WHEN})
    assert "<h1>Evidencia</h1>" in empty and "<h2>" not in empty


def test_images_inline_or_as_resources():
    images = [{"data": PNG, "mime": "image/png", "width": 1080, "height": 2340, "caption": "tras <pulsar>"}]
    doc = evidence.build_html(sample(images))
    assert "data:image/png;base64," + base64.b64encode(PNG).decode("ascii") in doc
    assert "Captura 1 · tras &lt;pulsar&gt;" in doc
    printed = evidence.build_html(sample(images), for_print=True)
    assert "data:" not in printed and evidence.image_resource_name(0) in printed
    # La captura cabe en la página sin deformarse.
    width, height = evidence._print_size(1080, 2340)
    assert height <= 400 and width <= 260 and abs(width / height - 1080 / 2340) < 0.01
    assert f'width="{width}" height="{height}"' in printed


def test_default_file_name():
    assert evidence.default_file_name("Fallo: login/entrada?", WHEN) == "evidencia_Fallo_login_entrada_20260314_092653"
    assert evidence.default_file_name("", WHEN) == "evidencia_20260314_092653"


def main():
    test_related_calls_by_overlap()
    test_call_item_formats_payloads()
    test_context_items_skip_internal_fields()
    test_html_escapes_everything()
    test_html_sections()
    test_images_inline_or_as_resources()
    test_default_file_name()
    print("evidence ok")


if __name__ == "__main__":
    main()

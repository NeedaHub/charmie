# -*- coding: utf-8 -*-
"""Paquete de evidencia: un documento con las líneas del log, las llamadas y las capturas.

Este módulo no depende de Qt: recibe datos planos (diccionarios y bytes de imagen) y
devuelve el HTML. La misma función sirve para el fichero HTML autocontenido (imágenes en
base64) y para el PDF, que se imprime con ``QTextDocument``: en ese caso se le pasa
``for_print=True`` y el HTML se limita a lo que ese motor entiende (tablas, colores de
fondo, ``pre``), y las imágenes se nombran para registrarlas como recursos del documento.

Todo el texto que llega del log se escapa: una línea puede traer ``<``, ``&`` o HTML.
"""
import base64
import datetime
import html
import json
import re

from charmie.engine.barcodes import visible_controls

MAX_PAYLOAD_CHARS = 20000
_UNSAFE_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

# Paleta sobria pensada para imprimir: fondo claro y un único color de acento.
_INK = "#1F2328"
_MUTED = "#5F6670"
_RULE = "#D5D9DE"
_SOFT = "#F4F6F8"
_ERROR = "#A4262C"
_WARN = "#8A5A00"
_OK = "#1E6B3A"


def _esc(value):
    return html.escape("" if value is None else str(value), quote=True)


# ── Selección de datos ────────────────────────────────────────────────────────
def related_calls(api_calls, records):
    """Llamadas cuyo rango de líneas (``start_idx``..``end_idx``) toca alguna de ``records``."""
    indices = sorted({rec.get("idx") for rec in records if isinstance(rec.get("idx"), int)})
    if not indices:
        return []
    related = []
    for call in api_calls:
        start, end = call.get("start_idx"), call.get("end_idx")
        if not isinstance(start, int):
            continue
        if not isinstance(end, int) or end < start:
            end = start
        if any(start <= idx <= end for idx in indices):
            related.append(call)
    return related


def _payload_text(payload):
    """Texto legible de un cuerpo JSON capturado: formateado si se puede."""
    if not payload:
        return ""
    value = payload.get("value") if isinstance(payload, dict) else payload
    if value is not None:
        try:
            text = json.dumps(value, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            text = str(value)
    else:
        text = payload.get("text", "") if isinstance(payload, dict) else str(payload)
    if len(text) > MAX_PAYLOAD_CHARS:
        text = text[:MAX_PAYLOAD_CHARS] + "\n… (recortado)"
    return text


def call_item(call):
    """Llamada HTTP resumida para el documento."""
    status = call.get("status")
    if status is None:
        status_text = "fallida" if call.get("failed") else "sin respuesta"
    else:
        status_text = str(status)
        if call.get("status_reason"):
            status_text += " " + str(call["status_reason"])
    response = _payload_text(call.get("response_json"))
    if not response:
        response = (call.get("response_text") or "").strip()[:MAX_PAYLOAD_CHARS]
    return {
        "method": (call.get("method") or "").upper(),
        "endpoint": call.get("endpoint", ""),
        "status": status,
        "status_text": status_text,
        "failed": call.get("failed", ""),
        "duration": call.get("duration", ""),
        "time": call.get("start_fecha", ""),
        "request": _payload_text(call.get("request_json")),
        "response": response,
    }


def log_line_item(rec):
    return {
        "idx": rec.get("idx"),
        "level": (rec.get("level") or "").upper(),
        "text": visible_controls(rec.get("raw") or rec.get("message") or ""),
    }


def context_items(profile_name="", device_meta=None, session_user="", generated_at=None):
    """Pares (etiqueta, valor) con el contexto en que se generó la evidencia."""
    generated_at = generated_at or datetime.datetime.now()
    items = [("Fecha de generación", generated_at.strftime("%d/%m/%Y %H:%M:%S"))]
    if profile_name:
        items.append(("Perfil", profile_name))
    if session_user:
        items.append(("Usuario de sesión", session_user))
    for key, value in (device_meta or {}).items():
        # Solo datos simples: los metadatos pueden arrastrar estructuras internas del parseo.
        if key in ("idx", "json") or isinstance(value, (dict, list, tuple)) or value in (None, ""):
            continue
        items.append((str(key).replace("_", " ").capitalize(), str(value)))
    return items


def default_file_name(title, when=None):
    when = when or datetime.datetime.now()
    clean = _UNSAFE_FILE_CHARS.sub(" ", title or "").strip().strip(".")
    clean = re.sub(r"\s+", "_", clean)[:60]
    stamp = when.strftime("%Y%m%d_%H%M%S")
    return f"evidencia_{clean}_{stamp}" if clean else f"evidencia_{stamp}"


# ── Documento ─────────────────────────────────────────────────────────────────
_SCREEN_CSS = f"""
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #FFFFFF; color: {_INK};
       font: 14px/1.5 "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif; }}
main {{ max-width: 980px; margin: 0 auto; padding: 40px 32px 56px; }}
h1 {{ font-size: 24px; line-height: 1.25; margin: 0 0 6px; }}
h2 {{ font-size: 16px; margin: 36px 0 12px; padding-bottom: 6px; border-bottom: 1px solid {_RULE}; }}
h3 {{ font-size: 14px; margin: 0; font-weight: 600; }}
.subtitle {{ color: {_MUTED}; margin: 0 0 20px; }}
.description {{ white-space: pre-wrap; margin: 0 0 8px; }}
table.context {{ border-collapse: collapse; width: 100%; }}
table.context th, table.context td {{ text-align: left; vertical-align: top; padding: 6px 10px;
       border-bottom: 1px solid {_RULE}; }}
table.context th {{ width: 34%; color: {_MUTED}; font-weight: 500; }}
pre {{ margin: 0; white-space: pre-wrap; word-break: break-word; overflow-wrap: anywhere;
       font: 12px/1.45 Consolas, "Cascadia Mono", Menlo, monospace; }}
.log {{ background: {_SOFT}; border: 1px solid {_RULE}; border-radius: 6px; padding: 10px 12px; }}
.log .line {{ padding: 1px 0; }}
.log .error {{ color: {_ERROR}; }}
.log .warn {{ color: {_WARN}; }}
.call {{ border: 1px solid {_RULE}; border-radius: 6px; margin: 0 0 14px; page-break-inside: avoid; }}
.call header {{ padding: 8px 12px; background: {_SOFT}; border-bottom: 1px solid {_RULE}; }}
.call .meta {{ color: {_MUTED}; font-size: 12px; }}
.call .body {{ padding: 8px 12px 12px; }}
.call .label {{ color: {_MUTED}; font-size: 12px; margin: 8px 0 4px; }}
.status-ok {{ color: {_OK}; font-weight: 600; }}
.status-bad {{ color: {_ERROR}; font-weight: 600; }}
.shots {{ display: flex; flex-wrap: wrap; gap: 18px; }}
figure {{ margin: 0; page-break-inside: avoid; }}
figure img {{ display: block; max-width: 100%; max-height: 640px; border: 1px solid {_RULE}; border-radius: 6px; }}
figcaption {{ color: {_MUTED}; font-size: 12px; margin-top: 6px; }}
footer {{ margin-top: 40px; color: {_MUTED}; font-size: 12px; }}
@media print {{ main {{ padding: 0; }} h2 {{ page-break-after: avoid; }} }}
"""

# QTextDocument entiende un subconjunto de CSS: sin flex, sin bordes redondeados, sin max-width.
_PRINT_CSS = f"""
body {{ color: {_INK}; font-family: "Segoe UI", Arial, sans-serif; font-size: 10pt; }}
h1 {{ font-size: 17pt; margin-bottom: 2px; }}
h2 {{ font-size: 12.5pt; margin-top: 18px; margin-bottom: 6px; }}
h3 {{ font-size: 10.5pt; margin: 0; }}
.subtitle {{ color: {_MUTED}; }}
.muted {{ color: {_MUTED}; font-size: 9pt; }}
pre {{ font-family: Consolas, "Courier New", monospace; font-size: 8.5pt; white-space: pre-wrap; margin: 0; }}
.error {{ color: {_ERROR}; }}
.warn {{ color: {_WARN}; }}
.status-ok {{ color: {_OK}; font-weight: bold; }}
.status-bad {{ color: {_ERROR}; font-weight: bold; }}
th {{ color: {_MUTED}; font-weight: normal; text-align: left; }}
"""


def _level_class(level):
    if level in ("ERROR", "E", "FATAL", "F", "CRITICAL"):
        return "error"
    if level in ("WARN", "WARNING", "W"):
        return "warn"
    return ""


def _status_class(item):
    status = item.get("status")
    if item.get("failed") or (isinstance(status, int) and status >= 400) or status is None:
        return "status-bad"
    return "status-ok"


def _section_context(items, for_print):
    rows = "".join(
        f'<tr><th>{_esc(label)}</th><td>{_esc(value)}</td></tr>' for label, value in items
    )
    if for_print:
        return (f'<table width="100%" cellspacing="0" cellpadding="4" border="0">{rows}</table>')
    return f'<table class="context">{rows}</table>'


def _section_log(lines, for_print):
    parts = []
    for line in lines:
        css = _level_class(line.get("level", ""))
        text = _esc(line.get("text", ""))
        if for_print:
            parts.append(f'<pre class="{css}">{text}</pre>' if css else f"<pre>{text}</pre>")
        else:
            parts.append(f'<pre class="line {css}">{text}</pre>' if css else f'<pre class="line">{text}</pre>')
    if for_print:
        return (f'<table width="100%" cellspacing="0" cellpadding="8" border="0" bgcolor="{_SOFT}">'
                f'<tr><td>{"".join(parts)}</td></tr></table>')
    return f'<div class="log">{"".join(parts)}</div>'


def _call_meta(item):
    bits = []
    if item.get("time"):
        bits.append(item["time"])
    if item.get("duration"):
        bits.append("duración " + str(item["duration"]))
    if item.get("failed"):
        bits.append("error: " + str(item["failed"]))
    return " · ".join(bits)


def _section_calls(calls, for_print):
    parts = []
    for item in calls:
        head = (f'{_esc(item["method"])} {_esc(item["endpoint"])} '
                f'<span class="{_status_class(item)}">{_esc(item["status_text"])}</span>')
        meta = _esc(_call_meta(item))
        payloads = []
        for label, key in (("Petición", "request"), ("Respuesta", "response")):
            text = item.get(key) or ""
            if text:
                payloads.append((label, text))
        if for_print:
            body = "".join(
                f'<p class="muted">{label}</p><pre>{_esc(text)}</pre>' for label, text in payloads
            ) or '<p class="muted">Sin cuerpo capturado.</p>'
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="6" border="1" '
                f'style="border-color: {_RULE}; border-style: solid; margin-bottom: 10px;">'
                f'<tr><td bgcolor="{_SOFT}"><h3>{head}</h3><span class="muted">{meta}</span></td></tr>'
                f'<tr><td>{body}</td></tr></table><p></p>'
            )
        else:
            body = "".join(
                f'<div class="label">{label}</div><pre>{_esc(text)}</pre>' for label, text in payloads
            ) or '<div class="label">Sin cuerpo capturado.</div>'
            parts.append(
                f'<section class="call"><header><h3>{head}</h3>'
                f'<div class="meta">{meta}</div></header><div class="body">{body}</div></section>'
            )
    return "".join(parts)


def _print_size(width, height, max_width=260, max_height=400):
    """Tamaño con que se pinta una captura en el PDF, sin deformarla."""
    if not width or not height:
        return max_width, 0
    scale = min(max_width / width, max_height / height, 1.0)
    return max(1, int(width * scale)), max(1, int(height * scale))


def _section_images(images, for_print):
    parts = []
    for number, image in enumerate(images, 1):
        caption = f"Captura {number}" + (f" · {image['caption']}" if image.get("caption") else "")
        if for_print:
            width, height = _print_size(image.get("width", 0), image.get("height", 0))
            size = f'width="{width}"' + (f' height="{height}"' if height else "")
            parts.append(
                f'<td valign="top" width="50%"><img src="{_esc(image_resource_name(number - 1))}" {size}><br>'
                f'<span class="muted">{_esc(caption)}</span></td>'
            )
        else:
            data = base64.b64encode(image.get("data", b"")).decode("ascii")
            mime = image.get("mime") or "image/png"
            parts.append(
                f'<figure><img src="data:{_esc(mime)};base64,{data}" alt="{_esc(caption)}">'
                f'<figcaption>{_esc(caption)}</figcaption></figure>'
            )
    if for_print:
        # Dos capturas por fila: en vertical caben dos en el ancho de un A4.
        rows = "".join(f"<tr>{''.join(parts[i:i + 2])}</tr>" for i in range(0, len(parts), 2))
        return f'<table width="100%" cellspacing="0" cellpadding="6" border="0">{rows}</table>'
    return f'<div class="shots">{"".join(parts)}</div>'


def image_resource_name(index):
    """Nombre con que se registra la imagen ``index`` en el QTextDocument del PDF."""
    return f"evidence-image-{index}.png"


def build_html(evidence, for_print=False):
    """HTML del documento de evidencia.

    ``evidence`` es un diccionario con ``title``, ``description``, ``generated_at``
    (datetime), ``context`` (pares etiqueta/valor), ``lines`` (de ``log_line_item``),
    ``calls`` (de ``call_item``) e ``images`` (``data`` en bytes, ``mime``, ``width``,
    ``height``, ``caption``). Las secciones vacías no aparecen.
    """
    title = (evidence.get("title") or "").strip() or "Evidencia"
    generated_at = evidence.get("generated_at") or datetime.datetime.now()
    stamp = generated_at.strftime("%d/%m/%Y %H:%M")
    description = (evidence.get("description") or "").strip()
    sections = []

    if description:
        if for_print:
            paragraphs = "".join(f"<p>{_esc(p)}</p>" for p in description.split("\n"))
            sections.append(f"<h2>Descripción</h2>{paragraphs}")
        else:
            sections.append(f'<h2>Descripción</h2><p class="description">{_esc(description)}</p>')
    if evidence.get("context"):
        sections.append("<h2>Contexto</h2>" + _section_context(evidence["context"], for_print))
    if evidence.get("images"):
        sections.append("<h2>Capturas</h2>" + _section_images(evidence["images"], for_print))
    if evidence.get("lines"):
        count = len(evidence["lines"])
        sections.append(f"<h2>Líneas del log ({count})</h2>" + _section_log(evidence["lines"], for_print))
    if evidence.get("calls"):
        count = len(evidence["calls"])
        sections.append(f"<h2>Llamadas HTTP ({count})</h2>" + _section_calls(evidence["calls"], for_print))

    head_title = _esc(title)
    subtitle = f"Evidencia generada el {_esc(stamp)}"
    if for_print:
        return (
            f'<html><head><meta charset="utf-8"><title>{head_title}</title>'
            f"<style>{_PRINT_CSS}</style></head><body>"
            f'<h1>{head_title}</h1><p class="subtitle">{subtitle}</p>'
            f'{"".join(sections)}</body></html>'
        )
    return (
        "<!doctype html>\n"
        '<html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{head_title}</title><style>{_SCREEN_CSS}</style></head><body><main>"
        f'<h1>{head_title}</h1><p class="subtitle">{subtitle}</p>'
        f'{"".join(sections)}'
        f"<footer>{subtitle}.</footer></main></body></html>\n"
    )

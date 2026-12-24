# -*- coding: utf-8 -*-
"""Lógica del editor de perfiles, sin Qt.

* ``preview_lines`` prueba una expresión de línea contra líneas de muestra.
* ``editor_values`` / ``merge_editor_values`` pasan de un ``profile.json`` a los
  valores que gestiona el editor y de vuelta, sin tocar el resto de claves.
* ``save_profile_data`` escribe el JSON respetando el estilo del fichero.
"""
import copy
import datetime
import json
import os
import re

from charmie.engine.profile import DEFAULT_EVENT_MESSAGE_REGEX, PROFILE_FILE, new_profile_folder, profile_file

EVENT_MESSAGE_GROUP = "event_message"
# Fecha de referencia para estimar cuánto ocupa una marca de tiempo con un formato.
_LONGEST_SAMPLE = datetime.datetime(2000, 12, 28, 23, 59, 59, 999999)


class PreviewResult:
    """Resultado de probar una expresión de línea contra unas líneas de muestra."""

    def __init__(self, columns=(), rows=(), error="", warnings=()):
        self.columns = list(columns)
        self.rows = list(rows)        # [{"line", "matched", "values": {col: str}}]
        self.error = error
        self.warnings = list(warnings)

    @property
    def matched(self):
        return sum(1 for row in self.rows if row["matched"])


def compile_regex(pattern):
    """(expresión compilada o None, mensaje de error o "")."""
    if not (pattern or "").strip():
        return None, ""
    try:
        return re.compile(pattern), ""
    except re.error as exc:
        where = f" (posición {exc.pos})" if exc.pos is not None else ""
        return None, f"{exc.msg}{where}"


def regex_groups(pattern):
    """Grupos con nombre de la expresión, en orden de aparición; [] si no compila."""
    compiled, _error = compile_regex(pattern)
    if not compiled:
        return []
    return [name for name, _index in sorted(compiled.groupindex.items(), key=lambda item: item[1])]


def fields_from_regex(pattern, event_message_group=EVENT_MESSAGE_GROUP):
    """Campos de ``line_format.fields``: los grupos con nombre salvo el de evento y mensaje."""
    return [name for name in regex_groups(pattern) if name != event_message_group]


def _parse_timestamp(value, formats):
    for fmt in formats:
        try:
            return datetime.datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def timestamp_length(formats):
    lengths = [len(_LONGEST_SAMPLE.strftime(fmt)) for fmt in formats if fmt]
    return max(lengths) if lengths else 19


def preview_lines(pattern, lines, event_message_group=EVENT_MESSAGE_GROUP,
                  event_message_regex="", timestamp_field="", timestamp_formats=()):
    """Aplica la expresión a cada línea de muestra.

    Columnas: un grupo con nombre por columna; si existe el grupo de evento y
    mensaje, además «evento» y «mensaje» separados; y si hay campo y formatos
    de fecha, si la marca de tiempo se entiende.
    """
    lines = [line.rstrip("\r\n") for line in lines if line.strip()]
    compiled, error = compile_regex(pattern)
    if error:
        return PreviewResult(rows=[{"line": line, "matched": False, "values": {}} for line in lines], error=error)
    if compiled is None:
        return PreviewResult(
            rows=[{"line": line, "matched": False, "values": {}} for line in lines],
            warnings=["Escribe la expresión regular de línea para ver cómo se separa cada línea."],
        )

    split_re, split_error = compile_regex(event_message_regex or DEFAULT_EVENT_MESSAGE_REGEX)
    warnings = []
    if split_error:
        warnings.append(f"La separación de evento y mensaje no compila: {split_error}")
    groups = [name for name, _i in sorted(compiled.groupindex.items(), key=lambda item: item[1])]
    columns = list(groups)
    has_event_message = event_message_group in groups
    if has_event_message:
        columns += ["evento", "mensaje"]
    else:
        warnings.append(
            f"La expresión no tiene el grupo «{event_message_group}»: el visor no sabrá qué parte es "
            "el evento y el mensaje."
        )
    check_time = bool(timestamp_field and timestamp_formats)
    if check_time:
        if timestamp_field not in groups:
            warnings.append(f"El campo de fecha «{timestamp_field}» no es un grupo de la expresión.")
            check_time = False
        else:
            columns.append("fecha válida")

    rows = []
    for line in lines:
        match = compiled.search(line)
        if not match:
            rows.append({"line": line, "matched": False, "values": {}})
            continue
        values = {name: (value or "").strip() for name, value in match.groupdict().items()}
        if has_event_message:
            event, message = _split_event_message(values.get(event_message_group, ""), split_re)
            values["evento"] = event
            values["mensaje"] = message
        if check_time:
            parsed = _parse_timestamp(values.get(timestamp_field, ""), timestamp_formats)
            values["fecha válida"] = "sí" if parsed else "no"
        rows.append({"line": line, "matched": True, "values": values})
    if check_time and rows and not any(row["values"].get("fecha válida") == "sí" for row in rows if row["matched"]):
        if any(row["matched"] for row in rows):
            warnings.append("Ninguna marca de tiempo se entiende con los formatos indicados.")
    return PreviewResult(columns, rows, "", warnings)


def _split_event_message(text, split_re):
    """Igual que el motor: «- texto» es solo mensaje; si no casa, todo es mensaje."""
    text = (text or "").strip()
    if not text:
        return "", ""
    if text.startswith("-"):
        return "", text.lstrip("-").strip()
    match = split_re.match(text) if split_re else None
    if match:
        groups = match.groupdict()
        return (groups.get("event") or "").strip(), (groups.get("message") or "").strip()
    return "", text


# ── Valores del editor ↔ profile.json ────────────────────────────────────────
def new_profile_template():
    """Datos de partida de un perfil nuevo (los mismos que ``create_profile``)."""
    return {
        "schema_version": 1,
        "id": "",
        "name": "",
        "package": "",
        "description": "",
        "log_source": {"remote_dir": "", "file_glob": "*.log", "today_file": ""},
        "line_format": {"regex": "", "fields": []},
        "header_fields": [],
        "session": {},
        "explanations": {},
    }


def editor_values(data):
    """Valores que muestra el editor, sacados de los datos de un perfil."""
    data = data or {}
    source = data.get("log_source") or {}
    line = data.get("line_format") or {}
    timestamp = data.get("timestamp") or {}
    http = data.get("http") or {}
    events = ([http["event"]] if http.get("event") else []) + list(http.get("events") or ())
    return {
        "name": data.get("name") or "",
        "package": data.get("package") or "",
        "remote_dir": source.get("remote_dir") or "",
        "file_glob": source.get("file_glob") or "",
        "today_file": source.get("today_file") or "",
        "regex": line.get("regex") or "",
        "event_message_regex": line.get("event_message_regex") or "",
        "line_start_marker": line.get("line_start_marker") or "",
        "timestamp_field": timestamp.get("field") or "",
        "timestamp_formats": list(timestamp.get("formats") or ()),
        "http_events": events,
        "http_event_regex": http.get("event_regex") or "",
        "header_fields": [
            (d.get("key", ""), d.get("label") or d.get("key", "")) for d in data.get("header_fields") or ()
        ],
        "session_user_field": (data.get("session") or {}).get("user_field") or "",
    }


def _set(container, key, value):
    """Asigna conservando el orden; no crea claves nuevas para valores vacíos."""
    if value in ("", [], None) and key not in container:
        return
    container[key] = value


def _section(data, key):
    section = data.get(key)
    if not isinstance(section, dict):
        section = {}
        data[key] = section
    return section


def merge_editor_values(original, values):
    """Datos nuevos del perfil: ``original`` con los valores del editor aplicados.

    Las claves que el editor no gestiona se conservan tal cual y en su sitio;
    las que sí gestiona se reemplazan en su posición o se añaden al final.
    """
    data = copy.deepcopy(original or {})
    data.pop("builtin", None)
    _set(data, "name", values.get("name", "").strip())
    _set(data, "package", values.get("package", "").strip())

    source = _section(data, "log_source")
    _set(source, "remote_dir", values.get("remote_dir", "").strip())
    _set(source, "file_glob", values.get("file_glob", "").strip())
    _set(source, "today_file", values.get("today_file", "").strip())

    line = _section(data, "line_format")
    regex = values.get("regex", "").strip()
    line["regex"] = regex
    group = line.get("event_message_group") or EVENT_MESSAGE_GROUP
    line["fields"] = fields_from_regex(regex, group)
    _set(line, "event_message_regex", values.get("event_message_regex", "").strip())
    _set(line, "line_start_marker", values.get("line_start_marker", ""))

    formats = [fmt.strip() for fmt in values.get("timestamp_formats") or () if fmt.strip()]
    ts_field = values.get("timestamp_field", "").strip()
    if ts_field or formats or "timestamp" in data:
        timestamp = _section(data, "timestamp")
        _set(timestamp, "field", ts_field)
        _set(timestamp, "formats", formats)
        if formats:
            old_formats = list((original or {}).get("timestamp", {}).get("formats") or ())
            if formats != old_formats or "length" not in timestamp:
                timestamp["length"] = timestamp_length(formats)

    events = [name.strip() for name in values.get("http_events") or () if name.strip()]
    event_regex = values.get("http_event_regex", "").strip()
    if events or event_regex or "http" in data:
        http = _section(data, "http")
        if len(events) <= 1 and "events" not in http:
            _set(http, "event", events[0] if events else "")
        else:
            http.pop("event", None)
            http["events"] = events
        _set(http, "event_regex", event_regex)

    header = [{"key": key, "label": label or key} for key, label in values.get("header_fields") or () if key]
    old_header = (original or {}).get("header_fields")
    if header != _plain_header(old_header):
        _set(data, "header_fields", header)

    user_field = values.get("session_user_field", "").strip()
    if user_field or "session" in data:
        _set(_section(data, "session"), "user_field", user_field)
    return data


def _plain_header(entries):
    """header_fields de un perfil en la forma que produce el editor."""
    if entries is None:
        return None
    return [{"key": d.get("key", ""), "label": d.get("label") or d.get("key", "")} for d in entries]


# ── Lectura y escritura ──────────────────────────────────────────────────────
def read_profile_data(path):
    with open(profile_file(path), "r", encoding="utf-8") as f:
        return json.load(f)


def dump_profile_json(data, newline="\n", final_newline=True):
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if final_newline:
        text += "\n"
    return text.replace("\n", newline)


def save_profile_data(path, data):
    """Escribe los datos en el ``profile.json`` de ``path`` (carpeta o fichero).

    Conserva los finales de línea y el salto final del fichero que había.
    Devuelve la ruta del JSON escrito.
    """
    json_path = profile_file(path)
    newline, final_newline = "\n", True
    if os.path.isfile(json_path):
        with open(json_path, "rb") as f:
            previous = f.read()
        newline = "\r\n" if b"\r\n" in previous else "\n"
        final_newline = previous.endswith(b"\n")
    text = dump_profile_json(data, newline, final_newline)
    tmp_path = json_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp_path, json_path)
    return json_path


def save_new_profile(data):
    """Crea la carpeta de un perfil nuevo en la del usuario y guarda en ella sus datos."""
    folder = new_profile_folder(data.get("name") or "perfil")
    data = dict(data)
    data["id"] = os.path.basename(folder)
    ordered = {"schema_version": data.pop("schema_version", 1), "id": data.pop("id")}
    ordered.update(data)
    save_profile_data(os.path.join(folder, PROFILE_FILE), ordered)
    return folder

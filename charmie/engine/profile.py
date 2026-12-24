# -*- coding: utf-8 -*-
"""Perfiles de app.

Un perfil es una carpeta con un ``profile.json`` que describe una app concreta:
dónde deja sus logs, qué formato tiene cada línea, cómo se detectan sus sesiones
y qué significa cada traza. Todo lo que el visor sabe de una app vive ahí; el
código de ``charmie`` es el mismo para cualquiera.

Opcionalmente la carpeta trae:

* ``traces.json``  — glosario de trazas documentadas (``traces_file``).
* un módulo Python — explicadores con lógica propia (``plugin``). Es código que
  se ejecuta dentro de la app, así que solo deben cargarse perfiles de confianza.
"""
import importlib.util
import json
import os
import re

from charmie.engine.builtin_docs import ANDROID_FAMILY_DOCS
from charmie.resources import APP_NAME, resource_path

PROFILE_FILE = "profile.json"
PROFILE_ENV_VAR = "CHARMIE_PROFILE"
PROFILES_DIR = "profiles"

DEFAULT_EVENT_MESSAGE_REGEX = r"^(?P<event>.*?)\s+-\s+(?P<message>.*)$"
DEFAULT_EVENT_COLOR = "#A7B0BA"

# Textos del motor que un perfil puede sustituir en su sección "texts".
DEFAULT_TEXTS = {
    "source_default": "Inferido desde el texto del log.",
    "source_specific": "Documentación funcional específica del visor.",
    "source_area_operation": "Documentado por el diccionario de pantallas y operaciones del perfil.",
    "source_operation": "Documentado por el diccionario de operaciones del perfil.",
    "source_area": "Documentado por el diccionario de pantallas del perfil.",
    "source_event_family": "Documentado por familia de evento del perfil.",
    "trace_source_header_code": "Coincidencias encontradas en la documentación del perfil:",
    "trace_source_header_doc": "Coincidencias encontradas en la documentación funcional:",
    "generic_no_description": "Se clasifica por palabras clave porque no hay una descripción documentada para este mensaje.",
    "help_processes_subtitle": "Procesos automáticos documentados en el perfil activo",
}


def _compile(pattern):
    return re.compile(pattern) if pattern else None


class Profile:
    """Vista ya validada y compilada de un ``profile.json``."""

    def __init__(self, data=None, base_dir=None):
        data = data or {}
        self.data = data
        self.base_dir = base_dir
        self.load_error = ""
        self.source_path = base_dir
        self.id = data.get("id") or data.get("name") or ""
        self.package = data.get("package") or ""
        self.name = data.get("name") or self.id or "Sin perfil"
        self.description = data.get("description") or ""

        source = data.get("log_source") or {}
        self.remote_dir = (source.get("remote_dir") or "").rstrip("/")
        self.file_glob = source.get("file_glob") or "*.log"
        self.today_file = source.get("today_file") or ""

        line = data.get("line_format") or {}
        self.line_re = _compile(line.get("regex"))
        self.fields = tuple(line.get("fields") or ())
        self.event_message_group = line.get("event_message_group") or "event_message"
        self.event_message_re = re.compile(line.get("event_message_regex") or DEFAULT_EVENT_MESSAGE_REGEX)
        self.partial_event_re = _compile(line.get("partial_event_regex"))
        self.partial_patterns = {
            key: re.compile(pattern) for key, pattern in (line.get("partial_fields") or {}).items()
        }
        self.line_start_marker = line.get("line_start_marker") or ""
        self.meta_marker_field = line.get("meta_marker_field") or ""

        timestamp = data.get("timestamp") or {}
        self.timestamp_field = timestamp.get("field") or "fecha"
        self.timestamp_formats = tuple(timestamp.get("formats") or ())
        self.timestamp_length = int(timestamp.get("length") or 19)

        # Nivel declarado: "level": {"field": "prio", "map": {"E": "ERROR", ...}}.
        # Sin él, el motor deduce el nivel por palabras del texto.
        level = data.get("level") or {}
        self.level_field = level.get("field") or ""
        self.level_map = {str(k): str(v) for k, v in (level.get("map") or {}).items()}

        # Eventos de las trazas HTTP: "event" (uno), "events" (varios) y/o
        # "event_regex" (patrón). Con "only_events", las líneas de otros eventos
        # nunca se toman como parte de una llamada aunque lo parezcan.
        http = data.get("http") or {}
        names = ([http["event"]] if http.get("event") else []) + list(http.get("events") or ())
        self.http_event = names[0] if names else ""
        self.http_event_re = _compile(http.get("event_regex"))
        # Sin nada declarado se conserva la comparación histórica con "".
        self.http_events = tuple(names) or (() if self.http_event_re else ("",))
        self.http_only_events = bool(http.get("only_events"))
        self.header_fields = [
            (d["key"], d.get("label") or d["key"]) for d in data.get("header_fields") or ()
        ]
        self.header_keys = tuple(key for key, _label in self.header_fields)
        self.inline_meta = [
            (d["key"], d.get("prefix") or d["key"]) for d in data.get("inline_meta") or ()
        ]
        self.json_errors = data.get("json_errors") or {}

        # Lecturas de códigos: "barcode_reads": {"code_regex": "...(?P<code>...)",
        # "mode_regex": "...(?P<mode>...)", "camera_modes": ["Camara"]}. El modo vale
        # para las lecturas siguientes, hasta que el log registre otro.
        reads = data.get("barcode_reads") or {}
        self.scan_code_re = _compile(reads.get("code_regex"))
        self.scan_mode_re = _compile(reads.get("mode_regex"))
        self.scan_camera_modes = {str(mode).lower() for mode in reads.get("camera_modes") or ()}

        self.session = data.get("session") or {}
        self.session_user_field = self.session.get("user_field") or ""
        inference = self.session.get("user_inference") or {}
        composite_text = inference.get("composite_text_pattern") or {}
        self.user_inference = {
            "text_patterns": [re.compile(p) for p in inference.get("text_patterns") or ()],
            "composite_text_pattern": (
                (re.compile(composite_text["regex"]), composite_text.get("format", ""))
                if composite_text.get("regex") else None
            ),
            "payload_user_key": inference.get("payload_user_key") or "",
            "payload_user_re": _compile(inference.get("payload_user_regex")),
            "payload_nested_keys": tuple(inference.get("payload_nested_keys") or ()),
            "payload_composite": inference.get("payload_composite") or None,
        }

        exp = data.get("explanations") or {}
        self.page_event = exp.get("page_event") or ""
        self.event_hints = {name: tuple(pair) for name, pair in (exp.get("event_hints") or {}).items()}
        self.area_docs = [
            (tuple(d["needles"]), d["summary"], d["detail"]) for d in exp.get("area_docs") or ()
        ]
        self.operation_docs = [
            (tuple(d["needles"]), d["summary"], d["detail"]) for d in exp.get("operation_docs") or ()
        ]
        self.message_hints = [(d["needle"], d["detail"]) for d in exp.get("message_hints") or ()]
        self.family_docs = self._build_family_docs(exp.get("family_docs") or ())
        self.event_family_hints = [
            (d["name"], d["summary"], d["detail"]) for d in exp.get("event_family_hints") or ()
        ]
        self.keyword_details = [
            (tuple(d["contains_any"]), d["detail"]) for d in exp.get("keyword_details") or ()
        ]
        self.generic_keyword_details = [
            (tuple(d["contains_any"]), d["detail"]) for d in exp.get("generic_keyword_details") or ()
        ]
        self.entities = [(tuple(d["words"]), d["label"]) for d in exp.get("entities") or ()]
        self.specific_rules = list(exp.get("specific_rules") or ())

        self.texts = dict(DEFAULT_TEXTS)
        self.texts.update(data.get("texts") or {})
        self.event_colors = [
            (tuple(str(n).upper() for n in d["contains_any"]), d["color"])
            for d in data.get("event_colors") or ()
        ]
        self.automatic_processes = list(data.get("automatic_processes") or ())

        self.traces = self._load_traces(data.get("traces_file"))
        self._plugin_file = data.get("plugin") or ""
        self._plugin = None
        self._plugin_loaded = False

    # ── construcción ─────────────────────────────────────────────────────────
    @staticmethod
    def _build_family_docs(entries):
        docs = []
        included = False
        for entry in entries:
            if entry.get("include") == "android":
                docs.extend(ANDROID_FAMILY_DOCS)
                included = True
                continue
            docs.append({
                "needles": tuple(entry["needles"]),
                "summary": entry["summary"],
                "details": list(entry.get("details") or ()),
                "source": entry.get("source", ""),
            })
        if not included:
            docs.extend(ANDROID_FAMILY_DOCS)
        return docs

    def _load_traces(self, traces_file):
        if not (traces_file and self.base_dir):
            return []
        try:
            with open(os.path.join(self.base_dir, traces_file), "r", encoding="utf-8") as f:
                return json.load(f).get("traces", [])
        except Exception:
            return []

    # ── consulta ─────────────────────────────────────────────────────────────
    @property
    def is_empty(self):
        return not self.id

    @property
    def is_builtin(self):
        """Perfil integrado en la app (no viene de ningún fichero)."""
        return bool(self.data.get("builtin"))

    @property
    def has_http_events(self):
        return bool(self.http_event_re) or any(self.http_events)

    def is_http_event(self, event):
        event = event or ""
        if event in self.http_events:
            return True
        return bool(self.http_event_re and self.http_event_re.search(event))

    def mapped_level(self, rec):
        """Nivel según el campo declarado en "level", o "" si no hay mapeo para la línea."""
        if not self.level_field:
            return ""
        value = (rec.get(self.level_field) or "").strip()
        return self.level_map.get(value, "")

    def text(self, key):
        return self.texts.get(key, "")

    def event_color(self, event):
        name = (event or "").upper()
        for needles, color in self.event_colors:
            if any(needle in name for needle in needles):
                return color
        return DEFAULT_EVENT_COLOR

    def remote_log_path(self, when):
        """Ruta en el dispositivo del log del día ``when`` (``datetime``), o ""."""
        if not (self.remote_dir and self.today_file):
            return ""
        return f"{self.remote_dir}/{when.strftime(self.today_file)}"

    def strip_to_line_start(self, raw):
        """Recorta lo que preceda a la cabecera de línea; "" si no es una línea de log."""
        marker = self.line_start_marker
        if not marker:
            return raw
        pos = raw.find(marker)
        return raw[pos:].strip() if pos >= 0 else ""

    # ── plugin ───────────────────────────────────────────────────────────────
    def _plugin_module(self):
        if not self._plugin_loaded:
            self._plugin_loaded = True
            if self._plugin_file and self.base_dir:
                path = os.path.join(self.base_dir, self._plugin_file)
                spec = importlib.util.spec_from_file_location(f"charmie_profile_{self.id}", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self._plugin = module
        return self._plugin

    def call_plugin(self, handler, engine, event, message, rec):
        module = self._plugin_module()
        fn = getattr(module, handler, None) if module else None
        return fn(engine, event, message, rec) if fn else None


def profile_file(path):
    """Ruta del JSON de un perfil, dada su carpeta o el propio fichero."""
    return os.path.join(path, PROFILE_FILE) if os.path.isdir(path) else path


def profile_exists(path):
    return bool(path) and os.path.isfile(profile_file(path))


def load_profile(path):
    """Carga un perfil desde su carpeta o desde su fichero JSON."""
    json_path = profile_file(path)
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not (data.get("id") or data.get("name")):
        raise ValueError("El fichero no es un perfil de app: le falta \"id\" o \"name\".")
    profile = Profile(data, base_dir=os.path.dirname(os.path.abspath(json_path)))
    profile.source_path = path
    return profile


def profile_summary(path):
    """(nombre, subtítulo) de un perfil sin cargarlo entero. El subtítulo es el paquete o el id."""
    fallback = os.path.splitext(os.path.basename(path.rstrip("/\\")))[0]
    try:
        with open(profile_file(path), "r", encoding="utf-8") as f:
            data = json.load(f)
        name = data.get("name") or data.get("id") or fallback
        return name, data.get("package") or data.get("id") or ""
    except Exception:
        return fallback, ""


def profile_display_name(path):
    return profile_summary(path)[0]


def user_profiles_dir():
    """Carpeta del usuario donde se guardan los perfiles creados desde la app."""
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, APP_NAME, PROFILES_DIR)


def new_profile_folder(name):
    """Crea y devuelve una carpeta libre en la del usuario para un perfil llamado ``name``."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "perfil"
    base = user_profiles_dir()
    folder = os.path.join(base, slug)
    suffix = 2
    while os.path.exists(folder):
        folder = os.path.join(base, f"{slug}-{suffix}")
        suffix += 1
    os.makedirs(folder)
    return folder


def create_profile(name, package="", remote_dir="", file_glob="", today_file=""):
    """Crea un perfil mínimo en la carpeta del usuario y devuelve su ruta."""
    folder = new_profile_folder(name)
    data = {
        "schema_version": 1,
        "id": os.path.basename(folder),
        "name": name.strip(),
        "package": package.strip(),
        "description": "",
        "log_source": {
            "remote_dir": remote_dir.strip(),
            "file_glob": file_glob.strip() or "*.log",
            "today_file": today_file.strip(),
        },
        "line_format": {"regex": "", "fields": []},
        "header_fields": [],
        "session": {},
        "explanations": {},
    }
    with open(os.path.join(folder, PROFILE_FILE), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return folder


def discover_profiles():
    """Perfiles instalados con la app y los creados por el usuario, en orden alfabético."""
    found = []
    for root in (resource_path(PROFILES_DIR), user_profiles_dir()):
        if not os.path.isdir(root):
            continue
        found.extend(
            os.path.join(root, name)
            for name in sorted(os.listdir(root))
            if os.path.isfile(os.path.join(root, name, PROFILE_FILE))
        )
    return found


_active = None


def fallback_profile():
    """Perfil que se usa cuando no hay ninguno: el integrado de logcat de Android."""
    from charmie.engine.builtin_profiles import logcat_profile  # evita el import circular
    return logcat_profile()


def active_profile():
    """Perfil en uso: el de ``CHARMIE_PROFILE``, o el primero instalado, o el de logcat."""
    global _active
    if _active is None:
        path = os.environ.get(PROFILE_ENV_VAR) or next(iter(discover_profiles()), "")
        if path:
            try:
                _active = load_profile(path)
            except Exception as exc:
                _active = fallback_profile()
                _active.load_error = f"{path}: {exc}"
        else:
            _active = fallback_profile()
    return _active


def set_active_profile(profile):
    global _active
    _active = profile
    return profile

# -*- coding: utf-8 -*-
"""Macros: listas ordenadas de pasos que se repiten en el dispositivo.

Un paso puede tocar un elemento por su texto, escribir texto, pulsar una tecla, esperar
un tiempo, esperar a que aparezca un texto o rellenar un formulario guardado. El
ejecutor va paso a paso, informa de cada uno, se puede cancelar entre pasos y se para
en el primer fallo.

Como el autorrelleno de formularios, no depende de Qt: recibe una función
``adb(*args, timeout, binary)`` y reutiliza la lectura de pantalla de ``forms``.
"""
import json
import os
import threading
import time
import uuid

from charmie.engine import forms
from charmie.resources import APP_NAME

MACROS_FILE = "macros.json"

STEP_TYPES = (
    ("tap", "Tocar un elemento"),
    ("text", "Escribir texto"),
    ("key", "Pulsar tecla"),
    ("wait", "Esperar"),
    ("wait_text", "Esperar a que aparezca un texto"),
    ("form", "Rellenar formulario"),
)
STEP_LABELS = dict(STEP_TYPES)

# Tecla: (nombre en pantalla, código de ``input keyevent``).
KEYS = {
    "back": ("Atrás", "4"),
    "enter": ("Intro", "66"),
    "home": ("Inicio", "3"),
}

DEFAULT_WAIT_MS = 1000
DEFAULT_TIMEOUT_MS = 10000
# Pausa tras tocar o pulsar para que la pantalla reaccione antes del paso siguiente.
SETTLE_SECONDS = 0.4
POLL_SECONDS = 0.5


class MacroError(Exception):
    """Fallo de un paso: el mensaje es el detalle que se muestra al usuario."""


# ── Modelo ────────────────────────────────────────────────────────────────────
def new_macro(name="", profile_id=""):
    return {"id": uuid.uuid4().hex, "name": name, "profile": profile_id, "steps": []}


def new_step(kind, **values):
    defaults = {
        "tap": {"text": ""},
        "text": {"value": "", "secret": False},
        "key": {"key": "back"},
        "wait": {"ms": DEFAULT_WAIT_MS},
        "wait_text": {"text": "", "timeout_ms": DEFAULT_TIMEOUT_MS},
        "form": {"form_id": ""},
    }
    if kind not in defaults:
        raise ValueError(f"Tipo de paso desconocido: {kind}")
    step = {"type": kind, **defaults[kind]}
    step.update({k: v for k, v in values.items() if k in defaults[kind]})
    return step


def _ms(value, default):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def describe_step(step, form_names=None):
    """Frase corta que resume un paso, sin mostrar nunca un valor secreto."""
    kind = step.get("type")
    if kind == "tap":
        return f"Tocar «{step.get('text', '')}»"
    if kind == "text":
        if step.get("secret"):
            return "Escribir texto secreto"
        return f"Escribir «{step.get('value', '')}»"
    if kind == "key":
        return f"Pulsar {KEYS.get(step.get('key'), (step.get('key', '?'),))[0]}"
    if kind == "wait":
        return f"Esperar {_ms(step.get('ms'), DEFAULT_WAIT_MS)} ms"
    if kind == "wait_text":
        seconds = _ms(step.get("timeout_ms"), DEFAULT_TIMEOUT_MS) / 1000
        return f"Esperar a «{step.get('text', '')}» (máx. {seconds:g} s)"
    if kind == "form":
        name = (form_names or {}).get(step.get("form_id"), "")
        return f"Rellenar formulario «{name}»" if name else "Rellenar formulario (no encontrado)"
    return f"Paso desconocido ({kind})"


# ── Guardado ──────────────────────────────────────────────────────────────────
def macros_path():
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, APP_NAME, MACROS_FILE)


def load_macros(path=None):
    """Macros guardadas, con los textos secretos ya descifrados en memoria."""
    path = path or macros_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            stored = json.load(f).get("macros", [])
    except Exception:
        return []
    macros = []
    for item in stored:
        macro = new_macro(item.get("name", ""), item.get("profile", ""))
        macro["id"] = item.get("id") or macro["id"]
        for raw in item.get("steps", []):
            kind = raw.get("type")
            if kind not in STEP_LABELS:
                continue
            values = dict(raw)
            if kind == "text" and raw.get("secret"):
                values["value"] = forms.reveal_secret(raw.get("protected", ""))
            macro["steps"].append(new_step(kind, **values))
        macros.append(macro)
    return macros


def save_macros(macros, path=None):
    """Guarda las macros. Un texto secreto nunca se escribe en claro."""
    path = path or macros_path()
    stored = []
    for macro in macros:
        steps = []
        for step in macro.get("steps", []):
            item = dict(new_step(step.get("type"), **step))
            if item["type"] == "text" and item.get("secret"):
                value = item.pop("value", "")
                item["protected"] = forms.protect_secret(value) if value and forms.secrets_supported() else ""
            steps.append(item)
        stored.append({
            "id": macro.get("id") or uuid.uuid4().hex,
            "name": macro.get("name", ""),
            "profile": macro.get("profile", ""),
            "steps": steps,
        })
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "macros": stored}, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ── Pantalla ──────────────────────────────────────────────────────────────────
def find_text_node(nodes, text):
    """Nodo con ese texto: exacto (como los botones de formularios) o, si no, el único que lo contenga."""
    node = forms.find_button(nodes, text)
    if node is not None:
        return node
    wanted = text.strip().lower()
    if not wanted:
        return None
    containing = [n for n in nodes if n["bounds"] and any(wanted in t.lower() for t in forms._node_texts(n))]
    clickable = [n for n in containing if n.get("clickable") == "true"]
    for group in (clickable, containing):
        if len(group) == 1:
            return group[0]
    return None


def screen_texts(nodes):
    """Textos visibles de la pantalla para elegir a qué tocar: primero los de elementos pulsables."""
    seen = []
    ranked = sorted(
        (n for n in nodes if n["bounds"]),
        key=lambda n: (0 if n.get("clickable") == "true" else 1, n["position"]),
    )
    for node in ranked:
        # El texto de un campo de contraseña son puntos: no sirve para localizarlo.
        if node.get("password") == "true":
            continue
        for text in forms._node_texts(node):
            if text not in seen:
                seen.append(text)
    return seen


# ── Ejecución ─────────────────────────────────────────────────────────────────
class MacroRunner:
    """Ejecuta una macro en el dispositivo con la función ``adb`` que se le pasa.

    ``forms_by_id`` da los formularios guardados para los pasos "rellenar formulario".
    ``cancel()`` puede llamarse desde otro hilo: la macro se detiene antes del paso
    siguiente (o durante una espera).
    """

    def __init__(self, adb, forms_by_id=None, settle=SETTLE_SECONDS, poll=POLL_SECONDS, clock=time.monotonic):
        self._adb = adb
        self._filler = forms.FormFiller(adb)
        self._forms = dict(forms_by_id or {})
        self._settle = settle
        self._poll = poll
        self._clock = clock
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    @property
    def cancelled(self):
        return self._cancel.is_set()

    def _pause(self, seconds):
        """Espera interrumpible. True si se ha cancelado mientras tanto."""
        if seconds > 0:
            return self._cancel.wait(seconds)
        return self._cancel.is_set()

    def _shell(self, command):
        self._adb("shell", command, timeout=20)

    def _settle_after_action(self):
        self._pause(self._settle)

    # ── pasos ────────────────────────────────────────────────────────────────
    def _tap(self, step):
        text = step.get("text", "").strip()
        if not text:
            raise MacroError("el paso no dice qué tocar")
        node = find_text_node(self._filler.read_screen(), text)
        if node is None:
            raise MacroError(f"no encuentro «{text}» en la pantalla")
        x, y = forms._center(node)
        self._shell(f"input tap {x} {y}")
        self._settle_after_action()
        return "tocado"

    def _text(self, step):
        value = step.get("value", "")
        if not value:
            raise MacroError("no hay texto que escribir" if not step.get("secret") else
                             "el texto secreto está vacío o no se pudo descifrar")
        self._shell("input text " + forms.escape_input_text(value))
        self._settle_after_action()
        odd = forms.untypable_characters(value)
        if odd and not step.get("secret"):
            return "escrito, salvo estos caracteres que adb no sabe escribir: " + " ".join(odd)
        return "escrito"

    def _key(self, step):
        key = KEYS.get(step.get("key"))
        if key is None:
            raise MacroError(f"tecla desconocida: {step.get('key')}")
        self._shell("input keyevent " + key[1])
        self._settle_after_action()
        return "pulsada"

    def _wait(self, step):
        self._pause(_ms(step.get("ms"), DEFAULT_WAIT_MS) / 1000)
        return "hecho"

    def _wait_text(self, step):
        text = step.get("text", "").strip()
        if not text:
            raise MacroError("el paso no dice qué texto esperar")
        timeout = _ms(step.get("timeout_ms"), DEFAULT_TIMEOUT_MS) / 1000
        deadline = self._clock() + timeout
        while True:
            if find_text_node(self._filler.read_screen(), text) is not None:
                return "aparecido"
            if self._cancel.is_set():
                return "cancelado"
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise MacroError(f"«{text}» no ha aparecido en {timeout:g} s")
            if self._pause(min(self._poll, remaining)):
                return "cancelado"

    def _form(self, step):
        form = self._forms.get(step.get("form_id"))
        if form is None:
            raise MacroError("el formulario ya no existe")
        report = self._filler.fill(form)
        failed = [item for item in report if not item["ok"]]
        if failed:
            raise MacroError("; ".join(f"{item['label']}: {item['detail']}" for item in failed))
        self._settle_after_action()
        return "rellenado"

    def run(self, macro, progress=None):
        """Ejecuta los pasos en orden. Devuelve ``{"ok", "cancelled", "steps": [...]}``."""
        runners = {
            "tap": self._tap, "text": self._text, "key": self._key,
            "wait": self._wait, "wait_text": self._wait_text, "form": self._form,
        }
        form_names = {key: form.get("name", "") for key, form in self._forms.items()}
        steps = macro.get("steps", [])
        report = []
        for number, step in enumerate(steps, 1):
            label = describe_step(step, form_names)
            if self._cancel.is_set():
                break
            if progress:
                progress(f"Paso {number} de {len(steps)}: {label}…")
            try:
                runner = runners.get(step.get("type"))
                if runner is None:
                    raise MacroError("tipo de paso desconocido")
                detail = runner(step)
            except (MacroError, forms.FormError) as exc:
                report.append({"number": number, "label": label, "ok": False, "detail": str(exc)})
                return {"ok": False, "cancelled": False, "steps": report}
            except Exception as exc:
                detail = str(exc) or exc.__class__.__name__
                report.append({"number": number, "label": label, "ok": False, "detail": detail})
                return {"ok": False, "cancelled": False, "steps": report}
            if detail == "cancelado":
                break
            report.append({"number": number, "label": label, "ok": True, "detail": detail})
        cancelled = self._cancel.is_set() and len(report) < len(steps)
        return {"ok": not cancelled, "cancelled": cancelled, "steps": report}

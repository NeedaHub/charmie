# -*- coding: utf-8 -*-
"""Autorrelleno de formularios en el dispositivo.

Un formulario guardado es una lista de campos (etiqueta + valor) y, si se quiere,
el botón que lo envía. Para rellenarlo se lee la jerarquía de la pantalla con
``uiautomator dump``, se localiza cada campo, se toca y se escribe su valor con
``adb shell input``.

Este módulo no depende de Qt: recibe una función ``adb(*args, timeout, binary)``
y con eso lee la pantalla y actúa, lo que permite probarlo con un dispositivo
simulado.
"""
import base64
import ctypes
import json
import os
import re
import uuid
import xml.etree.ElementTree as ET

from charmie.resources import APP_NAME

FORMS_FILE = "forms.json"
REMOTE_DUMP = "/sdcard/window.xml"
_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
_EDIT_CLASS_HINTS = ("EditText", "AutoCompleteTextView", "TextInputEditText")
_BUTTON_CLASS_HINTS = ("Button",)
# Caracteres que `input text` interpreta en el shell del dispositivo.
_SHELL_SPECIAL = "\\\"'`$&|;<>()*?~![]{}#"
_KEY_MOVE_END = "123"
_KEY_DELETE = "67"
_KEY_BACK = "4"


class FormError(Exception):
    """Fallo al leer la pantalla o al actuar sobre el dispositivo."""


# ── Protección de valores secretos ────────────────────────────────────────────
class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(function_name, data):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DataBlob()
    function = getattr(crypt32, function_name)
    if not function(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError(f"{function_name} ha fallado")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def secrets_supported():
    """Solo se guardan secretos donde el sistema puede cifrarlos para el usuario (Windows)."""
    return os.name == "nt"


def protect_secret(text):
    """Cifra ``text`` con la cuenta de Windows del usuario. Devuelve base64."""
    if not secrets_supported():
        raise FormError("En este sistema no se pueden guardar contraseñas cifradas.")
    return base64.b64encode(_dpapi("CryptProtectData", text.encode("utf-8"))).decode("ascii")


def reveal_secret(token):
    """Descifra un valor guardado con ``protect_secret``. "" si no se puede."""
    if not token or not secrets_supported():
        return ""
    try:
        return _dpapi("CryptUnprotectData", base64.b64decode(token)).decode("utf-8")
    except Exception:
        return ""


# ── Guardado ──────────────────────────────────────────────────────────────────
def forms_path():
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, APP_NAME, FORMS_FILE)


def new_form(name="", profile_id=""):
    return {"id": uuid.uuid4().hex, "name": name, "profile": profile_id, "fields": [], "submit": ""}


def new_field(label="", value="", secret=False, resource_id="", index=-1):
    return {"label": label, "value": value, "secret": bool(secret), "resource_id": resource_id, "index": index}


def load_forms(path=None):
    """Formularios guardados, con los valores secretos ya descifrados en memoria."""
    path = path or forms_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            stored = json.load(f).get("forms", [])
    except Exception:
        return []
    forms = []
    for item in stored:
        form = new_form(item.get("name", ""), item.get("profile", ""))
        form["id"] = item.get("id") or form["id"]
        form["submit"] = item.get("submit", "")
        for raw in item.get("fields", []):
            secret = bool(raw.get("secret"))
            value = reveal_secret(raw.get("protected", "")) if secret else raw.get("value", "")
            form["fields"].append(new_field(
                raw.get("label", ""), value, secret, raw.get("resource_id", ""), int(raw.get("index", -1)),
            ))
        forms.append(form)
    return forms


def save_forms(forms, path=None):
    """Guarda los formularios. Un valor secreto nunca se escribe en claro."""
    path = path or forms_path()
    stored = []
    for form in forms:
        fields = []
        for field in form.get("fields", []):
            item = {
                "label": field.get("label", ""),
                "secret": bool(field.get("secret")),
                "resource_id": field.get("resource_id", ""),
                "index": int(field.get("index", -1)),
            }
            if item["secret"]:
                value = field.get("value", "")
                item["protected"] = protect_secret(value) if value and secrets_supported() else ""
            else:
                item["value"] = field.get("value", "")
            fields.append(item)
        stored.append({
            "id": form.get("id") or uuid.uuid4().hex,
            "name": form.get("name", ""),
            "profile": form.get("profile", ""),
            "submit": form.get("submit", ""),
            "fields": fields,
        })
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "forms": stored}, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ── Lectura de la pantalla ────────────────────────────────────────────────────
def parse_screen(xml_text):
    """Nodos de un ``uiautomator dump`` en orden de documento, con ``bounds`` (l, t, r, b)."""
    start = xml_text.find("<hierarchy")
    if start < 0:
        raise FormError("El dispositivo no ha devuelto la jerarquía de la pantalla.")
    root = ET.fromstring(xml_text[start:])
    nodes = []

    def walk(element, parent):
        for child in element:
            if child.tag != "node":
                continue
            match = _BOUNDS_RE.fullmatch(child.attrib.get("bounds", ""))
            node = dict(child.attrib)
            node["bounds"] = tuple(int(g) for g in match.groups()) if match else None
            node["parent"] = parent
            node["position"] = len(nodes)
            nodes.append(node)
            walk(child, node)

    walk(root, None)
    return nodes


def _is_editable(node):
    cls = node.get("class", "")
    return any(hint in cls for hint in _EDIT_CLASS_HINTS)


def _is_button(node):
    cls = node.get("class", "")
    return node.get("clickable") == "true" and any(hint in cls for hint in _BUTTON_CLASS_HINTS)


def _node_texts(node):
    return [t.strip() for t in (node.get("hint", ""), node.get("text", ""), node.get("content-desc", "")) if t and t.strip()]


def _descendant_texts(node, nodes):
    texts = []
    for other in nodes[node["position"] + 1:]:
        ancestor = other["parent"]
        while ancestor is not None and ancestor is not node:
            ancestor = ancestor["parent"]
        if ancestor is None:
            break
        texts.extend(_node_texts(other))
    return texts


def _resource_tail(node):
    return node.get("resource-id", "").rsplit("/", 1)[-1]


def _field_label(node, nodes, number):
    """Etiqueta de un campo: su pista o texto, el de sus hijos, su id o, si no hay nada, su número."""
    is_password = node.get("password") == "true"
    for text in _node_texts(node):
        # El texto de un campo de contraseña son puntos: no sirve de etiqueta.
        if not (is_password and text == node.get("text", "").strip()):
            return text
    for text in _descendant_texts(node, nodes):
        return text
    return _resource_tail(node) or f"Campo {number}"


def detect_form(nodes):
    """Campos de texto y botones visibles en la pantalla, en el orden en que aparecen."""
    fields = []
    for node in nodes:
        if node["bounds"] and _is_editable(node):
            fields.append(new_field(
                label=_field_label(node, nodes, len(fields) + 1),
                secret=node.get("password") == "true",
                resource_id=node.get("resource-id", ""),
                index=len(fields),
            ))
    buttons = []
    for node in nodes:
        if node["bounds"] and _is_button(node):
            label = next(iter(_node_texts(node) + _descendant_texts(node, nodes)), "")
            if label and label not in buttons:
                buttons.append(label)
    return {"fields": fields, "buttons": buttons}


def _center(node):
    left, top, right, bottom = node["bounds"]
    return (left + right) // 2, (top + bottom) // 2


def _matches(node, nodes, wanted):
    wanted = wanted.strip().lower()
    return bool(wanted) and any(text.lower() == wanted for text in _node_texts(node) + _descendant_texts(node, nodes))


def find_field(nodes, field):
    """Nodo del campo: por su id, por su etiqueta o por su posición entre los campos de texto."""
    editable = [n for n in nodes if n["bounds"] and _is_editable(n)]
    resource_id = field.get("resource_id", "")
    if resource_id:
        same_id = [n for n in editable if n.get("resource-id") == resource_id]
        if len(same_id) == 1:
            return same_id[0]
    label = field.get("label", "")
    for node in editable:
        if _matches(node, nodes, label):
            return node
    index = field.get("index", -1)
    if 0 <= index < len(editable):
        return editable[index]
    # Último recurso: cualquier nodo con ese texto (tocarlo suele enfocar el campo que rotula).
    for node in nodes:
        if node["bounds"] and _matches(node, nodes, label):
            return node
    return None


def find_button(nodes, label):
    candidates = [n for n in nodes if n["bounds"] and n.get("clickable") == "true"]
    for node in candidates:
        if _matches(node, nodes, label):
            return node
    for node in nodes:
        if node["bounds"] and _matches(node, nodes, label):
            return node
    return None


# ── Escritura en el dispositivo ───────────────────────────────────────────────
def escape_input_text(text):
    """Texto listo para ``adb shell input text``: %s por espacio y metacaracteres escapados."""
    return "".join("%s" if ch == " " else ("\\" + ch if ch in _SHELL_SPECIAL else ch) for ch in text)


def untypable_characters(text):
    """Caracteres que ``input text`` no sabe escribir (todo lo que no es ASCII imprimible)."""
    return sorted({ch for ch in text if not (32 <= ord(ch) < 127)})


# Cierra el teclado en pantalla si está abierto, para que la pantalla vuelva a estar como
# cuando se leyó y las coordenadas de los demás campos sigan valiendo. Solo se pulsa "atrás"
# si el teclado está a la vista: con él cerrado, "atrás" saldría de la pantalla.
CLOSE_KEYBOARD = (
    "dumpsys input_method | grep -qE 'mInputShown=true|mImeWindowVis=[1-9]' "
    "&& input keyevent " + _KEY_BACK + " && sleep 0.25 || true"
)


class FormFiller:
    """Rellena un formulario en el dispositivo usando la función ``adb`` que se le pasa.

    Lee la pantalla una sola vez, localiza todos los campos y lo envía todo en una única
    orden. Leer la pantalla es lo más lento (uno o dos segundos), así que hacerlo una vez
    en lugar de una por campo es lo que hace rápido el relleno.
    """

    def __init__(self, adb):
        self._adb = adb

    def read_screen(self):
        # Volcado directo a la salida: ahorra escribir el fichero en el móvil y volver a leerlo.
        xml_text = self._adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=15) or ""
        if "<hierarchy" not in xml_text:
            self._adb("shell", "uiautomator", "dump", REMOTE_DUMP, timeout=15)
            xml_text = self._adb("exec-out", "cat", REMOTE_DUMP, timeout=10) or ""
        end = xml_text.rfind("</hierarchy>")
        if end >= 0:
            xml_text = xml_text[:end + len("</hierarchy>")]
        return parse_screen(xml_text)

    @staticmethod
    def _clear_commands(node):
        """Órdenes para borrar lo que ya tuviera el campo, y no añadir el valor detrás."""
        current = node.get("text", "")
        showing_hint = current.strip() and current.strip() == node.get("hint", "").strip()
        if not current or showing_hint:
            return []
        commands = ["input keyevent " + _KEY_MOVE_END]
        count = len(current) + 2
        while count > 0:
            batch = min(count, 40)
            commands.append("input keyevent " + " ".join([_KEY_DELETE] * batch))
            count -= batch
        return commands

    def plan(self, form, nodes):
        """(órdenes, informe) para rellenar ``form`` en la pantalla descrita por ``nodes``."""
        commands = []
        report = []
        for field in form.get("fields", []):
            label = field.get("label", "")
            value = field.get("value", "")
            if not value:
                report.append({"label": label, "ok": True, "detail": "sin valor, se deja como está"})
                continue
            node = find_field(nodes, field)
            if node is None:
                report.append({"label": label, "ok": False, "detail": "no encuentro el campo en la pantalla"})
                continue
            x, y = _center(node)
            commands.append(f"input tap {x} {y}")
            commands.extend(self._clear_commands(node))
            commands.append("input text " + escape_input_text(value))
            commands.append(CLOSE_KEYBOARD)
            report.append({"label": label, "ok": True, "detail": "rellenado"})

        submit = form.get("submit", "").strip()
        if submit and all(step["ok"] for step in report):
            node = find_button(nodes, submit)
            if node is None:
                report.append({"label": submit, "ok": False, "detail": "no encuentro el botón en la pantalla"})
            else:
                x, y = _center(node)
                commands.append(f"input tap {x} {y}")
                report.append({"label": submit, "ok": True, "detail": "pulsado"})
        elif submit:
            report.append({"label": submit, "ok": False, "detail": "no se pulsa porque falta algún campo"})
        return commands, report

    def fill(self, form, progress=None):
        """Rellena los campos con valor y pulsa el botón final. Devuelve un informe por paso."""
        if progress:
            progress("Leyendo la pantalla del móvil…")
        commands, report = self.plan(form, self.read_screen())
        if commands:
            if progress:
                progress("Escribiendo en el móvil…")
            self._adb("shell", "; ".join(commands), timeout=20 + 4 * len(commands))
        return report

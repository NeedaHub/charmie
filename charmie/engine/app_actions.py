# -*- coding: utf-8 -*-
"""Acciones rápidas sobre la app del perfil: órdenes adb y lectura de su resultado (sin Qt).

Cada acción se traduce en una lista de órdenes; cada orden es la lista de argumentos que
va detrás de ``adb -s <serial>``. Quien las ejecuta (la ventana, en segundo plano) pasa
la salida de cada una por ``interpret_result``.
"""
import re

LAUNCH = "launch"
FORCE_STOP = "force_stop"
RESTART = "restart"
CLEAR_DATA = "clear_data"
OPEN_SETTINGS = "open_settings"
VERSION = "version"

ACTIONS = (LAUNCH, FORCE_STOP, RESTART, CLEAR_DATA, OPEN_SETTINGS, VERSION)

ACTION_LABELS = {
    LAUNCH: "Abrir app",
    FORCE_STOP: "Forzar cierre",
    RESTART: "Reiniciar app",
    CLEAR_DATA: "Borrar datos de la app…",
    OPEN_SETTINGS: "Abrir sus ajustes en el móvil",
    VERSION: "Copiar versión instalada",
}

# Acciones que borran algo en el dispositivo: la interfaz pide confirmación explícita.
DESTRUCTIVE_ACTIONS = frozenset({CLEAR_DATA})

NO_PACKAGE_TEXT = "El perfil activo no indica el paquete de la app («package» en profile.json)."

# Nombre de paquete Android: segmentos de letras, dígitos y guion bajo separados por puntos.
# Se valida antes de meterlo en una orden de shell del dispositivo.
_PACKAGE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$")


class AppActionError(ValueError):
    """Acción o paquete no válidos."""


def is_valid_package(package):
    return bool(package) and bool(_PACKAGE_RE.match(package))


def _checked_package(package):
    package = (package or "").strip()
    if not package:
        raise AppActionError(NO_PACKAGE_TEXT)
    if not is_valid_package(package):
        raise AppActionError(f"Nombre de paquete no válido: {package!r}")
    return package


def build_commands(action, package):
    """Órdenes adb (listas de argumentos, sin ``adb -s``) que realizan la acción."""
    package = _checked_package(package)
    launch = ["shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"]
    stop = ["shell", "am", "force-stop", package]
    if action == LAUNCH:
        return [launch]
    if action == FORCE_STOP:
        return [stop]
    if action == RESTART:
        return [stop, launch]
    if action == CLEAR_DATA:
        return [["shell", "pm", "clear", package]]
    if action == OPEN_SETTINGS:
        return [[
            "shell", "am", "start",
            "-a", "android.settings.APPLICATION_DETAILS_SETTINGS",
            "-d", f"package:{package}",
        ]]
    if action == VERSION:
        return [["shell", "dumpsys", "package", package]]
    raise AppActionError(f"Acción desconocida: {action!r}")


def parse_installed_version(dumpsys_text):
    """(versionName, versionCode) de la salida de ``dumpsys package``; ("", "") si no está instalada.

    Si hay varias entradas (app de sistema actualizada), la primera es la que está en uso.
    """
    text = dumpsys_text or ""
    name = re.search(r"\bversionName=([^\s]+)", text)
    code = re.search(r"\bversionCode=(\d+)", text)
    return (name.group(1) if name else "", code.group(1) if code else "")


def _first_line(text):
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def interpret_result(action, command, returncode, stdout, stderr):
    """(ok, mensaje) de una orden ya ejecutada.

    ``command`` es la orden tal como la devolvió ``build_commands`` (sirve para saber qué
    paso de la acción era). Para VERSION, el mensaje en caso de éxito es la versión.
    """
    out = stdout or ""
    err = stderr or ""
    both = f"{out}\n{err}"
    sub = command[1] if len(command) > 1 else ""
    if sub == "monkey":
        if "No activities found" in both or "monkey aborted" in both:
            return False, "La app no está instalada o no tiene pantalla de inicio."
        if returncode != 0:
            return False, _first_line(err) or _first_line(out) or "No se pudo abrir la app."
        return True, "App abierta."
    if sub == "am" and len(command) > 2 and command[2] == "force-stop":
        if returncode != 0:
            return False, _first_line(err) or _first_line(out) or "No se pudo cerrar la app."
        return True, "App cerrada."
    if sub == "pm":
        if returncode == 0 and "Success" in out:
            return True, "Datos de la app borrados."
        return False, _first_line(err) or _first_line(out) or "No se pudieron borrar los datos."
    if sub == "am":
        if returncode != 0 or re.search(r"^Error", both, re.MULTILINE):
            return False, _first_line(err) or _first_line(out) or "No se pudieron abrir los ajustes."
        return True, "Ajustes de la app abiertos en el móvil."
    if sub == "dumpsys":
        if returncode != 0:
            return False, _first_line(err) or "No se pudo leer la versión."
        name, code = parse_installed_version(out)
        if not name and not code:
            return False, "La app no está instalada en el dispositivo."
        return True, f"{name} ({code})" if name and code else (name or code)
    return returncode == 0, _first_line(err) or _first_line(out)


def success_message(action, last_message):
    """Texto final de la acción completa (todas sus órdenes salieron bien)."""
    if action == RESTART:
        return "App reiniciada."
    return last_message

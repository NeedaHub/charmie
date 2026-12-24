# -*- coding: utf-8 -*-
"""Grabación de pantalla con scrcpy y marcas en el log (sin Qt).

La grabación es un proceso scrcpy aparte, sin ventana, distinto del espejo incrustado.
Las opciones de scrcpy han cambiado entre versiones, así que se construye una lista
ordenada de variantes: primero la que corresponde a la versión detectada y después el
resto, de la más moderna a la más antigua, por si la versión no se pudo leer.
"""
import datetime
import os
import re

MARK_EVENT = "CHARMIE·REC"
MARK_START_TEXT = "● Grabación iniciada"
MARK_STOP_TEXT = "■ Grabación terminada"

# (versión mínima, opciones para grabar sin mostrar nada en el PC). Sin audio: no hace
# falta para casar el vídeo con el log y así no compite con el espejo por la captura de audio.
_RECORD_VARIANTS = (
    ((2, 5), ("--no-window", "--no-control", "--no-audio")),   # --no-window: sin ventana SDL
    ((2, 1), ("--no-playback", "--no-control", "--no-audio")),  # --no-display pasa a --no-playback
    ((2, 0), ("--no-display", "--no-control", "--no-audio")),   # 2.0 añade audio (--no-audio)
    ((0, 0), ("--no-display", "--no-control")),                 # 1.x: sin audio
)

_UNKNOWN_OPTION_RE = re.compile(
    r"unrecognized option|unknown option|invalid option|illegal option|has been removed",
    re.IGNORECASE,
)


def parse_scrcpy_version(text):
    """Tupla (mayor, menor[, parche]) de la salida de ``scrcpy --version``; None si no se lee."""
    match = re.search(r"\bscrcpy\s+v?(\d+)\.(\d+)(?:\.(\d+))?", text or "", re.IGNORECASE)
    if not match:
        return None
    return tuple(int(part) for part in match.groups() if part is not None)


def record_option_variants(version=None):
    """Variantes de opciones a probar, en orden: la de la versión detectada primero."""
    variants = [list(options) for _minimum, options in _RECORD_VARIANTS]
    if version:
        for index, (minimum, _options) in enumerate(_RECORD_VARIANTS):
            if tuple(version[:2]) >= minimum:
                return variants[index:] + variants[:index]
    return variants


def build_record_command(scrcpy, serial, output_path, options, max_size=1920):
    """Orden completa de scrcpy para grabar a ``output_path`` con unas opciones dadas."""
    cmd = [scrcpy]
    if serial:
        cmd += ["--serial", serial]
    cmd += list(options)
    if max_size:
        # Mismo límite que el espejo: algunos codificadores fallan a resolución completa.
        cmd += ["--max-size", str(int(max_size))]
    cmd += ["--record", output_path]
    return cmd


def is_unknown_option_error(text):
    """True si scrcpy terminó porque no reconoce alguna opción (hay que probar otra variante)."""
    return bool(_UNKNOWN_OPTION_RE.search(text or ""))


def recording_filename(now=None):
    now = now or datetime.datetime.now()
    return f"rec_{now:%Y%m%d_%H%M%S}.mp4"


def recording_path(folder, now=None):
    return os.path.join(folder, recording_filename(now))


def format_elapsed(seconds):
    """«mm:ss» (o «h:mm:ss» a partir de una hora)."""
    seconds = max(int(seconds or 0), 0)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def mark_text(started, path="", note=""):
    """Texto de la marca: inicio, o fin con la ruta del vídeo."""
    if started:
        text = MARK_START_TEXT
        if path:
            text += f" → {path}"
    else:
        text = MARK_STOP_TEXT
        if path:
            text += f" → {path}"
    if note:
        text += f" ({note})"
    return text


def make_mark_record(text, now=None, fields=()):
    """Registro de log con la marca, con la misma forma que los que produce el motor.

    No pasa por el parseo ni por la reconstrucción de llamadas: solo se añade a la lista.
    ``fields`` son los campos del perfil, que se dejan vacíos para que la interfaz no falle.
    """
    now = now or datetime.datetime.now()
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    rec = {key: "" for key in fields}
    raw = f"{stamp} {MARK_EVENT} - {text}"
    rec.update({
        "raw": raw,
        "event": MARK_EVENT,
        "message": text,
        "level": "INFO",
        "json": None,
        "fecha": stamp,
        "_raw_lc": raw.lower(),
        "_mark": True,
    })
    return rec


def append_mark(records, rec):
    """Añade la marca al final de ``records`` con su índice; devuelve el índice."""
    rec["idx"] = len(records)
    records.append(rec)
    return rec["idx"]


def is_mark(rec):
    return bool((rec or {}).get("_mark"))

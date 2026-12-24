# -*- coding: utf-8 -*-
"""Lecturas de códigos de barras: caracteres invisibles y dígito de control de Code 128.

Nace de un fallo de ML Kit (googlesamples/mlkit#348, corregido en la 17.0.2): si el
dígito de control de un Code 128 vale 102, que es también el valor de FNC1, la
librería lo toma por dato y añade al código leído un separador GS (ASCII 29). No se
ve en pantalla, pero el código ya no coincide con el de la etiqueta. Depende solo de
la etiqueta: la que falla, falla siempre, y le ocurre más o menos a una de cada 103.
"""
import re

GS = "\x1d"
FNC1_VALUE = 102

# Blancos que se pueden recortar de una línea de log. ``str.strip()`` a secas (y
# ``str.splitlines()``) también se comen los separadores ASCII 28-31, GS incluido.
LINE_BLANKS = " \t\r\n\f\v﻿\xa0"
_LINE_BREAK_RE = re.compile(r"\r\n|\n|\r")

# Símbolos visibles de Unicode para los caracteres de control (GS → ␝).
_VISIBLE = {code: 0x2400 + code for code in range(0x20) if chr(code) not in "\t\n\r"}
_VISIBLE[0x7F] = 0x2421

# Un GS que cierra un valor, tal cual o escapado en un JSON. Los que van en medio de
# un código son separadores GS1 legítimos y no cuentan.
_TRAILING_GS_RE = re.compile(r"(?:\x1d|\\u001[dD])(?=[\"' \t,;|)\]}]|$)")

START_A, START_B, START_C = 103, 104, 105
SWITCH_A, SWITCH_B, SWITCH_C = 101, 100, 99  # valores para pasar de un conjunto a otro


def split_lines(text):
    """Como ``splitlines`` pero cortando solo en saltos de línea de verdad."""
    return _LINE_BREAK_RE.split(text)


def visible_controls(text):
    """Cambia los caracteres de control por su símbolo, uno a uno (no varía la longitud)."""
    return text.translate(_VISIBLE) if text else text


def readable_code(code):
    """Código para un texto explicativo: el GS como «[GS]», que se lee mejor que su símbolo."""
    return visible_controls(code.replace(GS, "[GS]"))


def has_trailing_gs(text):
    return bool(text) and _TRAILING_GS_RE.search(text) is not None


# ── Code 128 ─────────────────────────────────────────────────────────────────
def check_encodable(data):
    if not data:
        raise ValueError("Introduce texto para generar el código de barras.")
    if any(not 32 <= ord(ch) <= 126 for ch in data):
        raise ValueError(
            "Code128 solo admite caracteres ASCII imprimibles "
            "(sin acentos, tabuladores ni saltos de línea)."
        )


def code128_checksum(values):
    """Dígito de control de una lista de valores que empieza por el de inicio."""
    return (values[0] + sum(i * value for i, value in enumerate(values[1:], start=1))) % 103


def code128_values(data):
    """Valores de *data* (inicio + datos) pasando al conjunto C los tramos de dígitos."""
    check_encodable(data)
    length = len(data)

    def digits_ahead(pos):
        count = 0
        while pos + count < length and data[pos + count].isdigit():
            count += 1
        return count

    values = []
    pos = 0
    start_digits = digits_ahead(0)
    if length >= 2 and (start_digits == length or start_digits >= 4):
        current = "C"
        values.append(START_C)
    else:
        current = "B"
        values.append(START_B)

    while pos < length:
        if current == "C":
            run = digits_ahead(pos)
            if run >= 2:
                for _ in range(run // 2):
                    values.append(int(data[pos:pos + 2]))
                    pos += 2
                if pos < length:  # queda un dígito suelto o un no-dígito
                    values.append(SWITCH_B)
                    current = "B"
            else:
                values.append(SWITCH_B)
                current = "B"
        else:  # conjunto B
            run = digits_ahead(pos)
            at_end_even = pos + run == length and run % 2 == 0
            if run >= 4 or (run >= 2 and at_end_even):
                values.append(SWITCH_C)
                current = "C"
            else:
                values.append(ord(data[pos]) - 32)
                pos += 1
    return values


def _usual_encodings(data):
    """Codificaciones habituales de una etiqueta: compacta, sin parejas y, si el número
    de dígitos es impar, con el dígito suelto al principio. Cada una, en B y en A."""
    encodings = [code128_values(data), [START_B] + [ord(ch) - 32 for ch in data]]
    if data.isdigit() and len(data) > 2 and len(data) % 2:
        pairs = [int(data[i:i + 2]) for i in range(1, len(data), 2)]
        encodings.append([START_B, ord(data[0]) - 32, SWITCH_C] + pairs)
    yield from encodings
    if all(ord(ch) < 96 for ch in data):  # sin minúsculas, A y B comparten valores
        to_a = {START_B: START_A, SWITCH_B: SWITCH_A}
        for values in encodings:
            yield [to_a.get(value, value) for value in values]


def may_trigger_fnc1(data):
    """True si alguna codificación habitual de *data* tiene el 102 como dígito de control.

    El log solo trae el texto leído, no cómo estaba impreso, así que es un indicio.
    """
    try:
        check_encodable(data)
    except ValueError:
        return False
    return any(code128_checksum(values) == FNC1_VALUE for values in _usual_encodings(data))


def fnc1_checksum_values(data):
    """Codificación válida de *data* cuyo dígito de control es 102, o ``None``.

    Un mismo texto se puede imprimir de muchas formas, según qué dígitos vayan
    sueltos (conjunto B) y cuáles por parejas (C), y cada una tiene su dígito de
    control. Se recorren por número de símbolos, así que sale la más corta.
    """
    check_encodable(data)
    length = len(data)
    # Estado: (posición, conjunto, recién cambiado, suma módulo 103).
    layer = {(0, "B", True, START_B % 103): None, (0, "C", True, START_C % 103): None}
    history = [layer]
    for index in range(1, 2 * length + 2):
        following = {}
        for state in layer:
            pos, current, switched, total = state
            steps = []
            if pos < length:
                if current == "B":
                    steps.append((ord(data[pos]) - 32, pos + 1, "B", False))
                elif data[pos:pos + 2].isdigit() and pos + 2 <= length:
                    steps.append((int(data[pos:pos + 2]), pos + 2, "C", False))
                if not switched:  # dos cambios seguidos no aportan nada
                    steps.append((SWITCH_C, pos, "C", True) if current == "B" else (SWITCH_B, pos, "B", True))
            for value, new_pos, new_set, new_switched in steps:
                new_state = (new_pos, new_set, new_switched, (total + value * index) % 103)
                following.setdefault(new_state, (state, value))
        history.append(following)
        final = next((s for s in following if s[0] == length and not s[2] and s[3] == FNC1_VALUE), None)
        if final:
            values = []
            for step in reversed(history[1:]):
                final, value = step[final]
                values.append(value)
            values.append(START_B if final[1] == "B" else START_C)
            return values[::-1]
        layer = following
    return None


# ── Lecturas en el log ───────────────────────────────────────────────────────
def scan_explanation(scan):
    """(resumen o "", detalles) que se añaden a la explicación de una línea con lectura."""
    code = scan.get("code") or ""
    mode = scan.get("mode") or ""
    details = []
    if scan.get("trailing_gs"):
        summary = "Código leído con un carácter invisible al final (GS, ASCII 29)."
        if code:
            clean = code.rstrip(GS)
            details.append(
                f"La app ha recibido «{readable_code(code)}» en lugar de «{clean}». En pantalla se ven "
                "iguales, pero al compararlos o mandarlos al servidor son códigos distintos."
            )
        details.append(
            "Es el síntoma de un fallo conocido de ML Kit, la librería que lee con la cámara "
            "(github.com/googlesamples/mlkit/issues/348): cuando el dígito de control de un Code 128 "
            "coincide con el valor de FNC1 (102), lo añade al código. Se corrigió en barcode-scanning 17.0.2."
        )
        if code:
            details.append(
                "El dígito de control de este código puede ser 102, así que encaja con ese fallo."
                if scan.get("fnc1") else
                "Con las codificaciones habituales este código no tiene 102 como dígito de control: puede estar "
                "impreso de otra forma o llevar el separador en la propia etiqueta (GS1-128)."
            )
        details.append("Depende de la etiqueta, no del pulso ni de la luz: esa misma etiqueta fallará siempre.")
        if mode and not scan.get("camera"):
            details.append(f"Ojo: el último modo de lectura registrado es «{mode}», no la cámara.")
        return summary, details
    if scan.get("camera") and scan.get("fnc1"):
        details.append(
            "Etiqueta candidata al fallo de ML Kit con FNC1 (googlesamples/mlkit#348): su dígito de control puede "
            "ser 102. Aquí no aparece el carácter GS al final, así que la lectura ha llegado bien o la app lo quita "
            "antes de escribir el log."
        )
    return "", details

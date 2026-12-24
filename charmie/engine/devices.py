# -*- coding: utf-8 -*-
"""Elección del dispositivo adb con el que trabaja la app (sin Qt)."""

MULTIPLE_DEVICES_ERROR = (
    "Hay varios dispositivos conectados. Elige uno pulsando el estado de conexión "
    "de la barra superior o en el menú «⋮» de la portada."
)
NO_DEVICE_ERROR = "Sin dispositivo conectado"


def pick_device_serial(devices, preferred=""):
    """(serial, error) del dispositivo a usar.

    El elegido si sigue conectado; si solo hay uno, ese; si hay varios y ninguno
    elegido (o el elegido ya no está), un error que pide elegir.
    """
    devices = [d for d in (devices or ()) if d]
    if not devices:
        return "", NO_DEVICE_ERROR
    if preferred and preferred in devices:
        return preferred, ""
    if len(devices) == 1:
        return devices[0], ""
    return "", MULTIPLE_DEVICES_ERROR


def adb_base(adb, serial=""):
    """Orden base de adb dirigida a un dispositivo concreto (si se conoce)."""
    return [adb] + (["-s", serial] if serial else [])


def device_label(serial, model=""):
    """Texto de un dispositivo en los menús: «Modelo · serial» o solo el serial."""
    model = (model or "").strip()
    return f"{model} · {serial}" if model else serial

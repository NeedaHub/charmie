# -*- coding: utf-8 -*-
"""Migración única de los datos guardados con el nombre anterior de la app.

Copia (no mueve) los ajustes y los elementos guardados la primera vez que
arranca Charmie. Este módulo y sus dos llamadas se pueden borrar cuando todos
los equipos hayan abierto la app al menos una vez.
"""
import os
import shutil

from PySide6.QtCore import QSettings

from charmie.resources import APP_NAME

_LEGACY_ORG = "Correos" + "Express"
_LEGACY_APP = "Core" + "Watch"


def migrate_settings(settings):
    """Copia los ajustes antiguos si los nuevos están vacíos. Devuelve True si copió algo."""
    if settings.allKeys():
        return False
    old = QSettings(_LEGACY_ORG, _LEGACY_APP)
    keys = old.allKeys()
    for key in keys:
        settings.setValue(key, old.value(key))
    settings.sync()
    return bool(keys)


def migrate_local_data():
    """Copia los elementos guardados de la carpeta local antigua a la nueva."""
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    old = os.path.join(root, _LEGACY_APP, "saved_items.json")
    new = os.path.join(root, APP_NAME, "saved_items.json")
    if os.path.isfile(old) and not os.path.exists(new):
        os.makedirs(os.path.dirname(new), exist_ok=True)
        shutil.copy2(old, new)
        return True
    return False

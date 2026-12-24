# -*- coding: utf-8 -*-
"""Acciones rápidas sobre la app del perfil y elección de dispositivo, sin dispositivo real."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import app_actions as aa
from charmie.engine.devices import MULTIPLE_DEVICES_ERROR, NO_DEVICE_ERROR, adb_base, device_label, pick_device_serial

PKG = "com.ejemplo.demo_app"

DUMPSYS = """Packages:
  Package [com.ejemplo.demo_app] (1a2b3c):
    userId=10234
    versionCode=4021 minSdk=26 targetSdk=34
    versionName=4.2.1-beta
    splits=[base]
  Package [com.ejemplo.demo_app] (9f8e7d):
    versionCode=1 minSdk=26 targetSdk=34
    versionName=1.0
"""


def test_package_validation():
    assert aa.is_valid_package(PKG)
    assert aa.is_valid_package("a.b")
    for bad in ("", "demo", "com.demo;reboot", "com.demo app", "com.demo&&ls", "com..demo", ".com.demo",
                "com.demo.", "com.1demo", "com.demo$(id)", "com/demo"):
        assert not aa.is_valid_package(bad), bad
        try:
            aa.build_commands(aa.LAUNCH, bad)
        except aa.AppActionError:
            pass
        else:
            raise AssertionError(f"debe rechazarse {bad!r}")


def test_no_package():
    try:
        aa.build_commands(aa.LAUNCH, "")
    except aa.AppActionError as exc:
        assert "package" in str(exc)
    else:
        raise AssertionError("sin paquete no hay órdenes")


def test_commands():
    launch = ["shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1"]
    stop = ["shell", "am", "force-stop", PKG]
    assert aa.build_commands(aa.LAUNCH, PKG) == [launch]
    assert aa.build_commands(aa.FORCE_STOP, PKG) == [stop]
    assert aa.build_commands(aa.RESTART, PKG) == [stop, launch]
    assert aa.build_commands(aa.CLEAR_DATA, PKG) == [["shell", "pm", "clear", PKG]]
    assert aa.build_commands(aa.OPEN_SETTINGS, f"  {PKG} ") == [[
        "shell", "am", "start", "-a", "android.settings.APPLICATION_DETAILS_SETTINGS", "-d", f"package:{PKG}",
    ]]
    assert aa.build_commands(aa.VERSION, PKG) == [["shell", "dumpsys", "package", PKG]]
    assert aa.CLEAR_DATA in aa.DESTRUCTIVE_ACTIONS and aa.LAUNCH not in aa.DESTRUCTIVE_ACTIONS
    assert set(aa.ACTION_LABELS) == set(aa.ACTIONS)
    try:
        aa.build_commands("reboot", PKG)
    except aa.AppActionError:
        pass
    else:
        raise AssertionError("acción desconocida")


def _run(action, responses):
    """Ejecuta la acción contra respuestas simuladas (código, stdout, stderr) por orden."""
    last = ""
    for command, (code, out, err) in zip(aa.build_commands(action, PKG), responses):
        ok, last = aa.interpret_result(action, command, code, out, err)
        if not ok:
            return False, last
    return True, aa.success_message(action, last)


def test_results():
    assert _run(aa.LAUNCH, [(0, "  bash arg: -p\nEvents injected: 1\n", "")]) == (True, "App abierta.")
    ok, msg = _run(aa.LAUNCH, [(252, "", "** No activities found to run, monkey aborted.\n")])
    assert not ok and "no está instalada" in msg
    assert _run(aa.FORCE_STOP, [(0, "", "")]) == (True, "App cerrada.")
    assert _run(aa.RESTART, [(0, "", ""), (0, "Events injected: 1", "")]) == (True, "App reiniciada.")
    ok, msg = _run(aa.RESTART, [(1, "", "error: device offline"), (0, "", "")])
    assert not ok and msg == "error: device offline"
    assert _run(aa.CLEAR_DATA, [(0, "Success\n", "")]) == (True, "Datos de la app borrados.")
    ok, msg = _run(aa.CLEAR_DATA, [(1, "Failed\n", "")])
    assert not ok and msg == "Failed"
    ok, msg = _run(aa.OPEN_SETTINGS, [(0, "Starting: Intent { act=android.settings.APPLICATION_DETAILS_SETTINGS }", "")])
    assert ok and "Ajustes" in msg
    ok, msg = _run(aa.OPEN_SETTINGS, [(0, "Starting: Intent {...}\nError: Activity not started, unable to resolve Intent", "")])
    assert not ok and msg.startswith("Starting")
    assert _run(aa.VERSION, [(0, DUMPSYS, "")]) == (True, "4.2.1-beta (4021)")
    ok, msg = _run(aa.VERSION, [(0, "Unable to find package: com.ejemplo.demo_app\n", "")])
    assert not ok and "no está instalada" in msg
    assert aa.parse_installed_version(DUMPSYS) == ("4.2.1-beta", "4021")
    assert aa.parse_installed_version("") == ("", "")


def test_device_choice():
    assert pick_device_serial([], "abc") == ("", NO_DEVICE_ERROR)
    assert pick_device_serial(["abc"], "") == ("abc", "")
    # El elegido ya no está y queda uno solo: se usa ese.
    assert pick_device_serial(["abc"], "zzz") == ("abc", "")
    assert pick_device_serial(["abc", "def"], "def") == ("def", "")
    assert pick_device_serial(["abc", "def"], "") == ("", MULTIPLE_DEVICES_ERROR)
    assert pick_device_serial(["abc", "def"], "zzz") == ("", MULTIPLE_DEVICES_ERROR)
    assert "Elige" in MULTIPLE_DEVICES_ERROR
    assert adb_base("adb", "abc") == ["adb", "-s", "abc"]
    assert adb_base("adb", "") == ["adb"]
    assert device_label("abc", "Pixel 8") == "Pixel 8 · abc"
    assert device_label("abc", " ") == "abc"


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
    print("app actions ok")

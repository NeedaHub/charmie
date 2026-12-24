# -*- coding: utf-8 -*-
"""Autorrelleno de formularios contra un dispositivo simulado."""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import forms

LOGIN_SCREEN = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node class="android.widget.FrameLayout" bounds="[0,0][1080,2340]" clickable="false">
    <node class="android.widget.TextView" text="Inicio de sesión" bounds="[250,580][830,680]" clickable="false"/>
    <node class="android.widget.EditText" resource-id="com.demo:id/route" text="{route}" hint="Ruta"
          password="false" clickable="true" bounds="[110,830][970,980]"/>
    <node class="android.view.View" clickable="true" bounds="[110,1050][970,1200]">
      <node class="android.widget.EditText" text="" password="false" clickable="true" bounds="[110,1050][970,1200]">
        <node class="android.widget.TextView" text="Delegación" bounds="[150,1100][400,1150]"/>
      </node>
    </node>
    <node class="android.widget.EditText" resource-id="com.demo:id/password" text="" hint="Contraseña"
          password="true" clickable="true" bounds="[110,1270][970,1420]"/>
    <node class="android.widget.Button" text="ACCEDER" clickable="true" bounds="[110,1540][970,1670]"/>
  </node>
</hierarchy>
"""


class FakeDevice:
    """Responde a los comandos adb que usa FormFiller y apunta lo que se le pide."""

    def __init__(self, route="", direct_dump=True):
        self.calls = []
        self.route = route
        self.direct_dump = direct_dump

    def __call__(self, *args, timeout=10, binary=False):
        self.calls.append(args)
        screen = LOGIN_SCREEN.format(route=self.route)
        if args == ("exec-out", "uiautomator", "dump", "/dev/tty"):
            return screen + "UI hierchary dumped to: /dev/tty\n" if self.direct_dump else "ERROR: no se pudo\n"
        if args[:3] == ("exec-out", "cat", forms.REMOTE_DUMP):
            return screen
        return ""

    def scripts(self):
        """Órdenes enviadas al dispositivo, cada una ya partida en sus pasos."""
        return [args[1].split("; ") for args in self.calls if args[0] == "shell" and len(args) == 2]

    def actions(self):
        """Pasos que tocan la pantalla, sin las lecturas ni el cierre condicional del teclado."""
        return [tuple(step.split(" ")[1:]) for script in self.scripts() for step in script if step.startswith("input ")]

    def screen_reads(self):
        return sum(1 for args in self.calls if "uiautomator" in args)


def login_form():
    form = forms.new_form("Login demo", "demo")
    form["fields"] = [
        forms.new_field("Ruta", "1234", resource_id="com.demo:id/route", index=0),
        forms.new_field("Delegación", "28", index=1),
        forms.new_field("Contraseña", "s3cr$t 1", secret=True, resource_id="com.demo:id/password", index=2),
    ]
    form["submit"] = "ACCEDER"
    return form


def test_detect_form():
    detected = forms.detect_form(forms.parse_screen(LOGIN_SCREEN.format(route="")))
    assert [f["label"] for f in detected["fields"]] == ["Ruta", "Delegación", "Contraseña"]
    assert [f["secret"] for f in detected["fields"]] == [False, False, True]
    assert [f["index"] for f in detected["fields"]] == [0, 1, 2]
    assert detected["fields"][0]["resource_id"] == "com.demo:id/route"
    assert detected["buttons"] == ["ACCEDER"]


def test_fill_types_every_field_and_submits():
    device = FakeDevice()
    report = forms.FormFiller(device).fill(login_form())
    assert [step["ok"] for step in report] == [True, True, True, True], report
    assert device.actions() == [
        ("tap", "540", "905"), ("text", "1234"),
        ("tap", "540", "1125"), ("text", "28"),
        ("tap", "540", "1345"), ("text", "s3cr\\$t%s1"),
        ("tap", "540", "1605"),
    ]
    # Rápido: la pantalla se lee una sola vez y todo viaja en una única orden.
    assert device.screen_reads() == 1 and len(device.scripts()) == 1
    # Tras cada campo se cierra el teclado (solo si está abierto) para que no se mueva la pantalla.
    assert device.scripts()[0].count(forms.CLOSE_KEYBOARD) == 3
    assert device.scripts()[0][-2] == forms.CLOSE_KEYBOARD


def test_fill_clears_existing_text_and_skips_empty_values():
    device = FakeDevice(route="9999")
    form = login_form()
    form["fields"][1]["value"] = ""
    form["submit"] = ""
    report = forms.FormFiller(device).fill(form)
    assert [step["detail"] for step in report] == ["rellenado", "sin valor, se deja como está", "rellenado"]
    actions = device.actions()
    assert actions[0] == ("tap", "540", "905")
    assert actions[1] == ("keyevent", "123")
    assert actions[2] == ("keyevent",) + ("67",) * 6
    assert actions[3] == ("text", "1234")
    assert actions[4:] == [("tap", "540", "1345"), ("text", "s3cr\\$t%s1")]


def test_falls_back_to_file_dump():
    device = FakeDevice(direct_dump=False)
    report = forms.FormFiller(device).fill(login_form())
    assert all(step["ok"] for step in report)
    assert ("exec-out", "cat", forms.REMOTE_DUMP) in device.calls


def test_missing_field_blocks_submit():
    device = FakeDevice()
    form = login_form()
    form["fields"] = [forms.new_field("No existe", "x", index=9)]
    report = forms.FormFiller(device).fill(form)
    assert [step["ok"] for step in report] == [False, False]
    assert device.actions() == [] and device.scripts() == []


def test_storage_never_writes_secrets_in_clear():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "forms.json")
        forms.save_forms([login_form()], path)
        raw = open(path, encoding="utf-8").read()
        assert "s3cr" not in raw and '"1234"' in raw
        loaded = forms.load_forms(path)
        assert len(loaded) == 1 and loaded[0]["name"] == "Login demo" and loaded[0]["submit"] == "ACCEDER"
        assert [f["value"] for f in loaded[0]["fields"]][:2] == ["1234", "28"]
        if forms.secrets_supported():
            assert loaded[0]["fields"][2]["value"] == "s3cr$t 1"
        else:
            assert loaded[0]["fields"][2]["value"] == ""


def test_text_helpers():
    assert forms.escape_input_text("a b&c") == "a%sb\\&c"
    assert forms.untypable_characters("niño 1") == ["ñ"]
    assert forms.untypable_characters("abc 123") == []


def main():
    test_detect_form()
    test_fill_types_every_field_and_submits()
    test_fill_clears_existing_text_and_skips_empty_values()
    test_falls_back_to_file_dump()
    test_missing_field_blocks_submit()
    test_storage_never_writes_secrets_in_clear()
    test_text_helpers()
    print("forms ok")


if __name__ == "__main__":
    main()

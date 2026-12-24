# -*- coding: utf-8 -*-
"""Macros de pasos contra un dispositivo simulado cuya pantalla cambia con lo que se hace."""
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import forms, macros

HEADER = "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>\n<hierarchy rotation=\"0\">\n"
FOOTER = "</hierarchy>\n"

SCREENS = {
    "home": """
  <node class="android.widget.FrameLayout" bounds="[0,0][1080,2340]" clickable="false">
    <node class="android.widget.TextView" text="Bienvenida" bounds="[100,200][980,300]" clickable="false"/>
    <node class="android.widget.Button" text="Entrar" clickable="true" bounds="[100,1000][980,1100]"/>
    <node class="android.widget.Button" text="Ajustes avanzados" clickable="true" bounds="[100,1200][980,1300]"/>
  </node>
""",
    "login": """
  <node class="android.widget.FrameLayout" bounds="[0,0][1080,2340]" clickable="false">
    <node class="android.widget.EditText" resource-id="com.demo:id/user" text="" hint="Usuario"
          password="false" clickable="true" bounds="[100,400][980,500]"/>
    <node class="android.widget.EditText" resource-id="com.demo:id/pass" text="" hint="Clave"
          password="true" clickable="true" bounds="[100,600][980,700]"/>
    <node class="android.widget.Button" text="ACCEDER" clickable="true" bounds="[100,900][980,1000]"/>
  </node>
""",
    "loading": """
  <node class="android.widget.FrameLayout" bounds="[0,0][1080,2340]" clickable="false">
    <node class="android.widget.TextView" text="Cargando…" bounds="[100,200][980,300]" clickable="false"/>
  </node>
""",
    "main": """
  <node class="android.widget.FrameLayout" bounds="[0,0][1080,2340]" clickable="false">
    <node class="android.widget.TextView" text="Menú principal" bounds="[100,200][980,300]" clickable="false"/>
  </node>
""",
}

# (pantalla, centro tocado) -> pantalla siguiente.
TAPS = {
    ("home", (540, 1050)): "login",
    ("login", (540, 950)): "loading",
}


class FakePhone:
    """Responde a adb como un móvil: la pantalla cambia al tocar, al pulsar Atrás y con el tiempo."""

    def __init__(self, loading_reads=2):
        self.screen = "home"
        self.history = []
        self.calls = []
        self.typed = []
        self.keys = []
        self.loading_reads = loading_reads

    def __call__(self, *args, timeout=10, binary=False):
        self.calls.append(args)
        if args == ("exec-out", "uiautomator", "dump", "/dev/tty"):
            # La pantalla de carga se va sola tras unas cuantas lecturas.
            if self.screen == "loading":
                if self.loading_reads <= 0:
                    self.screen = "main"
                self.loading_reads -= 1
            return HEADER + SCREENS[self.screen] + FOOTER
        if args[0] == "shell" and len(args) == 2:
            for command in args[1].split("; "):
                self._run(command)
        return ""

    def _run(self, command):
        parts = command.split(" ")
        if parts[:2] == ["input", "tap"]:
            target = TAPS.get((self.screen, (int(parts[2]), int(parts[3]))))
            if target:
                self.history.append(self.screen)
                self.screen = target
        elif parts[:2] == ["input", "text"]:
            self.typed.append(parts[2])
        elif parts[:2] == ["input", "keyevent"]:
            self.keys.append(parts[2:])
            if parts[2] == "4" and self.history:
                self.screen = self.history.pop()

    def reads(self):
        return sum(1 for args in self.calls if "uiautomator" in args)


def login_form():
    form = forms.new_form("Login demo", "demo")
    form["fields"] = [
        forms.new_field("Usuario", "ana", resource_id="com.demo:id/user", index=0),
        forms.new_field("Clave", "p4ss", secret=True, resource_id="com.demo:id/pass", index=1),
    ]
    form["submit"] = "ACCEDER"
    return form


def runner(phone, **kwargs):
    kwargs.setdefault("settle", 0)
    kwargs.setdefault("poll", 0.01)
    return macros.MacroRunner(phone, **kwargs)


def full_macro(form_id):
    macro = macros.new_macro("Entrar", "demo")
    macro["steps"] = [
        macros.new_step("tap", text="Entrar"),
        macros.new_step("form", form_id=form_id),
        macros.new_step("wait_text", text="Menú principal", timeout_ms=3000),
        macros.new_step("wait", ms=5),
        macros.new_step("key", key="home"),
    ]
    return macro


def test_runs_every_step_and_follows_the_screen():
    phone = FakePhone()
    form = login_form()
    messages = []
    result = runner(phone, forms_by_id={form["id"]: form}).run(full_macro(form["id"]), messages.append)
    assert result["ok"] and not result["cancelled"], result
    assert [s["ok"] for s in result["steps"]] == [True] * 5
    assert [s["label"] for s in result["steps"]] == [
        "Tocar «Entrar»", "Rellenar formulario «Login demo»", "Esperar a «Menú principal» (máx. 3 s)",
        "Esperar 5 ms", "Pulsar Inicio",
    ]
    assert phone.screen == "main"
    assert phone.typed == ["ana", "p4ss"]
    assert phone.keys[-1] == ["3"]
    assert messages[0] == "Paso 1 de 5: Tocar «Entrar»…" and len(messages) == 5
    # La espera de texto ha tenido que leer la pantalla varias veces hasta que salió.
    assert phone.reads() >= 4


def test_stops_at_first_failure():
    phone = FakePhone()
    macro = macros.new_macro("Mal")
    macro["steps"] = [
        macros.new_step("tap", text="No existe"),
        macros.new_step("key", key="back"),
    ]
    result = runner(phone).run(macro)
    assert not result["ok"] and not result["cancelled"]
    assert len(result["steps"]) == 1
    assert result["steps"][0]["detail"] == "no encuentro «No existe» en la pantalla"
    assert phone.keys == []


def test_wait_text_times_out():
    phone = FakePhone(loading_reads=10 ** 6)
    phone.screen = "loading"
    macro = macros.new_macro("Espera")
    macro["steps"] = [macros.new_step("wait_text", text="Menú principal", timeout_ms=60)]
    result = runner(phone).run(macro)
    assert not result["ok"] and "no ha aparecido" in result["steps"][0]["detail"]


def test_missing_form_and_unknown_key_fail():
    phone = FakePhone()
    macro = macros.new_macro("Mal")
    macro["steps"] = [macros.new_step("form", form_id="borrado")]
    result = runner(phone).run(macro)
    assert result["steps"][0]["detail"] == "el formulario ya no existe"
    macro["steps"] = [{"type": "key", "key": "volumen"}]
    assert not runner(phone).run(macro)["ok"]


def test_cancel_between_steps():
    phone = FakePhone()
    macro = macros.new_macro("Larga")
    macro["steps"] = [macros.new_step("key", key="back"), macros.new_step("wait", ms=5000),
                      macros.new_step("key", key="enter")]
    job = runner(phone)
    seen = []

    def progress(text):
        seen.append(text)
        if len(seen) == 2:
            # Se cancela desde otro hilo mientras la espera está en curso.
            threading.Timer(0.05, job.cancel).start()

    result = job.run(macro, progress)
    assert result["cancelled"] and not result["ok"], result
    assert [s["label"] for s in result["steps"]] == ["Pulsar Atrás", "Esperar 5000 ms"]
    assert phone.keys == [["4"]]
    # Cancelada antes de empezar: no se hace nada.
    idle = runner(phone)
    idle.cancel()
    assert idle.run(macro) == {"ok": False, "cancelled": True, "steps": []}


def test_text_step_and_partial_match():
    phone = FakePhone()
    macro = macros.new_macro("Texto")
    macro["steps"] = [macros.new_step("tap", text="avanzados"), macros.new_step("text", value="a b&c")]
    result = runner(phone).run(macro)
    assert result["ok"], result
    assert ("shell", "input tap 540 1250") in phone.calls
    assert phone.typed == ["a%sb\\&c"]


def test_screen_texts_lists_clickable_first():
    nodes = forms.parse_screen(HEADER + SCREENS["home"] + FOOTER)
    assert macros.screen_texts(nodes) == ["Entrar", "Ajustes avanzados", "Bienvenida"]
    login = forms.parse_screen(HEADER + SCREENS["login"] + FOOTER)
    assert "Clave" not in macros.screen_texts(login) and "Usuario" in macros.screen_texts(login)


def test_storage_never_writes_secrets_in_clear():
    macro = macros.new_macro("Con secreto", "demo")
    macro["steps"] = [
        macros.new_step("text", value="visible"),
        macros.new_step("text", value="s3cr$t", secret=True),
        macros.new_step("wait_text", text="Hola", timeout_ms=1500),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "macros.json")
        macros.save_macros([macro], path)
        raw = open(path, encoding="utf-8").read()
        assert "s3cr" not in raw and '"visible"' in raw
        loaded = macros.load_macros(path)
        assert len(loaded) == 1 and loaded[0]["id"] == macro["id"] and loaded[0]["profile"] == "demo"
        steps = loaded[0]["steps"]
        assert steps[0] == {"type": "text", "value": "visible", "secret": False}
        assert steps[2] == {"type": "wait_text", "text": "Hola", "timeout_ms": 1500}
        assert steps[1]["secret"] is True
        assert steps[1]["value"] == ("s3cr$t" if forms.secrets_supported() else "")
        assert macros.describe_step(steps[1]) == "Escribir texto secreto"
    assert macros.load_macros(os.path.join(ROOT, "no-existe.json")) == []


def main():
    test_runs_every_step_and_follows_the_screen()
    test_stops_at_first_failure()
    test_wait_text_times_out()
    test_missing_form_and_unknown_key_fail()
    test_cancel_between_steps()
    test_text_step_and_partial_match()
    test_screen_texts_lists_clickable_first()
    test_storage_never_writes_secrets_in_clear()
    print("macros ok")


if __name__ == "__main__":
    main()

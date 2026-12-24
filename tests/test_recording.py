# -*- coding: utf-8 -*-
"""Grabación de pantalla: órdenes de scrcpy, degradación de opciones y marcas en el log.

Sin dispositivo: scrcpy se sustituye por dobles. La parada con Ctrl+C se prueba contra un
proceso de consola de Python que hace de scrcpy.
"""
import datetime
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine import recording as rec
from charmie.engine.profile import Profile
from charmie.facade import EngineFacade

from test_engine_profiles import DEMO_PROFILE

NOW = datetime.datetime(2026, 3, 4, 5, 6, 7)


def test_version_and_variants():
    assert rec.parse_scrcpy_version("scrcpy 4.0 <https://github.com/Genymobile/scrcpy>\n") == (4, 0)
    assert rec.parse_scrcpy_version("scrcpy v1.25\n") == (1, 25)
    assert rec.parse_scrcpy_version("scrcpy 2.4.1 <x>") == (2, 4, 1)
    assert rec.parse_scrcpy_version("") is None
    assert rec.parse_scrcpy_version("comando no encontrado") is None

    newest = ["--no-window", "--no-control", "--no-audio"]
    playback = ["--no-playback", "--no-control", "--no-audio"]
    display_audio = ["--no-display", "--no-control", "--no-audio"]
    display = ["--no-display", "--no-control"]
    assert rec.record_option_variants((4, 0)) == [newest, playback, display_audio, display]
    assert rec.record_option_variants(None) == [newest, playback, display_audio, display]
    assert rec.record_option_variants((2, 4, 1))[0] == playback
    assert rec.record_option_variants((2, 0))[0] == display_audio
    v1 = rec.record_option_variants((1, 25))
    assert v1[0] == display and len(v1) == 4 and newest in v1


def test_command():
    cmd = rec.build_record_command("C:/scrcpy/scrcpy.exe", "ABC123", "C:/out/rec.mp4", ["--no-window", "--no-control"])
    assert cmd == [
        "C:/scrcpy/scrcpy.exe", "--serial", "ABC123", "--no-window", "--no-control",
        "--max-size", "1920", "--record", "C:/out/rec.mp4",
    ]
    assert "--serial" not in rec.build_record_command("scrcpy", "", "x.mp4", [])
    assert rec.recording_filename(NOW) == "rec_20260304_050607.mp4"
    assert rec.recording_path("D:/docs", NOW) == os.path.join("D:/docs", "rec_20260304_050607.mp4")
    assert rec.format_elapsed(0) == "00:00"
    assert rec.format_elapsed(75.9) == "01:15"
    assert rec.format_elapsed(3725) == "1:02:05"
    assert rec.is_unknown_option_error("scrcpy.exe: unrecognized option '--no-window'")
    assert rec.is_unknown_option_error("ERROR: --no-display has been removed, use --no-playback")
    assert not rec.is_unknown_option_error("ERROR: Could not find any ADB device")


def test_marks_do_not_break_calls():
    lines = [
        "[2026-01-01 10:00:00] user=ana BOOT - init",
        "[2026-01-01 10:00:01] user=ana NET - --> GET https://example.test/items",
        "[2026-01-01 10:00:01] user=ana NET - --> END GET",
        "[2026-01-01 10:00:02] user=ana NET - <-- 200 OK https://example.test/items (12ms)",
        '[2026-01-01 10:00:02] user=ana NET - {"code": 3}',
        "[2026-01-01 10:00:02] user=ana NET - <-- END HTTP",
        "[2026-01-01 10:00:03] user=ana SCREEN - Login",
    ]
    profile = Profile(DEMO_PROFILE)

    plain = EngineFacade(profile)
    plain_records = []
    for raw in lines:
        plain.parse_line_into(raw, plain_records)

    facade = EngineFacade(profile)
    records = []
    path = "C:/Users/x/Documents/Charmie/recordings/rec_20260304_050607.mp4"
    for i, raw in enumerate(lines):
        if i == 0:
            rec.append_mark(records, rec.make_mark_record(rec.mark_text(True, path), NOW, profile.fields))
        if i == 3:  # en mitad de una llamada (entre la petición y la respuesta)
            rec.append_mark(records, rec.make_mark_record(rec.mark_text(False, path), NOW, profile.fields))
        facade.parse_line_into(raw, records)

    assert len(records) == len(lines) + 2
    assert [r["idx"] for r in records] == list(range(len(records)))
    marks = [r for r in records if rec.is_mark(r)]
    assert [m["idx"] for m in marks] == [0, 4]
    start, stop = marks
    assert start["event"] == rec.MARK_EVENT and start["message"].startswith("● Grabación iniciada")
    assert stop["message"] == f"■ Grabación terminada → {path}"
    assert start["fecha"] == "2026-03-04 05:06:07" and start["json"] is None and start["level"] == "INFO"
    assert start["ts"] == "" and start["user"] == ""
    assert start["_raw_lc"] == start["raw"].lower() and "grabación iniciada" in start["_raw_lc"]
    # Misma reconstrucción de llamadas y sesiones que sin marcas.
    calls, plain_calls = facade.engine.api_calls, plain.engine.api_calls
    assert len(calls) == len(plain_calls) == 1
    assert calls[0]["status"] == plain_calls[0]["status"] == 200 and calls[0]["complete"]
    assert len(facade.engine.login_history) == len(plain.engine.login_history) == 1
    assert [r["raw"] for r in records if not rec.is_mark(r)] == [r["raw"] for r in plain_records]
    assert rec.mark_text(False, path, "scrcpy se cerró").endswith("(scrcpy se cerró)")


class FakeProc:
    def __init__(self, exit_code=None, pid=4321):
        self.exit_code = exit_code
        self.returncode = exit_code
        self.pid = pid
        self.terminated = False
        self.waits = []

    def poll(self):
        return self.exit_code

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.exit_code is None:
            raise subprocess.TimeoutExpired("scrcpy", timeout)
        return self.exit_code

    def terminate(self):
        self.terminated = True
        self.exit_code = self.returncode = 1


class FakeScrcpy:
    """Hace de scrcpy: rechaza las opciones de ``unknown`` y arranca con el resto."""

    def __init__(self, unknown=(), other_error=""):
        self.unknown = set(unknown)
        self.other_error = other_error
        self.commands = []

    def __call__(self, cmd, cwd, log_path):
        self.commands.append(cmd)
        bad = [opt for opt in cmd if opt in self.unknown]
        message = f"scrcpy.exe: unrecognized option '{bad[0]}'\n" if bad else self.other_error
        if message:
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(message)
            return FakeProc(exit_code=1)
        return FakeProc(exit_code=None)


def _start(fake, version):
    from charmie.ui.device_tools import start_recording

    return start_recording("C:/scrcpy/scrcpy.exe", "SER1", "C:/out/r.mp4", startup_wait=0.05,
                           launcher=fake, version_reader=lambda _exe: version)


def test_start_with_fallback():
    fake = FakeScrcpy()
    proc, options, version, error = _start(fake, (4, 0))
    assert proc is not None and not error and options == ["--no-window", "--no-control", "--no-audio"]
    assert len(fake.commands) == 1 and fake.commands[0][1:3] == ["--serial", "SER1"]

    # Versión desconocida y un scrcpy antiguo: degrada hasta --no-display.
    fake = FakeScrcpy(unknown={"--no-window", "--no-playback", "--no-audio"})
    proc, options, version, error = _start(fake, None)
    assert proc is not None and options == ["--no-display", "--no-control"], options
    assert [c[3] for c in fake.commands] == ["--no-window", "--no-playback", "--no-display", "--no-display"]

    # Un error que no es de opciones no se intenta tapar probando otras variantes.
    fake = FakeScrcpy(other_error="ERROR: Could not find ADB device SER1\n")
    proc, options, version, error = _start(fake, (4, 0))
    assert proc is None and "Could not find ADB device" in error and len(fake.commands) == 1

    fake = FakeScrcpy(unknown={"--no-window", "--no-playback", "--no-display"})
    proc, options, version, error = _start(fake, (4, 0))
    assert proc is None and "unrecognized option" in error and len(fake.commands) == 4


def test_stop_with_doubles():
    from charmie.ui.device_tools import stop_recording

    sent = []
    ok_proc = FakeProc()

    def ctrl_c_ok(pid):
        sent.append(pid)
        ok_proc.exit_code = ok_proc.returncode = 0
        return True

    assert stop_recording(ok_proc, ctrl_c=ctrl_c_ok) is True
    assert sent == [4321] and not ok_proc.terminated

    stuck = FakeProc()
    assert stop_recording(stuck, timeout=0.01, ctrl_c=lambda pid: True) is False and stuck.terminated
    deaf = FakeProc()
    assert stop_recording(deaf, ctrl_c=lambda pid: False) is False and deaf.terminated
    assert stop_recording(FakeProc(exit_code=0), ctrl_c=lambda pid: 1 / 0) is True
    assert stop_recording(None) is True


_FAKE_SCRCPY = (
    "import sys, time\n"
    "out = sys.argv[1]\n"
    "open(out + '.started', 'w').close()\n"
    "try:\n"
    "    while True:\n"
    "        time.sleep(0.1)\n"
    "except KeyboardInterrupt:\n"
    "    open(out, 'w').write('cerrado bien')\n"
)


def test_ctrl_c_reaches_hidden_console_process():
    """El mecanismo real de parada: Ctrl+C a un proceso lanzado sin ventana como scrcpy."""
    if os.name != "nt":
        return
    from charmie.ui.device_tools import launch_record_process, send_ctrl_c, stop_recording

    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "fake.mp4")
        proc = launch_record_process([sys.executable, "-I", "-c", _FAKE_SCRCPY, out], tmp, os.path.join(tmp, "log.txt"))
        try:
            deadline = time.monotonic() + 15
            while not os.path.exists(out + ".started") and time.monotonic() < deadline:
                time.sleep(0.05)
            assert proc.poll() is None, "el proceso de prueba no arrancó"
            assert stop_recording(proc, timeout=10, ctrl_c=send_ctrl_c) is True
            with open(out, encoding="utf-8") as f:
                assert f.read() == "cerrado bien"
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(5)


if __name__ == "__main__":
    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            func()
    print("recording ok")

# -*- coding: utf-8 -*-
"""Perfil integrado de logcat y lector de ``adb logcat`` por lotes."""
import io
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from charmie.engine.builtin_profiles import logcat_profile
from charmie.engine.profile import Profile
from charmie.facade import EngineFacade

LOGCAT = """--------- beginning of main
11-24 10:15:02.101  4321  4321 I ActivityManager: Start proc 4321:com.ejemplo.app/u0a123 for activity
11-24 10:15:02.230  4321  4321 D MainActivity: onCreate
11-24 10:15:02.231  4321  4350 V Choreographer: Skipped 2 frames
--------- beginning of system
11-24 10:15:02.400  4321  4360 W System.err: java.io.IOException: timeout
11-24 10:15:02.401  4321  4360 E AndroidRuntime: FATAL EXCEPTION: main
11-24 10:15:02.402  4321  4360 F libc    : Fatal signal 6 (SIGABRT)
11-24 10:15:02.500  4321  4370 I Some Tag With Spaces: valor: 3
11-24 10:15:02.501  4321  4370 D AudioFlinger::Track: start
11-24 10:15:03.000  4321  4380 I okhttp.OkHttpClient: --> POST https://api.example.test/v1/login
11-24 10:15:03.001  4321  4380 I okhttp.OkHttpClient: Content-Type: application/json; charset=UTF-8
11-24 10:15:03.001  4321  4380 I okhttp.OkHttpClient: Content-Length: 16
11-24 10:15:03.002  4321  4380 I okhttp.OkHttpClient:
11-24 10:15:03.002  4321  4390 I Status  : ok: sin cambios
11-24 10:15:03.003  4321  4380 I okhttp.OkHttpClient: {"user":"ana"}
11-24 10:15:03.003  4321  4380 I okhttp.OkHttpClient: --> END POST (16-byte body)
11-24 10:15:03.250  4321  4380 I okhttp.OkHttpClient: <-- 200 https://api.example.test/v1/login (247ms)
11-24 10:15:03.251  4321  4380 I okhttp.OkHttpClient: content-type: application/json
11-24 10:15:03.252  4321  4390 D Worker  : {"tick": 1}
11-24 10:15:03.253  4321  4380 I okhttp.OkHttpClient: {"token":"abc","ok":true}
11-24 10:15:03.254  4321  4380 I okhttp.OkHttpClient: <-- END HTTP (26-byte body)
"""


def parse(text):
    return EngineFacade(logcat_profile()).parse_text(text)


def test_profile_identity():
    profile = logcat_profile()
    assert profile.name == "Logcat de Android" and profile.is_builtin and not profile.is_empty
    assert not profile.remote_dir and profile.source_path is None


def test_levels_and_tags():
    records, _calls, _meta, _history, _user = parse(LOGCAT)
    by_message = {r["message"]: r for r in records}
    assert by_message["onCreate"]["level"] == "DEBUG"
    assert by_message["onCreate"]["event"] == "MainActivity"
    assert by_message["Skipped 2 frames"]["level"] == "VERBOSE"
    # El texto dice "timeout" pero la letra W manda.
    assert by_message["java.io.IOException: timeout"]["level"] == "WARN"
    assert by_message["java.io.IOException: timeout"]["event"] == "System.err"
    assert by_message["FATAL EXCEPTION: main"]["level"] == "ERROR"
    fatal = by_message["Fatal signal 6 (SIGABRT)"]
    assert fatal["level"] == "ERROR" and fatal["event"] == "libc"
    assert fatal["pid"] == "4321" and fatal["tid"] == "4360" and fatal["prio"] == "F"
    # Etiquetas con espacios y con dos puntos; el mensaje conserva sus propios ":".
    spaced = by_message["valor: 3"]
    assert spaced["event"] == "Some Tag With Spaces" and spaced["level"] == "INFO"
    assert by_message["start"]["event"] == "AudioFlinger::Track"
    assert by_message["ok: sin cambios"]["event"] == "Status"
    # Marca de tiempo copiada a "fecha", que es la que leen la UI y el motor.
    first = next(r for r in records if r["event"] == "ActivityManager")
    assert first["fecha"] == "11-24 10:15:02.101"
    assert "4321:com.ejemplo.app" in first["message"]


def test_header_lines():
    records, *_ = parse(LOGCAT)
    headers = [r for r in records if r["raw"].startswith("---------")]
    assert len(headers) == 2
    assert all(r["level"] == "" and r["event"] == "" for r in headers)


def test_okhttp_call():
    records, calls, _meta, _history, _user = parse(LOGCAT)
    assert len(calls) == 1, calls
    call = calls[0]
    assert call["method"] == "POST" and call["endpoint"] == "https://api.example.test/v1/login"
    assert call["status"] == 200 and call["duration"] == "247ms" and call["complete"]
    assert ("Content-Type", "application/json; charset=UTF-8") in call["request_headers"]
    assert ("content-type", "application/json") in call["response_headers"]
    # Las líneas de otras etiquetas intercaladas no se cuelan en la llamada.
    assert ("Status", "ok: sin cambios") not in call["request_headers"]
    assert call["request_json"]["value"] == {"user": "ana"}
    assert call["response_json"]["value"] == {"token": "abc", "ok": True}
    assert call["response_text"] == ""
    assert call["start_fecha"] == "11-24 10:15:03.000"


def test_timestamp_parsing():
    facade = EngineFacade(logcat_profile())
    parsed = facade.engine._parse_log_datetime("11-24 10:15:03.250")
    assert parsed and (parsed.month, parsed.day, parsed.second) == (11, 24, 3)
    with_year = facade.engine._parse_log_datetime("2026-11-24 10:15:03.250")
    assert with_year and with_year.year == 2026


def test_level_declaration_is_optional():
    data = {
        "id": "x",
        "line_format": {"regex": r"^(?P<lvl>\w) (?P<event_message>.*)$", "fields": ["lvl"]},
    }
    without = EngineFacade(Profile(data)).parse_text("I Tag - algo de error\n")[0][0]
    assert without["level"] == "ERROR"  # sin declaración: palabras del texto
    data["level"] = {"field": "lvl", "map": {"I": "INFO"}}
    declared = EngineFacade(Profile(data)).parse_text("I Tag - algo de error\nX Tag - un warn\n")[0]
    assert declared[0]["level"] == "INFO"
    assert declared[1]["level"] == "WARN"  # valor sin mapeo: vuelve a las palabras


def test_http_events_compat():
    assert Profile({"id": "a", "http": {"event": "NET"}}).is_http_event("NET")
    several = Profile({"id": "b", "http": {"events": ["NET", "Http"]}})
    assert several.is_http_event("Http") and not several.is_http_event("UI")
    both = Profile({"id": "c", "http": {"event": "NET", "event_regex": "^ok"}})
    assert both.is_http_event("NET") and both.is_http_event("okhttp.X") and both.http_event == "NET"
    empty = Profile()
    assert not empty.has_http_events and empty.is_http_event("")


class FakeStream:
    """stdout de un proceso simulado: entrega líneas con pausas y bloquea hasta que lo cierran."""

    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.closed = threading.Event()

    def readline(self):
        while self.chunks:
            delay, data = self.chunks.pop(0)
            time.sleep(delay)
            return data
        self.closed.wait(5)
        return b""


class FakeProcess:
    def __init__(self, cmd, chunks):
        self.cmd = cmd
        self.stdout = FakeStream(chunks)
        self.stderr = io.BytesIO(b"")
        self.returncode = None
        self.killed = False

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9
        self.stdout.closed.set()

    terminate = kill

    def wait(self, timeout=None):
        return self.returncode


class FakeRun:
    def __init__(self, stdout):
        self.stdout = stdout
        self.calls = []

    def __call__(self, cmd, **_kwargs):
        self.calls.append(cmd)
        return type("Done", (), {"stdout": self.stdout, "returncode": 0, "stderr": b""})()


def run_worker(package, pid_output, chunks, stop_after):
    from charmie.workers import LogcatWorker

    started = []

    def popen(cmd, **_kwargs):
        proc = FakeProcess(cmd, chunks)
        started.append(proc)
        return proc

    fake_run = FakeRun(pid_output)
    stop = threading.Event()
    worker = LogcatWorker("adb", "SERIAL1", package, stop, popen=popen, run=fake_run)
    batches, notices = [], []
    worker.batch.connect(batches.append)
    worker.notice.connect(notices.append)
    # run() en este hilo (el del QObject) para que las señales lleguen directas;
    # el temporizador hace de botón «Detener».
    timer = threading.Timer(stop_after, stop.set)
    timer.start()
    began = time.monotonic()
    worker.run()
    assert time.monotonic() - began < stop_after + 2
    timer.cancel()
    return started[0], fake_run, batches, notices


def test_logcat_worker_batches():
    lines = [line.encode("utf-8") + b"\n" for line in LOGCAT.splitlines()]
    # Unas líneas seguidas, una pausa larga y el resto: al menos dos lotes.
    chunks = [(0.0, line) for line in lines[:5]] + [(0.4, lines[5])] + [(0.0, line) for line in lines[6:]]
    proc, fake_run, batches, notices = run_worker("com.ejemplo.app", b"4321\n", chunks, stop_after=1.0)
    assert fake_run.calls == [["adb", "-s", "SERIAL1", "shell", "pidof", "com.ejemplo.app"]]
    assert proc.cmd == ["adb", "-s", "SERIAL1", "logcat", "-v", "threadtime", "--pid=4321"]
    assert len(batches) >= 2, batches
    assert "".join(batches) == LOGCAT
    assert proc.killed and not notices


def test_logcat_worker_without_package_or_process():
    proc, fake_run, batches, notices = run_worker("", b"", [(0.0, b"x\n")], stop_after=0.4)
    assert not fake_run.calls and "--pid" not in " ".join(proc.cmd)
    assert batches == ["x\n"] and proc.killed
    proc, _run, _batches, notices = run_worker("com.no.arrancada", b"", [], stop_after=0.3)
    assert not any(part.startswith("--pid") for part in proc.cmd)
    assert notices and "com.no.arrancada" in notices[0]


def main():
    test_profile_identity()
    test_levels_and_tags()
    test_header_lines()
    test_okhttp_call()
    test_timestamp_parsing()
    test_level_declaration_is_optional()
    test_http_events_compat()
    test_logcat_worker_batches()
    test_logcat_worker_without_package_or_process()
    print("logcat profile ok")


if __name__ == "__main__":
    main()

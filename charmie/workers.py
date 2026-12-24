# -*- coding: utf-8 -*-
import queue
import subprocess
import threading
import time

from PySide6.QtCore import QObject, Signal

from charmie.engine.adb import POLL_INTERVAL_S, adb_tail_bytes
from charmie.engine.textutil import decode_log_bytes
from charmie.facade import EngineFacade
from charmie.resources import hidden_subprocess_kwargs


class LoadLogWorker(QObject):
    finished = Signal(list, list, dict, list, str, str, str)
    failed = Signal(str)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        try:
            with open(self.path, "rb") as f:
                text, encoding = decode_log_bytes(f.read())
            facade = EngineFacade()
            records, calls, meta, login_history, current_user = facade.parse_text(text)
            self.finished.emit(records, calls, meta, login_history, current_user, encoding, self.path)
        except Exception as exc:
            self.failed.emit(str(exc))


class ApkInstallWorker(QObject):
    """Instala una APK vía ``adb install`` en un hilo aparte (no bloquea la UI)."""

    finished = Signal(bool, str)  # (éxito, mensaje)

    def __init__(self, cmd):
        super().__init__()
        self.cmd = cmd

    def run(self):
        try:
            proc = subprocess.run(
                self.cmd,
                capture_output=True,
                timeout=300,
                **hidden_subprocess_kwargs(),
            )
            out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
            err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
            success = proc.returncode == 0 and "Success" in out
            message = "\n".join(part for part in (out, err) if part)
            if not message:
                message = "Instalación completada." if success else "Error desconocido al instalar."
            self.finished.emit(success, message)
        except subprocess.TimeoutExpired:
            self.finished.emit(False, "La instalación superó el tiempo límite (5 min).")
        except Exception as exc:
            self.finished.emit(False, str(exc))


class LiveWorker(QObject):
    batch = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, adb_path, remote_path, stop_event, device_id=""):
        super().__init__()
        self.adb_path = adb_path
        self.remote_path = remote_path
        self.stop_event = stop_event
        self.device_id = device_id or ""

    def run(self):
        offset = 0
        try:
            while not self.stop_event.is_set():
                proc = adb_tail_bytes(self.adb_path, self.remote_path, offset, self.device_id)
                if proc.stdout:
                    offset += len(proc.stdout)
                    self.batch.emit(proc.stdout.decode("utf-8", errors="replace"))
                if proc.returncode != 0 and proc.stderr:
                    self.failed.emit(proc.stderr.decode("utf-8", errors="replace"))
                self.stop_event.wait(POLL_INTERVAL_S)
        except Exception as exc:
            self.failed.emit(str(exc))
        self.finished.emit()


class LogcatWorker(QObject):
    """``adb logcat -v threadtime`` en streaming, emitido por lotes.

    Si hay paquete, filtra por el proceso de esa app (``pidof`` + ``--pid``);
    si la app no está en marcha avisa por ``notice`` y muestra todo el logcat.
    ``popen`` y ``run`` se pueden sustituir en las pruebas.
    """

    batch = Signal(str)
    failed = Signal(str)
    notice = Signal(str)
    finished = Signal()

    BATCH_INTERVAL_S = 0.15
    POLL_S = 0.05

    def __init__(self, adb_path, serial, package, stop_event, popen=None, run=None):
        super().__init__()
        self.adb_path = adb_path
        self.serial = serial
        self.package = package
        self.stop_event = stop_event
        self._popen = popen or subprocess.Popen
        self._run = run or subprocess.run

    def _adb(self, *args):
        cmd = [self.adb_path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        return cmd

    def app_pid(self):
        try:
            proc = self._run(
                self._adb("shell", "pidof", self.package),
                capture_output=True,
                timeout=5,
                **hidden_subprocess_kwargs(),
            )
        except Exception:
            return ""
        parts = (proc.stdout or b"").decode("utf-8", errors="replace").split()
        return parts[0] if parts and parts[0].isdigit() else ""

    def command(self, pid=""):
        cmd = self._adb("logcat", "-v", "threadtime")
        if pid:
            cmd.append(f"--pid={pid}")
        return cmd

    def run(self):
        proc = None
        try:
            pid = ""
            if self.package:
                pid = self.app_pid()
                if not pid:
                    self.notice.emit(f"{self.package} no está en ejecución: se muestra todo el logcat.")
            proc = self._popen(
                self.command(pid),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **hidden_subprocess_kwargs(),
            )
            self._pump(proc)
            if not self.stop_event.is_set():
                # El proceso terminó solo (dispositivo desconectado, adb caído...).
                err = proc.stderr.read() if proc.stderr else b""
                text = (err or b"").decode("utf-8", errors="replace").strip()
                self.failed.emit(text or "logcat se ha detenido.")
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.finished.emit()

    def _pump(self, proc):
        """Lee la salida en un hilo aparte y la emite agrupada cada ``BATCH_INTERVAL_S``."""
        lines = queue.Queue()

        def reader():
            try:
                for line in iter(proc.stdout.readline, b""):
                    lines.put(line)
            except Exception:
                pass
            lines.put(None)

        threading.Thread(target=reader, daemon=True).start()
        pending = []
        last_flush = time.monotonic()
        ended = False
        while not self.stop_event.is_set() and not ended:
            try:
                item = lines.get(timeout=self.POLL_S)
                if item is None:
                    ended = True
                else:
                    pending.append(item)
            except queue.Empty:
                pass
            if pending and (ended or time.monotonic() - last_flush >= self.BATCH_INTERVAL_S):
                self.batch.emit(b"".join(pending).decode("utf-8", errors="replace"))
                pending = []
                last_flush = time.monotonic()
        if self.stop_event.is_set():
            try:
                proc.kill()
            except Exception:
                pass
            # Lo ya leído antes de parar también se entrega.
            while True:
                try:
                    item = lines.get_nowait()
                except queue.Empty:
                    break
                if item is not None:
                    pending.append(item)
        if pending:
            self.batch.emit(b"".join(pending).decode("utf-8", errors="replace"))

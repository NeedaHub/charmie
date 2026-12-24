# -*- coding: utf-8 -*-
"""Herramientas sobre el dispositivo: elección de dispositivo, acciones sobre la app del
perfil y grabación de pantalla con marcas en el log.

Todo lo que habla con el dispositivo va en hilos de trabajo; sus señales se conectan a
métodos de QObject que viven en el hilo de la interfaz (nunca a lambdas que toquen widgets).
"""
import os
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QStandardPaths, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QMenu, QMessageBox

from charmie.engine import app_actions, recording
from charmie.engine.devices import adb_base, device_label
from charmie.engine.profile import active_profile
from charmie.resources import CREATE_NO_WINDOW, hidden_subprocess_kwargs


# ── Elección de dispositivo ──────────────────────────────────────────────────
def fill_device_menu(menu, window):
    """Rellena ``menu`` con los dispositivos conectados que conoce la ventana."""
    menu.clear()
    devices = list(getattr(window, "_known_devices", []) or [])
    models = dict(getattr(window, "_device_models", {}) or {})
    selected = getattr(window, "selected_device_serial", "") or ""
    if not devices:
        empty = menu.addAction("Sin dispositivos conectados")
        empty.setEnabled(False)
    else:
        header = menu.addAction("Dispositivo con el que trabajar")
        header.setEnabled(False)
        for serial in devices:
            action = QAction(device_label(serial, models.get(serial, "")), menu)
            action.setCheckable(True)
            action.setChecked(serial == selected or (len(devices) == 1 and not selected))
            action.setData(serial)
            action.triggered.connect(window.select_device_from_action)
            menu.addAction(action)
    menu.addSeparator()
    menu.addAction("Volver a buscar dispositivos", window.refresh_adb_title_status)
    return menu


# ── Acciones sobre la app del perfil ─────────────────────────────────────────
class AppActionWorker(QObject):
    """Ejecuta las órdenes adb de una acción, una tras otra, y avisa al terminar."""

    finished = Signal(str, bool, str)  # (acción, éxito, mensaje)

    def __init__(self, base, action, commands):
        super().__init__()
        self.base = list(base)
        self.action = action
        self.commands = [list(cmd) for cmd in commands]

    def run(self):
        message = ""
        try:
            for command in self.commands:
                proc = subprocess.run(
                    self.base + command,
                    capture_output=True,
                    timeout=30,
                    **hidden_subprocess_kwargs(),
                )
                ok, message = app_actions.interpret_result(
                    self.action,
                    command,
                    proc.returncode,
                    (proc.stdout or b"").decode("utf-8", errors="replace"),
                    (proc.stderr or b"").decode("utf-8", errors="replace"),
                )
                if not ok:
                    self.finished.emit(self.action, False, message)
                    return
            self.finished.emit(self.action, True, app_actions.success_message(self.action, message))
        except subprocess.TimeoutExpired:
            self.finished.emit(self.action, False, "El dispositivo no respondió a tiempo.")
        except Exception as exc:
            self.finished.emit(self.action, False, str(exc))


class AppActionsController(QObject):
    """Submenú «App del perfil» y ejecución de sus acciones en segundo plano."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.menu = None
        self._thread = None
        self._worker = None

    def build_menu(self, parent_menu):
        self.menu = parent_menu.addMenu("App del perfil")
        self._actions = {}
        for action in app_actions.ACTIONS:
            item = self.menu.addAction(app_actions.ACTION_LABELS[action])
            item.setData(action)
            item.triggered.connect(self._on_menu_action)
            self._actions[action] = item
        self.refresh_menu()
        return self.menu

    def refresh_menu(self):
        """Habilita el submenú según el perfil activo (puede cambiar en cualquier momento)."""
        if self.menu is None:
            return
        package = (active_profile().package or "").strip()
        if package:
            self.menu.setTitle(f"App del perfil ({package})")
            self.menu.setEnabled(True)
            self.menu.menuAction().setToolTip("")
        else:
            self.menu.setTitle("App del perfil (el perfil no indica paquete)")
            self.menu.setEnabled(False)
            self.menu.menuAction().setToolTip(app_actions.NO_PACKAGE_TEXT)

    def _on_menu_action(self):
        sender = self.sender()
        if sender is not None:
            self.run(str(sender.data()))

    def run(self, action):
        window = self.window
        package = (active_profile().package or "").strip()
        title = "App del perfil"
        try:
            commands = app_actions.build_commands(action, package)
        except app_actions.AppActionError as exc:
            QMessageBox.warning(window, title, str(exc))
            return
        if self._thread is not None:
            window.footer_label.setText("Espera a que termine la acción anterior sobre la app.")
            return
        if action in app_actions.DESTRUCTIVE_ACTIONS:
            answer = QMessageBox.warning(
                window,
                "Borrar datos de la app",
                f"Se borrarán TODOS los datos de {package} en el dispositivo "
                "(sesión, ajustes, bases de datos y ficheros de la app).\n\n"
                "No se puede deshacer. ¿Continuar?",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if answer != QMessageBox.Yes:
                return
        adb, serial, error = window._adb_command_base()
        if error:
            QMessageBox.warning(window, title, error)
            return
        label = app_actions.ACTION_LABELS[action].rstrip("…")
        window.footer_label.setText(f"{label}: {package}…")
        self._thread = QThread(self)
        self._worker = AppActionWorker(adb_base(adb, serial), action, commands)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_finished)
        self._worker.finished.connect(self._thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_finished(self, action, ok, message):
        self._thread = None
        self._worker = None
        window = self.window
        if not ok:
            window.footer_label.setText(f"Error: {message}")
            QMessageBox.critical(window, "App del perfil", message)
            return
        if action == app_actions.VERSION:
            QGuiApplication.clipboard().setText(message)
            window.footer_label.setText(f"Versión instalada: {message} (copiada)")
            window._show_copy_toast(f"versión {message}")
            return
        window.footer_label.setText(message)


# ── Grabación de pantalla ────────────────────────────────────────────────────
def recordings_dir():
    """Documentos\\Charmie\\recordings."""
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
    return os.path.join(docs, "Charmie", "recordings")


def scrcpy_version(scrcpy, timeout=6):
    """Versión de scrcpy (tupla) o None. ``--version`` no habla con ningún dispositivo."""
    try:
        proc = subprocess.run(
            [scrcpy, "--version"],
            capture_output=True,
            timeout=timeout,
            cwd=os.path.dirname(scrcpy) or None,
            **hidden_subprocess_kwargs(),
        )
    except Exception:
        return None
    text = (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")
    return recording.parse_scrcpy_version(text)


def launch_record_process(cmd, cwd, log_path):
    """Lanza scrcpy grabando, sin ventana. Su salida va a un fichero (una tubería sin leer
    podría llenarse en una grabación larga y bloquear a scrcpy).

    Sin CREATE_NEW_PROCESS_GROUP: ese grupo ignora Ctrl+C, y Ctrl+C es la forma de pedir a
    scrcpy que cierre el MP4 bien. CREATE_NO_WINDOW le da una consola propia y oculta.
    """
    if os.name == "nt":
        import ctypes

        # El hijo hereda el indicador «ignorar Ctrl+C» de este proceso (lo trae puesto si
        # lo lanzó, p. ej., una terminal MSYS); sin quitarlo, scrcpy no se enteraría.
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    log = open(log_path, "wb")
    try:
        return subprocess.Popen(
            cmd,
            cwd=cwd or None,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    finally:
        log.close()


def _read_text(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def start_recording(scrcpy, serial, output_path, startup_wait=2.0, launcher=launch_record_process,
                    version_reader=scrcpy_version):
    """Prueba las variantes de opciones hasta que una arranca.

    Devuelve (proceso, opciones, versión, error). Si scrcpy no reconoce una opción, se
    prueba la siguiente variante; cualquier otro fallo al arrancar se devuelve como error.
    """
    version = version_reader(scrcpy)
    last_error = ""
    for options in recording.record_option_variants(version):
        cmd = recording.build_record_command(scrcpy, serial, output_path, options)
        log_path = os.path.join(tempfile.gettempdir(), f"charmie_rec_{os.getpid()}_{int(time.time() * 1000)}.log")
        proc = launcher(cmd, os.path.dirname(scrcpy), log_path)
        deadline = time.monotonic() + startup_wait
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(0.1)
        if proc.poll() is None:
            return proc, options, version, ""
        output = _read_text(log_path)
        try:
            os.remove(log_path)
        except OSError:
            pass
        if recording.is_unknown_option_error(output):
            last_error = output.strip()
            continue
        return None, options, version, output.strip() or f"scrcpy terminó al arrancar (código {proc.returncode})."
    return None, [], version, last_error or "Ninguna combinación de opciones de scrcpy funcionó."


_CTRL_C_HELPER = (
    "import ctypes,sys,time\n"
    "k=ctypes.windll.kernel32\n"
    "k.FreeConsole()\n"
    "if not k.AttachConsole(int(sys.argv[1])): sys.exit(2)\n"
    "k.SetConsoleCtrlHandler(None,1)\n"
    "r=k.GenerateConsoleCtrlEvent(0,0)\n"
    "time.sleep(0.5)\n"
    "sys.exit(0 if r else 3)\n"
)


def send_ctrl_c(pid):
    """Envía Ctrl+C a la consola (oculta) de ``pid``. True si se pudo enviar.

    Para engancharse a la consola de otro proceso hay que soltar la propia. Ejecutable
    empaquetado (sin consola): se hace aquí mismo. Desde el código fuente, la ventana
    puede tener consola (la de quien la lanzó), así que lo hace un proceso auxiliar.
    """
    if os.name != "nt" or not pid:
        return False
    if not getattr(sys, "frozen", False):
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", _CTRL_C_HELPER, str(int(pid))],
                capture_output=True,
                timeout=10,
                **hidden_subprocess_kwargs(),
            )
            return proc.returncode == 0
        except Exception:
            return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(int(pid)):
        return False
    # Ignorar Ctrl+C en este proceso mientras dura el envío: el evento llega a todos los
    # procesos de esa consola, también a este.
    kernel32.SetConsoleCtrlHandler(None, True)
    try:
        ok = bool(kernel32.GenerateConsoleCtrlEvent(0, 0))
        time.sleep(0.5)
    finally:
        kernel32.FreeConsole()
        kernel32.SetConsoleCtrlHandler(None, False)
    return ok


def stop_recording(proc, timeout=10.0, ctrl_c=send_ctrl_c):
    """Pide a scrcpy que termine (Ctrl+C) para que cierre el MP4; si no, lo mata.

    Devuelve True si terminó de forma ordenada.
    """
    if proc is None or proc.poll() is not None:
        return True
    graceful = ctrl_c(proc.pid)
    if graceful:
        try:
            proc.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        pass
    return False


class RecordingStartWorker(QObject):
    finished = Signal(object, str, str)  # (proceso o None, opciones usadas, error)

    def __init__(self, scrcpy, serial, output_path):
        super().__init__()
        self.scrcpy = scrcpy
        self.serial = serial
        self.output_path = output_path
        self.proc = None

    def run(self):
        try:
            proc, options, version, error = start_recording(self.scrcpy, self.serial, self.output_path)
        except Exception as exc:
            proc, options, version, error = None, [], None, str(exc)
        self.proc = proc
        version_text = ".".join(str(part) for part in version) if version else "desconocida"
        self.finished.emit(proc, f"scrcpy {version_text}: {' '.join(options)}", error)


class RecordingStopWorker(QObject):
    finished = Signal(bool)  # terminó de forma ordenada

    def __init__(self, proc):
        super().__init__()
        self.proc = proc

    def run(self):
        try:
            graceful = stop_recording(self.proc)
        except Exception:
            graceful = False
        self.finished.emit(graceful)


class ScreenRecorder(QObject):
    """Grabación de la pantalla del dispositivo a MP4 con scrcpy, en un proceso aparte.

    La ventana conecta ``stateChanged`` para reflejar el estado en su botón y su menú.
    """

    stateChanged = Signal(bool)

    IDLE, STARTING, RECORDING, STOPPING = range(4)

    def __init__(self, window, find_scrcpy):
        super().__init__(window)
        self.window = window
        self.find_scrcpy = find_scrcpy
        self.state = self.IDLE
        self.proc = None
        self.path = ""
        self.options_text = ""
        self.started_at = 0.0
        self._thread = None
        self._worker = None
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    @property
    def active(self):
        return self.state in (self.STARTING, self.RECORDING)

    def toggle(self, _checked=False):
        if self.state == self.IDLE:
            self.start()
        elif self.state == self.RECORDING:
            self.stop()
        else:
            self.stateChanged.emit(self.active)

    def start(self):
        window = self.window
        title = "Grabar pantalla"
        scrcpy = self.find_scrcpy()
        if not scrcpy:
            QMessageBox.warning(
                window, title,
                "No encuentro scrcpy.exe, que hace falta para grabar la pantalla.\n\n"
                "Instálalo (Instalar_scrcpy.bat) o cópialo en tools\\scrcpy\\scrcpy.exe.",
            )
            self.stateChanged.emit(False)
            return
        adb, serial, error = window._adb_command_base()
        if error:
            QMessageBox.warning(window, title, error)
            self.stateChanged.emit(False)
            return
        folder = recordings_dir()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(window, title, f"No se pudo crear la carpeta:\n{folder}\n\n{exc}")
            self.stateChanged.emit(False)
            return
        self.path = recording.recording_path(folder)
        self.state = self.STARTING
        self.stateChanged.emit(True)
        window.footer_label.setText("Iniciando grabación de pantalla…")
        self._thread = QThread(self)
        self._worker = RecordingStartWorker(scrcpy, serial, self.path)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_started)
        self._worker.finished.connect(self._thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_started(self, proc, options_text, error):
        self._thread = None
        self._worker = None
        window = self.window
        if proc is None:
            self.state = self.IDLE
            self.stateChanged.emit(False)
            window.footer_label.setText("No se pudo iniciar la grabación.")
            QMessageBox.critical(window, "Grabar pantalla", f"scrcpy no pudo empezar a grabar.\n\n{error[-1500:]}")
            return
        self.proc = proc
        self.options_text = options_text
        self.started_at = time.monotonic()
        self.state = self.RECORDING
        window.add_log_mark(recording.mark_text(True, self.path))
        self.timer.start()
        self._tick()

    def _tick(self):
        if self.state != self.RECORDING:
            self.timer.stop()
            return
        if self.proc is not None and self.proc.poll() is not None:
            # scrcpy terminó por su cuenta (dispositivo desconectado, error de codificación…).
            self._finish(graceful=True, note=f"scrcpy se cerró, código {self.proc.returncode}")
            return
        elapsed = recording.format_elapsed(time.monotonic() - self.started_at)
        self.window.footer_label.setText(f"● Grabando {elapsed}  |  {os.path.basename(self.path)}")

    def stop(self):
        if self.state != self.RECORDING:
            return
        self.state = self.STOPPING
        self.timer.stop()
        self.window.footer_label.setText("Terminando la grabación (cerrando el MP4)…")
        self._thread = QThread(self)
        self._worker = RecordingStopWorker(self.proc)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_stopped)
        self._worker.finished.connect(self._thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_stopped(self, graceful):
        self._thread = None
        self._worker = None
        self._finish(graceful)

    def _finish(self, graceful, note="", ask=True):
        window = self.window
        elapsed = recording.format_elapsed(time.monotonic() - self.started_at) if self.started_at else ""
        if not graceful and not note:
            note = "scrcpy no respondió y se forzó el cierre; el vídeo puede estar dañado"
        window.add_log_mark(recording.mark_text(False, self.path, note))
        self.timer.stop()
        self.proc = None
        self.state = self.IDLE
        self.stateChanged.emit(False)
        exists = os.path.isfile(self.path) and os.path.getsize(self.path) > 0
        if not exists:
            window.footer_label.setText("La grabación terminó sin generar vídeo.")
            if ask:
                QMessageBox.warning(window, "Grabar pantalla", f"No se generó el vídeo:\n{self.path}")
            return
        window.footer_label.setText(f"Grabación guardada ({elapsed}): {self.path}")
        if not ask:
            return
        text = f"Vídeo guardado en:\n{self.path}"
        if note:
            text += f"\n\n{note[:1].upper()}{note[1:]}."
        answer = QMessageBox.question(
            window, "Grabación terminada", f"{text}\n\n¿Abrir la carpeta?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            window._open_in_explorer(os.path.dirname(self.path))

    def shutdown(self):
        """Al cerrar la ventana: termina la grabación de forma ordenada, sin preguntar."""
        if self.state == self.STARTING and self._thread is not None:
            # scrcpy está arrancando: se espera a que arranque para no dejarlo huérfano.
            try:
                self._thread.wait(10000)
                stop_recording(getattr(self._worker, "proc", None))
            except RuntimeError:
                pass
            self.state = self.IDLE
            return
        if self.state == self.STOPPING and self._thread is not None:
            try:
                self._thread.wait(16000)
            except RuntimeError:
                pass
            return
        if self.state == self.RECORDING and self.proc is not None:
            self.timer.stop()
            graceful = stop_recording(self.proc)
            self._finish(graceful, ask=False)

"""Adapter for the separately installed NekoDrop 3.2 AirDrop engine and radio service."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QProcess, QStandardPaths, QTimer, Signal
from PySide6.QtNetwork import QLocalSocket

BACKEND_RELEASE = "https://github.com/zheznanohana/nekodrop/releases/tag/v3.2.0"
MAX_EVENT_BYTES = 1024 * 1024


def engine_path():
    root = os.environ.get("ProgramFiles")
    return Path(root) / "nekodrop" / "nekodrop-airdrop.exe" if root else None


def service_pipe_is_trusted(handle):
    """The service pipe owner must be SYSTEM or the local Administrators group."""
    if handle == -1:
        return False
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_security = advapi.GetSecurityInfo
    pointer = ctypes.c_void_p
    get_security.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
                            ctypes.POINTER(pointer), pointer, pointer, pointer,
                            ctypes.POINTER(pointer)]
    get_security.restype = wintypes.DWORD
    check_sid = advapi.IsWellKnownSid
    check_sid.argtypes = [pointer, ctypes.c_int]
    check_sid.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    owner, descriptor = pointer(), pointer()
    code = get_security(handle, 6, 1, ctypes.byref(owner), None, None, None,
                        ctypes.byref(descriptor))
    try:
        return code == 0 and bool(owner) and (check_sid(owner, 22) or check_sid(owner, 26))
    finally:
        if descriptor:
            kernel.LocalFree(descriptor)


def tray_is_running():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.OpenMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenMutexW(0x00100000, False, r"Local\nekodrop-ui")
    if handle:
        kernel.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == 5


def events_from(previous, chunk):
    lines = (previous + chunk).split(b"\n")
    events = []
    for line in lines[:-1]:
        if len(line) > MAX_EVENT_BYTES:
            continue
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(event, dict):
            events.append(event)
    return (lines[-1] if len(lines[-1]) <= MAX_EVENT_BYTES else b""), events


class WindowsSession(QObject):
    event = Signal(dict)
    log = Signal(str)
    finished = Signal(str)

    def __init__(self, parent, executable, name, folder, service_id):
        super().__init__(parent)
        self.executable = executable
        self.name = name
        self.folder = folder
        keys = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        self.keys = keys / "identity"
        self.lock = QLockFile(str(keys / "engine.lock"))
        self.root = keys
        self.service_id = service_id
        self.engine = QProcess(self)
        self.engine.readyReadStandardOutput.connect(self.read_engine)
        self.engine.readyReadStandardError.connect(self.read_errors)
        self.engine.finished.connect(self.engine_exited)
        self.engine.errorOccurred.connect(self.engine_error)
        self.service = QLocalSocket(self)
        self.service.connected.connect(self.service_connected)
        self.service.readyRead.connect(self.read_service)
        self.service.errorOccurred.connect(self.service_error)
        self.tick = QTimer(self, interval=5_000)
        self.tick.timeout.connect(lambda: self.radio("touch"))
        self.startup = QTimer(self, interval=35_000, singleShot=True)
        self.startup.timeout.connect(lambda: self.stop("The Windows AirDrop radio did not become ready."))
        self.engine_buffer = b""
        self.service_buffer = b""
        self.trusted = False
        self.stopping = False
        self.cleaned = False
        self.result = ""

    def start(self):
        if tray_is_running():
            self.stop("Quit the NekoDrop tray app before opening an AirDrop session here.")
            return
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.stop(f"Could not create the local AirDrop settings folder. {error}")
            return
        if not self.lock.tryLock(0):
            self.stop("Another AirDrop window is already using the Windows backend.")
            return
        self.startup.start()
        self.service.connectToServer("nekodrop")

    def service_connected(self):
        self.trusted = service_pipe_is_trusted(self.service.socketDescriptor())
        if not self.trusted:
            self.stop("Windows could not verify the NekoDrop radio service.")
            return
        self.radio("status")

    def radio(self, action, **fields):
        if self.trusted:
            self.service.write(self.encode({"do": action, **fields}))
            self.service.flush()

    def read_service(self):
        self.service_buffer, events = events_from(self.service_buffer, bytes(self.service.readAll()))
        if not self.trusted:
            return
        for event in events:
            if event.get("event") != "state" or self.stopping:
                continue
            if event.get("mode") == "off":
                self.stop("AirDrop is off in the radio service. Enable it in NekoDrop, then quit its tray app.")
            elif event.get("radio") == "error" and self.engine.state() != QProcess.ProcessState.NotRunning:
                self.stop(event.get("detail") or "The radio service could not start AirDrop.")
            elif self.engine.state() == QProcess.ProcessState.NotRunning:
                self.radio("client-open")
                self.radio("panel-visible", on=True)
                self.radio("wake")
                self.tick.start()
                self.start_engine()

    def start_engine(self):
        from PySide6.QtCore import QProcessEnvironment

        env = QProcessEnvironment.systemEnvironment()
        env.insert("NEKODROP_SERVICE_ID", self.service_id)
        for key in ("NEKODROP_IDENTITY", "NEKODROP_RECEIVE"):
            env.remove(key)
        self.engine.setProcessEnvironment(env)
        self.engine.setWorkingDirectory(str(self.executable.parent))
        self.engine.start(str(self.executable), [
            "--name", self.name, "--outdir", str(self.folder), "--keys", str(self.keys),
        ])

    @staticmethod
    def encode(message):
        return (json.dumps(message, ensure_ascii=True) + "\n").encode("ascii")

    def command(self, action, **fields):
        if self.engine.state() == QProcess.ProcessState.Running:
            self.engine.write(self.encode({"do": action, **fields}))

    def read_engine(self):
        self.engine_buffer, events = events_from(self.engine_buffer, bytes(self.engine.readAllStandardOutput()))
        for event in events:
            if event.get("event") == "link" and event.get("up") is True:
                self.startup.stop()
            self.event.emit(event)

    def read_errors(self):
        text = bytes(self.engine.readAllStandardError()).decode("utf-8", errors="replace")
        if text:
            self.log.emit(text)

    def service_error(self, _error):
        if not self.stopping:
            self.stop("The NekoDrop radio service is unavailable. Check the Windows setup instructions.")

    def engine_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            if self.stopping:
                self.cleanup()
            else:
                self.stop(f"Could not launch the NekoDrop engine. {self.engine.errorString()}")

    def engine_exited(self, _exit_code, _status):
        self.read_engine()
        self.read_errors()
        if not self.stopping:
            self.stop("The Windows AirDrop engine closed. See Activity for diagnostics.")
        else:
            self.cleanup()

    def stop(self, message=""):
        if self.stopping:
            return
        self.stopping = True
        self.result = message
        self.startup.stop()
        self.tick.stop()
        if self.engine.state() == QProcess.ProcessState.NotRunning:
            self.cleanup()
            return
        if self.engine.state() == QProcess.ProcessState.Starting:
            self.engine.started.connect(self.quit_engine)
        else:
            self.quit_engine()
        QTimer.singleShot(3000, self.kill_engine)

    def quit_engine(self):
        self.command("quit")
        self.engine.closeWriteChannel()

    def kill_engine(self):
        if self.engine.state() != QProcess.ProcessState.NotRunning:
            self.engine.kill()

    def cleanup(self):
        if self.cleaned:
            return
        self.cleaned = True
        self.radio("panel-visible", on=False)
        self.radio("transfer-done")
        self.service.disconnectFromServer()
        self.lock.unlock()
        self.finished.emit(self.result)

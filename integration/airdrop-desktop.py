#!/usr/bin/python3
"""AirDrop desktop client for Owly's local radio and transfer processes."""

import codecs
from datetime import datetime
from html import escape
import json
import os
from pathlib import Path
import re
import signal
import sys
import time
from uuid import uuid4

from PySide6.QtCore import QProcess, QSettings, QStandardPaths, QSysInfo, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QListWidgetItem, QMainWindow, QMessageBox,
)

import airdrop_ui as view
from windows_backend import WindowsSession, engine_path

OWLY = "/usr/bin/owly"
APP_DIRECTORY = Path(__file__).resolve().parent
PROJECT_DIRECTORY = APP_DIRECTORY.parent
INSTALLED_HELPER = Path.home() / ".local/libexec/airdrop/owly"
TRANSFER_OWLY = str(next((path for path in (
    APP_DIRECTORY / "owly",
    PROJECT_DIRECTORY / "build/owly/target/release/owly",
) if path.is_file()), INSTALLED_HELPER))
SETUP_INSTRUCTIONS = APP_DIRECTORY / "README.md"
if not SETUP_INSTRUCTIONS.is_file():
    SETUP_INSTRUCTIONS = PROJECT_DIRECTORY / "README.md"
SYSTEM_FILES = (
    "/usr/lib/owly/owlyd",
    "/usr/lib/systemd/system/owlyd.service",
    "/usr/share/dbus-1/system-services/io.github.t4t5.Owly.service",
)
SETUP_INCOMPLETE = "Setup incomplete: AirDrop backend files are missing"
RADIO_READY = re.compile(r"(?:^|\n)awdl0 is up:")
PROMPT = re.compile(r"(?:^|\n)accept\? \[y/N\] ")
PROGRESS = re.compile(r"(?:^|[\r\n])(\d+) / (\d+) bytes")
SCAN_SECONDS = 30
BROWSE_IDLE_MS = 90_000
APPROVAL_SECONDS = 12


def missing_prerequisites():
    missing = [path for path in (OWLY, TRANSFER_OWLY) if not os.access(path, os.X_OK) or not Path(path).is_file()]
    missing.extend(path for path in SYSTEM_FILES if not Path(path).is_file())
    return missing


def prompt_offer(text):
    """Recognize only the CLI's own line, not a quoted sender or file name."""
    match = PROMPT.search(text)
    if not match:
        return None
    before = text[:match.start()]
    offer_start = before.rfind(" wants to send:")
    if offer_start >= 0:
        before = before[before.rfind("\n", 0, offer_start) + 1:]
    return before[-6000:], text[match.end():]


def readable_size(size):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def one_line(text):
    return " ".join(text.split())


class AirDropWindow(QMainWindow):
    def __init__(self, files=(), settings=None):
        super().__init__()
        self.setWindowTitle("AirDrop")
        self.setMinimumSize(760, 640)
        self.resize(1060, 743)
        self.setAcceptDrops(True)

        self.settings = settings if settings is not None else QSettings("AirDrop", "Desktop")
        default_device_name = QSysInfo.machineHostName().split(".", 1)[0] or "Linux PC"
        self.device_name = self.settings.value("deviceName", default_device_name, str) or default_device_name
        saved_folder = self.settings.value("receiveFolder", "", str)
        self.downloads = Path(saved_folder) if saved_folder else self.download_directory()
        self.history = self.read_history()

        self.radio = None
        self.radio_ready = False
        self.radio_buffer = ""
        self.transfer = None
        self.pending = None
        self.after_scan = None
        self.selected_files = []
        self.recipient_keys = set()
        self.phase = "idle"
        self.stopping = False
        self.closing = False
        self.finish_notice = None
        self.missing_setup = []
        self.scan_buffer = b""
        self.receive_buffer = ""
        self.receive_events = ""
        self.incoming = {}
        self.send_progress_buffer = ""
        self.outgoing = None
        self.prompt = None
        self.prompt_deadline = 0

        view.build(self)
        self.show_diagnostics(False)
        self.update_settings_labels()
        self.update_queue()
        self.update_history()
        self.update_device_list("No active search", "Set the receiving device to Everyone for 10 Minutes.")
        self.release_timer = QTimer(self, singleShot=True, interval=BROWSE_IDLE_MS)
        self.release_timer.timeout.connect(self.end_idle_search)
        self.prompt_timer = QTimer(self, interval=150)
        self.prompt_timer.timeout.connect(self.update_prompt_countdown)
        self.setup_timer = QTimer(self, interval=2000)
        self.setup_timer.timeout.connect(self.recheck_missing_setup)
        self.set_phase("idle", "Ready — AirDrop is off")
        ready = self.refresh_setup_state()
        self.setup_timer.start()
        if files and ready:
            QTimer.singleShot(0, lambda: self.send(list(files)))

    @staticmethod
    def download_directory():
        value = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        return Path(value or str(Path.home() / "Downloads")) / "AirDrop"

    def show_page(self, page):
        titles = (
            ("Send to a nearby\ndevice.", "Share files with iPhone, iPad, or Mac."),
            ("Receive over\nAirDrop.", "Choose where incoming files go on this PC."),
            ("Transfer\nactivity.", "Review recent transfers and check your hardware."),
        )
        title, detail = titles[page]
        self.hero.title.setText(title)
        self.hero.detail.setText(detail)
        self.tabs.button(page).setChecked(True)
        self.pages.setCurrentIndex(page)

    def set_phase(self, phase, message, warning=False):
        self.phase = phase
        self.status.setText(message)
        view.set_property(self.status, "warning", warning)
        view.set_property(self.radio_badge, "active", self.radio_ready)
        view.set_property(self.radio_badge, "warning", phase == "setup")
        if self.radio_ready:
            self.radio_badge.setText("●  Radio active")
        elif self.radio:
            self.radio_badge.setText("◌  Radio starting")
        elif phase == "setup":
            self.radio_badge.setText("Setup required")
        else:
            self.radio_badge.setText("○  Radio idle")

        idle = phase == "idle"
        self.find_button.setEnabled(idle or phase == "results")
        self.find_button.setText("Search again" if phase == "results" else "Find devices")
        self.receive_button.setEnabled(idle)
        self.edit_name_button.setEnabled(phase in ("idle", "setup"))
        self.edit_folder_button.setEnabled(phase in ("idle", "setup"))
        self.doctor_button.setEnabled(idle)
        self.stop_button.setEnabled(self.radio is not None and phase != "stopping")
        self.receive_state.setText(f"Visible as {self.device_name}" if phase == "receiving" else "Receiving is off")
        self.update_queue_actions()
        self.update_recipient_actions()
        self.progress.setVisible(phase in ("starting", "searching", "preparing", "sending", "stopping", "diagnostics"))
        self.progress_caption.hide()
        self.progress.setRange(0, 0)

    def refresh_setup_state(self):
        missing = missing_prerequisites()
        if missing:
            self.set_phase("setup", SETUP_INCOMPLETE, warning=True)
            if missing != self.missing_setup:
                self.say(SETUP_INCOMPLETE + ".\n" + "".join(f"  {path}\n" for path in missing)
                         + f"Setup instructions: {SETUP_INSTRUCTIONS}\n")
        elif self.phase == "setup":
            self.set_phase("idle", "Ready — AirDrop is off")
        else:
            self.update_queue_actions()
            self.update_recipient_actions()
        self.missing_setup = missing
        return not missing

    def recheck_missing_setup(self):
        if self.missing_setup and not self.radio and not self.transfer:
            self.refresh_setup_state()

    def say(self, text):
        cursor = self.log.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def show_diagnostics(self, visible):
        self.activity_stack.setCurrentIndex(int(visible))
        self.activity_title.setText("Diagnostics" if visible else "Transfer history")
        self.history_tab_button.setVisible(visible)
        self.logs_tab_button.setVisible(not visible)

    def doctor(self):
        if self.phase != "idle" or not self.refresh_setup_state():
            return
        self.show_page(2)
        self.show_diagnostics(True)
        self.say("\nChecking wireless hardware…\n")
        self.start_transfer(["doctor"])

    def copy_log(self):
        QApplication.clipboard().setText(self.log.toPlainText())
        if self.phase in ("idle", "setup"):
            self.status.setText("Diagnostic log copied." if self.phase == "idle" else SETUP_INCOMPLETE)

    def open_setup(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SETUP_INSTRUCTIONS)))

    def update_settings_labels(self):
        self.device_name_label.setText(self.device_name)
        self.download_label.setText(str(self.downloads))
        self.download_label.setToolTip(f"<qt>{escape(str(self.downloads))}</qt>")

    def change_device_name(self):
        name, ok = QInputDialog.getText(self, "Device name", "Name shown to other AirDrop devices:", text=self.device_name)
        if ok and one_line(name) and self.phase in ("idle", "setup"):
            self.device_name = one_line(name)[:64]
            self.settings.setValue("deviceName", self.device_name)
            self.update_settings_labels()

    def change_download_directory(self):
        folder = QFileDialog.getExistingDirectory(self, "Save received files to", str(self.downloads))
        if folder and self.phase in ("idle", "setup"):
            self.downloads = Path(folder)
            self.settings.setValue("receiveFolder", folder)
            self.update_settings_labels()

    def open_download_directory(self):
        if self.prepare_download_directory():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.downloads)))

    def prepare_download_directory(self):
        try:
            self.downloads.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            QMessageBox.warning(self, "Receive folder unavailable", str(error))
            return False
        return True

    def read_history(self):
        try:
            records = json.loads(self.settings.value("history", "[]", str))
        except ValueError:
            return []
        if not isinstance(records, list):
            return []
        return [entry for entry in records if isinstance(entry, dict)
                and all(isinstance(entry.get(key), str) for key in ("title", "detail", "when"))][:50]

    def record_activity(self, title, detail):
        self.history.insert(0, {
            "title": title,
            "detail": one_line(detail),
            "when": datetime.now().astimezone().strftime("%b %d · %H:%M"),
        })
        del self.history[50:]
        self.save_history()

    def save_history(self):
        self.settings.setValue("history", json.dumps(self.history, ensure_ascii=False))
        self.update_history()

    def update_history(self):
        self.history_list.clear()
        for event in self.history:
            item = QListWidgetItem(f"{event['title']}  ·  {event['detail']}\n{event['when']}")
            self.history_list.addItem(item)
        self.history_list.setVisible(bool(self.history))
        self.history_empty.setVisible(not self.history)
        self.clear_history_button.setEnabled(bool(self.history))

    def clear_history(self):
        answer = QMessageBox.question(self, "Clear transfer history?", "Remove the transfer entries from this PC?",
                                      QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer == QMessageBox.Yes:
            self.history.clear()
            self.save_history()

    def queue_editable(self):
        return self.phase in ("idle", "searching", "results")

    def update_queue_actions(self):
        editable = self.queue_editable()
        for button in (self.drop_zone, self.send_button, self.add_folder_button):
            button.setEnabled(editable)
        self.remove_button.setEnabled(editable and bool(self.queue_list.selectedItems()))
        self.clear_queue_button.setEnabled(editable and bool(self.selected_files))

    def update_queue(self):
        self.queue_list.clear()
        files = 0
        folders = 0
        size = 0
        for path in self.selected_files:
            try:
                if path.is_dir():
                    kind = "Folder"
                    folders += 1
                else:
                    files += 1
                    file_size = path.stat().st_size
                    size += file_size
                    kind = readable_size(file_size)
            except OSError:
                kind = "Unavailable"
            item = QListWidgetItem(f"{one_line(path.name) or str(path)}   ·   {kind}")
            item.setData(Qt.UserRole, str(path))
            item.setToolTip(f"<qt>{escape(str(path))}</qt>")
            self.queue_list.addItem(item)

        details = []
        if files:
            details.append(f"{files} {'file' if files == 1 else 'files'} · {readable_size(size)}")
        if folders:
            details.append(f"{folders} {'folder' if folders == 1 else 'folders'}")
        self.queue_summary.setText("  /  ".join(details) or "Nothing queued")
        self.queue_stack.setCurrentIndex(int(bool(self.selected_files)))
        self.update_queue_actions()

    def add_files(self, files):
        if not self.queue_editable():
            return
        valid = []
        skipped = 0
        for value in files:
            try:
                path = Path(value).resolve(strict=True)
                if path.is_file() or path.is_dir():
                    valid.append(path)
                    continue
            except (OSError, RuntimeError):
                pass
            skipped += 1
        self.selected_files = list(dict.fromkeys([*self.selected_files, *valid]))
        self.update_queue()
        if skipped:
            self.status.setText(f"Skipped {skipped} unavailable or unsupported {'item' if skipped == 1 else 'items'}.")

    def pick_files(self):
        if self.queue_editable():
            files, _ = QFileDialog.getOpenFileNames(self, "Choose files to send")
            self.add_files(files)

    def pick_folder(self):
        if self.queue_editable():
            folder = QFileDialog.getExistingDirectory(self, "Choose a folder to send")
            if folder:
                self.add_files([folder])

    def remove_files(self):
        selected = {item.data(Qt.UserRole) for item in self.queue_list.selectedItems()}
        self.selected_files = [file for file in self.selected_files if str(file) not in selected]
        self.update_queue()

    def clear_queue(self):
        self.selected_files.clear()
        self.update_queue()

    def dragEnterEvent(self, event):
        if self.queue_editable() and self.pages.currentIndex() == 0 and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            view.set_property(self.drop_zone, "dragging", True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        view.set_property(self.drop_zone, "dragging", False)

    def dropEvent(self, event):
        view.set_property(self.drop_zone, "dragging", False)
        if self.queue_editable() and self.pages.currentIndex() == 0:
            self.add_files([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
            event.acceptProposedAction()

    def start_radio(self, action):
        if self.radio or self.transfer or not self.refresh_setup_state():
            return
        box = QMessageBox(self)
        box.setWindowTitle("Start AirDrop")
        box.setIcon(QMessageBox.Information)
        box.setText("Start an AirDrop session?")
        box.setInformativeText("Some adapters need exclusive access. If Wi-Fi pauses, it reconnects when you stop AirDrop, close the app, or finish sending.")
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Ok or self.radio or self.transfer or self.closing:
            return
        self.pending = action
        self.finish_notice = None
        self.radio_buffer = ""
        process = QProcess(self)
        self.radio = process
        process.setProcessChannelMode(QProcess.MergedChannels)
        process.readyReadStandardOutput.connect(self.radio_output)
        process.finished.connect(self.radio_finished)
        process.errorOccurred.connect(lambda error: self.process_error(process, "radio", error))
        self.set_phase("starting", "Starting AirDrop…")
        process.start(OWLY, ["radio", "up"])

    def radio_output(self):
        if not self.radio:
            return
        text = bytes(self.radio.readAllStandardOutput()).decode("utf-8", "replace")
        self.say(text)
        self.radio_buffer = (self.radio_buffer + text)[-20000:]
        if self.pending and RADIO_READY.search(self.radio_buffer):
            self.radio_ready = True
            action, self.pending = self.pending, None
            action()

    def process_error(self, process, kind, error):
        if error != QProcess.FailedToStart:
            return
        self.say(f"Could not start {kind}: {process.errorString()}\n")
        if kind == "radio":
            self.radio_finished(-1, QProcess.CrashExit)
        elif kind == "search":
            self.scan_finished(-1, QProcess.CrashExit)
        else:
            self.transfer_finished(process, kind, -1)

    def receive(self):
        if self.phase != "idle" or not self.refresh_setup_state() or not self.prepare_download_directory():
            return
        self.start_radio(lambda: self.start_transfer(
            ["receive", "--json", "--dir", str(self.downloads), f"--name={self.device_name}"], receiving=True
        ))

    def send(self, files=None):
        """Handle the Dolphin and desktop file-argument entry points."""
        if not self.queue_editable() or not self.refresh_setup_state():
            return
        self.show_page(0)
        if files is None:
            self.pick_files()
        else:
            self.add_files(files)
        if self.selected_files:
            self.find_nearby()

    def find_nearby(self):
        if self.phase == "results" and self.radio and not self.transfer:
            self.start_scan()
        elif self.phase == "idle":
            self.start_radio(self.start_scan)

    def update_device_list(self, title, detail):
        self.empty_title.setText(title)
        self.empty_detail.setText(detail)
        self.device_stack.setCurrentIndex(int(self.devices.count() > 0))
        self.update_recipient_actions()

    def update_recipient_actions(self, *_):
        self.manual_button.setEnabled(self.phase in ("idle", "searching", "results"))
        self.send_to_button.setEnabled(
            self.phase in ("searching", "results") and self.devices.currentItem() is not None
        )

    def start_scan(self):
        self.release_timer.stop()
        self.scan_buffer = b""
        self.recipient_keys.clear()
        self.devices.clear()
        self.device_summary.setText("Looking for AirDrop receivers nearby.")
        self.update_device_list("Searching…", "Keep the receiver awake with Wi-Fi and Bluetooth on.")
        self.set_phase("searching", "Searching for nearby AirDrop devices…")
        process = QProcess(self)
        self.transfer = process
        process.readyReadStandardOutput.connect(self.scan_output)
        process.readyReadStandardError.connect(self.scan_errors)
        process.finished.connect(self.scan_finished)
        process.errorOccurred.connect(lambda error: self.process_error(process, "search", error))
        process.start(TRANSFER_OWLY, ["browse", "--json", f"--name={self.device_name}", "--seconds", str(SCAN_SECONDS)])

    def scan_output(self):
        self.scan_buffer += bytes(self.transfer.readAllStandardOutput())
        lines = self.scan_buffer.split(b"\n")
        self.scan_buffer = lines.pop()
        if self.stopping or self.after_scan:
            return
        for line in lines:
            try:
                result = json.loads(line)
            except ValueError:
                self.say("AirDrop returned an unreadable device entry.\n")
                continue
            if not isinstance(result, dict):
                continue
            name, instance, mac = (result.get(key) for key in ("name", "instance", "mac"))
            if not isinstance(name, str) or not isinstance(instance, str) or not instance or "\x00" in instance:
                continue
            target = f"--mac={mac}" if isinstance(mac, str) and mac else f"--to={instance}"
            if target in self.recipient_keys:
                continue
            self.recipient_keys.add(target)
            item = QListWidgetItem(one_line(name) or "Unnamed AirDrop device")
            item.setData(Qt.UserRole, target)
            item.setToolTip(f"<qt>Device ID {escape(instance)}</qt>")
            self.devices.addItem(item)
        count = self.devices.count()
        if count:
            self.device_summary.setText(f"{count} {'device' if count == 1 else 'devices'} found. Search in progress.")
            self.device_stack.setCurrentIndex(1)

    def scan_errors(self):
        self.say(bytes(self.transfer.readAllStandardError()).decode("utf-8", "replace"))

    def scan_finished(self, code, exit_status):
        self.scan_output()
        self.scan_errors()
        self.transfer.deleteLater()
        self.transfer = None
        outgoing, self.after_scan = self.after_scan, None
        if self.stopping:
            self.continue_stop()
        elif outgoing and self.radio_ready:
            self.start_send(*outgoing)
        elif self.radio_ready:
            self.show_scan_results(code == 0 and exit_status == QProcess.NormalExit)

    def show_scan_results(self, successful):
        self.release_timer.start()
        if not successful:
            self.device_summary.setText("Search ended early. See Activity for diagnostics.")
            self.update_device_list("Search interrupted", "Try again or enter the device name manually.")
            self.set_phase("results", "Device search ended early. Wi-Fi resumes after 90 seconds idle.", warning=True)
        elif self.devices.count():
            count = self.devices.count()
            self.device_summary.setText(f"{count} {'device' if count == 1 else 'devices'} found.")
            self.set_phase("results", "Select a nearby device. Wi-Fi resumes after 90 seconds idle.")
        else:
            self.device_summary.setText("Search complete.")
            self.update_device_list("No devices found", "Unlock the receiver and check Everyone for 10 Minutes.")
            self.set_phase("results", "No AirDrop devices found. Wi-Fi resumes after 90 seconds idle.")

    def end_idle_search(self):
        if self.phase == "results":
            self.finish_notice = ("Search session expired. Start a new search to reconnect.", False)
            self.stop()

    def send_to_selected(self):
        item = self.devices.currentItem()
        if item and self.phase in ("searching", "results"):
            self.send_to(item.data(Qt.UserRole), item.text())

    def send_by_name(self):
        name, ok = QInputDialog.getText(self, "Send by device name", "Enter the receiving device’s AirDrop name:")
        if ok and name.strip() and self.phase in ("idle", "searching", "results"):
            self.send_to(f"--to={name.strip()}", one_line(name))

    def send_to(self, target, recipient):
        began_idle = self.phase == "idle"
        if not self.selected_files:
            self.pick_files()
        if not self.selected_files or self.phase not in ("idle", "searching", "results"):
            return
        if self.phase == "idle" and not began_idle:
            return
        if not self.validate_queue():
            return
        if self.phase == "searching":
            self.after_scan = (target, recipient)
            self.set_phase("preparing", "Preparing your transfer…")
            self.interrupt(self.transfer, graceful=False)
        elif self.phase == "results":
            self.start_send(target, recipient)
        elif target.startswith("--to="):
            self.start_radio(lambda: self.start_send(target, recipient))

    def validate_queue(self):
        if any(not (path.is_file() or path.is_dir()) for path in self.selected_files):
            self.status.setText("A queued item is unavailable. Remove it and try again.")
            self.update_queue()
            return False
        if len({path.name for path in self.selected_files}) != len(self.selected_files):
            self.status.setText("Two queued items share a name. Send them in separate batches.")
            return False
        return True

    def start_send(self, target, recipient):
        self.release_timer.stop()
        paths = list(self.selected_files)
        self.outgoing = (recipient, paths)
        self.start_transfer(["send", f"--name={self.device_name}", target, "--seconds", "60", "--", *map(str, paths)])

    def start_transfer(self, arguments, receiving=False):
        mode = "receive" if receiving else arguments[0]
        self.receive_buffer = ""
        self.receive_events = ""
        self.incoming.clear()
        self.send_progress_buffer = ""
        process = QProcess(self)
        self.transfer = process
        self.stderr_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.stdout_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        process.readyReadStandardOutput.connect(lambda: self.transfer_output(process, mode))
        process.readyReadStandardError.connect(lambda: self.transfer_output(process, mode))
        process.finished.connect(lambda code, status: self.transfer_finished(
            process, mode, code if status == QProcess.NormalExit else -1
        ))
        process.errorOccurred.connect(lambda error: self.process_error(process, mode, error))
        if mode == "receive":
            self.set_phase("receiving", "Waiting for an incoming AirDrop request…")
        elif mode == "send":
            self.set_phase("sending", f"Waiting for {self.outgoing[0]} to accept…")
        else:
            self.set_phase("diagnostics", "Checking wireless hardware…")
        process.start(OWLY if mode == "doctor" else TRANSFER_OWLY, arguments)

    def transfer_output(self, process, mode, final=False):
        stdout = self.stdout_decoder.decode(bytes(process.readAllStandardOutput()), final)
        stderr = self.stderr_decoder.decode(bytes(process.readAllStandardError()), final)
        self.say(stderr if mode == "receive" else stderr + stdout)
        if mode == "receive":
            self.receive_events += stdout
            lines = self.receive_events.split("\n")
            self.receive_events = lines.pop()
            for line in lines:
                self.handle_receive_event(line)
            if not self.stopping:
                self.receive_buffer = (self.receive_buffer + stderr)[-20000:]
                offer = prompt_offer(self.receive_buffer)
                if offer and not self.prompt:
                    message, self.receive_buffer = offer
                    self.approve_receive(message)
        elif mode == "send" and not self.stopping:
            self.update_send_progress(stderr)

    def handle_receive_event(self, line):
        try:
            event = json.loads(line)
        except ValueError:
            self.say(line + "\n")
            return
        self.apply_receive_event(event)

    def apply_receive_event(self, event):
        if not isinstance(event, dict) or type(event.get("id")) not in (int, str):
            return
        transfer_id = event["id"]
        kind = event.get("event")
        if kind == "progress":
            if self.stopping:
                return
            received, total = event.get("bytes"), event.get("total")
            if type(received) is not int or received < 0:
                return
            if type(total) is not int or total <= 0 or total < received:
                total = None
            self.incoming[transfer_id] = (received, total)
            self.show_receive_progress()
        elif kind == "received":
            progress = self.incoming.pop(transfer_id, None)
            paths = event.get("paths")
            names = []
            if isinstance(paths, list):
                for value in paths:
                    if name := self.record_received_path(value):
                        names.append(one_line(name))
            if not self.stopping:
                self.show_receive_progress()
                if names and not self.incoming:
                    items = names[0] if len(names) == 1 else f"{len(names)} items"
                    size = f" ({readable_size(progress[0])})" if progress is not None else ""
                    self.status.setText(f"Received {items}{size}. Ready for another transfer.")
        elif kind == "failed":
            self.incoming.pop(transfer_id, None)
            if not self.stopping:
                self.show_receive_progress()
                if not self.incoming:
                    self.status.setText("Incoming transfer failed. See Activity for diagnostics.")
        elif kind == "urls":
            self.say(line + "\n")

    def show_receive_progress(self):
        if not self.incoming:
            self.progress.hide()
            self.progress_caption.hide()
            return
        received = sum(count for count, _ in self.incoming.values())
        totals = [total for _, total in self.incoming.values() if total is not None]
        count = len(self.incoming)
        status = f"Receiving {count} transfers…" if count > 1 else "Receiving files…"
        if len(totals) == count:
            total = sum(totals)
            percent = received * 100 // total
            self.progress.setRange(0, 100)
            self.progress.setValue(percent)
            self.progress_caption.setText(f"{readable_size(received)} / {readable_size(total)}  ·  {percent}%")
            if percent == 100:
                status = "Saving incoming files…"
        else:
            self.progress.setRange(0, 0)
            self.progress_caption.setText(f"{readable_size(received)} received")
        self.status.setText(status)
        self.progress.show()
        self.progress_caption.show()

    def record_received_path(self, value):
        if not isinstance(value, str) or "\x00" in value or not Path(value).is_absolute():
            return
        try:
            path = Path(value).resolve(strict=True)
            directory = self.downloads.resolve()
            if not path.is_relative_to(directory) or path == directory:
                return
        except (OSError, RuntimeError):
            return
        self.say(f"{path}\n")
        self.record_activity("Received", path.name)
        return path.name

    def update_send_progress(self, text):
        self.send_progress_buffer = (self.send_progress_buffer + text)[-3000:]
        matches = list(PROGRESS.finditer(self.send_progress_buffer))
        if matches:
            sent, total = map(int, matches[-1].groups())
            self.show_send_progress(sent, total)
        elif re.search(r"(?:^|\n)accepted\n", self.send_progress_buffer):
            self.status.setText(f"Accepted by {self.outgoing[0]}. Preparing files…")

    def show_send_progress(self, sent, total):
        if total:
            percent = min(100, sent * 100 // total)
            self.progress.setRange(0, 100)
            self.progress.setValue(percent)
            self.progress_caption.setText(f"{readable_size(sent)} / {readable_size(total)}  ·  {percent}%")
        else:
            self.progress_caption.setText(f"{readable_size(sent)} sent")
        self.progress_caption.show()
        self.status.setText(f"Sending to {self.outgoing[0]}…")

    def approve_receive(self, message):
        prompt = QMessageBox(self)
        self.prompt = prompt
        prompt.setWindowTitle("Incoming AirDrop")
        prompt.setIcon(QMessageBox.Question)
        prompt.setTextFormat(Qt.PlainText)
        prompt.setText(message)
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.button(QMessageBox.Yes).setText("Accept")
        prompt.button(QMessageBox.No).setText("Decline")
        prompt.setDefaultButton(QMessageBox.No)
        prompt.setEscapeButton(QMessageBox.No)
        self.prompt_deadline = time.monotonic() + APPROVAL_SECONDS
        prompt.finished.connect(self.answer_receive)
        self.update_prompt_countdown()
        self.prompt_timer.start()
        prompt.open()

    def update_prompt_countdown(self):
        if not self.prompt:
            return
        remaining = self.prompt_deadline - time.monotonic()
        if remaining <= 0:
            self.prompt.done(QMessageBox.No)
        else:
            self.prompt.setInformativeText(f"This request expires in {int(remaining + .999)} seconds.")

    def answer_receive(self, answer):
        self.prompt_timer.stop()
        prompt, self.prompt = self.prompt, None
        prompt.deleteLater()
        if self.transfer and self.transfer.state() == QProcess.Running:
            allowed = answer == QMessageBox.Yes and not self.stopping and time.monotonic() < self.prompt_deadline
            self.transfer.write(b"y\n" if allowed else b"n\n")
            if allowed and not self.incoming:
                self.status.setText("Accepted. Waiting for the sender to start uploading…")

    def transfer_finished(self, process, mode, code):
        self.transfer_output(process, mode, final=True)
        if self.prompt:
            self.prompt.done(QMessageBox.No)
        process.deleteLater()
        self.transfer = None
        self.say(f"\n{mode.capitalize()} ended (exit {code}).\n")
        if mode == "doctor" and not self.stopping:
            message = "Hardware check finished." if code == 0 else "Hardware check failed. See Diagnostics."
            self.set_phase("idle", message, warning=code != 0)
            return

        if mode == "send":
            self.record_send_result(code)
        elif mode == "receive" and not self.stopping:
            self.finish_notice = ("Receiving ended. See Activity for diagnostics.", code != 0)

        if self.stopping:
            self.continue_stop()
        else:
            self.stop()

    def record_send_result(self, code):
        recipient, paths = self.outgoing
        self.outgoing = None
        if self.stopping:
            return
        if code == 0:
            title, notice = "Sent", f"Delivered to {recipient}."
            self.clear_queue()
        elif code == 1:
            title, notice = "Declined", f"{recipient} declined the transfer. Your queue is ready to retry."
        else:
            title, notice = "Send failed", "Transfer failed. Your queue is ready to retry. See Activity for diagnostics."
        file_label = one_line(paths[0].name) if len(paths) == 1 else f"{len(paths)} items"
        self.record_activity(title, f"{file_label} → {recipient}")
        self.finish_notice = (notice, code != 0)

    def stop(self):
        if self.stopping:
            return
        if self.phase in ("preparing", "sending") and self.finish_notice is None:
            self.finish_notice = ("Transfer stopped. Your queue is ready to retry.", False)
        self.pending = None
        self.after_scan = None
        self.release_timer.stop()
        self.stopping = True
        message = ("Stopping AirDrop and reconnecting Wi-Fi…" if isinstance(self.radio, QProcess)
                   else "Stopping AirDrop…")
        self.set_phase("stopping", message)
        if self.prompt:
            self.prompt.done(QMessageBox.No)
        self.continue_stop()

    def continue_stop(self):
        if self.transfer:
            self.interrupt(self.transfer)
        elif self.radio:
            if self.radio.state() == QProcess.Starting:
                self.radio.started.connect(self.radio.terminate)
            else:
                self.radio.terminate()
        else:
            self.finish_stop()

    def interrupt(self, process, graceful=True):
        if process.state() == QProcess.Starting:
            process.started.connect(lambda: self.interrupt(process, graceful))
            return
        if process.state() != QProcess.Running:
            return
        if graceful:
            try:
                os.kill(process.processId(), signal.SIGINT)
            except ProcessLookupError:
                pass
        else:
            process.terminate()
        QTimer.singleShot(2500, lambda: process.terminate() if self.transfer is process else None)
        QTimer.singleShot(5000, lambda: process.kill() if self.transfer is process else None)

    def radio_finished(self, code, exit_status):
        self.pending = None
        self.radio_output()
        self.radio.deleteLater()
        self.radio = None
        self.radio_ready = False
        if code or exit_status != QProcess.NormalExit or not self.stopping:
            message = "AirDrop radio ended unexpectedly. See Activity for diagnostics."
            self.finish_notice = (message, True)
            self.say(message + "\n")
        if self.stopping:
            self.continue_stop()
        else:
            self.stop()

    def finish_stop(self):
        self.stopping = False
        self.devices.clear()
        self.device_summary.setText("Search when the receiving device is ready.")
        self.update_device_list("No active search", "Set the receiving device to Everyone for 10 Minutes.")
        message, warning = self.finish_notice or ("Ready — AirDrop is off", False)
        self.finish_notice = None
        self.set_phase("idle", message, warning)
        self.refresh_setup_state()
        if self.closing:
            self.close()

    def closeEvent(self, event):
        if self.radio or self.transfer:
            self.closing = True
            event.ignore()
            self.stop()
        else:
            event.accept()


class WindowsAirDropWindow(AirDropWindow):
    session_factory = WindowsSession

    def __init__(self, files=(), settings=None):
        self.request_id = None
        self.send_id = None
        self.peers = {}
        super().__init__(files, settings)
        self.manual_button.hide()
        self.scan_timer = QTimer(self, interval=SCAN_SECONDS * 1000, singleShot=True)
        self.scan_timer.timeout.connect(self.windows_scan_finished)

    def refresh_setup_state(self):
        executable = engine_path()
        if executable is None or not executable.is_file():
            message = "Install the NekoDrop 3.2.0 radio backend to use AirDrop."
            if not self.missing_setup:
                self.say(message + "\n")
            self.missing_setup = [message]
            self.set_phase("setup", message, warning=True)
            return False
        if self.missing_setup:
            self.missing_setup.clear()
            self.set_phase("idle", "Ready — AirDrop is off")
        return True

    def open_setup(self):
        instructions = APP_DIRECTORY / "windows-setup.md"
        if not instructions.is_file():
            instructions = PROJECT_DIRECTORY / "windows/README.md"
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(instructions)))

    def doctor(self):
        self.show_page(2)
        self.show_diagnostics(True)
        executable = engine_path()
        cli = executable.with_name("nekodrop-cli.exe") if executable else None
        if self.phase != "idle" or self.transfer or not cli or not cli.is_file():
            return
        self.set_phase("diagnostics", "Checking the Windows radio service…")
        process = QProcess(self)
        self.transfer = process
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(
            lambda: self.say(bytes(process.readAllStandardOutput()).decode("utf-8", "replace"))
        )
        process.finished.connect(lambda code, _: self.diagnostics_finished(code))
        process.errorOccurred.connect(lambda error: self.diagnostics_finished(-1)
                                      if error == QProcess.ProcessError.FailedToStart else None)
        process.start(str(cli), ["status"])

    def diagnostics_finished(self, code):
        self.transfer.deleteLater()
        self.transfer = None
        if self.closing:
            self.close()
            return
        message = "Radio service checked." if code == 0 else "Could not query the radio service. See diagnostics."
        self.set_phase("idle", message, warning=code != 0)

    def start_radio(self, action):
        if self.radio or self.transfer or not self.refresh_setup_state() or not self.prepare_download_directory():
            return
        box = QMessageBox(self)
        box.setWindowTitle("Start AirDrop")
        box.setText("Start the Windows AirDrop radio?")
        box.setInformativeText("NekoDrop manages the adapter. On-demand mode can pause Wi-Fi during a transfer.")
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Ok or self.radio or self.transfer or self.closing:
            return
        if not (service_id := self.settings.value("windowsAirDropId", "", str)):
            service_id = uuid4().hex[:12]
            self.settings.setValue("windowsAirDropId", service_id)
        self.pending = action
        self.finish_notice = None
        self.incoming.clear()
        session = self.session_factory(self, engine_path(), self.device_name, self.downloads, service_id)
        self.radio = session
        session.event.connect(self.windows_event)
        session.log.connect(self.say)
        session.finished.connect(self.windows_finished)
        self.set_phase("starting", "Starting the Windows AirDrop radio…")
        session.start()

    def receive(self):
        if self.phase == "idle":
            self.start_radio(lambda: self.set_phase("receiving", "Waiting for an incoming AirDrop request…"))

    def start_scan(self):
        self.release_timer.stop()
        self.peers.clear()
        self.devices.clear()
        self.device_summary.setText("Looking for AirDrop receivers nearby.")
        self.update_device_list("Searching…", "Keep the receiver awake with Wi-Fi and Bluetooth on.")
        self.set_phase("searching", "Searching for nearby AirDrop devices…")
        self.radio.command("look", on=True)
        self.scan_timer.start()

    def windows_scan_finished(self):
        if self.phase != "searching":
            return
        count = self.devices.count()
        self.device_summary.setText(f"{count} devices found." if count else "Search complete.")
        if not count:
            self.update_device_list("No devices found", "Unlock the receiver and check Everyone for 10 Minutes.")
        self.set_phase("results", "Select a nearby device." if count else "No AirDrop devices found.")
        self.release_timer.start()

    def end_idle_search(self):
        if self.phase == "results":
            self.finish_notice = ("Search session expired. You can search again.", False)
            self.stop()

    def send_to(self, target, recipient):
        if not self.selected_files:
            self.pick_files()
        if (self.phase not in ("searching", "results") or target not in self.peers
                or not self.selected_files or not self.validate_queue()):
            return
        self.scan_timer.stop()
        self.release_timer.stop()
        self.outgoing = (recipient, list(self.selected_files))
        self.send_id = uuid4().hex
        self.set_phase("sending", f"Waiting for {recipient} to accept…")
        self.radio.command("send", id=self.send_id, peer=target, files=list(map(str, self.selected_files)))

    def windows_event(self, event):
        if self.stopping:
            return
        kind = event.get("event")
        transfer_id = event.get("id")
        if kind == "link":
            self.radio_ready = event.get("up") is True
            if self.radio_ready and self.pending:
                action, self.pending = self.pending, None
                action()
            elif not self.radio_ready and self.phase != "starting":
                self.finish_notice = ("The Windows AirDrop link was interrupted.", True)
                self.stop()
        elif kind == "peer" and isinstance(transfer_id, str) and self.phase in ("searching", "results"):
            if transfer_id not in self.peers:
                self.peers[transfer_id] = QListWidgetItem()
                self.peers[transfer_id].setData(Qt.UserRole, transfer_id)
                self.devices.addItem(self.peers[transfer_id])
            self.peers[transfer_id].setText(one_line(str(event.get("name") or "AirDrop device")))
            self.device_stack.setCurrentIndex(1)
        elif kind == "peer_gone" and isinstance(transfer_id, str) and transfer_id in self.peers:
            self.devices.takeItem(self.devices.row(self.peers.pop(transfer_id)))
            if not self.peers:
                self.update_device_list("No devices found", "Keep the receiving device awake.")
        elif kind == "asked" and isinstance(transfer_id, str):
            self.windows_offer(transfer_id, event)
        elif kind == "incoming" and self.phase == "receiving":
            self.apply_receive_event({"id": transfer_id, "event": "progress",
                                      "bytes": event.get("done"), "total": event.get("total")})
        elif kind == "stored" and self.phase == "receiving":
            names = event.get("names")
            paths = [str(self.downloads / name) for name in names if isinstance(name, str)] if isinstance(names, list) else []
            self.apply_receive_event({"id": transfer_id, "event": "received", "paths": paths})
        elif kind == "lost" and isinstance(transfer_id, str) and transfer_id in self.incoming:
            self.apply_receive_event({"id": transfer_id, "event": "failed"})
        elif kind == "receiving" and self.phase == "receiving" and event.get("on") is False:
            self.say(f"Receiver unavailable. {event.get('reason', '')}\n")
            self.status.setText("The Windows receiver could not bind. See Activity for diagnostics.")
        elif kind == "send" and self.send_id and transfer_id == self.send_id:
            self.windows_send_event(event)
        elif kind in ("fatal", "error"):
            self.say(f"{event.get('reason', kind)}. {event.get('detail', '')}\n")

    def windows_offer(self, transfer_id, event):
        files = event.get("files")
        if self.phase != "receiving" or self.prompt or not isinstance(files, list) or not files:
            self.radio.command("answer", id=transfer_id, accept=False)
            return
        names = [str(item.get("name", "File"))[:240] for item in files[:12] if isinstance(item, dict)]
        sender = one_line(str(event.get("sender") or "An AirDrop device"))[:100]
        self.request_id = transfer_id
        self.approve_receive(f"{sender} wants to send {len(files)} item(s).\n\n" + "\n".join(names))

    def answer_receive(self, answer):
        self.prompt_timer.stop()
        prompt, self.prompt = self.prompt, None
        prompt.deleteLater()
        accepted = answer == QMessageBox.Yes and not self.stopping and time.monotonic() < self.prompt_deadline
        if self.radio and self.request_id:
            self.radio.command("answer", id=self.request_id, accept=accepted)
            if accepted and not self.incoming:
                self.status.setText("Accepted. Waiting for the sender to start uploading…")
        self.request_id = None

    def windows_send_event(self, event):
        state = event.get("state")
        if state == "sending":
            done, total = event.get("done"), event.get("total")
            if type(done) is int and done >= 0:
                self.show_send_progress(done, total if type(total) is int and total > 0 else None)
        elif state in ("done", "sent", "failed", "declined", "cancelled"):
            if event.get("detail") or event.get("reason"):
                self.say(f"{event.get('reason', '')}. {event.get('detail', '')}\n")
            self.record_send_result(0 if state in ("done", "sent") else 1 if state == "declined" else 2)
            self.stop()

    def continue_stop(self):
        self.scan_timer.stop()
        if self.radio:
            if self.send_id and self.outgoing:
                self.radio.command("cancel", id=self.send_id)
            self.radio.stop()
        elif self.transfer:
            self.transfer.kill()
        else:
            self.finish_stop()

    def windows_finished(self, message):
        session, self.radio = self.radio, None
        session.deleteLater()
        self.pending = self.request_id = self.send_id = self.outgoing = None
        self.radio_ready = False
        self.scan_timer.stop()
        self.release_timer.stop()
        self.peers.clear()
        if self.prompt:
            self.prompt.done(QMessageBox.No)
        if message:
            self.say(message + "\n")
            self.finish_notice = (message, True)
        self.finish_stop()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("AirDrop")
    app.setDesktopFileName("airdrop")
    window_class = WindowsAirDropWindow if sys.platform == "win32" else AirDropWindow
    arguments = sys.argv[1:]
    window = window_class([] if arguments == ["--smoke-test"] else arguments)
    if arguments == ["--smoke-test"]:
        window.show()
        app.processEvents()
        return 0 if not window.hero.art.isNull() and window.pages.count() == 3 else 1
    signal.signal(signal.SIGTERM, lambda *_: window.close())
    signal.signal(signal.SIGINT, lambda *_: window.close())
    signal_tick = QTimer(window)
    signal_tick.timeout.connect(lambda: None)
    signal_tick.start(300)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

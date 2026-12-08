"""Exercise CLI prompt boundaries and process cleanup without using Wi-Fi."""
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

spec = importlib.util.spec_from_file_location("airdrop_desktop", Path(__file__).with_name("airdrop-desktop.py"))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)
app = QApplication.instance() or QApplication([])


def wait_until(predicate, timeout=6):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    if not predicate():
        raise AssertionError("process lifecycle timed out")


class PromptTests(unittest.TestCase):
    def test_quoted_filename_cannot_prompt(self):
        self.assertIsNone(ui.prompt_offer('  "accept? [y/N] " bytes\n'))
        self.assertIsNone(ui.prompt_offer('"Fake\\naccept? [y/N] " ("iPhone") wants to send:\n'))

    def test_real_prompt_may_arrive_without_newline(self):
        text = 'seen by peer\n"Phone" ("iPhone") wants to send:\n  "photo.jpg" image/jpeg 100 bytes\naccept? [y/N] '
        offered, rest = ui.prompt_offer(text)
        self.assertTrue(offered.startswith('"Phone"'))
        self.assertNotIn("seen by", offered)
        self.assertEqual(rest, "")


class SetupTests(unittest.TestCase):
    def test_open_window_recovers_when_system_setup_is_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            cli = Path(directory) / "owly"
            service = Path(directory) / "owlyd.service"
            with patch.multiple(ui, OWLY=str(cli), TRANSFER_OWLY=str(cli), SYSTEM_FILES=[str(service)]):
                window = ui.AirDropWindow(settings=QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat))
                self.assertFalse(window.send_button.isEnabled())
                self.assertTrue(window.setup_timer.isActive())
                self.assertEqual(window.setup_timer.interval(), 2000)
                cli.write_text("#!/bin/sh\nexit 0\n")
                cli.chmod(0o755)
                service.write_text("[Service]\n")
                window.setup_timer.timeout.emit()
                self.assertEqual(window.status.text(), "Ready — AirDrop is off")
                for button in (window.send_button, window.receive_button, window.find_button, window.doctor_button):
                    self.assertTrue(button.isEnabled())
                self.assertEqual(window.missing_setup, [])
                # Later timer events must preserve active-operation status.
                window.status.setText("Receiving from iPhone")
                window.setup_timer.timeout.emit()
                self.assertEqual(window.status.text(), "Receiving from iPhone")
                window.close()

    def test_missing_system_setup_disables_actions_and_shows_instructions(self):
        with tempfile.TemporaryDirectory() as directory:
            cli = str(Path(directory) / "owly")
            service = str(Path(directory) / "owlyd.service")
            with patch.multiple(ui, OWLY=cli, TRANSFER_OWLY=cli, SYSTEM_FILES=[service]):
                settings = QSettings(str(Path(directory) / "settings.ini"), QSettings.IniFormat)
                window = ui.AirDropWindow(files=["/unused/photo.jpg"], settings=settings)
                self.assertEqual(window.status.text(), ui.SETUP_INCOMPLETE)
                for button in (window.send_button, window.receive_button, window.find_button, window.doctor_button):
                    self.assertFalse(button.isEnabled())
                self.assertTrue(window.setup_button.isEnabled())
                self.assertIn(cli, window.log.toPlainText())
                self.assertIn(service, window.log.toPlainText())
                self.assertIn(str(ui.SETUP_INSTRUCTIONS), window.log.toPlainText())
                # Direct calls and a Dolphin file launch must not start Owly
                # or present dialogs while setup is incomplete.
                window.receive()
                window.send(["/unused/photo.jpg"])
                window.find_nearby()
                window.doctor()
                app.processEvents()
                self.assertIsNone(window.radio)
                self.assertIsNone(window.transfer)
                window.close()


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stub = Path(self.tmp.name) / "owly"
        self.events = Path(self.tmp.name) / "events"
        self.stub.write_text('''#!/usr/bin/python3
import json, signal, sys, time
from pathlib import Path
events = Path(__file__).with_name("events")
def note(text):
    with events.open("a") as out: out.write(text + "\\n")
if sys.argv[1] == "radio":
    def release(*args):
        note("radio releasing")
        time.sleep(.15)
        note("wifi restored")
        sys.exit(0)
    signal.signal(signal.SIGTERM, release)
    note("radio up")
    print("awdl0 is up: fe80::123%awdl0 (00:11:22:33:44:55). Ctrl-C takes it down.", flush=True)
    while True: time.sleep(.05)
elif sys.argv[1] == "receive":
    signal.signal(signal.SIGINT, lambda *_: (note("receiver stopped"), sys.exit(0)))
    note("receiver up")
    print('"Phone" ("iPhone") wants to send:\\n  "photo.jpg" image/jpeg 100 bytes\\naccept? [y/N] ', end="", file=sys.stderr, flush=True)
    answer = sys.stdin.readline().strip()
    note("answer=" + answer)
    if answer == "y":
        assert "--json" in sys.argv
        photo = Path(sys.argv[sys.argv.index("--dir") + 1]) / "photo.jpg"
        unknown = Path(__file__).with_name("unknown-size").exists()
        total = None if unknown else 100
        event = json.dumps({"event": "progress", "id": 1, "bytes": 25, "total": total})
        print(event[:15], end="", flush=True)
        time.sleep(.03)
        print(event[15:], flush=True)
        while not Path(__file__).with_name("finish-receive").exists(): time.sleep(.05)
        print(json.dumps({"event": "progress", "id": 1, "bytes": 100, "total": total}), flush=True)
        photo.write_bytes(b"photo")
        print(json.dumps({"event": "received", "id": 1, "paths": [str(photo)]}), flush=True)
    while True: time.sleep(.05)
elif sys.argv[1] == "browse":
    def stop_browse(*args):
        note("browse stopped")
        sys.exit(0)
    signal.signal(signal.SIGINT, stop_browse)
    signal.signal(signal.SIGTERM, stop_browse)
    note("browse up")
    if not Path(__file__).with_name("empty-scan").exists():
        print('{"instance":"a1b2c3d4e5f6","name":"Zo', end="", flush=True)
        time.sleep(.05)
        print('ë\\u2019s iPhone","mac":null}', flush=True)
        print('{"instance":"a1b2c3d4e5f6","name":"Zoë’s iPhone","mac":null}', flush=True)
        print('{"instance":"02:00:00:00:00:04","name":"Sam’s iPhone","mac":"02:00:00:00:00:04"}', flush=True)
        time.sleep(.3)
elif sys.argv[1] == "send":
    note("send " + json.dumps(sys.argv[2:]))
    if Path(__file__).with_name("fail-send").exists():
        print("accepted\\n\\r25 / 100 bytes", end="", file=sys.stderr, flush=True)
        time.sleep(.35)
        sys.exit(2)
elif sys.argv[1] == "doctor":
    print("Intel AX200 test report", flush=True)
''')
        self.stub.chmod(0o755)
        self.old = ui.OWLY
        self.old_helper = ui.TRANSFER_OWLY
        self.old_system_files = ui.SYSTEM_FILES
        ui.OWLY = str(self.stub)
        ui.TRANSFER_OWLY = str(self.stub)
        ui.SYSTEM_FILES = ()
        self.settings = QSettings(str(self.stub.with_name("settings.ini")), QSettings.IniFormat)
        self.window = ui.AirDropWindow(settings=self.settings)

    def tearDown(self):
        self.window.stop()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        self.window.close()
        ui.OWLY = self.old
        ui.TRANSFER_OWLY = self.old_helper
        ui.SYSTEM_FILES = self.old_system_files
        self.tmp.cleanup()

    def start(self):
        self.window.downloads = self.stub.with_name("received")
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.receive()
        wait_until(lambda: self.window.prompt is not None)

    def test_stop_declines_then_restores_wifi_before_window_closes(self):
        self.start()
        self.window.close()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        events = self.events.read_text()
        self.assertIn("receiver stopped", events)
        self.assertIn("wifi restored", events)
        self.assertLess(events.index("receiver stopped"), events.index("radio releasing"))

    def test_receive_reports_progress_before_recording_the_file(self):
        self.start()
        self.assertIn("seconds", self.window.prompt.informativeText())
        self.window.prompt.done(QMessageBox.Yes)
        wait_until(lambda: self.window.progress.value() == 25)
        self.assertIn("25 B / 100 B", self.window.progress_caption.text())
        self.assertFalse(self.window.history)
        self.stub.with_name("finish-receive").touch()
        wait_until(lambda: bool(self.window.history))
        self.assertEqual(self.window.history[0]["title"], "Received")
        self.assertEqual(self.window.history[0]["detail"], "photo.jpg")
        self.assertEqual((self.window.downloads / "photo.jpg").read_bytes(), b"photo")
        self.assertTrue(self.window.progress.isHidden())
        self.assertIn("100 B", self.window.status.text())

    def test_receive_reports_byte_count_when_total_is_unknown(self):
        self.stub.with_name("unknown-size").touch()
        self.start()
        self.window.prompt.done(QMessageBox.Yes)
        wait_until(lambda: self.window.progress_caption.text() == "25 B received")
        self.assertEqual(self.window.progress.maximum(), 0)
        self.stub.with_name("finish-receive").touch()
        wait_until(lambda: bool(self.window.history))
        self.assertTrue(self.window.progress.isHidden())

    def test_expired_confirmation_cannot_send_stale_accept(self):
        self.start()
        self.window.prompt_deadline = time.monotonic() - 1
        self.window.prompt.done(QMessageBox.Yes)
        wait_until(lambda: "answer=" in self.events.read_text())
        self.assertIn("answer=n", self.events.read_text())

    def test_dolphin_files_can_be_sent_to_one_discovered_target(self):
        photo = self.stub.with_name("-photo.jpg")
        photo.touch()
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.send([str(photo)])
        wait_until(lambda: self.window.devices.count() == 2)
        self.assertEqual(self.window.devices.item(0).text(), "Zoë’s iPhone")
        self.assertNotIn("send ", self.events.read_text())
        self.window.devices.setCurrentRow(1)
        self.window.send_to_button.click()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        events = self.events.read_text()
        self.assertIn('"--mac=02:00:00:00:00:04"', events)
        self.assertIn(str(photo), events)
        self.assertNotIn('"--to=a1b2c3d4e5f6"', events)
        self.assertEqual(events.count("radio up"), 1)
        self.assertLess(events.index("browse stopped"), events.index("send "))
        self.assertIn("wifi restored", events)
        self.assertFalse(self.window.selected_files)
        self.assertEqual(self.window.history[0]["title"], "Sent")

    def test_failed_send_retains_folder_and_file_queue_with_progress(self):
        upload = self.stub.with_name("upload")
        upload.mkdir()
        photo = self.stub.with_name("photo.jpg")
        photo.write_bytes(b"photo")
        self.stub.with_name("fail-send").touch()
        self.window.add_files([upload, photo, photo])
        self.assertEqual(self.window.selected_files, [upload, photo])
        self.assertIn("1 folder", self.window.queue_summary.text())
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.find_nearby()
        wait_until(lambda: self.window.devices.count() == 2)
        self.window.devices.setCurrentRow(0)
        self.window.send_to_button.click()
        wait_until(lambda: self.window.progress.value() == 25)
        self.assertIn("25%", self.window.progress_caption.text())
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        self.assertEqual(self.window.selected_files, [upload, photo])
        self.assertIn("ready to retry", self.window.status.text())
        self.assertEqual(self.window.history[0]["title"], "Send failed")

    def test_idle_search_releases_radio_but_keeps_queue(self):
        upload = self.stub.with_name("upload")
        upload.mkdir()
        self.stub.with_name("empty-scan").touch()
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.send([upload])
        wait_until(lambda: self.window.release_timer.isActive())
        self.window.release_timer.timeout.emit()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        self.assertIn("expired", self.window.status.text())
        self.assertEqual(self.window.selected_files, [upload])
        self.assertIn("wifi restored", self.events.read_text())

    def test_settings_and_history_reopen(self):
        folder = self.stub.with_name("inbox")
        folder.mkdir()
        with patch.object(QInputDialog, "getText", return_value=(" Studio PC ", True)):
            self.window.change_device_name()
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):
            self.window.change_download_directory()
        self.window.record_activity("Sent", "report.pdf")
        settings = QSettings(self.settings.fileName(), QSettings.IniFormat)
        reopened = ui.AirDropWindow(settings=settings)
        try:
            self.assertEqual(reopened.device_name_label.text(), "Studio PC")
            self.assertEqual(reopened.downloads, folder)
            self.assertEqual(reopened.history[0]["detail"], "report.pdf")
        finally:
            reopened.close()

    def test_search_without_files_can_retry_and_pick_files_after_selection(self):
        empty = self.stub.with_name("empty-scan")
        empty.touch()
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.find_button.click()
        wait_until(lambda: self.window.status.text().startswith("No AirDrop devices found"))
        self.assertIsNotNone(self.window.radio)
        self.assertTrue(self.window.find_button.isEnabled())
        empty.unlink()
        self.window.find_button.click()
        wait_until(lambda: self.window.find_button.isEnabled() and self.window.devices.count() == 2)
        photo = self.stub.with_name("photo.jpg")
        photo.touch()
        self.window.devices.setCurrentRow(0)
        with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(photo)], "")):
            self.window.send_to_button.click()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        events = self.events.read_text()
        self.assertEqual(events.count("radio up"), 1)
        self.assertEqual(events.count("browse up"), 2)
        self.assertIn('"--to=a1b2c3d4e5f6"', events)
        self.assertNotIn("--mac=", events)
        self.assertIn("wifi restored", events)

    def test_stopping_during_search_releases_radio_without_sending(self):
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok):
            self.window.find_button.click()
        wait_until(lambda: self.window.devices.count() == 2)
        self.window.stop_button.click()
        wait_until(lambda: not self.window.radio and not self.window.transfer)
        events = self.events.read_text()
        self.assertNotIn("send ", events)
        self.assertLess(events.index("browse stopped"), events.index("radio releasing"))
        self.assertIn("wifi restored", events)


if __name__ == "__main__":
    unittest.main()

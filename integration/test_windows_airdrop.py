"""Exercise the Windows window against recorded protocol messages without a radio."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QMessageBox

from test_airdrop_desktop import ui
from windows_backend import events_from


class MockWindowsSession(QObject):
    event = Signal(dict)
    log = Signal(str)
    finished = Signal(str)

    def __init__(self, parent, *_):
        super().__init__(parent)
        self.commands = []

    def start(self):
        self.event.emit({"event": "link", "up": True})

    def command(self, action, **fields):
        self.commands.append((action, fields))

    def stop(self):
        self.finished.emit("")


class WindowsAirDropTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.helper = self.root / "nekodrop-airdrop.exe"
        self.helper.touch()
        self.enterContext(patch.object(ui, "engine_path", return_value=self.helper))
        self.enterContext(patch.object(ui.WindowsAirDropWindow, "session_factory", MockWindowsSession))
        self.enterContext(patch.object(QMessageBox, "exec", return_value=QMessageBox.Ok))
        settings = QSettings(str(self.root / "settings.ini"), QSettings.IniFormat)
        settings.setValue("receiveFolder", str(self.root / "downloads"))
        self.window = ui.WindowsAirDropWindow(settings=settings)
        self.addCleanup(self.window.close)

    def test_send_to_discovered_device(self):
        file = self.root / "example.txt"
        file.write_bytes(b"example")
        window = self.window
        window.add_files([file])
        window.find_nearby()
        session = window.radio
        self.assertEqual(session.commands, [("look", {"on": True})])
        session.event.emit({"event": "peer", "id": "apple-peer", "name": "iPad"})
        window.devices.setCurrentRow(0)
        window.send_to_selected()
        self.assertEqual(session.commands[-1][0], "send")
        self.assertEqual(session.commands[-1][1]["peer"], "apple-peer")
        self.assertEqual(session.commands[-1][1]["files"], [str(file.resolve())])
        sent = {"event": "send", "id": window.send_id}
        session.event.emit({**sent, "state": "sending", "done": 3, "total": 7})
        self.assertEqual(window.progress.value(), 42)
        session.event.emit({**sent, "state": "sent"})
        self.assertEqual(window.phase, "idle")
        self.assertEqual(window.history[0]["title"], "Sent")

    def test_receive_approval_progress_and_saved_path(self):
        window = self.window
        window.receive()
        session = window.radio
        session.event.emit({"event": "asked", "id": "r1", "sender": "iPad",
                            "files": [{"name": "example.txt"}]})
        window.prompt.done(QMessageBox.Yes)
        self.assertEqual(session.commands[-1], ("answer", {"id": "r1", "accept": True}))
        session.event.emit({"event": "incoming", "id": "r1", "done": 3, "total": 7})
        self.assertEqual(window.progress.value(), 42)
        (window.downloads / "example.txt").write_bytes(b"example")
        session.event.emit({"event": "stored", "id": "r1", "names": ["example.txt"]})
        self.assertEqual(window.history[0]["title"], "Received")
        self.assertTrue(window.progress.isHidden())
        self.assertEqual(window.phase, "receiving")

    def test_event_framing_across_reads(self):
        pending, events = events_from(b"", b'{"event":"peer"')
        self.assertEqual(events, [])
        pending, events = events_from(pending, b',"id":"2"}\r\n')
        self.assertEqual(pending, b"")
        self.assertEqual(events, [{"event": "peer", "id": "2"}])


if __name__ == "__main__":
    unittest.main()

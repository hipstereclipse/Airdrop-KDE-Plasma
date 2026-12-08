"""Native Qt views for the AirDrop desktop app."""

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit,
    QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

ARTWORK = Path(__file__).resolve().parent / "assets/signal-buoy.jpg"
APP_ICON = ARTWORK.with_name("airdrop-desktop.png")

STYLE = """
QWidget { background: transparent; color: #202f33; font-size: 14px; }
QWidget#workspace { background: #f4f1eb; }
QDialog, QMessageBox, QInputDialog { background: #f9f7f2; }
QLabel#wordmark { font-size: 25px; font-weight: 750; color: #182a2d; }
QLabel#heroTitle { font-size: 39px; font-weight: 750; color: #fffaf0; }
QLabel#heroDetail { font-size: 14px; color: #c5d7d9; }
QLabel#cardTitle { font-size: 21px; font-weight: 700; color: #202f33; }
QLabel#detail { color: #57676a; }
QLabel#strong { font-weight: 650; }
QLabel#badge { background: #e7eae2; color: #425551; border-radius: 13px;
    padding: 6px 11px; font-size: 12px; font-weight: 700; }
QLabel#badge[active="true"] { background: #d8ece4; color: #17634f; }
QLabel#badge[warning="true"] { background: #f3e5cc; color: #7c4b21; }
QLabel#statusText { color: #4c5d60; }
QLabel#statusText[warning="true"] { color: #8a442d; }
QFrame#card { background: #fffcf7; border: 1px solid #dedfd5; border-radius: 18px; }
QFrame#statusBar { background: #eaece3; border: 1px solid #dfe3d9; border-radius: 13px; }
QFrame#deviceEmpty { background: #f5f6ef; border: 1px solid #e6e9df; border-radius: 12px; }
QPushButton { background: #fffcf7; border: 1px solid #d9ded5; border-radius: 9px;
    padding: 8px 13px; min-height: 18px; font-weight: 650; }
QPushButton:hover { background: #edf4ee; border-color: #bfcfc3; }
QPushButton:pressed { background: #deebe2; }
QPushButton:focus { border-color: #2e7969; }
QPushButton:disabled { background: #f4f3ee; color: #747c75; border-color: #e4e5dd; }
QPushButton#primary { background: #176454; color: #ffffff; border-color: #176454; }
QPushButton#primary:hover { background: #217665; border-color: #217665; }
QPushButton#primary:pressed { background: #104d40; }
QPushButton#primary:focus { border: 2px solid #d3975e; padding: 7px 12px; }
QPushButton#primary:disabled { background: #ecefe7; color: #626f66; border-color: #e4e8de; }
QPushButton#quiet { background: transparent; color: #345a51; border-color: transparent; }
QPushButton#quiet:hover, QPushButton#quiet:focus { background: #ecf0e8; border-color: #ced9d0; }
QPushButton#quiet:disabled { color: #747c75; border-color: transparent; }
QPushButton#compact { padding: 8px 8px; }
QPushButton#tab { background: transparent; border-color: transparent; color: #506063;
    font-weight: 650; padding: 7px 15px; }
QPushButton#tab:checked { background: #e1eae1; color: #18584c; }
QPushButton#tab:hover, QPushButton#tab:focus { border-color: #b5cbc0; }
QPushButton#dropZone { background: #f1f5ee; border: 1px dashed #a6c2b4;
    border-radius: 12px; color: #216050; font-size: 15px; }
QPushButton#dropZone:hover, QPushButton#dropZone:focus, QPushButton#dropZone[dragging="true"] {
    background: #e3efe6; border: 1px solid #448a76; }
QPushButton#dropZone:disabled { color: #747c75; background: #f4f3ee; }
QListWidget, QPlainTextEdit, QLineEdit { background: #f5f6ef; border: 1px solid #e2e7dc;
    border-radius: 11px; padding: 5px; selection-background-color: #d8e9df; selection-color: #174c3f; }
QListWidget:focus, QLineEdit:focus { border-color: #579180; }
QListWidget::item { padding: 8px; min-height: 24px; border-radius: 7px; }
QListWidget::item:selected { background: #d8e9df; color: #174c3f; }
QListWidget::item:hover:!selected { background: #e9eee5; }
QProgressBar { background: #d8e1d8; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; }
QProgressBar::chunk { background: #258670; border-radius: 4px; }
QScrollBar:vertical { background: #eeeee5; width: 9px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #a8bdb0; border-radius: 4px; min-height: 26px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { background: #263837; color: #fffaf0; border: none; padding: 5px; }
"""


def label(text, style="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def button(text, action, style="", shortcut=None):
    widget = QPushButton(text)
    widget.setObjectName(style)
    widget.setCursor(Qt.PointingHandCursor)
    widget.clicked.connect(action)
    if shortcut:
        widget.setShortcut(shortcut)
    return widget


def set_property(widget, name, value):
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def surface(style, margins, spacing):
    frame = QFrame()
    frame.setObjectName(style)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


class SignalMark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(38, 38)

    def paintEvent(self, event):
        self.draw(QPainter(self))

    @staticmethod
    def draw(painter):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#185a50"))
        painter.drawRoundedRect(QRectF(0, 0, 38, 38), 11, 11)
        painter.setPen(QPen(QColor("#e5f0dc"), 1.5, Qt.SolidLine, Qt.RoundCap))
        for radius in (5, 9, 13):
            painter.drawArc(QRectF(19-radius, 23-radius, radius*2, radius*2), 27*16, 126*16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#e5b176"))
        painter.drawEllipse(QPointF(19, 23), 1.8, 1.8)


class Hero(QWidget):
    def __init__(self):
        super().__init__()
        self.art = QPixmap(str(ARTWORK))
        self.setMinimumHeight(210)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(29, 20, 28, 20)
        layout.setSpacing(9)
        layout.addStretch()
        self.title = label("", "heroTitle")
        self.detail = label("", "heroDetail", wrap=True)
        self.detail.setMaximumWidth(335)
        layout.addWidget(self.title)
        layout.addWidget(self.detail)
        layout.addStretch()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        bounds = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(bounds, 17, 17)
        painter.setClipPath(clip)
        painter.fillRect(bounds, QColor("#10212c"))
        if not self.art.isNull():
            source_height = min(self.art.height(), self.art.width() * bounds.height() / bounds.width())
            source_y = (self.art.height() - source_height) * .57
            painter.drawPixmap(bounds, self.art, QRectF(0, source_y, self.art.width(), source_height))


def build(window):
    window.setStyleSheet(STYLE)
    window.setWindowIcon(QIcon(str(APP_ICON)))
    root = QWidget()
    root.setObjectName("workspace")
    frame = QVBoxLayout(root)
    frame.setContentsMargins(26, 16, 26, 18)
    frame.setSpacing(14)

    header = QHBoxLayout()
    header.setSpacing(11)
    header.addWidget(SignalMark())
    header.addWidget(label("AirDrop", "wordmark"))
    header.addStretch()
    window.tabs = QButtonGroup(window)
    for index, title in enumerate(("Send", "Receive", "Activity")):
        tab = button(title, lambda checked=False, page=index: window.show_page(page), "tab")
        tab.setCheckable(True)
        window.tabs.addButton(tab, index)
        header.addWidget(tab)
    header.addStretch()
    window.radio_badge = label("Radio idle", "badge")
    header.addWidget(window.radio_badge)
    frame.addLayout(header)

    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)
    window.hero = Hero()
    layout.addWidget(window.hero)
    window.pages = QStackedWidget()
    for page in (send_page(window), receive_page(window), activity_page(window)):
        window.pages.addWidget(page)
    layout.addWidget(window.pages, 1)
    frame.addWidget(content, 1)

    footer, footer_layout = surface("statusBar", (13, 6, 8, 6), 5)
    body = QHBoxLayout()
    body.setSpacing(12)
    window.status = label("Ready — AirDrop is off", "statusText", wrap=True)
    body.addWidget(window.status, 1)
    window.progress_caption = label("", "detail")
    window.progress_caption.hide()
    body.addWidget(window.progress_caption)
    window.stop_button = button("Stop AirDrop", window.stop, "quiet")
    window.stop_button.setEnabled(False)
    body.addWidget(window.stop_button)
    footer_layout.addLayout(body)
    window.progress = QProgressBar()
    window.progress.setTextVisible(False)
    window.progress.setAccessibleName("AirDrop progress")
    window.progress.hide()
    footer_layout.addWidget(window.progress)
    frame.addWidget(footer)
    window.setCentralWidget(root)
    window.show_page(0)


def send_page(window):
    page = QWidget()
    row = QHBoxLayout(page)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(14)
    files, files_layout = surface("card", (18, 16, 18, 14), 9)
    files_layout.addWidget(label("Files to send", "cardTitle"))
    window.queue_summary = label("Nothing queued", "detail", wrap=True)
    files_layout.addWidget(window.queue_summary)
    window.queue_stack = QStackedWidget()
    window.drop_zone = button("＋\nDrop files or folders here", window.pick_files, "dropZone")
    window.drop_zone.setAccessibleName("Choose files or drop them here")
    window.drop_zone.setMinimumHeight(112)
    window.queue_stack.addWidget(window.drop_zone)
    window.queue_list = QListWidget()
    window.queue_list.setAccessibleName("Files to send")
    window.queue_list.setSelectionMode(QListWidget.ExtendedSelection)
    window.queue_list.itemSelectionChanged.connect(window.update_queue_actions)
    window.queue_stack.addWidget(window.queue_list)
    files_layout.addWidget(window.queue_stack, 1)
    file_actions = QHBoxLayout()
    file_actions.setSpacing(5)
    window.send_button = button("＋ Files", window.pick_files, "compact", shortcut="Ctrl+O")
    window.send_button.setAccessibleName("Add files")
    window.add_folder_button = button("＋ Folder", window.pick_folder, "compact")
    window.add_folder_button.setAccessibleName("Add folder")
    window.remove_button = button("Remove", window.remove_files, "quiet")
    window.clear_queue_button = button("Clear", window.clear_queue, "quiet")
    file_actions.addWidget(window.send_button)
    file_actions.addWidget(window.add_folder_button)
    file_actions.addStretch()
    file_actions.addWidget(window.remove_button)
    file_actions.addWidget(window.clear_queue_button)
    files_layout.addLayout(file_actions)
    row.addWidget(files, 1)

    window.devices_panel, devices_layout = surface("card", (18, 16, 18, 14), 9)
    device_header = QHBoxLayout()
    device_header.addWidget(label("Nearby devices", "cardTitle"), 1)
    window.find_button = button("Find devices", lambda: window.find_nearby(), "primary")
    window.find_button.setAccessibleName("Find nearby devices")
    device_header.addWidget(window.find_button)
    devices_layout.addLayout(device_header)
    window.device_summary = label("Search when the receiving device is ready.", "detail", wrap=True)
    devices_layout.addWidget(window.device_summary)
    window.device_stack = QStackedWidget()
    empty, empty_layout = surface("deviceEmpty", (14, 12, 14, 12), 4)
    empty_layout.addStretch()
    window.empty_title = label("No active search", "strong")
    window.empty_detail = label("Set the receiving device to Everyone for 10 Minutes.", "detail", wrap=True)
    for widget in (window.empty_title, window.empty_detail):
        widget.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(widget)
    empty_layout.addStretch()
    window.device_stack.addWidget(empty)
    window.devices = QListWidget()
    window.devices.setAccessibleName("Nearby AirDrop devices")
    window.devices.currentItemChanged.connect(window.update_recipient_actions)
    window.device_stack.addWidget(window.devices)
    devices_layout.addWidget(window.device_stack, 1)
    device_actions = QHBoxLayout()
    window.manual_button = button("Enter name…", window.send_by_name, "quiet")
    window.send_to_button = button("Send to selected", window.send_to_selected)
    window.send_to_button.setAccessibleName("Send to selected device")
    device_actions.addWidget(window.manual_button)
    device_actions.addStretch()
    device_actions.addWidget(window.send_to_button)
    devices_layout.addLayout(device_actions)
    row.addWidget(window.devices_panel, 1)
    return page


def receive_page(window):
    page = QWidget()
    row = QHBoxLayout(page)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(14)
    receive, receive_layout = surface("card", (20, 17, 20, 16), 10)
    receive_header = QHBoxLayout()
    receive_header.addWidget(label("Incoming transfers", "cardTitle"), 1)
    window.receive_button = button("Start receiving", window.receive, "primary")
    receive_header.addWidget(window.receive_button)
    receive_layout.addLayout(receive_header)
    receive_panel, panel_layout = surface("deviceEmpty", (15, 13, 15, 13), 7)
    panel_layout.addStretch()
    window.receive_state = label("Receiving is off", "strong", wrap=True)
    window.receive_state.setAlignment(Qt.AlignCenter)
    panel_layout.addWidget(window.receive_state)
    instructions = label(
        "Start receiving, then choose this PC from the other device’s AirDrop menu. Approve each transfer here.",
        "detail", wrap=True,
    )
    instructions.setAlignment(Qt.AlignCenter)
    panel_layout.addWidget(instructions)
    panel_layout.addStretch()
    receive_layout.addWidget(receive_panel, 1)
    row.addWidget(receive, 1)

    options, options_layout = surface("card", (20, 17, 20, 16), 10)
    options_layout.addWidget(label("Receive settings", "cardTitle"))
    name_row = QHBoxLayout()
    name_row.addWidget(label("Device name", "detail"), 1)
    window.edit_name_button = button("Edit name…", window.change_device_name)
    name_row.addWidget(window.edit_name_button)
    options_layout.addLayout(name_row)
    window.device_name_label = label("", "strong", wrap=True)
    window.device_name_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    options_layout.addWidget(window.device_name_label)
    folder_row = QHBoxLayout()
    folder_row.addWidget(label("Save to", "detail"), 1)
    window.edit_folder_button = button("Change folder…", window.change_download_directory)
    folder_row.addWidget(window.edit_folder_button)
    options_layout.addLayout(folder_row)
    window.download_label = label("", "strong", wrap=True)
    window.download_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    options_layout.addWidget(window.download_label)
    options_layout.addStretch()
    options_layout.addWidget(button("Open received files", window.open_download_directory, "quiet"),
                             alignment=Qt.AlignLeft)
    row.addWidget(options, 1)
    return page


def activity_page(window):
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    card, content = surface("card", (18, 16, 18, 14), 9)
    toolbar = QHBoxLayout()
    window.activity_title = label("Transfer history", "cardTitle")
    toolbar.addWidget(window.activity_title, 1)
    window.history_tab_button = button("History", lambda: window.show_diagnostics(False), "quiet")
    window.logs_tab_button = button("Diagnostics", lambda: window.show_diagnostics(True), "quiet")
    toolbar.addWidget(window.history_tab_button)
    toolbar.addWidget(window.logs_tab_button)
    content.addLayout(toolbar)
    window.activity_stack = QStackedWidget()

    history = QWidget()
    history_layout = QVBoxLayout(history)
    history_layout.setContentsMargins(0, 0, 0, 0)
    window.history_empty = label("Completed transfers will appear here.", "detail")
    window.history_empty.setAlignment(Qt.AlignCenter)
    history_layout.addWidget(window.history_empty, 1)
    window.history_list = QListWidget()
    window.history_list.setAccessibleName("Recent transfers")
    history_layout.addWidget(window.history_list, 1)
    window.clear_history_button = button("Clear history…", window.clear_history, "quiet")
    history_layout.addWidget(window.clear_history_button, alignment=Qt.AlignRight)
    window.activity_stack.addWidget(history)

    diagnostics = QWidget()
    diagnostics_layout = QVBoxLayout(diagnostics)
    diagnostics_layout.setContentsMargins(0, 0, 0, 0)
    window.log = QPlainTextEdit()
    window.log.setReadOnly(True)
    window.log.setMaximumBlockCount(1000)
    window.log.setAccessibleName("AirDrop diagnostic log")
    window.log.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    diagnostics_layout.addWidget(window.log, 1)
    log_actions = QHBoxLayout()
    window.setup_button = button("Setup instructions", window.open_setup, "quiet")
    window.doctor_button = button("Check hardware", window.doctor)
    log_actions.addWidget(window.setup_button)
    log_actions.addStretch()
    log_actions.addWidget(button("Copy log", window.copy_log, "quiet"))
    log_actions.addWidget(window.doctor_button)
    diagnostics_layout.addLayout(log_actions)
    window.activity_stack.addWidget(diagnostics)
    content.addWidget(window.activity_stack, 1)
    layout.addWidget(card)
    return page

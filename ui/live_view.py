"""Corporate Qt edge dashboard for live video and local event logs."""
from __future__ import annotations
import csv
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
import cv2
from PySide6.QtCore import QEvent, QObject, QPoint, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QPushButton, QRadioButton, QScrollArea, QSlider, QSizePolicy, QSplitter, QStatusBar, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout

from modules.email import EmailWidget

FrameProvider = Callable[[], tuple[bool, Any]]
FrameProcessor = Callable[[Any], Any]
SourceChanger = Callable[[str, str], str | None]
FeatureChanger = Callable[[str, bool], str | None]
PlaybackController = Callable[[str], str | None]
UsbCameraProvider = Callable[[], list[tuple[str, int]]]
AlertPreferencesChanger = Callable[[dict[str, Any]], str | None]
EvidenceLoader = Callable[[dict[str, Any]], bytes]


class _UsbScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)

class LiveViewWindow(QMainWindow):
    """Display an OpenCV feed, source controls, and newest-first edge alerts."""
    _alert_requested = Signal(object)
    _processing_error = Signal(str)
    _evidence_loaded = Signal(object, str)
    _evidence_failed = Signal(str)
    def __init__(self, frame_provider: FrameProvider, frame_processor: FrameProcessor, *, source_type: str, source_value: str, source_changer: SourceChanger, usb_cameras: list[tuple[str, int]] | None = None, usb_camera_provider: UsbCameraProvider | None = None, playback_controller: PlaybackController | None = None, playback_position_provider: Callable[[], tuple[int, int, float]] | None = None, video_seeker: Callable[[int], tuple[bool, Any]] | None = None, saved_rtsp_url: str = "", saved_file_path: str = "", saved_image_path: str = "", saved_usb_index: str = "0", detection_features: dict[str, tuple[str, bool]] | None = None, feature_changer: FeatureChanger | None = None, alert_preferences: dict[str, Any] | None = None, alert_preferences_changer: AlertPreferencesChanger | None = None, email_config_path: str | Path | None = None, evidence_loader: EvidenceLoader | None = None, title: str = "VisualAI Edge", width: int = 1200, height: int = 760, refresh_interval_ms: int = 1) -> None:
        super().__init__()
        self._frame_provider, self._frame_processor, self._source_changer = frame_provider, frame_processor, source_changer
        self._feature_changer = feature_changer
        self._alert_preferences_changer = alert_preferences_changer
        self._evidence_loader = evidence_loader
        self._usb_camera_provider = usb_camera_provider
        self._usb_scan_in_progress = False
        self._usb_scan_signals = _UsbScanSignals(self)
        self._usb_scan_signals.completed.connect(self._usb_scan_completed)
        self._usb_scan_signals.failed.connect(self._usb_scan_failed)
        self._playback_controller = playback_controller
        self._playback_position_provider = playback_position_provider
        self._video_seeker = video_seeker
        self._seek_generation = 0
        self._active_source_type = source_type
        self._active_source_value = source_value
        self._image_zoom = 1.0
        self._image_pan = QPoint(0, 0)
        self._image_dragging = False
        self._image_drag_position = QPoint(0, 0)
        self._video_click_pending = False
        self._current_display_pixmap: QPixmap | None = None
        self._processing_enabled = threading.Event()
        self._processing_shutdown = threading.Event()
        self._frame_lock = threading.Lock()
        self._latest_processed_frame: Any = None
        self._processed_sequence = 0
        self._displayed_sequence = 0
        self._alert_requested.connect(self._append_alert)
        self.setWindowTitle(title); self.resize(max(1300, width), max(620, height))
        self.setStyleSheet("QMainWindow{background:#eef2f6}QFrame#sidebar,QFrame#featureSidebar{background:#10243b}QLabel#brand{color:white;font-size:20px;font-weight:700}QLabel#subtle{color:#a9bbce;font-size:11px}QLabel#section{color:#dce8f5;font-weight:700}QLabel{color:#263648}QGroupBox{color:#dce8f5;border:1px solid #385069;border-radius:6px;margin-top:9px;padding-top:9px;font-weight:700}QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 4px}QCheckBox,QRadioButton{color:#dce8f5;font-weight:400;padding:3px}QLineEdit,QComboBox{background:white;color:#1e293b;border:1px solid #b9c8d6;border-radius:5px;padding:7px}QComboBox QAbstractItemView{background:white;color:#1e293b;selection-background-color:#1267a8;selection-color:white;border:1px solid #b9c8d6}QPushButton{background:#1267a8;color:white;border:0;border-radius:5px;padding:9px 12px;font-weight:700}QPushButton:hover{background:#0d5790}QFrame#sidebar QPushButton{padding:6px 8px;font-size:11px}QFrame#sidebar QLineEdit,QFrame#sidebar QComboBox{padding:5px;font-size:11px}QFrame#sidebar QRadioButton{padding:2px;font-size:11px}QTabWidget#sideTabs::pane{border:1px solid #385069;border-radius:5px;background:#10243b;top:-1px}QTabWidget#sideTabs QTabBar::tab{background:#1b3a57;color:#b9cadb;padding:8px 13px;font-weight:700}QTabWidget#sideTabs QTabBar::tab:selected{background:#1267a8;color:white}QTableWidget{background:#fff;color:#1e293b;alternate-background-color:#f5f8fb;border:1px solid #d5dee7;gridline-color:#e2e8ef;selection-background-color:#1267a8;selection-color:white}QTableWidget::item{color:#1e293b;background:transparent}QTableWidget::item:selected{color:white;background:#1267a8}QHeaderView::section{background:#e8eef4;color:#34495e;border:0;padding:7px;font-weight:700}")
        sidebar = QFrame(objectName="sidebar"); sidebar.setFixedWidth(340); side = QVBoxLayout(sidebar); side.setContentsMargins(12,18,12,16); side.setSpacing(8)
        side_tabs = QTabWidget(objectName="sideTabs")
        source_page = QFrame(); source_page.setObjectName("sourcePage"); source_page.setStyleSheet("QFrame#sourcePage{background:#10243b}"); source_side = QVBoxLayout(source_page); source_side.setContentsMargins(8,8,8,8); source_side.setSpacing(8)
        feature_page = QFrame(); feature_page.setObjectName("featurePage"); feature_page.setStyleSheet("QFrame#featurePage{background:#10243b}QFrame#featurePage QCheckBox{color:#f3f6fa;background:transparent;font-size:12px}"); feature_side = QVBoxLayout(feature_page); feature_side.setContentsMargins(8,8,8,8); feature_side.setSpacing(8)
        alerts_page = QFrame(); alerts_page.setObjectName("alertsPage"); alerts_page.setStyleSheet("QFrame#alertsPage{background:#10243b}"); alerts_side = QVBoxLayout(alerts_page); alerts_side.setContentsMargins(8,8,8,8); alerts_side.setSpacing(8)
        side_tabs.addTab(source_page, "Sources"); side_tabs.addTab(feature_page, "AI Detection"); side_tabs.addTab(alerts_page, "Alerts"); side.addWidget(side_tabs, 1)

        preferences = alert_preferences or {}
        email_preferences = preferences.get("email", {})
        self._saved_alert_preferences = {
            "email": {
                "enabled": bool(email_preferences.get("enabled", False)),
                "recipients": str(email_preferences.get("recipients", "")),
            },
            "whatsapp": {
                "enabled": bool(preferences.get("whatsapp", {}).get("enabled", False)),
                "mobile_number": str(preferences.get("whatsapp", {}).get("mobile_number", "")),
            },
        }
        email_group = QGroupBox("EMAIL ALERT")
        email_layout = QVBoxLayout(email_group)
        self._email_alert_enabled = QCheckBox("Enable email alerts")
        self._email_alert_enabled.setChecked(bool(email_preferences.get("enabled", False)))
        self._email_recipients = QLineEdit(str(email_preferences.get("recipients", "")))
        self._email_recipients.setPlaceholderText("name@example.com, other@example.com")
        self._email_widget = EmailWidget(
            config_path=email_config_path,
            recipients_provider=lambda: (
                [
                    address.strip()
                    for address in self._email_recipients.text().split(",")
                    if address.strip()
                ]
                or None
            ),
        )
        self._email_widget.send_button.hide()
        self._email_widget.status_changed.connect(self._show_alert_status)
        email_layout.addWidget(self._email_alert_enabled)
        email_layout.addWidget(QLabel("Recipient email addresses", objectName="subtle"))
        email_layout.addWidget(self._email_recipients)
        email_layout.addWidget(self._email_widget)
        alerts_side.addWidget(email_group)

        whatsapp_preferences = preferences.get("whatsapp", {})
        whatsapp_group = QGroupBox("WHATSAPP ALERT")
        whatsapp_layout = QVBoxLayout(whatsapp_group)
        self._whatsapp_alert_enabled = QCheckBox("Enable WhatsApp alerts")
        self._whatsapp_alert_enabled.setChecked(bool(whatsapp_preferences.get("enabled", False)))
        self._whatsapp_mobile = QLineEdit(str(whatsapp_preferences.get("mobile_number", "")))
        self._whatsapp_mobile.setPlaceholderText("10-digit mobile or +country code")
        whatsapp_layout.addWidget(self._whatsapp_alert_enabled)
        whatsapp_layout.addWidget(QLabel("Mobile number", objectName="subtle"))
        whatsapp_layout.addWidget(self._whatsapp_mobile)
        alerts_side.addWidget(whatsapp_group)
        self._alert_preferences_status = QLabel("Settings are saved automatically.", objectName="subtle")
        self._alert_preferences_status.setWordWrap(True)
        alerts_side.addWidget(self._alert_preferences_status)
        alerts_side.addStretch(1)
        self._email_alert_enabled.toggled.connect(self._save_alert_preferences)
        self._email_recipients.editingFinished.connect(self._save_alert_preferences)
        self._whatsapp_alert_enabled.toggled.connect(self._save_alert_preferences)
        self._whatsapp_mobile.editingFinished.connect(self._save_alert_preferences)
        source_group = QGroupBox("CAMERA SOURCE"); source_layout = QVBoxLayout(source_group)
        self._source_buttons = QButtonGroup(self); self._source_buttons.setExclusive(True)
        self._usb_radio = QRadioButton("USB"); self._rtsp_radio = QRadioButton("RTSP Camera"); self._file_radio = QRadioButton("File"); self._image_radio = QRadioButton("Image")
        for button, value in ((self._usb_radio, "usb"), (self._rtsp_radio, "rtsp"), (self._file_radio, "video"), (self._image_radio, "image")):
            self._source_buttons.addButton(button); button.setProperty("source_type", value); button.toggled.connect(self._update_source_controls); button.clicked.connect(self._source_radio_selected)
        self._usb_list = QComboBox()
        self._usb_list.activated.connect(lambda _index: self._apply_source())
        self._refresh_usb_button = QPushButton("Refresh"); self._refresh_usb_button.clicked.connect(self._refresh_usb_cameras)
        usb_row = QHBoxLayout(); usb_row.addWidget(self._usb_radio); usb_row.addWidget(self._usb_list, 1); usb_row.addWidget(self._refresh_usb_button); source_layout.addLayout(usb_row)
        self._rtsp_url = QLineEdit(source_value if source_type == "rtsp" else saved_rtsp_url); self._rtsp_url.setPlaceholderText("rtsp://user:password@camera/stream")
        self._rtsp_url.editingFinished.connect(self._apply_source)
        rtsp_row = QHBoxLayout(); rtsp_row.addWidget(self._rtsp_radio); rtsp_row.addWidget(self._rtsp_url, 1); source_layout.addLayout(rtsp_row)
        source_side.addWidget(source_group)

        image_group = QGroupBox("IMAGE SOURCE"); image_layout = QVBoxLayout(image_group)
        self._image_path = QLineEdit(source_value if source_type == "image" else saved_image_path); self._image_path.setPlaceholderText("Still image file"); self._image_path.setReadOnly(True)
        self._browse_image_button = QPushButton("Browse"); self._browse_image_button.clicked.connect(self._browse_image)
        image_row = QHBoxLayout(); image_row.addWidget(self._image_radio); image_row.addWidget(self._image_path, 1); image_row.addWidget(self._browse_image_button); image_layout.addLayout(image_row)
        image_navigation = QHBoxLayout()
        self._previous_image_button = QPushButton("Previous"); self._previous_image_button.clicked.connect(lambda: self._navigate_folder_source("image", -1))
        self._next_image_button = QPushButton("Next"); self._next_image_button.clicked.connect(lambda: self._navigate_folder_source("image", 1))
        image_navigation.addWidget(self._previous_image_button, 1); image_navigation.addSpacing(8); image_navigation.addWidget(self._next_image_button, 1); image_layout.addLayout(image_navigation)
        source_side.addWidget(image_group)

        file_group = QGroupBox("FILE SOURCE"); file_layout = QVBoxLayout(file_group)
        self._file_path = QLineEdit(source_value if source_type == "video" else saved_file_path); self._file_path.setPlaceholderText("Recorded video file"); self._file_path.setReadOnly(True)
        self._browse_button = QPushButton("Browse"); self._browse_button.clicked.connect(self._browse_video)
        file_row = QHBoxLayout(); file_row.addWidget(self._file_radio); file_row.addWidget(self._file_path, 1); file_row.addWidget(self._browse_button); file_layout.addLayout(file_row)
        self._previous_video_button = QPushButton("Previous"); self._previous_video_button.clicked.connect(lambda: self._navigate_folder_source("video", -1))
        self._next_video_button = QPushButton("Next"); self._next_video_button.clicked.connect(lambda: self._navigate_folder_source("video", 1))
        self._populate_usb_cameras(usb_cameras or [], source_value if source_type == "usb" else saved_usb_index)
        {"usb": self._usb_radio, "rtsp": self._rtsp_radio, "video": self._file_radio, "image": self._image_radio}.get(source_type, self._rtsp_radio).setChecked(True)
        self._seek_slider = QSlider(Qt.Orientation.Horizontal)
        self._seek_slider.setAccessibleName("Video position")
        self._seek_slider.setEnabled(False)
        self._seek_slider.sliderReleased.connect(self._seek_video)
        self._seek_slider.valueChanged.connect(self._seek_value_changed)
        self._seek_time = QLabel("00:00 / 00:00")
        self._play_button = QPushButton("Play"); self._play_button.clicked.connect(self._play)
        self._pause_button = QPushButton("Pause"); self._pause_button.clicked.connect(self._pause)
        self._stop_button = QPushButton("Stop"); self._stop_button.clicked.connect(self._stop_playback)
        source_side.addWidget(file_group)
        self._source_status = QLabel("Ready", objectName="subtle"); self._source_status.setWordWrap(True); source_side.addWidget(self._source_status); source_side.addStretch(1)
        self._feature_checks: dict[str, QCheckBox] = {}
        feature_group = QGroupBox("AI DETECTION FEATURES"); feature_layout = QVBoxLayout(feature_group)
        feature_options = QFrame()
        feature_options.setObjectName("featureOptions")
        feature_options.setStyleSheet("QFrame#featureOptions{background:#10243b}")
        feature_options_layout = QVBoxLayout(feature_options)
        feature_options_layout.setContentsMargins(0, 0, 0, 0)
        for feature_key, (feature_label, enabled) in (detection_features or {}).items():
            checkbox = QCheckBox(feature_label); checkbox.setChecked(enabled)
            checkbox.setStyleSheet("QCheckBox{color:#f3f6fa;background:transparent;font-size:12px}")
            checkbox.toggled.connect(lambda checked, key=feature_key: self._toggle_feature(key, checked))
            self._feature_checks[feature_key] = checkbox; feature_options_layout.addWidget(checkbox)
        feature_options_layout.addStretch(1)
        feature_scroll = QScrollArea()
        feature_scroll.setObjectName("featureScroll")
        feature_scroll.setFrameShape(QFrame.Shape.NoFrame)
        feature_scroll.setWidgetResizable(True)
        feature_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        feature_scroll.setMinimumHeight(90)
        feature_scroll.setStyleSheet("QScrollArea#featureScroll{background:#10243b;border:0}")
        feature_scroll.setWidget(feature_options)
        feature_layout.addWidget(feature_scroll, 1)
        feature_buttons = QHBoxLayout()
        enable_all_button = QPushButton("Enable all"); enable_all_button.clicked.connect(lambda: self._set_all_features(True))
        disable_all_button = QPushButton("Disable all"); disable_all_button.clicked.connect(lambda: self._set_all_features(False))
        feature_buttons.addWidget(enable_all_button); feature_buttons.addWidget(disable_all_button); feature_layout.addLayout(feature_buttons)
        feature_side.addWidget(feature_group, 1)
        self._feature_status = QLabel("Checked features are active.", objectName="subtle"); self._feature_status.setWordWrap(True); feature_side.addWidget(self._feature_status)
        self._view = QLabel("Waiting for camera frames…"); self._view.setAlignment(Qt.AlignmentFlag.AlignCenter); self._view.setStyleSheet("background:#101820;color:#d7dde8;font-size:16px;")
        self._view.installEventFilter(self)
        self._event_log = QTableWidget(0,6); self._event_log.setHorizontalHeaderLabels(["Time","Event","Status","Confidence","Details","Evidence"]); self._event_log.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self._event_log.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self._event_log.setAlternatingRowColors(True); self._event_log.verticalHeader().setVisible(False)
        self._event_log.cellDoubleClicked.connect(lambda row, _column: self._open_evidence(row))
        self._event_log.cellClicked.connect(lambda row, column: self._open_evidence(row) if column == 5 else None)
        header = self._event_log.horizontalHeader(); header.setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch); header.setSectionResizeMode(5,QHeaderView.ResizeMode.ResizeToContents)
        for column in range(4): header.setSectionResizeMode(column,QHeaderView.ResizeMode.ResizeToContents)
        log_panel = QFrame(); log_layout = QVBoxLayout(log_panel); log_layout.setContentsMargins(0, 0, 0, 0); log_layout.setSpacing(6)
        log_title = QLabel("EVENT LOG"); log_title.setStyleSheet("font-weight:700;color:#34495e")
        log_actions = QHBoxLayout(); log_actions.addWidget(log_title); log_actions.addStretch(1)
        clear_log_button = QPushButton("Clear log"); clear_log_button.clicked.connect(self._clear_log)
        export_log_button = QPushButton("Export log"); export_log_button.clicked.connect(self._export_log)
        log_actions.addWidget(clear_log_button); log_actions.addWidget(export_log_button); log_layout.addLayout(log_actions); log_layout.addWidget(self._event_log)
        video_panel = QFrame()
        video_layout = QVBoxLayout(video_panel)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(6)
        video_layout.addWidget(self._view, 1)
        seek_row = QHBoxLayout()
        seek_row.setContentsMargins(8, 0, 8, 0)
        seek_row.addWidget(self._seek_slider, 1)
        seek_row.addWidget(self._seek_time)
        video_layout.addLayout(seek_row)
        playback_buttons = QHBoxLayout()
        playback_buttons.setContentsMargins(8, 0, 8, 6)
        playback_buttons.setSpacing(8)
        for button in (self._previous_video_button, self._play_button, self._pause_button, self._stop_button, self._next_video_button):
            playback_buttons.addWidget(button, 1)
        video_layout.addLayout(playback_buttons)
        right = QSplitter(Qt.Orientation.Vertical); right.addWidget(video_panel); right.addWidget(log_panel); right.setStretchFactor(0,3); right.setStretchFactor(1,2); right.setSizes([max(300,height-300),280])
        root = QFrame(); root_layout = QHBoxLayout(root); root_layout.setContentsMargins(0, 0, 0, 0); root_layout.setSpacing(0)
        root_layout.addWidget(sidebar); root_layout.addWidget(right, 1); self.setCentralWidget(root)
        for button in self.findChildren(QPushButton):
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        for button in (
            self._previous_image_button,
            self._next_image_button,
            self._previous_video_button,
            self._next_video_button,
            self._play_button,
            self._pause_button,
            self._stop_button,
            enable_all_button,
            disable_all_button,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._status = QStatusBar(); self.setStatusBar(self._status); self._status.showMessage("Connecting to camera…")
        self._processing_error.connect(lambda error: self._status.showMessage(f"Processing error: {error}"))
        self._evidence_loaded.connect(self._show_evidence_dialog)
        self._evidence_failed.connect(lambda error: self._status.showMessage(f"Evidence error: {error}"))
        self._timer = QTimer(self); self._timer.setInterval(max(16,refresh_interval_ms)); self._timer.timeout.connect(self._update_frame)
        self._processing_thread = threading.Thread(target=self._processing_loop, name="live-view-processing", daemon=True)
        self._processing_thread.start()
        if source_type == "usb" and self._usb_camera_provider is not None:
            QTimer.singleShot(0, self._refresh_usb_cameras)
    def _show_alert_status(self, message: str) -> None:
        self._alert_preferences_status.setText(message)
        self._status.showMessage(message)
    def _save_alert_preferences(self, _checked: bool | None = None) -> None:
        if self._alert_preferences_changer is None:
            return
        preferences = {
            "email": {
                "enabled": self._email_alert_enabled.isChecked(),
                "recipients": self._email_recipients.text().strip(),
            },
            "whatsapp": {
                "enabled": self._whatsapp_alert_enabled.isChecked(),
                "mobile_number": self._whatsapp_mobile.text().strip(),
            },
        }
        error = self._alert_preferences_changer(preferences)
        if error:
            with QSignalBlocker(self._email_alert_enabled):
                self._email_alert_enabled.setChecked(
                    self._saved_alert_preferences["email"]["enabled"]
                )
            with QSignalBlocker(self._whatsapp_alert_enabled):
                self._whatsapp_alert_enabled.setChecked(
                    self._saved_alert_preferences["whatsapp"]["enabled"]
                )
            self._show_alert_status(error)
            return
        self._saved_alert_preferences = preferences
        self._show_alert_status("Alert settings saved.")
    def start(self) -> None: self._play()
    def stop(self) -> None:
        self._processing_enabled.clear()
        self._timer.stop()
    def closeEvent(self,event: Any) -> None:
        """Close the entire edge application from the title-bar close button."""
        self.stop()
        self._processing_shutdown.set()
        event.accept()
        application = QApplication.instance()
        if application is not None:
            application.quit()
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self._view
            and event.type() == QEvent.Type.Wheel
            and self._active_source_type in {"image", "video"}
        ):
            delta = event.angleDelta().y()
            if delta:
                factor = 1.15 if delta > 0 else 1 / 1.15
                self._image_zoom = min(5.0, max(0.5, self._image_zoom * factor))
                if self._image_zoom <= 1.0:
                    self._image_pan = QPoint(0, 0)
                self._render_display_pixmap()
                self._status.showMessage(f"View zoom: {self._image_zoom:.2f}x")
            event.accept()
            return True
        if watched is self._view and self._active_source_type in {"image", "video"}:
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and self._image_zoom > 1.0 and self._active_source_type == "image":
                self._image_dragging = True
                self._image_drag_position = event.position().toPoint()
                self._view.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return True
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and self._active_source_type == "video":
                self._video_click_pending = True
                self._image_dragging = self._image_zoom > 1.0
                self._image_drag_position = event.position().toPoint()
                if self._image_dragging:
                    self._view.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return True
            if event.type() == QEvent.Type.MouseMove and self._video_click_pending:
                if (event.position().toPoint() - self._image_drag_position).manhattanLength() > 5:
                    self._video_click_pending = False
            if event.type() == QEvent.Type.MouseMove and self._image_dragging:
                position = event.position().toPoint()
                self._image_pan += position - self._image_drag_position
                self._image_drag_position = position
                self._render_display_pixmap()
                event.accept()
                return True
            if event.type() == QEvent.Type.MouseButtonRelease and self._video_click_pending:
                self._video_click_pending = False
                self._image_dragging = False
                self._view.setCursor(
                    Qt.CursorShape.OpenHandCursor if self._image_zoom > 1.0 else Qt.CursorShape.ArrowCursor
                )
                if self._processing_enabled.is_set():
                    self._pause()
                else:
                    self._play()
                event.accept()
                return True
            if event.type() == QEvent.Type.MouseButtonRelease and self._image_dragging:
                self._image_dragging = False
                self._view.setCursor(Qt.CursorShape.OpenHandCursor)
                event.accept()
                return True
        return super().eventFilter(watched, event)
    def _browse_video(self) -> None:
        path,_=QFileDialog.getOpenFileName(self,"Select recorded video",filter="Video files (*.mp4 *.avi *.mkv *.mov);;All files (*)")
        if path:
            self._file_radio.setChecked(True)
            self._file_path.setText(path)
            self._apply_source()
    def _browse_image(self) -> None:
        path,_=QFileDialog.getOpenFileName(self,"Select still image",filter="Image files (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff);;All files (*)")
        if path:
            self._image_radio.setChecked(True)
            self._image_path.setText(path)
            self._apply_source()
    def _navigate_folder_source(self, source_type: str, direction: int) -> None:
        if source_type == "image":
            path_field = self._image_path
            radio = self._image_radio
            extensions = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
        else:
            path_field = self._file_path
            radio = self._file_radio
            extensions = {".mp4", ".avi", ".mkv", ".mov", ".m4v", ".webm"}
        current = Path(path_field.text().strip()).expanduser()
        if not current.is_file():
            self._source_status.setText(f"Select a valid {source_type} file first.")
            return
        siblings = sorted(
            (
                candidate
                for candidate in current.parent.iterdir()
                if candidate.is_file() and candidate.suffix.casefold() in extensions
            ),
            key=lambda candidate: candidate.name.casefold(),
        )
        if not siblings:
            self._source_status.setText(f"No supported {source_type} files found in {current.parent}.")
            return
        current_resolved = current.resolve()
        current_index = next(
            (index for index, candidate in enumerate(siblings) if candidate.resolve() == current_resolved),
            0,
        )
        selected = siblings[(current_index + direction) % len(siblings)]
        radio.setChecked(True)
        path_field.setText(str(selected))
        self._apply_source()
    def _apply_source(self) -> None:
        source_type = self._selected_source_type()
        if source_type == "usb":
            source_value = str(self._usb_list.currentData()) if self._usb_list.currentData() is not None else ""
        elif source_type == "rtsp":
            source_value = self._rtsp_url.text().strip()
        elif source_type == "video":
            source_value = self._file_path.text().strip()
        else:
            source_value = self._image_path.text().strip()
        if not source_value:
            self._source_status.setText(f"Select a valid {source_type} source.")
            return
        if (
            source_type == self._active_source_type
            and source_value == self._active_source_value
        ):
            self._play()
            return
        error=self._source_changer(source_type, source_value); self._source_status.setText(error or "Camera source applied and saved.")
        if error is None:
            self._active_source_type = source_type
            self._active_source_value = source_value
            self._image_zoom = 1.0
            self._image_pan = QPoint(0, 0)
            self._image_dragging = False
            self._video_click_pending = False
            self._play()
    def _selected_source_type(self) -> str:
        checked = self._source_buttons.checkedButton()
        return str(checked.property("source_type")) if checked is not None else "rtsp"
    def _source_radio_selected(self) -> None:
        if self._selected_source_type() != "usb":
            self._apply_source()
    def _update_source_controls(self) -> None:
        source_type = self._selected_source_type()
        self._usb_list.setEnabled(source_type == "usb"); self._refresh_usb_button.setEnabled(source_type == "usb")
        self._rtsp_url.setEnabled(source_type == "rtsp")
        self._file_path.setEnabled(source_type == "video"); self._browse_button.setEnabled(source_type == "video")
        self._previous_video_button.setEnabled(source_type == "video"); self._next_video_button.setEnabled(source_type == "video")
        self._image_path.setEnabled(source_type == "image"); self._browse_image_button.setEnabled(source_type == "image")
        self._previous_image_button.setEnabled(source_type == "image"); self._next_image_button.setEnabled(source_type == "image")
        if (
            source_type == "usb"
            and self._usb_camera_provider is not None
            and hasattr(self, "_source_status")
        ):
            self._refresh_usb_cameras()
    def _populate_usb_cameras(self, cameras: list[tuple[str, int]], selected_value: str | None = None) -> None:
        self._usb_list.clear()
        for label, index in cameras:
            self._usb_list.addItem(label, index)
        if selected_value is not None and self._usb_list.findData(int(selected_value)) < 0:
            self._usb_list.addItem(f"Configured USB Camera {selected_value}", int(selected_value))
        if selected_value is not None:
            self._usb_list.setCurrentIndex(max(0, self._usb_list.findData(int(selected_value))))
        if self._usb_list.count() == 0:
            self._usb_list.addItem("No USB cameras found", None)
    def _refresh_usb_cameras(self) -> None:
        if self._usb_camera_provider is None or self._usb_scan_in_progress:
            return
        self._usb_scan_in_progress = True
        self._refresh_usb_button.setEnabled(False)
        self._source_status.setText("Searching for USB cameras...")

        def scan() -> None:
            try:
                cameras = self._usb_camera_provider()
                self._usb_scan_signals.completed.emit(cameras)
            except Exception as error:
                self._usb_scan_signals.failed.emit(str(error))

        threading.Thread(target=scan, name="usb-camera-scan", daemon=True).start()

    def _usb_scan_completed(self, cameras: object) -> None:
        selected = self._usb_list.currentData()
        available_cameras = list(cameras)
        available_indexes = {index for _, index in available_cameras}
        self._populate_usb_cameras(
            available_cameras,
            str(selected) if selected in available_indexes else None,
        )
        self._usb_scan_in_progress = False
        self._refresh_usb_button.setEnabled(self._selected_source_type() == "usb")
        count = sum(
            self._usb_list.itemData(i) is not None
            for i in range(self._usb_list.count())
        )
        self._source_status.setText(f"Found {count} USB camera(s).")
        if count and self._selected_source_type() == "usb":
            self._apply_source()

    def _usb_scan_failed(self, error: str) -> None:
        self._usb_scan_in_progress = False
        self._refresh_usb_button.setEnabled(self._selected_source_type() == "usb")
        self._source_status.setText(f"Could not search for USB cameras: {error}")
    @staticmethod
    def _format_video_time(seconds: float) -> str:
        seconds = max(0, int(seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"

    def _refresh_seek_bar(self) -> None:
        position, count, fps = self._playback_position_provider() if self._playback_position_provider else (0, 0, 0.0)
        enabled = self._active_source_type == "video" and count > 0 and self._video_seeker is not None
        self._seek_slider.setEnabled(enabled)
        if self._seek_slider.isSliderDown():
            return
        with QSignalBlocker(self._seek_slider):
            self._seek_slider.setRange(0, max(0, count - 1))
            self._seek_slider.setValue(position)
        self._show_seek_time(position, count, fps)

    def _show_seek_time(self, position: int, count: int, fps: float) -> None:
        self._seek_time.setText(f"{self._format_video_time(position / fps)} / {self._format_video_time(count / fps)}" if fps > 0 else "--:-- / --:--")

    def _seek_value_changed(self, value: int) -> None:
        if self._playback_position_provider:
            _, count, fps = self._playback_position_provider()
            self._show_seek_time(value, count, fps)
        if not self._seek_slider.isSliderDown():
            self._seek_video()

    def _seek_video(self) -> None:
        if self._video_seeker is None or not self._seek_slider.isEnabled():
            return
        self._seek_generation += 1
        success, frame = self._video_seeker(self._seek_slider.value())
        if not success or frame is None:
            self._source_status.setText("Could not seek to the selected video position.")
            return
        with self._frame_lock:
            self._seek_generation += 1
            self._latest_processed_frame = frame
            self._processed_sequence += 1
        self._update_frame()

    def _play(self) -> None:
        error = self._playback_controller("play") if self._playback_controller is not None else None
        if error:
            self._source_status.setText(error); return
        self._refresh_seek_bar()
        self._processing_enabled.set()
        self._timer.start(); self._source_status.setText("Playing live source.")
    def _pause(self) -> None:
        self._processing_enabled.clear(); self._timer.stop(); self._source_status.setText("Playback paused.")
    def _stop_playback(self) -> None:
        self._processing_enabled.clear(); self._timer.stop()
        error = self._playback_controller("stop") if self._playback_controller is not None else None
        self._refresh_seek_bar()
        self._view.clear(); self._view.setText("Playback stopped")
        self._source_status.setText(error or "Playback stopped.")
    def _toggle_feature(self, feature_key: str, enabled: bool) -> None:
        if self._feature_changer is None:
            return
        error = self._feature_changer(feature_key, enabled)
        if error:
            checkbox = self._feature_checks[feature_key]
            with QSignalBlocker(checkbox):
                checkbox.setChecked(not enabled)
            self._feature_status.setText(error)
            return
        state = "enabled" if enabled else "bypassed"
        self._feature_status.setText(f"{self._feature_checks[feature_key].text()} {state}.")
    def _set_all_features(self, enabled: bool) -> None:
        for checkbox in self._feature_checks.values():
            checkbox.setChecked(enabled)
        enabled_count = sum(checkbox.isChecked() for checkbox in self._feature_checks.values())
        total_count = len(self._feature_checks)
        if enabled and enabled_count != total_count:
            self._feature_status.setText(f"Enabled {enabled_count} of {total_count} features; check detector loading errors.")
        else:
            action = "enabled" if enabled else "bypassed"
            self._feature_status.setText(f"All available detection features {action}.")
    def add_alert(self,alert: dict[str,Any]) -> None:
        self._alert_requested.emit(alert)
    def load_alert_history(self, records: list[dict[str, Any]]) -> None:
        """Queue newest-first persisted records into the local event table."""
        for record in reversed(records):
            self.add_alert(
                {
                    "timestamp": record.get("timestamp", ""),
                    "event_id": record.get("event_id", ""),
                    "event_type": record.get("event_type", "Unknown"),
                    "status": record.get("status", "UNKNOWN"),
                    "confidence": record.get("confidence"),
                    "comments": record.get("details") or "—",
                    "evidence_path": record.get("evidence_path"),
                    "evidence_url": record.get("evidence_url"),
                }
            )
    def _append_alert(self,alert: dict[str,Any]) -> None:
        confidence=alert.get("confidence"); has_evidence=bool(alert.get("event_id") or alert.get("evidence_url") or alert.get("evidence_path")); row=[str(alert.get("timestamp","")),str(alert.get("event_type","Unknown")),str(alert.get("status","UNKNOWN")),f"{float(confidence)*100:.1f}%" if isinstance(confidence,(int,float)) else "—",str(alert.get("comments") or alert.get("remarks") or "—"),"View" if has_evidence else "—"]
        self._event_log.insertRow(0)
        for column,value in enumerate(row): item=QTableWidgetItem(value); item.setToolTip("Click to view evidence" if column == 5 and has_evidence else value); item.setData(Qt.ItemDataRole.UserRole, dict(alert)); self._event_log.setItem(0,column,item)
        while self._event_log.rowCount()>100: self._event_log.removeRow(self._event_log.rowCount()-1)
    def _open_evidence(self, row: int) -> None:
        if self._evidence_loader is None:
            self._status.showMessage("Evidence viewer is not configured.")
            return
        item = self._event_log.item(row, 0)
        record = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(record, dict) or not (
            record.get("event_id") or record.get("evidence_url") or record.get("evidence_path")
        ):
            self._status.showMessage("No evidence is available for this alert.")
            return
        self._status.showMessage("Loading alert evidence...")
        def load() -> None:
            try:
                image_data = self._evidence_loader(record)
                title = f"Evidence — {record.get('event_type', 'Alert')}"
                self._evidence_loaded.emit(image_data, title)
            except Exception as error:
                self._evidence_failed.emit(str(error))
        threading.Thread(target=load, name="evidence-preview-loader", daemon=True).start()
    def _show_evidence_dialog(self, image_data: bytes, title: str) -> None:
        pixmap = QPixmap()
        if not pixmap.loadFromData(image_data):
            self._evidence_failed.emit("Stored evidence is not a readable image.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(min(1100, pixmap.width() + 40), min(800, pixmap.height() + 90))
        layout = QVBoxLayout(dialog)
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image_label.setPixmap(pixmap)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(image_label)
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        self._status.showMessage("Evidence loaded.")
        dialog.exec()
    def _clear_log(self) -> None:
        self._event_log.setRowCount(0)
        self._status.showMessage("Local event log cleared.", 5000)
    def _export_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export event log",
            "visualai-event-log.csv",
            "CSV files (*.csv);;All files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as export_file:
                writer = csv.writer(export_file)
                writer.writerow(
                    self._event_log.horizontalHeaderItem(column).text()
                    for column in range(self._event_log.columnCount())
                )
                for row in range(self._event_log.rowCount()):
                    writer.writerow(
                        self._event_log.item(row, column).text()
                        if self._event_log.item(row, column) is not None
                        else ""
                        for column in range(self._event_log.columnCount())
                    )
        except OSError as error:
            self._status.showMessage(f"Could not export event log: {error}", 8000)
            return
        self._status.showMessage(f"Event log exported to {path}", 8000)
    def _processing_loop(self) -> None:
        while not self._processing_shutdown.is_set():
            if not self._processing_enabled.wait(timeout=0.1):
                continue
            try:
                generation = self._seek_generation
                success, frame = self._frame_provider()
                if not success or frame is None:
                    self._processing_shutdown.wait(0.01)
                    continue
                frame = self._frame_processor(frame)
                if frame is None:
                    continue
                if not self._processing_enabled.is_set() or generation != self._seek_generation:
                    continue
                with self._frame_lock:
                    if generation != self._seek_generation:
                        continue
                    self._latest_processed_frame = frame
                    self._processed_sequence += 1
            except Exception as error:
                self._processing_error.emit(str(error))
                self._processing_shutdown.wait(0.05)

    def _render_display_pixmap(self) -> None:
        if self._current_display_pixmap is None:
            return
        view_size = self._view.size()
        target_width = max(1, int(view_size.width() * self._image_zoom))
        target_height = max(1, int(view_size.height() * self._image_zoom))
        scaled = self._current_display_pixmap.scaled(
            target_width,
            target_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if self._image_zoom > 1.0:
            crop_width = min(view_size.width(), scaled.width())
            crop_height = min(view_size.height(), scaled.height())
            overflow_x = max(0, scaled.width() - crop_width)
            overflow_y = max(0, scaled.height() - crop_height)
            pan_x = max(-overflow_x // 2, min(overflow_x // 2, self._image_pan.x()))
            pan_y = max(-overflow_y // 2, min(overflow_y // 2, self._image_pan.y()))
            self._image_pan = QPoint(pan_x, pan_y)
            scaled = scaled.copy(
                overflow_x // 2 - pan_x,
                overflow_y // 2 - pan_y,
                crop_width,
                crop_height,
            )
            self._view.setCursor(Qt.CursorShape.OpenHandCursor if not self._image_dragging else Qt.CursorShape.ClosedHandCursor)
        else:
            self._image_pan = QPoint(0, 0)
            self._view.unsetCursor()
        self._view.setPixmap(scaled)

    def _update_frame(self) -> None:
        self._refresh_seek_bar()
        try:
            with self._frame_lock:
                if self._processed_sequence == self._displayed_sequence:
                    return
                frame = self._latest_processed_frame
                self._displayed_sequence = self._processed_sequence
            if frame is None:
                return
            rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB); height,width,channels=rgb.shape; self._current_display_pixmap=QPixmap.fromImage(QImage(rgb.data,width,height,channels*width,QImage.Format.Format_RGB888).copy()); self._render_display_pixmap(); self._status.showMessage("Live")
        except Exception as error: self._status.showMessage(f"Live-view error: {error}")

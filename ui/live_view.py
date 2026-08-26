"""Corporate Qt edge dashboard for live video and local event logs."""
from __future__ import annotations
import csv
import threading
from collections.abc import Callable
from typing import Any
import cv2
from PySide6.QtCore import QObject, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QPushButton, QRadioButton, QScrollArea, QSplitter, QStatusBar, QTableWidget, QTableWidgetItem, QVBoxLayout

FrameProvider = Callable[[], tuple[bool, Any]]
FrameProcessor = Callable[[Any], Any]
SourceChanger = Callable[[str, str], str | None]
FeatureChanger = Callable[[str, bool], str | None]
PlaybackController = Callable[[str], str | None]
UsbCameraProvider = Callable[[], list[tuple[str, int]]]


class _UsbScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)

class LiveViewWindow(QMainWindow):
    """Display an OpenCV feed, source controls, and newest-first edge alerts."""
    _alert_requested = Signal(object)
    _processing_error = Signal(str)
    def __init__(self, frame_provider: FrameProvider, frame_processor: FrameProcessor, *, source_type: str, source_value: str, source_changer: SourceChanger, usb_cameras: list[tuple[str, int]] | None = None, usb_camera_provider: UsbCameraProvider | None = None, playback_controller: PlaybackController | None = None, saved_rtsp_url: str = "", saved_file_path: str = "", saved_usb_index: str = "0", detection_features: dict[str, tuple[str, bool]] | None = None, feature_changer: FeatureChanger | None = None, title: str = "VisualAI Edge", width: int = 1200, height: int = 760, refresh_interval_ms: int = 1) -> None:
        super().__init__()
        self._frame_provider, self._frame_processor, self._source_changer = frame_provider, frame_processor, source_changer
        self._feature_changer = feature_changer
        self._usb_camera_provider = usb_camera_provider
        self._usb_scan_in_progress = False
        self._usb_scan_signals = _UsbScanSignals(self)
        self._usb_scan_signals.completed.connect(self._usb_scan_completed)
        self._usb_scan_signals.failed.connect(self._usb_scan_failed)
        self._playback_controller = playback_controller
        self._active_source_type = source_type
        self._active_source_value = source_value
        self._processing_enabled = threading.Event()
        self._processing_shutdown = threading.Event()
        self._frame_lock = threading.Lock()
        self._latest_processed_frame: Any = None
        self._processed_sequence = 0
        self._displayed_sequence = 0
        self._alert_requested.connect(self._append_alert)
        self.setWindowTitle(title); self.resize(max(1100, width), max(620, height))
        self.setStyleSheet("QMainWindow{background:#eef2f6}QFrame#sidebar{background:#10243b}QLabel#brand{color:white;font-size:20px;font-weight:700}QLabel#subtle{color:#a9bbce;font-size:11px}QLabel#section{color:#dce8f5;font-weight:700}QLabel{color:#263648}QGroupBox{color:#dce8f5;border:1px solid #385069;border-radius:6px;margin-top:9px;padding-top:9px;font-weight:700}QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 4px}QCheckBox,QRadioButton{color:#dce8f5;font-weight:400;padding:3px}QLineEdit,QComboBox{background:white;color:#1e293b;border:1px solid #b9c8d6;border-radius:5px;padding:7px}QComboBox QAbstractItemView{background:white;color:#1e293b;selection-background-color:#1267a8;selection-color:white;border:1px solid #b9c8d6}QPushButton{background:#1267a8;color:white;border:0;border-radius:5px;padding:9px 12px;font-weight:700}QPushButton:hover{background:#0d5790}QTableWidget{background:#fff;color:#1e293b;alternate-background-color:#f5f8fb;border:1px solid #d5dee7;gridline-color:#e2e8ef;selection-background-color:#1267a8;selection-color:white}QTableWidget::item{color:#1e293b;background:transparent}QTableWidget::item:selected{color:white;background:#1267a8}QHeaderView::section{background:#e8eef4;color:#34495e;border:0;padding:7px;font-weight:700}")
        sidebar = QFrame(objectName="sidebar"); sidebar.setFixedWidth(450); side = QVBoxLayout(sidebar); side.setContentsMargins(22,24,22,20); side.setSpacing(12)
        side.addWidget(QLabel("VISUALAI EDGE", objectName="brand")); side.addWidget(QLabel("JUTEMILL / LIVE OPERATIONS", objectName="subtle")); side.addSpacing(12)
        source_group = QGroupBox("CAMERA SOURCE"); source_layout = QVBoxLayout(source_group)
        self._source_buttons = QButtonGroup(self); self._source_buttons.setExclusive(True)
        self._usb_radio = QRadioButton("USB"); self._rtsp_radio = QRadioButton("RTSP Camera"); self._file_radio = QRadioButton("File")
        for button, value in ((self._usb_radio, "usb"), (self._rtsp_radio, "rtsp"), (self._file_radio, "video")):
            self._source_buttons.addButton(button); button.setProperty("source_type", value); button.toggled.connect(self._update_source_controls); button.clicked.connect(self._source_radio_selected)
        self._usb_list = QComboBox()
        self._usb_list.activated.connect(lambda _index: self._apply_source())
        self._refresh_usb_button = QPushButton("Refresh"); self._refresh_usb_button.clicked.connect(self._refresh_usb_cameras)
        usb_row = QHBoxLayout(); usb_row.addWidget(self._usb_radio); usb_row.addWidget(self._usb_list, 1); usb_row.addWidget(self._refresh_usb_button); source_layout.addLayout(usb_row)
        self._rtsp_url = QLineEdit(source_value if source_type == "rtsp" else saved_rtsp_url); self._rtsp_url.setPlaceholderText("rtsp://user:password@camera/stream")
        self._rtsp_url.editingFinished.connect(self._apply_source)
        rtsp_row = QHBoxLayout(); rtsp_row.addWidget(self._rtsp_radio); rtsp_row.addWidget(self._rtsp_url, 1); source_layout.addLayout(rtsp_row)
        side.addWidget(source_group)

        file_group = QGroupBox("FILE SOURCE"); file_layout = QVBoxLayout(file_group)
        self._file_path = QLineEdit(source_value if source_type == "video" else saved_file_path); self._file_path.setPlaceholderText("Recorded video file"); self._file_path.setReadOnly(True)
        self._browse_button = QPushButton("Browse"); self._browse_button.clicked.connect(self._browse_video)
        file_row = QHBoxLayout(); file_row.addWidget(self._file_radio); file_row.addWidget(self._file_path, 1); file_row.addWidget(self._browse_button); file_layout.addLayout(file_row)
        self._populate_usb_cameras(usb_cameras or [], source_value if source_type == "usb" else saved_usb_index)
        {"usb": self._usb_radio, "rtsp": self._rtsp_radio, "video": self._file_radio}.get(source_type, self._rtsp_radio).setChecked(True)
        playback_buttons = QHBoxLayout()
        self._play_button = QPushButton("Play"); self._play_button.clicked.connect(self._play)
        self._pause_button = QPushButton("Pause"); self._pause_button.clicked.connect(self._pause)
        self._stop_button = QPushButton("Stop"); self._stop_button.clicked.connect(self._stop_playback)
        playback_buttons.addWidget(self._play_button); playback_buttons.addWidget(self._pause_button); playback_buttons.addWidget(self._stop_button); file_layout.addLayout(playback_buttons)
        side.addWidget(file_group)
        self._source_status = QLabel("Ready", objectName="subtle"); self._source_status.setWordWrap(True); side.addWidget(self._source_status)
        self._feature_checks: dict[str, QCheckBox] = {}
        feature_group = QGroupBox("AI DETECTION FEATURES"); feature_layout = QVBoxLayout(feature_group)
        for feature_key, (feature_label, enabled) in (detection_features or {}).items():
            checkbox = QCheckBox(feature_label); checkbox.setChecked(enabled)
            checkbox.toggled.connect(lambda checked, key=feature_key: self._toggle_feature(key, checked))
            self._feature_checks[feature_key] = checkbox; feature_layout.addWidget(checkbox)
        feature_buttons = QHBoxLayout()
        enable_all_button = QPushButton("Enable all"); enable_all_button.clicked.connect(lambda: self._set_all_features(True))
        disable_all_button = QPushButton("Disable all"); disable_all_button.clicked.connect(lambda: self._set_all_features(False))
        feature_buttons.addWidget(enable_all_button); feature_buttons.addWidget(disable_all_button); feature_layout.addLayout(feature_buttons)
        side.addWidget(feature_group)
        self._feature_status = QLabel("Checked features are active.", objectName="subtle"); self._feature_status.setWordWrap(True); side.addWidget(self._feature_status)
        side.addStretch(1); side.addWidget(QLabel("LIVE EDGE CONSOLE", objectName="subtle"))
        self._view = QLabel("Waiting for camera frames…"); self._view.setAlignment(Qt.AlignmentFlag.AlignCenter); self._view.setStyleSheet("background:#101820;color:#d7dde8;font-size:16px;")
        self._event_log = QTableWidget(0,5); self._event_log.setHorizontalHeaderLabels(["Time","Event","Status","Confidence","Details"]); self._event_log.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self._event_log.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows); self._event_log.setAlternatingRowColors(True); self._event_log.verticalHeader().setVisible(False)
        header = self._event_log.horizontalHeader(); header.setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch)
        for column in range(4): header.setSectionResizeMode(column,QHeaderView.ResizeMode.ResizeToContents)
        log_panel = QFrame(); log_layout = QVBoxLayout(log_panel); log_layout.setContentsMargins(0, 0, 0, 0); log_layout.setSpacing(6)
        log_title = QLabel("EVENT LOG"); log_title.setStyleSheet("font-weight:700;color:#34495e")
        log_actions = QHBoxLayout(); log_actions.addWidget(log_title); log_actions.addStretch(1)
        clear_log_button = QPushButton("Clear log"); clear_log_button.clicked.connect(self._clear_log)
        export_log_button = QPushButton("Export log"); export_log_button.clicked.connect(self._export_log)
        log_actions.addWidget(clear_log_button); log_actions.addWidget(export_log_button); log_layout.addLayout(log_actions); log_layout.addWidget(self._event_log)
        right = QSplitter(Qt.Orientation.Vertical); right.addWidget(self._view); right.addWidget(log_panel); right.setStretchFactor(0,3); right.setStretchFactor(1,2); right.setSizes([max(300,height-300),280])
        sidebar_scroll = QScrollArea(); sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame); sidebar_scroll.setWidgetResizable(True); sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); sidebar_scroll.setFixedWidth(470); sidebar_scroll.setStyleSheet("QScrollArea{background:#10243b;border:0}"); sidebar_scroll.setWidget(sidebar)
        root = QSplitter(Qt.Orientation.Horizontal); root.setHandleWidth(0); root.addWidget(sidebar_scroll); root.addWidget(right); root.setStretchFactor(1,1); self.setCentralWidget(root)
        self._status = QStatusBar(); self.setStatusBar(self._status); self._status.showMessage("Connecting to camera…")
        self._processing_error.connect(lambda error: self._status.showMessage(f"Processing error: {error}"))
        self._timer = QTimer(self); self._timer.setInterval(max(16,refresh_interval_ms)); self._timer.timeout.connect(self._update_frame)
        self._processing_thread = threading.Thread(target=self._processing_loop, name="live-view-processing", daemon=True)
        self._processing_thread.start()
        if source_type == "usb" and self._usb_camera_provider is not None:
            QTimer.singleShot(0, self._refresh_usb_cameras)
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
    def _browse_video(self) -> None:
        path,_=QFileDialog.getOpenFileName(self,"Select recorded video",filter="Video files (*.mp4 *.avi *.mkv *.mov);;All files (*)")
        if path:
            self._file_radio.setChecked(True)
            self._file_path.setText(path)
            self._apply_source()
    def _apply_source(self) -> None:
        source_type = self._selected_source_type()
        if source_type == "usb":
            source_value = str(self._usb_list.currentData()) if self._usb_list.currentData() is not None else ""
        elif source_type == "rtsp":
            source_value = self._rtsp_url.text().strip()
        else:
            source_value = self._file_path.text().strip()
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
    def _play(self) -> None:
        error = self._playback_controller("play") if self._playback_controller is not None else None
        if error:
            self._source_status.setText(error); return
        self._processing_enabled.set()
        self._timer.start(); self._source_status.setText("Playing live source.")
    def _pause(self) -> None:
        self._processing_enabled.clear(); self._timer.stop(); self._source_status.setText("Playback paused.")
    def _stop_playback(self) -> None:
        self._processing_enabled.clear(); self._timer.stop()
        error = self._playback_controller("stop") if self._playback_controller is not None else None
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
    def _append_alert(self,alert: dict[str,Any]) -> None:
        confidence=alert.get("confidence"); row=[str(alert.get("timestamp","")),str(alert.get("event_type","Unknown")),str(alert.get("status","UNKNOWN")),f"{float(confidence)*100:.1f}%" if isinstance(confidence,(int,float)) else "—",str(alert.get("comments") or alert.get("remarks") or "—")]
        self._event_log.insertRow(0)
        for column,value in enumerate(row): item=QTableWidgetItem(value); item.setToolTip(value); self._event_log.setItem(0,column,item)
        while self._event_log.rowCount()>100: self._event_log.removeRow(self._event_log.rowCount()-1)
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
                success, frame = self._frame_provider()
                if not success or frame is None:
                    self._processing_shutdown.wait(0.01)
                    continue
                frame = self._frame_processor(frame)
                if frame is None:
                    continue
                with self._frame_lock:
                    self._latest_processed_frame = frame
                    self._processed_sequence += 1
            except Exception as error:
                self._processing_error.emit(str(error))
                self._processing_shutdown.wait(0.05)

    def _update_frame(self) -> None:
        try:
            with self._frame_lock:
                if self._processed_sequence == self._displayed_sequence:
                    return
                frame = self._latest_processed_frame
                self._displayed_sequence = self._processed_sequence
            if frame is None:
                return
            rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB); height,width,channels=rgb.shape; pixmap=QPixmap.fromImage(QImage(rgb.data,width,height,channels*width,QImage.Format.Format_RGB888)); self._view.setPixmap(pixmap.scaled(self._view.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); self._status.showMessage("Live")
        except Exception as error: self._status.showMessage(f"Live-view error: {error}")

"""Modern glassmorphic UI with proper threading, visualizations, and overflow-safe layout."""
import logging
import re
import time
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
from PySide6.QtCore import Qt, Signal, QObject, QThread, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from engine.song_recognizer import SongRecognizer
from music.datasets import DatasetManager
from music.importers import import_music, learn_chord_transitions
from music.library import MusicLibrary
from music.melody_fingerprint import MelodyFingerprinter
from ui.dialogs import AudioSettingsDialog, LibraryBrowserDialog
from ui.settings import get_settings
from ui.theme import (
    GlassBackdropWidget,
    GlassCard,
    GlassCheckBox,
    GlassComboBox,
    GlassPill,
    build_app_stylesheet,
)
from ui.visualizations import (
    KeyIndicatorWidget,
    LevelMeterWidget,
    PerformanceMonitor,
    PitchGraphWidget,
    TempoIndicatorWidget,
    WaveformWidget,
)

logger = logging.getLogger(__name__)

GENRES = [
    "Auto", "Pop", "Rock", "Jazz", "Blues", "R&B / Soul", "Afrobeats",
    "Highlife", "Reggae", "Country", "Folk", "Classical", "Gospel / Worship",
]
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


class Bridge(QObject):
    """Thread-safe bridge for audio callback to UI thread."""
    update = Signal(object, object)


class ImportWorker(QThread):
    """Background worker for music file import."""

    progress = Signal(str)
    finished = Signal(object, object)

    def __init__(
        self,
        file_path: str,
        library: Optional[MusicLibrary] = None,
        fingerprinter: Optional[MelodyFingerprinter] = None,
        recognizer: Optional[SongRecognizer] = None,
        memory=None,
    ):
        super().__init__()
        self.file_path = file_path
        self.library = library
        self.fingerprinter = fingerprinter
        self.recognizer = recognizer
        self.memory = memory

    def run(self):
        """Import the music file."""
        try:
            self.progress.emit("Analyzing file...")
            representation = import_music(self.file_path)

            if self.library:
                self.progress.emit("Saving to library...")
                entry_id = self.library.add(
                    representation["title"],
                    self.file_path,
                    representation["file_format"],
                    representation,
                )
                representation["entry_id"] = entry_id
                if (
                    self.fingerprinter
                    and representation.get("file_format") in ("MIDI", "PDF")
                ):
                    try:
                        count = self.fingerprinter.fingerprint_song(
                            entry_id,
                            representation.get("melody", []),
                            confidence=representation.get("confidence", 1.0),
                        )
                        representation["fingerprint_count"] = count
                        representation["recognition_ready"] = count > 0
                        if self.recognizer:
                            self.recognizer.refresh_index()
                    except Exception as exc:
                        logger.exception("Could not index MIDI melody for recognition")
                        representation["recognition_index_error"] = str(exc)

            if self.memory is not None:
                try:
                    learned = learn_chord_transitions(self.memory, representation)
                    representation["learned_transitions"] = learned
                except Exception as exc:
                    logger.warning("Could not learn chord transitions from import: %s", exc)

            self.finished.emit(representation, None)

        except Exception as exc:
            logger.error(f"Import failed: {exc}")
            self.finished.emit(None, str(exc))


class MainWindow(QMainWindow):
    """Modern glassmorphic main window with overflow-safe responsive layout."""

    def __init__(
        self,
        listener,
        brain,
        synth,
        library=None,
        fingerprinter=None,
        recognizer=None,
    ):
        super().__init__()
        self.listener = listener
        self.brain = brain
        self.synth = synth
        self.library = library
        self.fingerprinter = fingerprinter
        self.song_recognizer = recognizer
        if self.song_recognizer and not getattr(self.listener, "recognizer", None):
            self.listener.recognizer = self.song_recognizer

        # Settings
        self.settings = get_settings()

        # Thread safety
        self.bridge = Bridge()
        self.bridge.update.connect(self.update_display)

        # State
        self._is_listening = False
        self._import_worker: Optional[ImportWorker] = None
        self._last_pdf_entry_id = None
        self._chord_history: list[str] = []
        self._frame_count = 0
        self._start_time = 0

        # Window setup
        self.setWindowTitle("SmartAccompanist — Studio Console")
        self.setStyleSheet(build_app_stylesheet())

        width = max(1000, int(self.settings.get("ui.window_width", 1280)))
        height = max(700, int(self.settings.get("ui.window_height", 820)))
        self.resize(width, height)
        self.setMinimumSize(1000, 700)

        # Menu bar
        self._create_menu_bar()

        # Root atmospheric glass canvas
        root = GlassBackdropWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header
        header = self._create_header()
        main_layout.addWidget(header)

        # Main workspace container with splitter
        workspace = QWidget()
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(14, 12, 14, 12)
        workspace_layout.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(12)
        splitter.setChildrenCollapsible(False)

        # Left panel: controls & live detection
        left_panel = self._create_left_panel()
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setWidget(left_panel)
        splitter.addWidget(left_scroll)

        # Right panel: real-time visualizations
        right_panel = self._create_right_panel()
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right_scroll.setWidget(right_panel)
        splitter.addWidget(right_scroll)

        splitter.setStretchFactor(0, 13)
        splitter.setStretchFactor(1, 8)
        left_initial = int(width * 0.60)
        right_initial = max(340, width - left_initial - 40)
        splitter.setSizes([left_initial, right_initial])
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)

        workspace_layout.addWidget(splitter, 1)
        main_layout.addWidget(workspace, 1)

        # Status bar
        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Ready")

        # Apply settings
        self._apply_settings()

        # Performance monitoring timer
        self._perf_timer = QTimer(self)
        self._perf_timer.timeout.connect(self._update_performance)
        self._perf_timer.start(1000)

    def _create_menu_bar(self):
        """Create the menu bar."""
        menu_bar = self.menuBar()

        # File menu
        file_menu = menu_bar.addMenu("&File")

        import_action = QAction("&Import Music...", self)
        import_action.setShortcut(QKeySequence("Ctrl+I"))
        import_action.triggered.connect(self.import_music_file)
        file_menu.addAction(import_action)

        library_action = QAction("Browse &Library...", self)
        library_action.setShortcut(QKeySequence("Ctrl+L"))
        library_action.triggered.connect(self._show_library_browser)
        file_menu.addAction(library_action)

        export_action = QAction("&Export...", self)
        export_action.setShortcut(QKeySequence("Ctrl+E"))
        export_action.setEnabled(False)
        file_menu.addAction(export_action)

        file_menu.addSeparator()

        exit_action = QAction("E&xit", self)
        exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # Audio menu
        audio_menu = menu_bar.addMenu("&Audio")

        self.start_action = QAction("&Start Listening", self)
        self.start_action.setShortcut(QKeySequence("Ctrl+S"))
        self.start_action.triggered.connect(self.start_listening)
        audio_menu.addAction(self.start_action)

        self.stop_action = QAction("S&top Listening", self)
        self.stop_action.setShortcut(QKeySequence("Ctrl+T"))
        self.stop_action.setEnabled(False)
        self.stop_action.triggered.connect(self.stop_listening)
        audio_menu.addAction(self.stop_action)

        panic_action = QAction("&All Notes Off", self)
        panic_action.setShortcut(QKeySequence("Escape"))
        panic_action.triggered.connect(self.all_notes_off)
        audio_menu.addAction(panic_action)

        audio_menu.addSeparator()

        settings_action = QAction("Audio &Settings...", self)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        settings_action.triggered.connect(self._show_settings_dialog)
        audio_menu.addAction(settings_action)

        library_menu = menu_bar.addMenu("&Library")
        search_action = QAction("&Search Library...", self)
        search_action.setShortcut(QKeySequence("Ctrl+L"))
        search_action.triggered.connect(self._show_library_search)
        library_menu.addAction(search_action)
        datasets_action = QAction("&Dataset Catalog...", self)
        datasets_action.triggered.connect(self._show_dataset_catalog)
        library_menu.addAction(datasets_action)

        # Help menu
        help_menu = menu_bar.addMenu("&Help")

        about_action = QAction("&About", self)
        about_action.triggered.connect(self._show_about_dialog)
        help_menu.addAction(about_action)

    def _create_header(self):
        """Create the sleek top studio header bar."""
        header = QFrame()
        header.setObjectName("appHeader")
        header.setMinimumHeight(64)
        header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(14)

        brand_mark = QLabel("SA")
        brand_mark.setObjectName("brandMark")
        brand_mark.setFixedSize(38, 38)
        brand_mark.setAlignment(Qt.AlignCenter)
        layout.addWidget(brand_mark, 0, Qt.AlignVCenter)

        title_stack = QVBoxLayout()
        title_stack.setContentsMargins(0, 0, 0, 0)
        title_stack.setSpacing(1)

        title = QLabel("SmartAccompanist")
        title.setObjectName("appTitle")

        subtitle = QLabel("Real-time Harmonic Analysis & Accompaniment")
        subtitle.setObjectName("appSubtitle")

        title_stack.addWidget(title)
        title_stack.addWidget(subtitle)
        layout.addLayout(title_stack, 1)

        self._session_pill = GlassPill("Standby", variant="neutral")
        self._session_pill.setMinimumWidth(86)
        layout.addWidget(self._session_pill, 0, Qt.AlignRight | Qt.AlignVCenter)

        return header

    def _create_left_panel(self):
        """Create the left control and detection panel."""
        panel = QWidget()
        panel.setMinimumWidth(460)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout = QVBoxLayout(panel)
        layout.setSpacing(10)
        layout.setContentsMargins(2, 2, 10, 8)

        layout.addWidget(self._create_audio_section())
        layout.addWidget(self._create_music_section())

        # Side-by-side Live Detection + Chord Suggestions so both sit cleanly above the fold
        live_row = QHBoxLayout()
        live_row.setSpacing(10)
        live_row.addWidget(self._create_analysis_section(), 1)
        live_row.addWidget(self._create_chord_section(), 1)
        layout.addLayout(live_row)

        layout.addWidget(self._create_library_section())

        layout.addStretch(1)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(6, 2, 6, 0)
        self.memory_label = QLabel(f"Saved observations: {self.brain.memory.count()}")
        self.memory_label.setObjectName("footerMeta")
        self.memory_label.setWordWrap(True)
        footer_row.addWidget(self.memory_label)
        layout.addLayout(footer_row)

        return panel

    def _create_right_panel(self):
        """Create the right real-time visualization panel."""
        panel = QWidget()
        panel.setMinimumWidth(310)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout = QVBoxLayout(panel)
        layout.setSpacing(10)
        layout.setContentsMargins(6, 2, 6, 8)

        # Waveform card
        waveform_card = GlassCard("Audio Waveform", badge_text="LIVE", margins=(14, 11, 14, 12), spacing=8)
        self.waveform = WaveformWidget()
        waveform_card.body_layout.addWidget(self.waveform)
        layout.addWidget(waveform_card)

        # Pitch graph card
        pitch_card = GlassCard("Pitch Contour", badge_text="Hz", margins=(14, 11, 14, 12), spacing=8)
        self.pitch_graph = PitchGraphWidget()
        pitch_card.body_layout.addWidget(self.pitch_graph)
        layout.addWidget(pitch_card)

        # Key & Tempo indicators side-by-side inside dedicated glass cards
        indicators_row = QHBoxLayout()
        indicators_row.setSpacing(10)

        key_card = GlassCard(
            "Estimated Key",
            radius=12,
            margins=(12, 10, 12, 11),
            spacing=8,
        )
        self.key_indicator = KeyIndicatorWidget()
        key_card.body_layout.addWidget(self.key_indicator)
        indicators_row.addWidget(key_card, 1)

        tempo_card = GlassCard(
            "Estimated Tempo",
            radius=12,
            margins=(12, 10, 12, 11),
            spacing=8,
        )
        self.tempo_indicator = TempoIndicatorWidget()
        tempo_card.body_layout.addWidget(self.tempo_indicator)
        indicators_row.addWidget(tempo_card, 1)

        layout.addLayout(indicators_row)

        # Performance telemetry card
        perf_card = GlassCard("System Telemetry", margins=(14, 11, 14, 12), spacing=8)
        self.perf_monitor = PerformanceMonitor()
        perf_card.body_layout.addWidget(self.perf_monitor)
        layout.addWidget(perf_card)

        layout.addStretch(1)

        return panel

    @staticmethod
    def _create_metric_tile(caption: str, initial_value: str) -> tuple[QFrame, QLabel]:
        """Build a compact translucent metric tile with wrapping-safe value label."""
        tile = QFrame()
        tile.setObjectName("metricTile")
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tile.setMinimumWidth(0)

        t_layout = QVBoxLayout(tile)
        t_layout.setContentsMargins(10, 7, 10, 7)
        t_layout.setSpacing(2)

        cap = QLabel(caption.upper())
        cap.setObjectName("metricCaption")

        val = QLabel(initial_value)
        val.setObjectName("metricValue")
        val.setWordWrap(True)
        val.setMinimumWidth(0)

        t_layout.addWidget(cap)
        t_layout.addWidget(val)
        return tile, val

    def _create_audio_section(self):
        """Create audio input section."""
        card = GlassCard("Audio Input", margins=(14, 11, 14, 12), spacing=9)

        device_row = QHBoxLayout()
        device_row.setSpacing(10)

        device_label = QLabel("Microphone")
        device_label.setObjectName("fieldLabel")
        device_label.setFixedWidth(84)

        self.device = GlassComboBox()
        self._configure_combo_box(self.device, popup_min_width=280)
        self.device_error = None
        self.populate_devices()

        self.refresh_devices_button = QPushButton("↻")
        self.refresh_devices_button.setFixedSize(36, 36)
        self.refresh_devices_button.setToolTip("Refresh audio input devices")
        self.refresh_devices_button.setCursor(Qt.PointingHandCursor)
        self.refresh_devices_button.clicked.connect(self.populate_devices)

        device_row.addWidget(device_label)
        device_row.addWidget(self.device, 1)
        device_row.addWidget(self.refresh_devices_button)
        card.body_layout.addLayout(device_row)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.start_button = QPushButton("▶  Start Listening")
        self.start_button.setObjectName("primaryStartBtn")
        self.start_button.setMinimumHeight(38)
        self.start_button.setCursor(Qt.PointingHandCursor)

        self.stop_button = QPushButton("■  Stop")
        self.stop_button.setObjectName("dangerStopBtn")
        self.stop_button.setEnabled(False)
        self.stop_button.setMinimumHeight(38)
        self.stop_button.setCursor(Qt.PointingHandCursor)

        button_row.addWidget(self.start_button, 2)
        button_row.addWidget(self.stop_button, 1)
        card.body_layout.addLayout(button_row)

        status_row = QHBoxLayout()
        status_row.setSpacing(10)

        input_tile, self.input_level = self._create_metric_tile("Input Level", "Input: —")
        vocal_tile, self.vocal_state = self._create_metric_tile("Vocal State", "Status: waiting")
        status_row.addWidget(input_tile, 1)
        status_row.addWidget(vocal_tile, 1)
        card.body_layout.addLayout(status_row)

        self.level_meter = LevelMeterWidget()
        card.body_layout.addWidget(self.level_meter)

        self.start_button.clicked.connect(self.start_listening)
        self.stop_button.clicked.connect(self.stop_listening)

        return card

    def _create_music_section(self):
        """Create musical direction section."""
        card = GlassCard("Musical Context", margins=(14, 11, 14, 12), spacing=9)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        key_lbl = QLabel("Song Key")
        key_lbl.setObjectName("fieldLabel")
        self.key_box = GlassComboBox()
        self._configure_combo_box(self.key_box, popup_min_width=180)
        self.key_box.addItems(KEYS)
        self.key_box.setCurrentText(self.settings.get("music.key", "C"))

        mode_lbl = QLabel("Scale")
        mode_lbl.setObjectName("fieldLabel")
        self.mode_box = GlassComboBox()
        self._configure_combo_box(self.mode_box, popup_min_width=180)
        self.mode_box.addItems(["Major", "Minor"])
        self.mode_box.setCurrentText(self.settings.get("music.mode", "Major"))

        genre_lbl = QLabel("Style")
        genre_lbl.setObjectName("fieldLabel")
        self.genre_box = GlassComboBox()
        self._configure_combo_box(self.genre_box, popup_min_width=220)
        self.genre_box.addItems(GENRES)
        self.genre_box.setCurrentText(self.settings.get("music.genre", "Auto"))

        grid.addWidget(key_lbl, 0, 0)
        grid.addWidget(self.key_box, 0, 1)
        grid.addWidget(mode_lbl, 0, 2)
        grid.addWidget(self.mode_box, 0, 3)
        grid.addWidget(genre_lbl, 1, 0)
        grid.addWidget(self.genre_box, 1, 1, 1, 3)

        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 0)
        grid.setColumnStretch(3, 1)

        card.body_layout.addLayout(grid)

        self.key_box.currentTextChanged.connect(self.update_music_settings)
        self.mode_box.currentTextChanged.connect(self.update_music_settings)
        self.genre_box.currentTextChanged.connect(self.update_music_settings)

        return card

    @staticmethod
    def _configure_combo_box(combo, minimum_width=180, popup_min_width=None):
        """Configure combo boxes to avoid horizontal overflow while keeping wide scrollable popups."""
        effective_popup_width = max(180, popup_min_width if popup_min_width is not None else minimum_width)

        combo.setMinimumHeight(36)
        combo.setMinimumWidth(0)
        combo.setMaxVisibleItems(8)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(6)
        combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        popup = QListView(combo)
        popup.setUniformItemSizes(True)
        popup.setTextElideMode(Qt.ElideRight)
        popup.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        popup.setMinimumWidth(effective_popup_width)
        popup.setStyleSheet("""
            QListView {
                background-color: #111b30;
                color: #f1f5f9;
                border: 1px solid rgba(255, 255, 255, 0.16);
                padding: 4px;
                outline: 0;
            }
            QListView::item {
                min-height: 28px;
                padding: 4px 10px;
                border-radius: 5px;
            }
            QListView::item:hover {
                background-color: rgba(255, 255, 255, 0.08);
            }
            QListView::item:selected {
                background-color: rgba(56, 189, 248, 0.25);
                color: #f8fafc;
            }
        """)
        combo.setView(popup)

    def _create_analysis_section(self):
        """Create live detection readout card."""
        card = GlassCard("Live Detection", margins=(14, 11, 14, 12), spacing=9)

        self.note_label = QLabel("—")
        self.note_label.setObjectName("noteReadout")
        self.note_label.setAlignment(Qt.AlignCenter)
        self.note_label.setMinimumHeight(80)
        self.note_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        card.body_layout.addWidget(self.note_label)

        details_grid = QGridLayout()
        details_grid.setHorizontalSpacing(8)
        details_grid.setVerticalSpacing(8)

        freq_tile, self.frequency_label = self._create_metric_tile("Frequency", "Frequency: —")
        conf_tile, self.confidence_label = self._create_metric_tile("Confidence", "Confidence: —")
        voices_tile, self.voices_label = self._create_metric_tile("Voices", "Multi-pitch: —")

        details_grid.addWidget(freq_tile, 0, 0)
        details_grid.addWidget(conf_tile, 0, 1)
        details_grid.addWidget(voices_tile, 1, 0, 1, 2)
        details_grid.setColumnStretch(0, 1)
        details_grid.setColumnStretch(1, 1)
        card.body_layout.addLayout(details_grid)

        rec_tile, self.song_recognition_label = self._create_metric_tile(
            "Local Recognition",
            "Song recognition: waiting for melody",
        )
        card.body_layout.addWidget(rec_tile)

        return card

    def _create_chord_section(self):
        """Create chord accompaniment card with subtle emerald glass tint."""
        card = GlassCard(
            "Chord Suggestions",
            tint=QColor(12, 42, 44, 134),
            margins=(14, 11, 14, 12),
            spacing=9,
        )

        self.chord_label = QLabel("Waiting for input...")
        self.chord_label.setObjectName("chordReadout")
        self.chord_label.setAlignment(Qt.AlignCenter)
        self.chord_label.setWordWrap(True)
        self.chord_label.setMinimumHeight(80)
        self.chord_label.setMinimumWidth(0)
        self.chord_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        card.body_layout.addWidget(self.chord_label)

        voicing_row = QVBoxLayout()
        voicing_row.setSpacing(8)

        voicing_tile, self.voicing_label = self._create_metric_tile("Voicing", "Voicing: —")
        bass_tile, self.bass_label = self._create_metric_tile("Bass Note", "Bass: —")
        voicing_row.addWidget(voicing_tile)
        voicing_row.addWidget(bass_tile)
        card.body_layout.addLayout(voicing_row)

        self.chord_history_label = QLabel("Progression: —")
        self.chord_history_label.setObjectName("subtleLabel")
        self.chord_history_label.setWordWrap(True)
        self.chord_history_label.setMinimumWidth(0)
        card.body_layout.addWidget(self.chord_history_label)

        self.play_chords = GlassCheckBox("Enable chord output (headphones)")
        self.play_chords.setChecked(False)
        self.play_chords.setCursor(Qt.PointingHandCursor)
        self.play_chords.toggled.connect(self.toggle_accompaniment)
        card.body_layout.addWidget(self.play_chords)

        return card

    def _create_library_section(self):
        """Create music library management card."""
        card = GlassCard("Music Library", margins=(14, 11, 14, 12), spacing=9)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)

        self.import_button = QPushButton("Import Music File")
        self.import_button.setObjectName("accentActionBtn")
        self.import_button.setMinimumHeight(36)
        self.import_button.setCursor(Qt.PointingHandCursor)
        self.import_button.clicked.connect(self.import_music_file)

        self.browse_library_button = QPushButton("Browse Library")
        self.browse_library_button.setMinimumHeight(36)
        self.browse_library_button.setCursor(Qt.PointingHandCursor)
        self.browse_library_button.clicked.connect(self._show_library_browser)

        self.train_pdf_button = QPushButton("Teach PDF Melody")
        self.train_pdf_button.setEnabled(False)
        self.train_pdf_button.setMinimumHeight(36)
        self.train_pdf_button.setCursor(Qt.PointingHandCursor)
        self.train_pdf_button.setToolTip(
            "Correct the melody recognized from the most recently imported PDF."
        )
        self.train_pdf_button.clicked.connect(lambda: self._correct_pdf_melody())

        actions_row.addWidget(self.import_button, 1)
        actions_row.addWidget(self.browse_library_button, 1)
        actions_row.addWidget(self.train_pdf_button, 1)
        card.body_layout.addLayout(actions_row)

        search_row = QHBoxLayout()
        self.library_search = QLineEdit()
        self.library_search.setPlaceholderText("Search title, artist, composer, format, or source")
        self.library_search.returnPressed.connect(self._show_library_search)
        search_button = QPushButton("Search")
        search_button.setObjectName("accentActionBtn")
        search_button.clicked.connect(self._show_library_search)
        search_row.addWidget(self.library_search, 1)
        search_row.addWidget(search_button)
        card.body_layout.addLayout(search_row)

        dataset_button = QPushButton("View Offline Dataset Catalog")
        dataset_button.clicked.connect(self._show_dataset_catalog)
        card.body_layout.addWidget(dataset_button)

        info_tile, self.library_label = self._create_metric_tile("Catalog", "Library: —")
        card.body_layout.addWidget(info_tile)

        self.import_status = QLabel("No import in progress.")
        self.import_status.setObjectName("subtleLabel")
        self.import_status.setWordWrap(True)
        self.import_status.setMinimumWidth(0)
        card.body_layout.addWidget(self.import_status)

        self.refresh_library_label()

        return card

    def _set_session_state(self, text: str, variant: str):
        """Update the header session indicator pill."""
        if hasattr(self, "_session_pill") and self._session_pill is not None:
            self._session_pill.setText(text)
            self._session_pill.set_variant(variant)

    def _apply_settings(self):
        """Apply saved audio, musical, and analysis settings to active components."""
        if hasattr(self, "brain") and self.brain is not None:
            self.brain.configure(
                key=self.key_box.currentText(),
                mode=self.mode_box.currentText(),
                genre=self.genre_box.currentText(),
            )
        if self.synth is not None:
            for key, method_name in (
                ("audio.master_volume", "set_master_volume"),
                ("audio.chord_volume", "set_chord_volume"),
                ("audio.bass_volume", "set_bass_volume"),
            ):
                setter = getattr(self.synth, method_name, None)
                if callable(setter):
                    setter(float(self.settings.get(key, 1.0)))

    def _show_settings_dialog(self):
        """Open the interactive audio and analysis settings dialog."""
        dialog = AudioSettingsDialog(
            self.settings,
            synth=self.synth,
            on_applied=self._apply_settings,
            parent=self,
        )
        if dialog.exec():
            self.status_bar.showMessage("Audio and analysis settings saved.", 3000)

    def _show_library_browser(self):
        """Open the searchable MusicLibrary browser dialog."""
        dialog = LibraryBrowserDialog(
            self.library,
            on_select_pdf=self._correct_pdf_melody,
            parent=self,
        )
        dialog.exec()

    def all_notes_off(self):
        """Immediately silence all active synthesizer notes."""
        if self.synth is not None:
            panic = getattr(self.synth, "emergency_all_notes_off", None)
            if callable(panic):
                panic()
            else:
                self.synth.set_chord([], None)
        self.status_bar.showMessage("All notes silenced.", 2000)

    def _show_about_dialog(self):
        """Show about dialog."""
        QMessageBox.about(
            self,
            "About SmartAccompanist",
            "<h2>SmartAccompanist</h2>"
            "<p>Version 2.0</p>"
            "<p>Intelligent real-time music analysis and chord accompaniment</p>"
            "<p><b>Features:</b></p>"
            "<ul>"
            "<li>Real-time pitch detection and vocal analysis</li>"
            "<li>Key and tempo estimation</li>"
            "<li>Smart chord suggestions</li>"
            "<li>Multi-format music import</li>"
            "<li>Visual feedback and performance monitoring</li>"
            "</ul>"
            "<p>Built with Python, PySide6, NumPy, and sounddevice</p>",
        )

    def _update_performance(self):
        """Update performance metrics and cached observation count once per second."""
        try:
            self.memory_label.setText(f"Saved observations: {self.brain.memory.count()}")
        except Exception:
            pass

        if not self._is_listening:
            return

        sample_rate = getattr(self.listener, "sample_rate", 48000) or 48000
        window_size = getattr(self.listener, "analysis_window_size", 2048)
        hop_size = getattr(self.listener, "analysis_hop_size", 512) or 512

        elapsed = time.time() - self._start_time if self._start_time > 0 else 0
        fps = self._frame_count / max(1, elapsed)

        latency_ms = (window_size / sample_rate) * 1000
        expected_fps = sample_rate / hop_size
        cpu_percent = min(100, (fps / expected_fps) * 100) if expected_fps > 0 else 0

        self.perf_monitor.update_metrics(latency_ms, cpu_percent, 0)

    def populate_devices(self):
        """Populate device list while preserving the current selection when possible."""
        previous_data = self.device.currentData() if self.device.count() else None
        self.device.clear()
        self.device.addItem("System default input", None)
        try:
            for index, info in enumerate(sd.query_devices()):
                if int(info.get("max_input_channels", 0)) > 0:
                    label = f"{index}: {info['name']} ({int(info['default_samplerate'])} Hz)"
                    self.device.addItem(label, index)
        except Exception as exc:
            self.device_error = str(exc)
            logger.error(f"Failed to enumerate audio devices: {exc}")
        if previous_data is not None:
            idx = self.device.findData(previous_data)
            if idx >= 0:
                self.device.setCurrentIndex(idx)

    def update_music_settings(self, *_):
        """Update music settings."""
        key = self.key_box.currentText()
        mode = self.mode_box.currentText()
        genre = self.genre_box.currentText()

        self.settings.set("music.key", key)
        self.settings.set("music.mode", mode)
        self.settings.set("music.genre", genre)
        self.settings.save()

        self.brain.configure(key=key, mode=mode, genre=genre)
        self.status_bar.showMessage(f"Musical settings updated: {key} {mode}, {genre} style", 3000)

    def start_listening(self):
        """Start audio listening with error handling."""
        try:
            index = self.device.currentData()
            if index is None:
                default_input = sd.default.device[0]
                if default_input is None or int(default_input) < 0:
                    QMessageBox.warning(
                        self,
                        "No default microphone",
                        "Please select an input device from the microphone list.",
                    )
                    return
                index = int(default_input)

            rate = int(sd.query_devices(index)["default_samplerate"])
            if rate <= 0:
                raise ValueError(f"Invalid sample rate for device {index}: {rate}")

            self.listener.device_index = index
            self.listener.sample_rate = rate

            self.listener.start(lambda result, error: self.bridge.update.emit(result, error))

            self._is_listening = True
            self._frame_count = 0
            self._start_time = time.time()
            self._chord_history.clear()
            self.chord_history_label.setText("Progression: —")

            self.start_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.start_action.setEnabled(False)
            self.stop_action.setEnabled(True)
            self._set_session_state("● Listening", "live")

            self.waveform.update_data(np.zeros(100))
            self.level_meter.clear()
            self.pitch_graph.clear()
            self.key_indicator.clear()
            self.tempo_indicator.clear()

            self.status_bar.showMessage(f"Listening on device {index} at {rate} Hz", 5000)
            logger.info(f"Started listening on device {index} at {rate} Hz")

        except Exception as exc:
            self._is_listening = False
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.start_action.setEnabled(True)
            self.stop_action.setEnabled(False)
            self.level_meter.clear()
            self._set_session_state("Standby", "neutral")

            error_msg = f"Could not start microphone: {exc}"
            self.status_bar.showMessage(error_msg)
            logger.error(error_msg)

            QMessageBox.critical(
                self,
                "Microphone Error",
                f"Failed to start audio input:\n\n{exc}\n\n"
                f"Try selecting a different device or check audio permissions.",
            )

    def stop_listening(self):
        """Stop audio listening with error handling."""
        try:
            if self.listener:
                self.listener.stop()

            if self.synth:
                self.synth.set_chord([], None)

            self._is_listening = False
            self.play_chords.setChecked(False)

            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(False)
            self.start_action.setEnabled(True)
            self.stop_action.setEnabled(False)
            self.level_meter.clear()
            self._set_session_state("Standby", "neutral")

            self.status_bar.showMessage("Microphone stopped", 3000)
            logger.info("Stopped listening")

        except Exception as exc:
            error_msg = f"Error stopping microphone: {exc}"
            self.status_bar.showMessage(error_msg)
            logger.error(error_msg)

            QMessageBox.warning(
                self,
                "Audio Stop Error",
                f"An error occurred while stopping:\n\n{exc}",
            )

    def update_display(self, result, error):
        """Update display with analysis results."""
        if error:
            self.status_bar.showMessage(f"Audio warning: {error}", 5000)
            logger.warning(f"Audio callback error: {error}")

        if not isinstance(result, dict):
            return

        self._frame_count += 1

        vocal_state = result.get("vocal_state", "Unknown")
        self.vocal_state.setText(f"Vocal: {vocal_state}")

        input_level = result.get("input_level", 0.0)
        self.input_level.setText(f"Input: {input_level:.4f}")
        self.level_meter.set_level(input_level)
        if result.get("samples") is not None:
            self.waveform.update_data(result["samples"])

        voices = result.get("voices", [])
        if voices:
            voice_text = ", ".join(v.get("note", "?") for v in voices)
            self.voices_label.setText(f"Multi-pitch: {voice_text}")
        else:
            self.voices_label.setText("Multi-pitch: —")

        recognition = result.get("song_recognition") or {}
        matches = recognition.get("matches", [])
        if matches:
            best = matches[0]
            self.song_recognition_label.setText(
                f"Possible song: {best['title']} "
                f"({best['confidence']:.0%}); using adaptive harmony"
            )
        elif recognition.get("status") == "recognizing":
            self.song_recognition_label.setText(
                "Song recognition: matching local MIDI library…"
            )
        elif recognition.get("status") == "no_match":
            self.song_recognition_label.setText(
                "Song recognition: no confident library match"
            )
        elif recognition.get("status") == "error":
            self.song_recognition_label.setText(
                f"Song recognition error: {recognition.get('error', 'unknown error')}"
            )
        elif recognition.get("status") == "disabled":
            self.song_recognition_label.setText("Song recognition: unavailable")
        else:
            self.song_recognition_label.setText(
                "Song recognition: sing a melody to search local MIDI"
            )

        key_estimate = result.get("key_estimate") or {}
        if key_estimate.get("key") and not key_estimate.get("uncertain"):
            self.key_indicator.update_key(
                key_estimate["key"],
                key_estimate["mode"],
                key_estimate["confidence"],
                False,
            )
        else:
            self.key_indicator.update_key(None, None, 0.0, True)

        tempo_estimate = result.get("tempo_estimate") or {}
        if tempo_estimate.get("bpm"):
            self.tempo_indicator.update_tempo(
                tempo_estimate["bpm"],
                tempo_estimate["confidence"],
            )
        else:
            self.tempo_indicator.update_tempo(None, 0.0)

        if result.get("note"):
            note = result["note"]
            frequency = result["frequency"]
            confidence = result["confidence"]

            self.note_label.setText(note)
            self.frequency_label.setText(f"Frequency: {frequency:.1f} Hz")
            self.confidence_label.setText(f"Confidence: {confidence:.2f}")
            self.pitch_graph.add_pitch(frequency, confidence, note)
        else:
            self.note_label.setText("—")
            self.frequency_label.setText("Frequency: —")
            self.confidence_label.setText("Confidence: —")

        chord = result.get("chord")
        if chord:
            self.chord_label.setText(
                f"{chord['label']}  •  {chord['key']}  •  {chord['genre']}"
            )
            self.voicing_label.setText("Voicing: " + " – ".join(chord["notes"]))
            self.bass_label.setText(f"Bass: {chord['bass']}")
            if not self._chord_history or self._chord_history[-1] != chord["label"]:
                self._chord_history.append(chord["label"])
                self._chord_history = self._chord_history[-5:]
                self.chord_history_label.setText(
                    "Progression: " + "  →  ".join(self._chord_history)
                )

            if self.play_chords.isChecked():
                self.synth.set_chord(chord["frequencies"], chord["bass_frequency"])
        elif not result.get("note"):
            self.chord_label.setText("Waiting...")
            self.voicing_label.setText("Voicing: —")
            self.bass_label.setText("Bass: —")
            self.synth.set_chord([], None)
        else:
            self.chord_label.setText("Speech / non-melodic — paused")
            self.voicing_label.setText("Voicing: —")
            self.bass_label.setText("Bass: —")
            self.synth.set_chord([], None)

    def toggle_accompaniment(self, enabled):
        """Toggle chord accompaniment playback."""
        try:
            if enabled:
                if self.synth:
                    self.synth.start()

                current = self.brain.last_result or {}
                chord = current.get("chord")
                if chord:
                    self.synth.set_chord(chord["frequencies"], chord["bass_frequency"])

                self.status_bar.showMessage("Chord playback enabled", 2000)
            else:
                if self.synth:
                    self.synth.set_chord([], None)
                    self.synth.stop()

                self.status_bar.showMessage("Chord playback disabled", 2000)

        except Exception as exc:
            self.play_chords.setChecked(False)
            error_msg = f"Audio output error: {exc}"
            self.status_bar.showMessage(error_msg)
            logger.error(error_msg)

            QMessageBox.warning(
                self,
                "Audio Output Error",
                f"Failed to control audio output:\n\n{exc}\n\n"
                f"Check your audio output device settings.",
            )

    def _show_library_search(self):
        """Show a focused, read-only search of the local music library."""
        if not self.library:
            QMessageBox.information(self, "Music Library", "The local library is unavailable.")
            return
        query = self.library_search.text().strip() if hasattr(self, "library_search") else ""
        try:
            entries = self.library.search_entries(query, limit=100)
        except Exception as exc:
            QMessageBox.critical(self, "Library Search", f"Could not search the library:\n\n{exc}")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Search Local Music Library")
        dialog.resize(760, 420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(14, 14, 14, 14)

        search = QLineEdit(query)
        search.setPlaceholderText("Search title, artist, composer, format, or source")
        layout.addWidget(search)
        table = QTableWidget(0, 7)
        table.setHorizontalHeaderLabels([
            "Title", "Format", "Key", "Tempo", "Status", "Learning", "Confidence",
        ])
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)

        def populate(text):
            try:
                results = self.library.search_entries(text, limit=100)
            except Exception as exc:
                logger.error("Library search failed: %s", exc)
                results = []
            table.setRowCount(len(results))
            for row, entry in enumerate(results):
                values = [
                    entry["title"],
                    entry["format"] or "",
                    entry["key"] or "",
                    str(entry["tempo"]) if entry["tempo"] is not None else "",
                    entry["analysis_status"],
                    entry["learning_status"],
                    f"{float(entry['confidence']):.0%}",
                ]
                for column, value in enumerate(values):
                    table.setItem(row, column, QTableWidgetItem(str(value)))
            table.resizeColumnsToContents()

        search.textChanged.connect(populate)
        populate(query)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _show_dataset_catalog(self):
        """Show cataloged dataset sources, licensing context, and status."""
        manager = DatasetManager()
        dialog = QDialog(self)
        dialog.setWindowTitle("Offline Dataset Catalog")
        dialog.resize(920, 500)
        layout = QVBoxLayout(dialog)

        notice = QLabel(
            "Catalog only: no dataset downloads are performed automatically. "
            "Review source terms and licensing before any import."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)

        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels([
            "Dataset", "Formats", "License", "Download Size", "Status", "Source",
        ])
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        datasets = manager.list_datasets()
        table.setRowCount(len(datasets))
        for row, item in enumerate(datasets):
            values = [
                item["name"],
                ", ".join(item["supported_formats"]),
                item["license"],
                item["download_size"] or "",
                item["import_status"],
                item["source_url"],
            ]
            for column, value in enumerate(values):
                table.setItem(row, column, QTableWidgetItem(str(value)))
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def refresh_library_label(self):
        """Refresh music library count display."""
        if not self.library:
            self.library_label.setText("Library: unavailable")
            return

        try:
            count = len(self.library.list_entries())
            self.library_label.setText(f"Library: {count} entries")
        except Exception as exc:
            self.library_label.setText(f"Library: error ({exc})")
            logger.error(f"Failed to query library: {exc}")

    def import_music_file(self):
        """Import a music file with async processing."""
        if self._import_worker is not None and self._import_worker.isRunning():
            QMessageBox.warning(
                self,
                "Import in Progress",
                "Please wait for the current import to complete.",
            )
            return

        file_name, _ = QFileDialog.getOpenFileName(
            self,
            "Import Music File",
            str(Path.home()),
            "Music files (*.mid *.midi *.musicxml *.mxl *.xml *.docx *.wav *.mp3 *.pdf);;All files (*.*)",
        )

        if not file_name:
            return

        self.import_button.setEnabled(False)
        self.import_status.setText("Starting import...")
        if not self._is_listening:
            self._set_session_state("Importing…", "accent")

        self._import_worker = ImportWorker(
            file_name,
            self.library,
            self.fingerprinter,
            self.song_recognizer,
            memory=getattr(self.brain, "memory", None),
        )
        self._import_worker.progress.connect(self._on_import_progress)
        self._import_worker.finished.connect(self._on_import_finished)
        self._import_worker.start()

        logger.info(f"Starting import of {file_name}")

    def _on_import_progress(self, message: str):
        """Handle import progress update."""
        self.import_status.setText(message)

    def _on_import_finished(self, representation, error):
        """Handle import completion."""
        self.import_button.setEnabled(True)
        if not self._is_listening:
            self._set_session_state("Standby", "neutral")

        if error:
            self.import_status.setText(f"Import failed: {error}")
            self.status_bar.showMessage(f"Import failed: {error}", 5000)
            logger.error(f"Import failed: {error}")

            QMessageBox.critical(
                self,
                "Import Error",
                f"Failed to import music file:\n\n{error}",
            )
        else:
            file_name = Path(self._import_worker.file_path).name
            status = representation.get("analysis_status", "complete")
            limitation = representation.get("limitation")
            entry_id = representation.get("entry_id")

            status_text = f"Imported: {file_name}"
            if entry_id:
                status_text += f" (ID: {entry_id})"
            if status != "complete":
                status_text += f" [{status}]"
            if limitation:
                status_text += f" — {limitation}"
            if representation.get("recognition_index_error"):
                status_text += (
                    " — song matching index failed: "
                    + representation["recognition_index_error"]
                )
            if representation.get("recognition_ready"):
                status_text += (
                    f" — indexed {representation['fingerprint_count']} melody patterns"
                )
            elif representation.get("file_format") in ("MIDI", "PDF"):
                status_text += " — no usable melody track for song matching"

            if representation.get("file_format") == "PDF" and entry_id:
                self._last_pdf_entry_id = entry_id
                self.train_pdf_button.setEnabled(True)

            self.import_status.setText(status_text)
            self.status_bar.showMessage(f"Successfully imported {file_name}", 5000)
            logger.info(f"Successfully imported {file_name}")

            self.refresh_library_label()

        self._import_worker = None

    @staticmethod
    def _note_name_to_midi(note_name):
        match = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", note_name.strip())
        if not match:
            return None
        semitones = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
        pitch = (
            (int(match.group(3)) + 1) * 12
            + semitones[match.group(1).upper()]
            + (1 if match.group(2) == "#" else -1 if match.group(2) == "b" else 0)
        )
        return pitch if 0 <= pitch <= 127 else None

    def _correct_pdf_melody(self, entry_id=None):
        target_id = entry_id if entry_id is not None else self._last_pdf_entry_id
        if self.library is None or self.fingerprinter is None or target_id is None:
            QMessageBox.warning(self, "PDF Training", "Import a PDF score first.")
            return

        stored = self.library.get(target_id)
        if not stored:
            QMessageBox.warning(self, "PDF Training", "The imported score is no longer in the library.")
            if target_id == self._last_pdf_entry_id:
                self.train_pdf_button.setEnabled(False)
                self._last_pdf_entry_id = None
            return

        representation = stored["representation"]
        default_notes = " ".join(
            self._midi_to_note_name(note["pitch"])
            for note in representation.get("melody", [])
            if note.get("pitch") is not None
        )
        note_text, accepted = QInputDialog.getText(
            self,
            "Teach PDF Melody",
            "Enter the correct melody as note names separated by spaces or commas "
            "(for example: C4 D4 E4 G4). At least 8 notes are needed for matching:",
            text=default_notes,
        )
        if not accepted:
            return

        note_names = [token for token in re.split(r"[\s,;]+", note_text.strip()) if token]
        pitches = [self._note_name_to_midi(token) for token in note_names]
        if len(pitches) < 8 or any(pitch is None for pitch in pitches):
            QMessageBox.warning(
                self,
                "Invalid Melody",
                "Enter at least 8 valid note names, such as C4, F#4, or Bb3.",
            )
            return

        corrected_melody = [
            {"pitch": pitch, "start": index * 0.5, "duration": 0.45}
            for index, pitch in enumerate(pitches)
        ]
        corrections = dict(stored["corrections"])
        corrections["melody"] = corrected_melody
        self.library.save_corrections(target_id, corrections)
        count = self.fingerprinter.fingerprint_song(
            target_id, corrected_melody, confidence=1.0,
        )
        if self.song_recognizer:
            self.song_recognizer.refresh_index()
        self.import_status.setText(
            f"Saved corrected PDF melody ({len(pitches)} notes); "
            f"indexed {count} local song patterns."
        )
        self.status_bar.showMessage("PDF melody corrections saved for local matching.", 5000)

    @staticmethod
    def _midi_to_note_name(pitch):
        note_names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
        return f"{note_names[pitch % 12]}{pitch // 12 - 1}"

    def closeEvent(self, event):
        """Handle window close event with proper cleanup."""
        errors = []

        if self._import_worker is not None and self._import_worker.isRunning():
            reply = QMessageBox.question(
                self,
                "Import in Progress",
                "An import is still in progress. Close anyway?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if reply == QMessageBox.No:
                event.ignore()
                return

            self._import_worker.requestInterruption()
            self._import_worker.wait(2000)

        if hasattr(self, "_perf_timer") and self._perf_timer.isActive():
            self._perf_timer.stop()

        try:
            if self.listener:
                self.listener.stop()
        except Exception as exc:
            errors.append(f"Microphone: {exc}")
            logger.error(f"Error stopping listener: {exc}")

        try:
            if self.synth:
                self.synth.set_chord([], None)
                self.synth.stop()
        except Exception as exc:
            errors.append(f"Audio output: {exc}")
            logger.error(f"Error stopping synth: {exc}")

        try:
            self.settings.set("ui.window_width", self.width())
            self.settings.set("ui.window_height", self.height())
            self.settings.save()
        except Exception as exc:
            logger.error(f"Error saving settings: {exc}")

        event.accept()

        if errors:
            QMessageBox.warning(
                self,
                "Shutdown Warnings",
                "Some resources did not close cleanly:\n\n" + "\n".join(errors),
            )

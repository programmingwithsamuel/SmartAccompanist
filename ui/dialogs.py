"""Glassmorphic studio dialogs for audio settings and music library management."""
from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ui.theme import GlassBackdropWidget, GlassCard, GlassCheckBox, GlassComboBox


_DIALOG_STYLE = """
QDialog {
    background-color: #090f1d;
    color: #f1f5f9;
}
QSlider::groove:horizontal {
    height: 6px;
    border-radius: 3px;
    background: rgba(255, 255, 255, 0.12);
}
QSlider::sub-page:horizontal {
    height: 6px;
    border-radius: 3px;
    background: #38bdf8;
}
QSlider::handle:horizontal {
    background: #e0f2fe;
    border: 2px solid #38bdf8;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}
QTableWidget {
    background-color: rgba(7, 13, 26, 0.72);
    color: #e2e8f0;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    gridline-color: rgba(255, 255, 255, 0.06);
    selection-background-color: rgba(56, 189, 248, 0.24);
    selection-color: #f8fafc;
    outline: 0;
}
QHeaderView::section {
    background-color: rgba(15, 23, 42, 0.92);
    color: #94a3b8;
    font-size: 11px;
    font-weight: 700;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.10);
}
QTableWidget::item {
    padding: 6px 10px;
}
"""


class AudioSettingsDialog(QDialog):
    """Modal dialog for configuring synthesizer volumes and analysis options."""

    def __init__(self, settings, synth=None, on_applied: Optional[Callable[[], None]] = None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.synth = synth
        self.on_applied = on_applied

        self.setWindowTitle("Audio & Analysis Settings")
        self.setMinimumSize(460, 420)
        self.setStyleSheet(_DIALOG_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        backdrop = GlassBackdropWidget()
        root.addWidget(backdrop)

        layout = QVBoxLayout(backdrop)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Volume mixer card
        mixer_card = GlassCard("Accompaniment Mixer", margins=(14, 12, 14, 12), spacing=10)
        mixer_grid = QGridLayout()
        mixer_grid.setHorizontalSpacing(12)
        mixer_grid.setVerticalSpacing(10)

        self._sliders = {}
        self._value_labels = {}
        for row, (key, label_text) in enumerate([
            ("audio.master_volume", "Master Volume"),
            ("audio.chord_volume", "Chord Voicing"),
            ("audio.bass_volume", "Bass Voice"),
        ]):
            lbl = QLabel(label_text)
            lbl.setObjectName("fieldLabel")
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 150)
            current_pct = int(round(float(self.settings.get(key, 1.0)) * 100))
            slider.setValue(max(0, min(150, current_pct)))

            val_lbl = QLabel(f"{slider.value()}%")
            val_lbl.setFixedWidth(44)
            val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val_lbl.setObjectName("metaLabel")

            slider.valueChanged.connect(lambda val, k=key, vl=val_lbl: self._on_slider_changed(k, val, vl))
            mixer_grid.addWidget(lbl, row, 0)
            mixer_grid.addWidget(slider, row, 1)
            mixer_grid.addWidget(val_lbl, row, 2)
            self._sliders[key] = slider
            self._value_labels[key] = val_lbl

        mixer_grid.setColumnStretch(1, 1)
        mixer_card.body_layout.addLayout(mixer_grid)
        layout.addWidget(mixer_card)

        # Analysis engine card
        engine_card = GlassCard("Analysis Engine", margins=(14, 12, 14, 12), spacing=10)
        q_row = QHBoxLayout()
        q_lbl = QLabel("Analysis Quality")
        q_lbl.setObjectName("fieldLabel")
        self.quality_box = GlassComboBox()
        self.quality_box.addItems(["fast", "balanced", "quality"])
        self.quality_box.setCurrentText(str(self.settings.get("performance.analysis_quality", "balanced")))
        q_row.addWidget(q_lbl)
        q_row.addWidget(self.quality_box, 1)
        engine_card.body_layout.addLayout(q_row)

        self.multipitch_cb = GlassCheckBox("Enable multi-pitch harmonic detection")
        self.multipitch_cb.setChecked(bool(self.settings.get("performance.enable_multipitch", True)))
        self.key_cb = GlassCheckBox("Enable real-time key estimation")
        self.key_cb.setChecked(bool(self.settings.get("performance.enable_key_estimation", True)))
        self.tempo_cb = GlassCheckBox("Enable real-time tempo tracking")
        self.tempo_cb.setChecked(bool(self.settings.get("performance.enable_tempo_estimation", True)))

        engine_card.body_layout.addWidget(self.multipitch_cb)
        engine_card.body_layout.addWidget(self.key_cb)
        engine_card.body_layout.addWidget(self.tempo_cb)
        layout.addWidget(engine_card)

        layout.addStretch(1)

        # Action row
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        reset_btn = QPushButton("Reset Defaults")
        reset_btn.clicked.connect(self._reset_defaults)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("accentActionBtn")
        save_btn.clicked.connect(self._save_and_accept)

        btn_row.addWidget(reset_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _on_slider_changed(self, key: str, value: int, label: QLabel):
        label.setText(f"{value}%")
        scaled = value / 100.0
        if self.synth is not None:
            setter_map = {
                "audio.master_volume": "set_master_volume",
                "audio.chord_volume": "set_chord_volume",
                "audio.bass_volume": "set_bass_volume",
            }
            setter = getattr(self.synth, setter_map.get(key, ""), None)
            if callable(setter):
                setter(scaled)

    def _reset_defaults(self):
        for key, slider in self._sliders.items():
            slider.setValue(100)
        self.quality_box.setCurrentText("balanced")
        self.multipitch_cb.setChecked(True)
        self.key_cb.setChecked(True)
        self.tempo_cb.setChecked(True)

    def _save_and_accept(self):
        for key, slider in self._sliders.items():
            self.settings.set(key, round(slider.value() / 100.0, 2))
        self.settings.set("performance.analysis_quality", self.quality_box.currentText())
        self.settings.set("performance.enable_multipitch", self.multipitch_cb.isChecked())
        self.settings.set("performance.enable_key_estimation", self.key_cb.isChecked())
        self.settings.set("performance.enable_tempo_estimation", self.tempo_cb.isChecked())
        self.settings.save()
        if callable(self.on_applied):
            self.on_applied()
        self.accept()


class LibraryBrowserDialog(QDialog):
    """Searchable browser for imported songs in the local MusicLibrary."""

    def __init__(self, library, on_select_pdf: Optional[Callable[[int], None]] = None, parent=None):
        super().__init__(parent)
        self.library = library
        self.on_select_pdf = on_select_pdf

        self.setWindowTitle("Music Library Browser")
        self.setMinimumSize(680, 440)
        self.setStyleSheet(_DIALOG_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        backdrop = GlassBackdropWidget()
        root.addWidget(backdrop)

        layout = QVBoxLayout(backdrop)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        top_card = GlassCard("Catalog Search", margins=(14, 11, 14, 12), spacing=8)
        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by title, artist, composer, or format...")
        self.search_input.textChanged.connect(self.refresh_entries)
        search_row.addWidget(self.search_input, 1)

        self.count_label = QLabel("0 songs")
        self.count_label.setObjectName("subtleLabel")
        search_row.addWidget(self.count_label)
        top_card.body_layout.addLayout(search_row)
        layout.addWidget(top_card)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Title", "Format", "Key", "Tempo", "Status", "Confidence"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col in range(1, 6):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._update_selection_buttons)
        layout.addWidget(self.table, 1)

        btn_row = QHBoxLayout()
        self.teach_btn = QPushButton("Teach / Correct Selected PDF")
        self.teach_btn.setObjectName("accentActionBtn")
        self.teach_btn.setEnabled(False)
        self.teach_btn.clicked.connect(self._teach_selected)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(self.teach_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

        self._entries = []
        self.refresh_entries()

    def refresh_entries(self):
        query = self.search_input.text().strip()
        if self.library is None:
            self._entries = []
        elif query and hasattr(self.library, "search_entries"):
            self._entries = self.library.search_entries(query, limit=200)
        else:
            self._entries = self.library.list_entries()

        self.table.setRowCount(len(self._entries))
        for row_idx, entry in enumerate(self._entries):
            key_str = "—"
            if entry.get("key"):
                key_str = f"{entry['key']} {entry.get('mode') or ''}".strip()
            tempo_str = f"{int(round(entry['tempo']))} BPM" if entry.get("tempo") else "—"
            conf_str = f"{float(entry.get('confidence') or 0.0):.0%}"
            cells = [
                str(entry.get("title") or "Untitled"),
                str(entry.get("format") or "—"),
                key_str,
                tempo_str,
                str(entry.get("analysis_status") or "complete"),
                conf_str,
            ]
            for col_idx, val in enumerate(cells):
                item = QTableWidgetItem(val)
                if col_idx == 0:
                    item.setData(Qt.UserRole, entry.get("id"))
                self.table.setItem(row_idx, col_idx, item)

        self.count_label.setText(f"{len(self._entries)} {'song' if len(self._entries) == 1 else 'songs'}")
        self._update_selection_buttons()

    def _update_selection_buttons(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._entries):
            is_pdf = self._entries[row].get("format") == "PDF"
            self.teach_btn.setEnabled(is_pdf and callable(self.on_select_pdf))
        else:
            self.teach_btn.setEnabled(False)

    def _teach_selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._entries) and callable(self.on_select_pdf):
            entry_id = self._entries[row].get("id")
            if entry_id is not None:
                self.on_select_pdf(entry_id)
                self.refresh_entries()

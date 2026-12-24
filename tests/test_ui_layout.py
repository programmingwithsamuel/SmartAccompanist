import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

from engine.music_brain import MusicBrain
from music.library import MusicLibrary
from music.memory import MusicalMemory
from ui.dialogs import AudioSettingsDialog, LibraryBrowserDialog
from ui.settings import Settings
from ui.window import MainWindow


class DummyListener:
    sample_rate = 48000
    analysis_window_size = 2048
    analysis_hop_size = 1024

    def stop(self):
        pass


class DummySynth:
    def __init__(self):
        self.master = 1.0
        self.chord = 1.0
        self.bass = 1.0

    def set_master_volume(self, value):
        self.master = value

    def set_chord_volume(self, value):
        self.chord = value

    def set_bass_volume(self, value):
        self.bass = value

    def emergency_all_notes_off(self):
        pass

    def set_chord(self, *_args):
        pass

    def stop(self):
        pass


class UiLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_has_scrollable_control_and_visualization_panels(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            memory = MusicalMemory(root / "memory.db")
            library = MusicLibrary(root / "library.db")
            brain = MusicBrain(memory)
            window = MainWindow(DummyListener(), brain, DummySynth(), library)
            window.show()
            self.app.processEvents()

            scroll_areas = window.findChildren(QScrollArea)
            self.assertGreaterEqual(len(scroll_areas), 2)
            self.assertGreaterEqual(window.width(), 1000)
            for combo in (window.device, window.key_box, window.mode_box,
                          window.genre_box):
                with self.subTest(combo=combo.objectName() or combo.count()):
                    self.assertEqual(combo.maxVisibleItems(), 8)
                    self.assertIsNotNone(combo.view())
                    self.assertGreaterEqual(combo.view().minimumWidth(), 180)
            self.assertEqual(window.genre_box.count(), 13)

            window.close()
            library.close()
            memory.close()

    def test_update_display_populates_progression_and_avoids_overflow(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            memory = MusicalMemory(root / "memory.db")
            library = MusicLibrary(root / "library.db")
            brain = MusicBrain(memory)
            window = MainWindow(DummyListener(), brain, DummySynth(), library)
            window.resize(1000, 700)
            window.show()

            for chord_name in ("Cmaj7", "Am7", "Fmaj7"):
                window.update_display(
                    {
                        "vocal_state": "Sustained vocal melody",
                        "input_level": 0.12,
                        "samples": np.sin(np.linspace(0, 6.28, 100), dtype=np.float32),
                        "note": "E4",
                        "frequency": 329.6,
                        "confidence": 0.92,
                        "voices": [{"note": "E4"}, {"note": "G4"}],
                        "key_estimate": {"key": "C", "mode": "Major", "confidence": 0.85, "uncertain": False},
                        "tempo_estimate": {"bpm": 116, "confidence": 0.81},
                        "chord": {
                            "label": chord_name,
                            "key": "C Major",
                            "genre": "Jazz",
                            "notes": ["C3", "E3", "G3", "B3"],
                            "bass": "C2",
                            "frequencies": [130.8, 164.8, 196.0, 246.9],
                            "bass_frequency": 65.4,
                        },
                    },
                    None,
                )
            self.app.processEvents()

            self.assertIn("Cmaj7", window.chord_history_label.text())
            self.assertIn("Fmaj7", window.chord_history_label.text())
            for sa in window.findChildren(QScrollArea):
                inner = sa.widget()
                if inner:
                    self.assertLessEqual(inner.width(), sa.viewport().width() + 2)
            for lbl in window.findChildren(QLabel):
                if lbl.isVisible() and lbl.parentWidget() is not None:
                    self.assertLessEqual(lbl.geometry().right(), lbl.parentWidget().rect().right() + 2)

            window.close()
            library.close()
            memory.close()

    def test_dialogs_and_settings_sanitization(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            cfg_path = root / "config.json"
            cfg_path.write_text('{"audio": {"master_volume": 9.0}, "ui": {"window_width": 200}}', encoding="utf-8")
            settings = Settings(cfg_path)
            self.assertEqual(settings.get("audio.master_volume"), 1.5)
            self.assertEqual(settings.get("ui.window_width"), 1000)

            synth = DummySynth()
            dlg = AudioSettingsDialog(settings, synth=synth)
            dlg._sliders["audio.master_volume"].setValue(75)
            self.assertAlmostEqual(synth.master, 0.75)
            dlg.close()

            library = MusicLibrary(root / "library.db")
            library.add("Test Anthem", "anthem.mid", "MIDI", {"key": "G", "mode": "Major", "tempo": 120})
            browser = LibraryBrowserDialog(library)
            self.assertEqual(browser.table.rowCount(), 1)
            browser.search_input.setText("Anthem")
            self.assertEqual(browser.table.rowCount(), 1)
            browser.search_input.setText("Nonexistent")
            self.assertEqual(browser.table.rowCount(), 0)
            browser.close()
            library.close()

    def test_pdf_correction_note_names_parse_sharps_and_flats(self):
        self.assertEqual(MainWindow._note_name_to_midi("C4"), 60)
        self.assertEqual(MainWindow._note_name_to_midi("F#4"), 66)
        self.assertEqual(MainWindow._note_name_to_midi("Bb3"), 58)
        self.assertIsNone(MainWindow._note_name_to_midi("H4"))


if __name__ == "__main__":
    unittest.main()

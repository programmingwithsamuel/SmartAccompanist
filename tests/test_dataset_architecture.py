import tempfile
import unittest
from pathlib import Path

from music.datasets import DatasetManager
from music.library import MusicLibrary
from music.matching import match_score, normalize_title
from music.melody_fingerprint import MelodyFingerprinter
from music.model import normalize_record


class DatasetArchitectureTests(unittest.TestCase):
    def test_dataset_catalog_preserves_sources_and_license_context(self):
        manager = DatasetManager()
        datasets = manager.list_datasets()
        names = {item["name"] for item in datasets}
        self.assertIn("PDMX", names)
        self.assertIn("Lakh MIDI", names)
        self.assertIn("MAESTRO", names)
        self.assertIn("MusicBrainz", names)
        pdmx = manager.get_dataset("PDMX")
        self.assertIn("Zenodo", pdmx["description"])
        self.assertIn("MXL", pdmx["supported_formats"])

    def test_normalized_record_keeps_missing_values_explicit(self):
        record = normalize_record({
            "title": "Test Hymn",
            "file_format": "DOCX",
            "source_location": "hymn.docx",
            "confidence": 0.0,
        })
        self.assertEqual(record["title"], "Test Hymn")
        self.assertIsNone(record["key"])
        self.assertIsNone(record["tempo"])
        self.assertEqual(record["melody"], [])
        self.assertEqual(record["provenance"]["original_source"], "hymn.docx")

    def test_cross_source_matching_requires_multiple_evidence(self):
        left = {
            "title": "The Amazing Grace",
            "composer": "John Newton",
            "melody": [{"pitch": pitch} for pitch in (60, 62, 64, 67)],
        }
        right = {
            "title": "Amazing Grace",
            "artist": "John Newton",
            "melody": [{"pitch": pitch} for pitch in (60, 62, 64, 67)],
        }
        self.assertEqual(normalize_title(left["title"]), "amazing grace")
        self.assertGreaterEqual(match_score(left, right), 0.7)
        self.assertEqual(match_score({"title": "Amazing Grace"}, {"title": "Amazing Grace"}), 0.0)

    def test_library_migrates_and_stores_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "music.db"
            library = MusicLibrary(db_path)
            entry_id = library.add(
                "Catalog Song",
                "catalog://song",
                "MusicXML",
                {
                    "artist": "Artist",
                    "composer": "Composer",
                    "license": "CC-BY",
                    "provenance": {"dataset": "PDMX", "verification_status": "source"},
                    "confidence": 0.8,
                },
            )
            stored = library.get(entry_id)
            self.assertEqual(stored["representation"]["artist"], "Artist")
            self.assertEqual(stored["representation"]["provenance"]["dataset"], "PDMX")
            library.close()

    def test_library_search_and_melody_backfill(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "music.db"
            library = MusicLibrary(db_path)
            fingerprinter = MelodyFingerprinter(db_path)
            notes = [
                {"pitch": pitch, "start": index * 0.5, "duration": 0.45}
                for index, pitch in enumerate((60, 62, 64, 67, 65, 64, 62, 60))
            ]
            entry_id = library.add(
                "Amazing Grace",
                "hymn.mid",
                "MIDI",
                {"artist": "John Newton", "melody": notes, "confidence": 1.0},
            )

            results = library.search_entries("Newton")
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["id"], entry_id)
            backfill = library.reindex_melodies(fingerprinter)
            self.assertGreater(backfill["fingerprints"], 0)
            self.assertEqual(backfill["failures"], [])
            fingerprinter.close()
            library.close()


if __name__ == "__main__":
    unittest.main()

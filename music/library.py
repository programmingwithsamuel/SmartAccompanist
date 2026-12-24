"""Local song-library metadata and unified music representations."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from music.model import normalize_record


class MusicLibrary:
    def __init__(self, db_path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = RLock()
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS music_library (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                artist TEXT,
                composer TEXT,
                alternative_titles TEXT,
                original_source TEXT,
                file_format TEXT,
                license TEXT,
                provenance_json TEXT,
                duration_seconds REAL,
                key TEXT,
                mode TEXT,
                tempo REAL,
                time_signature TEXT,
                analysis_status TEXT NOT NULL,
                learning_status TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.0,
                analysis_json TEXT,
                source_location TEXT,
                corrections_json TEXT,
                analysis_version TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        self._migrate_columns()
        self.conn.commit()

    def _migrate_columns(self):
        existing = {
            row[1] for row in self.conn.execute("PRAGMA table_info(music_library)").fetchall()
        }
        migrations = {
            "artist": "ALTER TABLE music_library ADD COLUMN artist TEXT",
            "composer": "ALTER TABLE music_library ADD COLUMN composer TEXT",
            "alternative_titles": "ALTER TABLE music_library ADD COLUMN alternative_titles TEXT",
            "license": "ALTER TABLE music_library ADD COLUMN license TEXT",
            "provenance_json": "ALTER TABLE music_library ADD COLUMN provenance_json TEXT",
        }
        for column, statement in migrations.items():
            if column not in existing:
                self.conn.execute(statement)

    def add(self, title, original_source=None, file_format=None, representation=None):
        representation = representation or {}
        representation = normalize_record({
            "title": title,
            "original_source": original_source,
            "file_format": file_format,
            **representation,
        })
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        provenance = representation.get("provenance") or {}
        with self.lock:
            existing = None
            if original_source:
                existing = self.conn.execute(
                    """SELECT id FROM music_library
                       WHERE original_source = ? AND file_format = ?
                       ORDER BY id LIMIT 1""",
                    (str(original_source), file_format),
                ).fetchone()
            if existing:
                return int(existing[0])
            cursor = self.conn.execute(
                """INSERT INTO music_library
                   (title, artist, composer, alternative_titles, original_source,
                    file_format, license, provenance_json, duration_seconds, key, mode,
                    tempo, time_signature, analysis_status, learning_status, confidence,
                    analysis_json, source_location, corrections_json, analysis_version,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    title,
                    representation.get("artist"),
                    representation.get("composer"),
                    json.dumps(representation.get("alternative_titles") or [], ensure_ascii=False),
                    str(original_source) if original_source else None,
                    file_format,
                    representation.get("license"),
                    json.dumps(provenance, ensure_ascii=False),
                    representation.get("duration"), representation.get("key"),
                    representation.get("mode"), representation.get("tempo"),
                    representation.get("time_signature"),
                    representation.get("analysis_status", "complete"),
                    representation.get("learning_status", "inferred"),
                    float(representation.get("confidence", 0.0)),
                    json.dumps(representation, ensure_ascii=False),
                    representation.get("source_location"), "{}",
                    representation.get("analysis_version", "1"),
                    now, now,
                ),
            )
            self.conn.commit()
            return cursor.lastrowid

    def list_entries(self):
        with self.lock:
            rows = self.conn.execute(
                """SELECT id, title, file_format, duration_seconds, key, mode, tempo,
                          analysis_status, learning_status, confidence, updated_at
                   FROM music_library ORDER BY updated_at DESC"""
            ).fetchall()
        return [
            dict(zip(("id", "title", "format", "duration", "key", "mode", "tempo",
                      "analysis_status", "learning_status", "confidence", "updated_at"), row))
            for row in rows
        ]

    def search_entries(self, query="", limit=100):
        """Search local songs by title, artist, composer, format, or source."""
        pattern = f"%{str(query).strip()}%"
        with self.lock:
            rows = self.conn.execute(
                """SELECT id, title, file_format, duration_seconds, key, mode, tempo,
                          analysis_status, learning_status, confidence, updated_at
                   FROM music_library
                   WHERE (? = '%%' OR title LIKE ? OR artist LIKE ? OR composer LIKE ?
                          OR file_format LIKE ? OR original_source LIKE ?
                          OR license LIKE ?)
                   ORDER BY updated_at DESC
                   LIMIT ?""",
                (pattern, pattern, pattern, pattern, pattern, pattern, pattern, int(limit)),
            ).fetchall()
        return [
            dict(zip(("id", "title", "format", "duration", "key", "mode", "tempo",
                      "analysis_status", "learning_status", "confidence", "updated_at"), row))
            for row in rows
        ]

    def find_duplicate(self, title, original_source=None, file_format=None):
        with self.lock:
            if original_source:
                row = self.conn.execute(
                    """SELECT id FROM music_library
                       WHERE original_source = ? AND (? IS NULL OR file_format = ?)
                       ORDER BY id LIMIT 1""",
                    (str(original_source), file_format, file_format),
                ).fetchone()
                if row:
                    return int(row[0])
            row = self.conn.execute(
                """SELECT id FROM music_library
                   WHERE lower(trim(title)) = lower(trim(?))
                     AND (? IS NULL OR file_format = ?)
                   ORDER BY id LIMIT 1""",
                (str(title), file_format, file_format),
            ).fetchone()
            return int(row[0]) if row else None

    def deduplicate(self):
        """Delete exact source or title/format duplicates, retaining the oldest entry."""
        removed = 0
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, title, original_source, file_format FROM music_library ORDER BY id"
            ).fetchall()
            keep = set()
            seen_sources = set()
            seen_titles = set()
            remove_ids = []
            for entry_id, title, source, file_format in rows:
                source_key = (str(source), str(file_format)) if source else None
                title_key = (str(title).strip().lower(), str(file_format))
                duplicate = (
                    source_key in seen_sources if source_key
                    else title_key in seen_titles
                )
                if duplicate:
                    remove_ids.append(entry_id)
                    removed += 1
                else:
                    keep.add(entry_id)
                    if source_key:
                        seen_sources.add(source_key)
                    seen_titles.add(title_key)
            for entry_id in remove_ids:
                self.conn.execute("DELETE FROM music_library WHERE id = ?", (entry_id,))
            self.conn.commit()
        return {"removed": removed, "kept": len(keep)}

    def reindex_melodies(self, fingerprinter):
        """Backfill fingerprints for all existing library entries."""
        indexed = 0
        failures = []
        entries = self.list_entries()
        for entry in entries:
            stored = self.get(entry["id"])
            if not stored:
                continue
            representation = stored["representation"]
            corrections = stored["corrections"]
            notes = corrections.get("melody") or representation.get("melody") or []
            if not notes:
                continue
            try:
                count = fingerprinter.fingerprint_song(
                    entry["id"],
                    notes,
                    confidence=float(representation.get("confidence") or 1.0),
                )
                indexed += count
            except Exception as exc:
                failures.append({"song_id": entry["id"], "error": str(exc)})
        return {"fingerprints": indexed, "failures": failures}

    def get(self, entry_id):
        with self.lock:
            row = self.conn.execute(
                "SELECT analysis_json, corrections_json FROM music_library WHERE id = ?",
                (int(entry_id),),
            ).fetchone()
        if not row:
            return None
        return {
            "representation": json.loads(row[0]) if row[0] else {},
            "corrections": json.loads(row[1]) if row[1] else {},
        }

    def save_corrections(self, entry_id, corrections):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.lock:
            self.conn.execute(
                """UPDATE music_library SET corrections_json = ?, learning_status = 'corrected',
                          updated_at = ? WHERE id = ?""",
                (json.dumps(corrections, ensure_ascii=False), now, int(entry_id)),
            )
            self.conn.commit()

    def delete(self, entry_id):
        with self.lock:
            self.conn.execute("DELETE FROM music_library WHERE id = ?", (int(entry_id),))
            self.conn.commit()

    def close(self):
        with self.lock:
            self.conn.close()

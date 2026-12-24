import sqlite3
from pathlib import Path
from threading import RLock

class MusicalMemory:
    """Local, transparent event memory. Stores stable note observations, not recordings."""
    def __init__(self, db_path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS note_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note TEXT NOT NULL,
            frequency REAL NOT NULL,
            confidence REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS chord_transitions (
            key TEXT NOT NULL,
            mode TEXT NOT NULL,
            genre TEXT NOT NULL,
            from_chord TEXT NOT NULL,
            to_chord TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (key, mode, genre, from_chord, to_chord)
        )""")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS musical_corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT,
            mode TEXT,
            genre TEXT,
            action TEXT NOT NULL,
            previous_chord TEXT,
            corrected_chord TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        self.conn.commit()
        self.lock = RLock()

    def remember_note(self, note, frequency, confidence):
        with self.lock:
            self.conn.execute("INSERT INTO note_events(note,frequency,confidence) VALUES(?,?,?)",
                              (note, float(frequency), float(confidence)))
            self.conn.commit()

    def count(self):
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM note_events").fetchone()[0]

    def recent(self, limit=12):
        with self.lock:
            return self.conn.execute(
                "SELECT note, frequency, confidence, created_at FROM note_events ORDER BY id DESC LIMIT ?",
                (int(limit),)).fetchall()

    def remember_chord_transition(self, key, mode, genre, from_chord, to_chord):
        if from_chord == to_chord:
            return
        with self.lock:
            self.conn.execute(
                """INSERT INTO chord_transitions(key, mode, genre, from_chord, to_chord)
                   VALUES(?,?,?,?,?)
                   ON CONFLICT(key, mode, genre, from_chord, to_chord)
                   DO UPDATE SET count = count + 1""",
                (key, mode, genre, from_chord, to_chord),
            )
            self.conn.commit()

    def chord_transition_counts(self, key, mode, genre, from_chord):
        with self.lock:
            rows = self.conn.execute(
                """SELECT to_chord, count FROM chord_transitions
                   WHERE key = ? AND mode = ? AND genre = ? AND from_chord = ?""",
                (key, mode, genre, from_chord),
            ).fetchall()
            return dict(rows)

    def remember_correction(self, action, key=None, mode=None, genre=None,
                            previous_chord=None, corrected_chord=None):
        with self.lock:
            self.conn.execute(
                """INSERT INTO musical_corrections
                   (key, mode, genre, action, previous_chord, corrected_chord)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (key, mode, genre, action, previous_chord, corrected_chord),
            )
            self.conn.commit()

    def correction_count(self):
        with self.lock:
            return self.conn.execute(
                "SELECT COUNT(*) FROM musical_corrections"
            ).fetchone()[0]

    def clear(self):
        with self.lock:
            self.conn.execute("DELETE FROM note_events")
            self.conn.execute("DELETE FROM chord_transitions")
            self.conn.execute("DELETE FROM musical_corrections")
            self.conn.commit()

    def close(self):
        with self.lock:
            self.conn.close()

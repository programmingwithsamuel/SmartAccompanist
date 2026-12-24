"""Melody fingerprinting for song recognition.

Creates searchable patterns from note sequences using:
- Interval sequences (melodic contour)
- Rhythm patterns (note durations)
- Pitch range (tessitura)
"""
import sqlite3
import math
from pathlib import Path
from threading import RLock
from collections import deque
import logging

logger = logging.getLogger(__name__)


class MelodyFingerprinter:
    """Extract and store melody fingerprints from imported songs."""
    
    # Recognition parameters
    MIN_NOTES_FOR_MATCH = 8
    MAX_NOTES_FOR_MATCH = 16
    WINDOW_SLIDE = 4  # Overlap windows for better matching
    
    def __init__(self, db_path):
        """Initialize fingerprinter with database connection.
        
        Args:
            db_path: Path to music_library.db (will add fingerprints table)
        """
        self.path = Path(db_path)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.lock = RLock()
        self._create_tables()
    
    def _create_tables(self):
        """Create fingerprints table if not exists."""
        with self.lock:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS melody_fingerprints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    song_id INTEGER NOT NULL,
                    start_time REAL NOT NULL,
                    window_size INTEGER NOT NULL,
                    interval_sequence TEXT NOT NULL,
                    rhythm_pattern TEXT NOT NULL,
                    pitch_range TEXT NOT NULL,
                    first_note TEXT NOT NULL,
                    avg_interval REAL NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (song_id) REFERENCES music_library(id) ON DELETE CASCADE
                )
            """)
            # Indexes for fast searching
            self.conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_fingerprint_intervals
                ON melody_fingerprints(interval_sequence)
            """)
            self.conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_fingerprint_song
                ON melody_fingerprints(song_id)
            """)
            self.conn.commit()
    
    def fingerprint_song(self, song_id, notes, confidence=1.0):
        """Create fingerprints from a song's note sequence.
        
        Args:
            song_id: Database ID of the song
            notes: List of note dicts with 'pitch', 'start', 'duration'
                   e.g., [{'pitch': 60, 'start': 0.0, 'duration': 0.5}, ...]
            confidence: Base confidence for all fingerprints (0.0-1.0)
        
        Returns:
            Number of fingerprints created
        """
        normalized_notes = []
        for note in notes or []:
            try:
                pitch = int(note["pitch"])
                start = float(note.get("start", 0.0))
                duration = float(note.get("duration", 0.0))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not 0 <= pitch <= 127 or not math.isfinite(start) or not math.isfinite(duration):
                continue
            normalized_notes.append({
                "pitch": pitch,
                "start": max(0.0, start),
                "duration": max(0.0, duration),
            })
        normalized_notes.sort(key=lambda note: note["start"])

        confidence = float(confidence)
        if not math.isfinite(confidence):
            raise ValueError("Fingerprint confidence must be finite.")
        confidence = min(1.0, max(0.0, confidence))
        
        fingerprints = []
        for window_size in (self.MIN_NOTES_FOR_MATCH, self.MAX_NOTES_FOR_MATCH):
            if len(normalized_notes) < window_size:
                continue
            starts = list(range(0, len(normalized_notes) - window_size + 1, self.WINDOW_SLIDE))
            final_start = len(normalized_notes) - window_size
            if starts[-1] != final_start:
                starts.append(final_start)
            for start_idx in starts:
                window = normalized_notes[start_idx:start_idx + window_size]
                fp = self._create_fingerprint(window, song_id, confidence)
                if fp:
                    fingerprints.append(fp)

        with self.lock:
            try:
                self.conn.execute("BEGIN")
                self.conn.execute(
                    "DELETE FROM melody_fingerprints WHERE song_id = ?", (song_id,)
                )
                if fingerprints:
                    self.conn.executemany(
                        """INSERT INTO melody_fingerprints
                           (song_id, start_time, window_size, interval_sequence, rhythm_pattern,
                            pitch_range, first_note, avg_interval, confidence)
                           VALUES (:song_id, :start_time, :window_size, :interval_sequence,
                                   :rhythm_pattern, :pitch_range, :first_note, :avg_interval,
                                   :confidence)""",
                        fingerprints,
                    )
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
        
        if len(normalized_notes) < self.MIN_NOTES_FOR_MATCH:
            logger.info("Song %s: too few valid melody notes for fingerprinting", song_id)
        else:
            logger.info(
                "Song %s: created %s fingerprints from %s melody notes",
                song_id, len(fingerprints), len(normalized_notes),
            )
        return len(fingerprints)
    
    def _create_fingerprint(self, notes, song_id, confidence):
        """Create a single fingerprint from a note window.
        
        Args:
            notes: List of note dicts (must be sequential)
            song_id: Database ID
            confidence: Base confidence
        
        Returns:
            Fingerprint dict or None if invalid
        """
        if len(notes) < 2:
            return None
        
        # Extract pitches (MIDI note numbers)
        pitches = [n.get('pitch') for n in notes if n.get('pitch') is not None]
        if len(pitches) < 2:
            return None
        
        # Interval sequence: semitone differences
        intervals = []
        for i in range(1, len(pitches)):
            interval = pitches[i] - pitches[i-1]
            # Clamp to reasonable range (-12 to +12 semitones)
            interval = max(-12, min(12, interval))
            intervals.append(interval)
        
        interval_seq = ','.join(map(str, intervals))
        
        # Rhythm pattern: quantized durations
        durations = [max(0.001, float(n.get('duration', 0.5))) for n in notes]
        rhythm_pattern = ','.join(f"{d:.3f}" for d in durations)
        
        # Pitch range
        min_pitch = min(pitches)
        max_pitch = max(pitches)
        pitch_range = f"{self._midi_to_note(min_pitch)}-{self._midi_to_note(max_pitch)}"
        
        # First note (for quick filtering)
        first_note = self._midi_to_note(pitches[0])
        
        # Average interval (melodic contour indicator)
        avg_interval = sum(intervals) / len(intervals) if intervals else 0.0
        
        return {
            'song_id': song_id,
            'start_time': notes[0].get('start', 0.0),
            'window_size': len(notes),
            'interval_sequence': interval_seq,
            'rhythm_pattern': rhythm_pattern,
            'pitch_range': pitch_range,
            'first_note': first_note,
            'avg_interval': avg_interval,
            'confidence': confidence,
        }
    
    def _store_fingerprints(self, fingerprints):
        """Bulk insert fingerprints into database."""
        with self.lock:
            self.conn.executemany(
                """INSERT INTO melody_fingerprints
                   (song_id, start_time, window_size, interval_sequence, rhythm_pattern,
                    pitch_range, first_note, avg_interval, confidence)
                   VALUES (:song_id, :start_time, :window_size, :interval_sequence,
                           :rhythm_pattern, :pitch_range, :first_note, :avg_interval, :confidence)""",
                fingerprints
            )
            self.conn.commit()
    
    def _clear_song_fingerprints(self, song_id):
        """Remove all fingerprints for a song."""
        with self.lock:
            self.conn.execute("DELETE FROM melody_fingerprints WHERE song_id = ?", (song_id,))
            self.conn.commit()
    
    def _midi_to_note(self, midi_num):
        """Convert MIDI number to note name (e.g., 60 -> C4)."""
        notes = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
        octave = (midi_num // 12) - 1
        note = notes[midi_num % 12]
        return f"{note}{octave}"
    
    def get_song_fingerprint_count(self, song_id):
        """Get number of fingerprints for a song."""
        with self.lock:
            result = self.conn.execute(
                "SELECT COUNT(*) FROM melody_fingerprints WHERE song_id = ?",
                (song_id,)
            ).fetchone()
            return result[0] if result else 0
    
    def close(self):
        """Close database connection."""
        with self.lock:
            self.conn.close()


class LiveMelodyCapture:
    """Capture and normalize live melody for song recognition."""
    
    def __init__(self, max_notes=16):
        """Initialize melody capture buffer.
        
        Args:
            max_notes: Maximum notes to keep in buffer
        """
        self.max_notes = max_notes
        self.notes = deque(maxlen=max_notes)
        self.last_note = None
        self.last_time = 0.0
        self.event_count = 0
    
    def add_note(self, pitch_info, timestamp):
        """Add a note to the melody buffer.
        
        Args:
            pitch_info: Dict with 'note', 'frequency', 'confidence'
            timestamp: Current time in seconds
        
        Returns:
            True if note was added (new stable note)
        """
        if not pitch_info or not pitch_info.get('note'):
            return False
        
        note_name = pitch_info["note"]
        try:
            current_time = float(timestamp)
            confidence = float(pitch_info.get("confidence", 0.0))
            frequency = float(pitch_info.get("frequency", 0.0))
        except (TypeError, ValueError):
            return False
        if not math.isfinite(current_time) or not math.isfinite(confidence):
            return False
        if confidence < 0.55 or (self.last_note is not None and current_time < self.last_time):
            return False

        midi_num = self._note_to_midi(note_name)
        if midi_num is None:
            return False

        if note_name == self.last_note:
            if self.notes:
                self.notes[-1]["duration"] = max(0.0, current_time - self.last_time)
            return False

        if self.notes:
            self.notes[-1]["duration"] = max(0.001, current_time - self.last_time)

        self.notes.append({
            "pitch": midi_num,
            "note": note_name,
            "frequency": frequency,
            "confidence": confidence,
            "start": current_time,
            "duration": 0.0,
        })
        self.last_note = note_name
        self.last_time = current_time
        self.event_count += 1
        return True
    
    def get_sequence(self, min_notes=8):
        """Get current note sequence for matching.
        
        Args:
            min_notes: Minimum notes required
        
        Returns:
            List of note dicts or None if too few notes
        """
        if len(self.notes) < min_notes:
            return None
        return [dict(note) for note in self.notes]
    
    def clear(self):
        """Clear the melody buffer."""
        self.notes.clear()
        self.last_note = None
        self.last_time = 0.0
        self.event_count = 0

    def break_phrase(self, timestamp):
        """Close the current note while retaining earlier notes for matching."""
        try:
            current_time = float(timestamp)
        except (TypeError, ValueError):
            return
        if not math.isfinite(current_time):
            return
        if self.notes and self.last_note is not None:
            self.notes[-1]["duration"] = max(0.001, current_time - self.last_time)
        self.last_note = None
        self.last_time = current_time
    
    def _note_to_midi(self, note_name):
        """Convert note name to MIDI number (e.g., 'C4' -> 60).
        
        Args:
            note_name: Note like 'C4', 'F#5', 'Bb3'
        
        Returns:
            MIDI number or None if invalid
        """
        if not note_name or len(note_name) < 2:
            return None
        
        notes = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
        
        # Parse note name
        note = note_name[0].upper()
        if note not in notes:
            return None
        
        midi_base = notes[note]
        
        # Handle accidentals
        idx = 1
        if idx < len(note_name) and note_name[idx] in ['#', 'b']:
            if note_name[idx] == '#':
                midi_base += 1
            elif note_name[idx] == 'b':
                midi_base -= 1
            idx += 1
        
        # Parse octave
        try:
            octave = int(note_name[idx:])
        except (ValueError, IndexError):
            return None
        
        midi_num = (octave + 1) * 12 + midi_base
        return midi_num if 0 <= midi_num <= 127 else None

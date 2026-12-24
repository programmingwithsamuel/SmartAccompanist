"""Conservative, transposition-tolerant matching against local MIDI fingerprints."""
import json
import logging
import math
import sqlite3
from pathlib import Path
from threading import RLock

logger = logging.getLogger(__name__)


class SongRecognizer:
    """Rank possible local songs from a recent sequence of sung notes."""

    MIN_NOTES_FOR_MATCH = 8
    MIN_MATCH_CONFIDENCE = 0.78

    def __init__(self, db_path):
        self.path = Path(db_path)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.lock = RLock()
        self._fingerprints = None
        self._cached_songs = {}

    def refresh_index(self):
        """Invalidate the cached fingerprint rows after an import or re-index."""
        with self.lock:
            self._fingerprints = None
            self._cached_songs.clear()

    def recognize(self, live_notes, top_k=5):
        """Return ranked candidates; a match is a suggestion, not confirmation."""
        notes = self._normalize_notes(live_notes)
        if len(notes) < self.MIN_NOTES_FOR_MATCH:
            return []

        fingerprints = self._get_fingerprints()
        if not fingerprints:
            return []

        live_windows = self._make_windows(notes)
        best_by_song = {}
        for fingerprint in fingerprints:
            size = fingerprint["window_size"]
            stored_intervals = fingerprint["intervals"]
            stored_rhythm = fingerprint["rhythm"]
            if len(stored_intervals) != size - 1:
                continue

            for window in live_windows.get(size, []):
                live_intervals = self._intervals(window)
                sequence_score = self._sequence_similarity(live_intervals, stored_intervals)
                if sequence_score < 0.70:
                    continue
                rhythm_score = self._rhythm_similarity(
                    [note["duration"] for note in window], stored_rhythm
                )
                score = (
                    0.85 * sequence_score + 0.15 * rhythm_score
                ) * max(0.0, min(1.0, fingerprint["confidence"]))
                song_id = fingerprint["song_id"]
                current = best_by_song.get(song_id)
                if current is None or score > current["confidence"]:
                    best_by_song[song_id] = {
                        "song_id": song_id,
                        "confidence": round(score, 4),
                        "match_position": fingerprint["start_time"],
                        "matched_notes": size,
                        "sequence_similarity": round(sequence_score, 4),
                        "rhythm_similarity": round(rhythm_score, 4),
                    }

        candidates = []
        for match in best_by_song.values():
            if match["confidence"] < self.MIN_MATCH_CONFIDENCE:
                continue
            info = self._get_song_info(match["song_id"])
            match.update(info)
            candidates.append(match)
        candidates.sort(key=lambda item: item["confidence"], reverse=True)
        return candidates[:max(1, int(top_k))]

    @staticmethod
    def _normalize_notes(notes):
        normalized = []
        for note in notes or []:
            try:
                pitch = int(note["pitch"])
                duration = float(note.get("duration", 0.0))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not 0 <= pitch <= 127:
                continue
            if not math.isfinite(duration) or duration < 0:
                duration = 0.0
            normalized.append({"pitch": pitch, "duration": duration})
        return normalized

    def _get_fingerprints(self):
        with self.lock:
            if self._fingerprints is not None:
                return self._fingerprints
            try:
                rows = self.conn.execute(
                    """SELECT song_id, start_time, window_size, interval_sequence,
                              rhythm_pattern, confidence
                       FROM melody_fingerprints"""
                ).fetchall()
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                logger.info("No melody fingerprint index exists yet.")
                rows = []
            self._fingerprints = [
                {
                    "song_id": row[0],
                    "start_time": row[1],
                    "window_size": row[2],
                    "interval_sequence": row[3],
                    "rhythm_pattern": row[4],
                    "confidence": row[5],
                    "intervals": self._parse_intervals(row[3]),
                    "rhythm": self._parse_rhythm(row[4]),
                }
                for row in rows
            ]
            return self._fingerprints

    def _get_song_info(self, song_id):
        with self.lock:
            if song_id in self._cached_songs:
                return dict(self._cached_songs[song_id])
            row = self.conn.execute(
                """SELECT title, key, mode, tempo, time_signature, duration_seconds
                   FROM music_library WHERE id = ?""",
                (song_id,),
            ).fetchone()
            if not row:
                info = {"title": f"Song {song_id}"}
            else:
                info = {
                    "title": row[0],
                    "key": row[1],
                    "mode": row[2],
                    "tempo": row[3],
                    "time_signature": row[4],
                    "duration": row[5],
                }
            self._cached_songs[song_id] = info
            return dict(info)

    @classmethod
    def _make_windows(cls, notes):
        windows = {}
        for size in (8, 16):
            if len(notes) < size:
                continue
            last_start = len(notes) - size
            starts = list(range(0, last_start + 1, 2))
            if starts[-1] != last_start:
                starts.append(last_start)
            windows[size] = [notes[start:start + size] for start in starts]
        return windows

    @staticmethod
    def _intervals(notes):
        return [
            max(-24, min(24, right["pitch"] - left["pitch"]))
            for left, right in zip(notes, notes[1:])
        ]

    @staticmethod
    def _parse_intervals(value):
        try:
            return [int(item) for item in value.split(",") if item]
        except (AttributeError, ValueError):
            return []

    @staticmethod
    def _parse_rhythm(value):
        try:
            return [max(0.0, float(item)) for item in value.split(",") if item]
        except (AttributeError, ValueError):
            return []

    @staticmethod
    def _sequence_similarity(left, right):
        if not left or not right:
            return 0.0
        previous = list(range(len(right) + 1))
        for i, left_value in enumerate(left, start=1):
            current = [i]
            for j, right_value in enumerate(right, start=1):
                difference = abs(left_value - right_value)
                substitution_cost = 0.0 if difference == 0 else (0.35 if difference <= 1 else 1.0)
                current.append(min(
                    previous[j] + 1.0,
                    current[j - 1] + 1.0,
                    previous[j - 1] + substitution_cost,
                ))
            previous = current
        distance = previous[-1]
        return max(0.0, 1.0 - distance / max(len(left), len(right)))

    @staticmethod
    def _rhythm_similarity(left, right):
        if not left or not right or len(left) != len(right):
            return 0.5
        left_sum = sum(left)
        right_sum = sum(right)
        if left_sum <= 0 or right_sum <= 0:
            return 0.5
        difference = sum(
            abs(a / left_sum - b / right_sum)
            for a, b in zip(left, right)
        )
        return max(0.0, 1.0 - difference / 2.0)

    def get_song_analysis(self, song_id):
        """Return the stored representation, or None when it is unavailable."""
        with self.lock:
            row = self.conn.execute(
                "SELECT analysis_json FROM music_library WHERE id = ?",
                (int(song_id),),
            ).fetchone()
        if not row or not row[0]:
            return None
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            logger.exception("Song %s has invalid analysis JSON", song_id)
            return None

    def close(self):
        with self.lock:
            self.conn.close()

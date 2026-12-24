from bisect import bisect_right
from collections import deque
from music.harmony import build_chord, chord_candidates_for_note
from music.progression_model import MarkovProgressionModel
from music.voicing import voice_lead_chord
import logging
import math

logger = logging.getLogger(__name__)


class MusicBrain:
    """Live note stabilizer and key/genre-aware chord voicing selector.
    
    Supports three operation modes:
    - UNKNOWN: Real-time chord inference from singing (original behavior)
    - KNOWN_SONG: Follow imported song chords with smart voicing
    - LEARNING: Capture patterns while accompanying unknown songs
    """
    chord_change_frames = 6
    silence_release_frames = 12
    
    # Operation modes
    MODE_UNKNOWN = "unknown"
    MODE_KNOWN_SONG = "known_song"
    MODE_LEARNING = "learning"

    def __init__(self, memory, stable_frames=2, key="C", mode="Major", genre="Auto"):
        self.memory = memory
        self.stable_frames = max(2, int(stable_frames))
        self.history = deque(maxlen=self.stable_frames)
        self.last_saved = None
        self.last_result = None
        self.last_chord = None
        self.current_chord = None
        self.pending_chord = None
        self.pending_chord_frames = 0
        self.silence_frames = 0
        self.key, self.mode, self.genre = key, mode, genre
        self.progression_model = MarkovProgressionModel(memory)
        
        # Song mode state
        self.operation_mode = self.MODE_UNKNOWN
        self.active_song = None  # Dict with song metadata and chords
        self.song_position = 0.0  # Current position in seconds
        self.song_tempo_ratio = 1.0  # Live tempo / song tempo
        self.song_loop = False

    def _clear_pending_chord(self):
        self.pending_chord = None
        self.pending_chord_frames = 0

    def _commit_chord(self, chord):
        chord = voice_lead_chord(chord, self.current_chord)
        self.progression_model.observe(
            self.last_chord, chord["label"],
            self.key, self.mode, self.genre,
        )
        self.last_chord = chord["label"]
        self.current_chord = chord
        self._clear_pending_chord()

    def configure(self, key=None, mode=None, genre=None):
        changed = False
        if key and key != self.key:
            self.key = key
            changed = True
        if mode and mode != self.mode:
            self.mode = mode
            changed = True
        if genre and genre != self.genre:
            self.genre = genre
            changed = True
        if changed:
            self.history.clear()
            self.last_saved = None
            self.last_chord = None
            self.current_chord = None
            self._clear_pending_chord()
    
    def set_operation_mode(self, mode):
        """Change operation mode.
        
        Args:
            mode: MODE_UNKNOWN | MODE_KNOWN_SONG | MODE_LEARNING
        """
        if mode not in [self.MODE_UNKNOWN, self.MODE_KNOWN_SONG, self.MODE_LEARNING]:
            logger.warning(f"Invalid operation mode: {mode}")
            return False
        
        if mode != self.operation_mode:
            logger.info(f"Switching mode: {self.operation_mode} -> {mode}")
            self.operation_mode = mode
            self.history.clear()
            self.last_chord = None
            self.current_chord = None
            self._clear_pending_chord()
            
            # Clear state when switching modes
            if mode != self.MODE_KNOWN_SONG:
                self.active_song = None
                self.song_position = 0.0
        
        return True
    
    def load_song(self, song_data):
        """Load a song for KNOWN_SONG mode.
        
        Args:
            song_data: Dict with:
                - 'song_id': int
                - 'title': str
                - 'tempo': float (BPM)
                - 'key': str
                - 'mode': str
                - 'chords': list of {'time': float, 'chord': str, 'duration': float}
                - 'structure': dict (optional sections)
        
        Returns:
            True if loaded successfully
        """
        if not song_data or not song_data.get("chords"):
            logger.error("Cannot load song: missing chord timeline")
            return False
        from music.harmony import parse_chord_label
        for item in song_data["chords"]:
            try:
                chord_time = float(item.get("time", 0.0))
                chord_duration = float(item.get("duration", 2.0))
            except (AttributeError, TypeError, ValueError):
                logger.error("Cannot load song: invalid chord timeline entry")
                return False
            if (
                not item.get("chord")
                or not math.isfinite(chord_time)
                or not math.isfinite(chord_duration)
                or chord_time < 0
                or chord_duration <= 0
                or parse_chord_label(item["chord"], song_data.get("key", self.key),
                                     song_data.get("mode", self.mode)) is None
            ):
                logger.error("Cannot load song: invalid chord timeline entry")
                return False
        
        self.active_song = dict(song_data)
        sorted_chords = sorted(
            [dict(item) for item in song_data["chords"]],
            key=lambda chord: float(chord.get("time", 0.0)),
        )
        self.active_song["chords"] = sorted_chords
        self._song_chord_starts = [float(chord.get("time", 0.0)) for chord in sorted_chords]
        self.song_position = 0.0
        self.song_tempo_ratio = 1.0
        self.song_loop = bool(song_data.get("loop", False))
        
        # Auto-configure key/mode from song
        if song_data.get('key'):
            self.key = song_data['key']
        if song_data.get('mode'):
            self.mode = song_data['mode']
        
        # Switch to known song mode
        self.set_operation_mode(self.MODE_KNOWN_SONG)
        
        logger.info(f"Loaded song: {song_data.get('title', 'Unknown')} "
                   f"({len(song_data['chords'])} chords, {song_data.get('tempo', 0)} BPM)")
        return True
    
    def update_song_position(self, delta_time):
        """Update position in known song.
        
        Args:
            delta_time: Time elapsed since last update (seconds)
        """
        if self.operation_mode == self.MODE_KNOWN_SONG and self.active_song:
            self.song_position += delta_time * self.song_tempo_ratio
            if self.active_song.get("duration"):
                duration = float(self.active_song["duration"])
            else:
                chords = self.active_song.get("chords") or []
                duration = max(
                    (
                        float(chord.get("time", 0.0))
                        + float(chord.get("duration", 0.0))
                        for chord in chords
                    ),
                    default=0.0,
                )
            if duration > 0 and self.song_position >= duration:
                if self.song_loop:
                    self.song_position %= duration
                else:
                    self.song_position = duration
    
    def get_song_chord_at_position(self, position=None):
        """Get the expected chord at current song position.
        
        Args:
            position: Time in seconds (default: current song_position)
        
        Returns:
            Dict with 'chord', 'time', 'duration' or None
        """
        if not self.active_song or 'chords' not in self.active_song:
            return None
        
        pos = position if position is not None else self.song_position
        chords = self.active_song['chords']
        if not chords:
            return None
        starts = getattr(self, "_song_chord_starts", None)
        if starts is None or len(starts) != len(chords):
            starts = [float(c.get("time", 0.0)) for c in chords]
        idx = bisect_right(starts, pos) - 1
        if idx >= 0:
            chord = chords[idx]
            chord_start = float(chord.get('time', 0.0))
            chord_duration = float(chord.get('duration', 2.0))
            if chord_start <= pos < chord_start + chord_duration:
                return chord
        return None

    def process(self, pitch, delta_time=0.0, vocal_state=None):
        """Process incoming pitch and determine chord.
        
        Args:
            pitch: Dict with 'note', 'frequency', 'confidence'
            delta_time: Time since last frame (for song position tracking)
            vocal_state: Optional VAD state; speech/noise suppresses chord playback
        
        Returns:
            Dict with 'note', 'frequency', 'confidence', 'stable', 'chord', 'mode', 'song_match'
        """
        # Update song position in known song mode
        if self.operation_mode == self.MODE_KNOWN_SONG and delta_time > 0:
            self.update_song_position(delta_time)
        
        if not pitch or not pitch.get("note"):
            self.history.clear()
            self.last_saved = None
            self.silence_frames += 1
            if vocal_state in ("Ordinary speech", "Uncertain speech"):
                chord = self._process_speech_mode()
                self.silence_frames = 0
            else:
                if vocal_state in ("Background noise", "Silence"):
                    chord = None
                    self.last_chord = None
                    self.current_chord = None
                    self._clear_pending_chord()
                else:
                    chord = self.current_chord
                    self._clear_pending_chord()
            if self.silence_frames >= self.silence_release_frames:
                self.last_chord = None
                self.current_chord = None
                if vocal_state not in ("Ordinary speech", "Uncertain speech"):
                    chord = None
            self.last_result = {
                "note": None, "frequency": None, "confidence": 0.0,
                "stable": False,
                "chord": chord,
                "mode": self.operation_mode,
                "song_match": self.active_song.get('title') if self.active_song else None
            }
            return self.last_result

        self.silence_frames = 0
        note = pitch["note"]

        # Speech receives a stable tonic accompaniment instead of pitch-by-pitch
        # harmony inferred from formants or noisy periodicity estimates.
        if vocal_state in ("Ordinary speech", "Uncertain speech", "Background noise", "Silence"):
            self.history.clear()
            self.last_saved = None
            if vocal_state in ("Ordinary speech", "Uncertain speech"):
                chord = self._process_speech_mode()
            else:
                chord = None
                self.last_chord = None
                self.current_chord = None
                self._clear_pending_chord()
            self.last_result = {
                "note": note,
                "frequency": float(pitch["frequency"]),
                "confidence": float(pitch["confidence"]),
                "stable": False,
                "chord": chord,
                "mode": self.operation_mode,
                "song_match": self.active_song.get('title') if self.active_song else None,
            }
            return self.last_result

        self.history.append(note)
        stable = len(self.history) == self.stable_frames and len(set(self.history)) == 1
        chord = self.current_chord
        
        # Route to appropriate processing based on mode
        if self.operation_mode == self.MODE_KNOWN_SONG:
            chord = self._process_known_song_mode(note, stable)
        elif self.operation_mode == self.MODE_LEARNING:
            chord = self._process_learning_mode(note, stable)
        else:  # MODE_UNKNOWN (default)
            chord = self._process_unknown_mode(note, stable)
        
        # Save note to memory (all modes)
        if stable and note != self.last_saved:
            self.memory.remember_note(
                note, float(pitch["frequency"]), float(pitch["confidence"])
            )
            self.last_saved = note

        result = {
            "note": note,
            "frequency": float(pitch["frequency"]),
            "confidence": float(pitch["confidence"]),
            "stable": stable,
            "chord": chord,
            "mode": self.operation_mode,
            "song_match": self.active_song.get('title') if self.active_song else None,
        }
        self.last_result = result
        return result

    def _process_speech_mode(self):
        """Provide a stable, low-complexity accompaniment for ordinary speech."""
        from music.harmony import parse_chord_label

        root = self.key if self.key in (
            "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"
        ) else "C"
        suffix = "" if self.mode != "Minor" else "m"
        label = f"{root}{suffix}"
        candidate = parse_chord_label(label, root, self.mode, self.genre)
        if candidate is None:
            return self.current_chord
        if self.current_chord and self.current_chord["label"] == label:
            return self.current_chord
        voiced = voice_lead_chord(candidate, self.current_chord)
        self.current_chord = voiced
        self.last_chord = voiced["label"]
        return voiced

    def _process_unknown_mode(self, note, stable):
        """Process in UNKNOWN mode (original real-time inference)."""
        chord = self.current_chord
        if stable:
            candidates = chord_candidates_for_note(
                note, self.key, self.mode, self.genre
            )
            candidate_labels = {candidate["label"] for candidate in candidates}
            if self.current_chord and self.current_chord["label"] in candidate_labels:
                self._clear_pending_chord()
            elif candidates:
                proposed = self.progression_model.choose(
                    candidates, self.last_chord, self.key, self.mode, self.genre
                )
                if self.current_chord is None:
                    self._commit_chord(proposed)
                else:
                    if proposed["label"] == self.pending_chord:
                        self.pending_chord_frames += 1
                    else:
                        self.pending_chord = proposed["label"]
                        self.pending_chord_frames = 1
                    if self.pending_chord_frames >= self.chord_change_frames:
                        self._commit_chord(proposed)
                chord = self.current_chord
        return chord
    
    def _process_known_song_mode(self, note, stable):
        """Process in KNOWN_SONG mode (follow imported chords)."""
        # Get expected chord from song at current position
        expected_chord_data = self.get_song_chord_at_position()
        
        if expected_chord_data:
            expected_label = expected_chord_data.get('chord')
            
            # Check if current chord matches expected
            if self.current_chord is None or self.current_chord['label'] != expected_label:
                # Need to transition to expected chord
                # Find the full chord structure for this label
                from music.harmony import parse_chord_label
                chord_struct = parse_chord_label(
                    expected_label, self.key, self.mode, genre=self.genre
                )
                
                if chord_struct:
                    # Apply voice leading from current chord
                    voiced_chord = voice_lead_chord(chord_struct, self.current_chord)
                    self.current_chord = voiced_chord
                    self.last_chord = voiced_chord['label']
                    logger.debug(f"Song chord transition: {expected_label} at {self.song_position:.2f}s")
        
        return self.current_chord
    
    def _process_learning_mode(self, note, stable):
        """Process in LEARNING mode (infer chords + capture patterns)."""
        chord = self._process_unknown_mode(note, stable)
        return chord

    def apply_feedback(self, action, chord=None):
        """Record explicit local corrections and adjustment requests."""
        action = str(action).strip().lower()
        if action == "wrong_chord" and self.last_chord and chord:
            self.progression_model.observe(
                self.last_chord, chord, self.key, self.mode, self.genre
            )
        elif action == "learn_progression" and chord:
            self.progression_model.observe(
                self.last_chord, chord, self.key, self.mode, self.genre
            )
        elif action == "correct_chord" and chord:
            self.progression_model.observe(
                self.last_chord, chord, self.key, self.mode, self.genre
            )
        elif action == "try_inversion" and self.current_chord:
            root = self.current_chord.get("root")
            quality = self.current_chord.get("quality", "major")
            next_inv = (int(self.current_chord.get("inversion", 0)) + 1) % max(
                1, len(self.current_chord.get("frequencies", []))
            )
            try:
                self.current_chord = build_chord(
                    root, quality, self.key, self.mode, self.genre, inversion=next_inv
                )
            except ValueError:
                pass
        return {"action": action, "accepted": action in {
            "correct_chord", "wrong_chord", "try_inversion",
            "change_style", "reduce_intensity", "increase_intensity",
            "save_arrangement", "learn_progression",
        }}

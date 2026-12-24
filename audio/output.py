"""Low-cost polyphonic additive organ prototype for chord playback."""
import logging
import math
import threading
import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)

class OrganSynth:
    def __init__(self, sample_rate=48000):
        self.sample_rate = int(sample_rate)
        self.stream = None
        self._lock = threading.Lock()
        self._stream_lock = threading.RLock()
        self._frequencies = []
        self._bass_frequency = None
        self._enabled = False
        self._phase = 0
        self._bass_phase = 0
        self._voice_phases = {}
        self._gain = 0.12
        self._master_volume = 1.0
        self._chord_volume = 1.0
        self._bass_volume = 1.0
        self._intensity = 1.0
        self._active_notes = []
        self._shutdown_flag = False

    def set_note(self, frequency):
        # Backward-compatible single-note method.
        self.set_chord([frequency] if frequency else [], None)

    def set_master_volume(self, value):
        with self._lock:
            self._master_volume = max(0.0, min(1.5, float(value)))

    def set_chord_volume(self, value):
        with self._lock:
            self._chord_volume = max(0.0, min(1.5, float(value)))

    def set_bass_volume(self, value):
        with self._lock:
            self._bass_volume = max(0.0, min(1.5, float(value)))

    def set_intensity(self, value):
        with self._lock:
            self._intensity = max(0.0, min(1.5, float(value)))

    def emergency_all_notes_off(self):
        self.set_chord([], None)

    def set_chord(self, frequencies, bass_frequency=None):
        normalized_frequencies = []
        for frequency in frequencies or []:
            if not frequency:
                continue
            value = float(frequency)
            if not math.isfinite(value) or value <= 0:
                raise ValueError("Chord frequencies must be finite and positive.")
            normalized_frequencies.append(value)
        normalized_bass = None
        if bass_frequency is not None:
            normalized_bass = float(bass_frequency)
            if not math.isfinite(normalized_bass) or normalized_bass <= 0:
                raise ValueError("Bass frequency must be finite and positive.")

        with self._lock:
            self._frequencies = normalized_frequencies[:6]
            self._bass_frequency = normalized_bass
            # Track active notes for debugging
            self._active_notes = list(normalized_frequencies)
            if normalized_bass:
                self._active_notes.append(normalized_bass)

    def start(self):
        with self._stream_lock:
            if self.stream and self.stream.active:
                logger.warning("OrganSynth.start() called on already-active stream")
                return
            if self.stream:
                self._dispose_stream(self.stream)
                self.stream = None

            self._shutdown_flag = False
            stream = None
            try:
                stream = sd.OutputStream(samplerate=self.sample_rate, channels=1,
                                         dtype="float32", blocksize=0,
                                         callback=self._callback)
                stream.start()
                self.stream = stream
                with self._lock:
                    self._enabled = True
                logger.info("OrganSynth started")
            except Exception as exc:
                with self._lock:
                    self._enabled = False
                    self._active_notes = []
                if stream is not None:
                    try:
                        self._dispose_stream(stream)
                    except Exception as cleanup_error:
                        self.stream = None
                        logger.error(f"Could not start audio output: {exc}. Stream cleanup also failed: {cleanup_error}")
                        raise RuntimeError(
                            f"Could not start audio output: {exc}. Stream cleanup "
                            f"also failed: {cleanup_error}"
                        ) from exc
                self.stream = None
                logger.error(f"Could not start audio output: {exc}")
                raise RuntimeError(f"Could not start audio output: {exc}") from exc

    def _callback(self, outdata, frames, _time_info, _status):
        with self._lock:
            freqs = list(self._frequencies) if self._enabled else []
            bass = self._bass_frequency if self._enabled else None
            master = self._master_volume
            chord_volume = self._chord_volume
            bass_volume = self._bass_volume
            intensity = self._intensity
        if not freqs and not bass:
            outdata.fill(0)
            return
        idx = np.arange(frames, dtype=np.float64)
        mix = np.zeros(frames, dtype=np.float64)
        active_phases = {}
        for freq in freqs:
            start_phase = self._voice_phases.get(freq, self._phase)
            phase = (start_phase + idx * freq / self.sample_rate) % 1.0
            # Fundamental with restrained drawbar-like harmonics.
            wave = (np.sin(2*np.pi*phase) + 0.22*np.sin(4*np.pi*phase)
                    + 0.08*np.sin(6*np.pi*phase))
            mix += (wave * chord_volume * intensity) / max(1, len(freqs))
            active_phases[freq] = (start_phase + frames * freq / self.sample_rate) % 1.0
        self._voice_phases = active_phases
        if bass:
            bphase = (self._bass_phase + idx * bass / self.sample_rate) % 1.0
            mix += 0.45 * bass_volume * np.sin(2*np.pi*bphase)
            self._bass_phase = (self._bass_phase + frames * bass / self.sample_rate) % 1.0
        else:
            self._bass_phase = 0.0
        self._phase = (self._phase + frames * 0.37 / self.sample_rate) % 1.0
        # Soft limiter keeps dense chords from clipping.
        outdata[:, 0] = (self._gain * master * np.tanh(mix)).astype(np.float32)

    @staticmethod
    def _dispose_stream(stream):
        try:
            if stream and stream.active:
                try:
                    stream.stop()
                except Exception as exc:
                    logger.error(f"Error stopping stream: {exc}")
        except Exception as exc:
            logger.error(f"Error checking stream state: {exc}")
        finally:
            if stream:
                try:
                    stream.close()
                except Exception as exc:
                    logger.error(f"Error closing stream: {exc}")

    def stop(self):
        with self._stream_lock:
            if self._shutdown_flag:
                logger.warning("OrganSynth.stop() called after shutdown")
                return
            self._shutdown_flag = True
            
            stream, self.stream = self.stream, None
            with self._lock:
                self._enabled = False
                self._frequencies = []
                self._bass_frequency = None
                self._active_notes = []
            if stream is not None:
                self._dispose_stream(stream)
            logger.info("OrganSynth stopped")

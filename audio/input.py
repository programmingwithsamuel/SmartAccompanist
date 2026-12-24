from collections import deque
import logging
import queue
import threading
import numpy as np
import sounddevice as sd

from music.pitch import detect_pitch
from music.multipitch import detect_multiple_pitches
from music.vocal_analysis import VocalAnalyzer
from audio.processing import AudioPreprocessor
from music.key_estimation import KeyEstimator
from music.tempo_estimator import TempoEstimator
from music.melody_fingerprint import LiveMelodyCapture

logger = logging.getLogger(__name__)

class AudioListener:
    analysis_window_size = 2048
    analysis_hop_size = 1024
    multipitch_interval = 4

    def __init__(self, brain, device_index=None, sample_rate=48000, block_size=0,
                 recognizer=None):
        self.brain = brain
        self.recognizer = recognizer
        self.device_index = device_index
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.stream = None
        self.callback = None
        self.error = None
        self._lock = threading.Lock()
        self._stream_lock = threading.RLock()
        self._analysis_window = np.zeros(self.analysis_window_size, dtype=np.float32)
        self._write_position = 0
        self._buffered_samples = 0
        self._samples_since_analysis = 0
        self._analysis_frame_count = 0
        self._last_voices = []
        self._shutdown_flag = False
        self.preprocessor = AudioPreprocessor(sample_rate)
        self.vocal_analyzer = VocalAnalyzer()
        self.key_estimator = KeyEstimator(window_size=16, stabilization_frames=8)
        self.tempo_estimator = TempoEstimator(sample_rate=sample_rate)
        self._pitch_history = deque(maxlen=64)
        self.live_melody_capture = LiveMelodyCapture(max_notes=32)
        self._audio_elapsed = 0.0
        self._last_recognition_event_count = 0
        self._recognition_requests = queue.Queue(maxsize=1)
        self._recognition_lock = threading.Lock()
        self._recognition_snapshot = {"status": "disabled", "matches": []}
        self._recognition_stop = threading.Event()
        self._recognition_thread = None

    def start(self, callback):
        with self._stream_lock:
            if self.stream and self.stream.active:
                logger.warning("AudioListener.start() called on already-active stream")
                return
            if self.stream:
                self._close_stream()
            
            self._shutdown_flag = False
            self.callback = callback
            self.error = None
            self.preprocessor = AudioPreprocessor(self.sample_rate)
            self.vocal_analyzer = VocalAnalyzer()
            self.key_estimator = KeyEstimator(window_size=16, stabilization_frames=8)
            self.tempo_estimator = TempoEstimator(sample_rate=self.sample_rate)
            self._pitch_history = deque(maxlen=64)
            self.live_melody_capture.clear()
            self._audio_elapsed = 0.0
            self._last_recognition_event_count = 0
            with self._recognition_lock:
                self._recognition_snapshot = {
                    "status": "waiting" if self.recognizer else "disabled",
                    "matches": [],
                }
            if self.recognizer:
                self._start_recognition_worker()
            self._analysis_window.fill(0)
            self._write_position = 0
            self._buffered_samples = 0
            self._samples_since_analysis = 0
            self._analysis_frame_count = 0
            self._last_voices = []
            while True:
                try:
                    self._recognition_requests.get_nowait()
                except queue.Empty:
                    break
            stream = None
            try:
                sd.check_input_settings(device=self.device_index,
                                        channels=1, dtype="float32",
                                        samplerate=self.sample_rate)
                stream = sd.InputStream(
                    device=self.device_index, channels=1, samplerate=self.sample_rate,
                    blocksize=self.block_size, dtype="float32",
                    callback=self._audio_callback)
                stream.start()
                self.stream = stream
                logger.info(f"AudioListener started on device {self.device_index} at {self.sample_rate} Hz")
            except Exception as exc:
                self._stop_recognition_worker()
                self.callback = None
                if stream is not None:
                    try:
                        self._dispose_stream(stream)
                    except Exception as cleanup_error:
                        self.stream = None
                        logger.error(f"Could not start microphone device {self.device_index}: {exc}. Stream cleanup also failed: {cleanup_error}")
                        raise RuntimeError(
                            f"Could not start microphone device {self.device_index} "
                            f"at {self.sample_rate} Hz: {exc}. Stream cleanup also failed: "
                            f"{cleanup_error}"
                        ) from exc
                self.stream = None
                logger.error(f"Could not start microphone device {self.device_index} at {self.sample_rate} Hz: {exc}")
                raise RuntimeError(
                    f"Could not start microphone device {self.device_index} "
                    f"at {self.sample_rate} Hz: {exc}"
                ) from exc

    def _dispose_stream(self, stream):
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

    def _close_stream(self):
        stream, self.stream = self.stream, None
        self.callback = None
        if stream is not None:
            self._dispose_stream(stream)
        logger.info("AudioListener stopped")

    def stop(self):
        with self._stream_lock:
            if self._shutdown_flag:
                logger.warning("AudioListener.stop() called after shutdown")
                return
            self._shutdown_flag = True
            self._close_stream()
            self._stop_recognition_worker()

    def _start_recognition_worker(self):
        self._recognition_stop.clear()
        if self._recognition_thread and self._recognition_thread.is_alive():
            return
        self._recognition_thread = threading.Thread(
            target=self._recognition_loop,
            name="SongRecognitionWorker",
            daemon=True,
        )
        self._recognition_thread.start()

    def _stop_recognition_worker(self):
        self._recognition_stop.set()
        thread = self._recognition_thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
            if thread.is_alive():
                logger.warning("Song recognition worker did not stop within 2 seconds")
        self._recognition_thread = None

    def _recognition_loop(self):
        while not self._recognition_stop.is_set():
            try:
                notes = self._recognition_requests.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                matches = self.recognizer.recognize(notes)
                snapshot = {
                    "status": "candidate" if matches else "no_match",
                    "matches": matches,
                }
            except Exception as exc:
                logger.exception("Live song recognition failed")
                snapshot = {"status": "error", "matches": [], "error": str(exc)}
            with self._recognition_lock:
                self._recognition_snapshot = snapshot

    def _queue_song_recognition(self, notes):
        try:
            self._recognition_requests.put_nowait(notes)
        except queue.Full:
            try:
                self._recognition_requests.get_nowait()
            except queue.Empty:
                pass
            try:
                self._recognition_requests.put_nowait(notes)
            except queue.Full:
                return
        with self._recognition_lock:
            self._recognition_snapshot = {"status": "recognizing", "matches": []}

    def _get_song_recognition(self):
        with self._recognition_lock:
            return dict(self._recognition_snapshot)

    def _write_analysis_samples(self, samples):
        end = self._write_position + samples.size
        if end <= self.analysis_window_size:
            self._analysis_window[self._write_position:end] = samples
        else:
            first_size = self.analysis_window_size - self._write_position
            self._analysis_window[self._write_position:] = samples[:first_size]
            self._analysis_window[:end - self.analysis_window_size] = samples[first_size:]
        self._write_position = end % self.analysis_window_size
        self._buffered_samples = min(
            self.analysis_window_size,
            self._buffered_samples + samples.size,
        )

    def _collect_analysis_frames(self, audio):
        samples = np.asarray(audio, dtype=np.float32).reshape(-1)
        if not samples.size:
            return []

        frames = []
        offset = 0
        if self._buffered_samples < self.analysis_window_size:
            needed = self.analysis_window_size - self._buffered_samples
            count = min(needed, samples.size)
            self._write_analysis_samples(samples[:count])
            offset += count
            if self._buffered_samples < self.analysis_window_size:
                return frames
            frames.append(self._get_ordered_analysis_frame())
            self._samples_since_analysis = 0

        while offset < samples.size:
            needed = self.analysis_hop_size - self._samples_since_analysis
            count = min(needed, samples.size - offset)
            self._write_analysis_samples(samples[offset:offset + count])
            offset += count
            self._samples_since_analysis += count
            if self._samples_since_analysis == self.analysis_hop_size:
                frames.append(self._get_ordered_analysis_frame())
                self._samples_since_analysis = 0
        return frames

    def _get_ordered_analysis_frame(self):
        if self._write_position == 0:
            return self._analysis_window.copy()
        return np.concatenate((
            self._analysis_window[self._write_position:],
            self._analysis_window[:self._write_position],
        ))

    def _voices_for_frame(self, audio):
        self._analysis_frame_count += 1
        if self._analysis_frame_count % self.multipitch_interval == 0:
            self._last_voices = detect_multiple_pitches(audio, self.sample_rate)
        return self._last_voices

    def _audio_callback(self, indata, _frames, _time_info, status):
        # Safety check: avoid processing if shutdown flag is set
        if self._shutdown_flag:
            return
        
        try:
            if status:
                self.error = str(status)
            raw = np.asarray(indata[:, 0], dtype=np.float32).copy()
            analysis_frames = self._collect_analysis_frames(raw)
            if not analysis_frames:
                return
        except Exception as exc:
            error = f"Audio processing error: {exc}"
            self.error = None
            callback = self.callback
            if callback:
                callback({}, error)
            return

        result = None
        try:
            for analysis_frame in analysis_frames:
                frame_step = self.analysis_hop_size / float(self.sample_rate)
                self._audio_elapsed += frame_step
                audio, raw_rms = self.preprocessor.process(analysis_frame)
                pitch = detect_pitch(
                    audio, self.sample_rate, min_hz=75.0, max_hz=1000.0,
                    min_confidence=0.48 if raw_rms >= 0.002 else 0.60,
                )
                voices = self._voices_for_frame(audio)
                vocal = self.vocal_analyzer.analyze(pitch, raw_rms, voices, audio)

                if pitch:
                    self._pitch_history.append(pitch.copy())
                key = self.key_estimator.process(pitch)
                tempo = self.tempo_estimator.process_frame(audio, raw_rms)

                # The singing classifier is descriptive; a valid voiced pitch
                # should still reach the harmony engine during short syllables.
                accepted_pitch = pitch
                with self._lock:
                    if hasattr(self.brain, "update_song_position"):
                        self.brain.update_song_position(frame_step)
                    try:
                        result = self.brain.process(accepted_pitch, vocal_state=vocal["state"])
                    except TypeError:
                        result = self.brain.process(accepted_pitch)

                if self.recognizer:
                    if accepted_pitch and result.get("stable"):
                        note_added = self.live_melody_capture.add_note(
                            accepted_pitch, self._audio_elapsed
                        )
                        event_count = self.live_melody_capture.event_count
                        if (
                            note_added
                                and event_count >= self.recognizer.MIN_NOTES_FOR_MATCH
                            and event_count - self._last_recognition_event_count >= 2
                        ):
                            sequence = self.live_melody_capture.get_sequence(
                                    min_notes=self.recognizer.MIN_NOTES_FOR_MATCH
                            )
                            if sequence:
                                self._queue_song_recognition(sequence)
                                self._last_recognition_event_count = event_count
                    elif not accepted_pitch:
                        self.live_melody_capture.break_phrase(self._audio_elapsed)

                step = max(1, len(audio) // 100)
                result.update({
                    "vocal_state": vocal["state"],
                    "likely_singing": vocal["likely_singing"],
                    "voices": voices,
                    "input_level": raw_rms,
                    "samples": audio[::step][:100].copy(),
                    "voiced_ratio": vocal["voiced_ratio"],
                    "key_estimate": key,
                    "tempo_estimate": tempo,
                    "song_recognition": self._get_song_recognition(),
                })
        except Exception as exc:
            error = f"Audio processing error: {exc}"
            self.error = None
            callback = self.callback
            if callback:
                callback({}, error)
            return

        error = self.error
        self.error = None
        callback = self.callback
        if callback and result is not None:
            callback(result, error)

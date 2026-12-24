"""Lightweight audio worker thread for real-time processing.

This module provides a QThread-based worker that handles audio processing
off the main UI thread and audio callback thread. It uses a bounded queue
to prevent memory issues and ensure responsive processing.

Key features:
- QThread-based for Qt integration
- Bounded queue (max 10 frames) to prevent memory overflow
- Graceful degradation when processing falls behind
- Safe shutdown with proper cleanup
- Qt signal emission to UI thread
"""
import logging
import queue
import threading
import numpy as np
from PySide6.QtCore import QThread, Signal, QObject

logger = logging.getLogger(__name__)


class AudioWorker(QThread):
    """Background worker for audio processing.
    
    This worker receives audio frames from the audio callback and
    performs pitch detection, vocal analysis, key estimation, and
    tempo estimation in a background thread.
    
    It uses a bounded queue to prevent memory issues and gracefully
    handles cases where processing cannot keep up with incoming audio.
    """
    
    # Qt signals
    analysis_ready = Signal(object, object)  # result, error
    error_occurred = Signal(str)  # error message
    
    def __init__(self, parent=None):
        """Initialize the audio worker.
        
        Args:
            parent: Parent QObject
        """
        super().__init__(parent)
        self._queue = queue.Queue(maxsize=10)  # Bounded queue
        self._shutdown_flag = threading.Event()
        self._running = False
        
        # Analysis components (initialized in run())
        self._pitch_processor = None
        self._vocal_analyzer = None
        self._key_estimator = None
        self._tempo_estimator = None
        self._frame_count = 0
        
        # Statistics
        self._frames_processed = 0
        self._frames_dropped = 0
    
    def initialize(self, pitch_processor, vocal_analyzer, key_estimator, tempo_estimator):
        """Initialize analysis components.
        
        Args:
            pitch_processor: Pitch detection object
            vocal_analyzer: Vocal analysis object
            key_estimator: Key estimation object
            tempo_estimator: Tempo estimation object
        """
        self._pitch_processor = pitch_processor
        self._vocal_analyzer = vocal_analyzer
        self._key_estimator = key_estimator
        self._tempo_estimator = tempo_estimator
    
    def push_frame(self, audio_frame, raw_rms, frame_time):
        """Push an audio frame for processing.
        
        Args:
            audio_frame: Audio numpy array
            raw_rms: Pre-computed RMS energy
            frame_time: Frame timestamp
        
        Returns:
            True if frame queued, False if queue full
        """
        if self._shutdown_flag.is_set():
            return False
        
        try:
            self._queue.put_nowait((audio_frame, raw_rms, frame_time))
            return True
        except queue.Full:
            self._frames_dropped += 1
            logger.warning("Audio worker queue full, dropping frame")
            return False
    
    def run(self):
        """Main worker loop."""
        self._running = True
        
        while not self._shutdown_flag.is_set():
            try:
                # Get frame with timeout to allow shutdown check
                frame_data = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            
            audio_frame, raw_rms, frame_time = frame_data
            
            try:
                result = self._process_frame(audio_frame, raw_rms, frame_time)
                self._frames_processed += 1
                self.analysis_ready.emit(result, None)
                
            except Exception as exc:
                logger.error(f"Error processing frame: {exc}")
                self.error_occurred.emit(str(exc))
            
            self._queue.task_done()
        
        self._running = False
    
    def _process_frame(self, audio_frame, raw_rms, frame_time):
        """Process a single audio frame.
        
        Args:
            audio_frame: Audio numpy array
            raw_rms: Pre-computed RMS energy
            frame_time: Frame timestamp
        
        Returns:
            Dict with all analysis results
        """
        self._frame_count += 1
        
        # Pitch detection
        pitch_result = self._pitch_processor.process(audio_frame, self._vocal_analyzer)
        
        # Vocal analysis
        vocal_result = self._vocal_analyzer.analyze(
            pitch_result, raw_rms, frame_time
        )
        
        # Key estimation (every N frames to save CPU)
        key_result = None
        if self._frame_count % 4 == 0:  # Every 4th frame
            key_result = self._key_estimator.process(pitch_result)
        
        # Tempo estimation (every N frames)
        tempo_result = None
        if self._frame_count % 2 == 0:  # Every 2nd frame
            tempo_result = self._tempo_estimator.process_frame(audio_frame, raw_rms)
        
        return {
            "pitch": pitch_result,
            "vocal": vocal_result,
            "key": key_result,
            "tempo": tempo_result,
            "frame_count": self._frame_count,
            "frames_dropped": self._frames_dropped,
        }
    
    def stop(self):
        """Stop the worker thread."""
        self._shutdown_flag.set()
        self.wait()
    
    def is_running(self):
        """Check if worker is running."""
        return self._running
    
    def get_stats(self):
        """Get processing statistics."""
        return {
            "frames_processed": self._frames_processed,
            "frames_dropped": self._frames_dropped,
        }
    
    def reset_stats(self):
        """Reset statistics counters."""
        self._frames_processed = 0
        self._frames_dropped = 0


class AudioProcessor:
    """Combined audio analysis processor.
    
    This class combines pitch detection, vocal analysis, key estimation,
    and tempo estimation into a single processing pipeline.
    """
    
    def __init__(self, sample_rate=48000):
        """Initialize the audio processor.
        
        Args:
            sample_rate: Audio sample rate in Hz
        """
        from music.pitch import detect_pitch
        from music.vocal_analysis import VocalAnalyzer
        from music.key_estimation import KeyEstimator
        from music.tempo_estimator import TempoEstimator
        
        self.sample_rate = int(sample_rate)
        
        # Initialize components
        self._pitch_processor = PitchProcessor(sample_rate)
        self._vocal_analyzer = VocalAnalyzer()
        self._key_estimator = KeyEstimator(window_size=16, min_confidence=0.6)
        self._tempo_estimator = TempoEstimator(sample_rate=sample_rate)
        
        # Pitch history for key estimation
        self._pitch_history = []
    
    def process(self, audio_frame, raw_rms):
        """Process an audio frame.
        
        Args:
            audio_frame: Audio numpy array
            raw_rms: Pre-computed RMS energy
        
        Returns:
            Dict with all analysis results
        """
        # Pitch detection
        pitch_result = self._pitch_processor.process(audio_frame, self._vocal_analyzer)
        
        # Track pitch for key estimation
        if pitch_result and pitch_result.get("note"):
            self._pitch_history.append(pitch_result.copy())
            # Keep only recent history
            if len(self._pitch_history) > 32:
                self._pitch_history = self._pitch_history[-32:]
        
        # Vocal analysis
        vocal_result = self._vocal_analyzer.analyze(
            pitch_result, raw_rms, self._pitch_history
        )
        
        # Key estimation
        key_result = self._key_estimator.process(pitch_result)
        
        # Tempo estimation
        tempo_result = self._tempo_estimator.process_frame(audio_frame, raw_rms)
        
        return {
            "pitch": pitch_result,
            "vocal": vocal_result,
            "key": key_result,
            "tempo": tempo_result,
        }
    
    def reset(self):
        """Reset all processors."""
        self._pitch_history.clear()
        self._vocal_analyzer = VocalAnalyzer()
        self._key_estimator = KeyEstimator(window_size=16, min_confidence=0.6)
        self._tempo_estimator = TempoEstimator(sample_rate=self.sample_rate)


class PitchProcessor:
    """Pitch detection wrapper with smoothing."""
    
    def __init__(self, sample_rate=48000):
        """Initialize pitch processor.
        
        Args:
            sample_rate: Audio sample rate in Hz
        """
        from music.pitch import detect_pitch
        
        self.sample_rate = int(sample_rate)
        self._detect_pitch = detect_pitch
        self._last_frequency = None
        self._smoothing_alpha = 0.3  # Exponential smoothing factor
        self._note_history = []
    
    def process(self, audio_frame, vocal_analyzer=None):
        """Process audio frame for pitch detection.
        
        Args:
            audio_frame: Audio numpy array
            vocal_analyzer: Optional VocalAnalyzer for state
        
        Returns:
            Dict with pitch result or None
        """
        # Detect pitch
        pitch = self._detect_pitch(
            audio_frame, 
            sample_rate=self.sample_rate, 
            min_hz=75.0, 
            max_hz=1000.0
        )
        
        if not pitch:
            self._last_frequency = None
            return None
        
        frequency = float(pitch.get("frequency", 0))
        
        # Apply exponential smoothing
        if self._last_frequency is not None:
            # Smooth frequency changes
            smoothed_freq = (self._smoothing_alpha * frequency + 
                           (1 - self._smoothing_alpha) * self._last_frequency)
            pitch["frequency"] = smoothed_freq
            
            # Recalculate note with smoothed frequency
            note = f"{pitch['note'][:-1]}{int(pitch['note'][-1])}"
            pitch["note"] = note
        
        self._last_frequency = frequency
        
        return pitch


def create_audio_worker():
    """Factory function to create an audio worker.
    
    Returns:
        AudioWorker instance
    """
    return AudioWorker()
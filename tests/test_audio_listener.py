import unittest
from unittest.mock import patch
from threading import Event

import numpy as np
from audio.input import AudioListener


class AudioListenerTests(unittest.TestCase):
    def test_stop_closes_stream_and_is_safe_to_repeat(self):
        class FakeStream:
            def __init__(self):
                self.active = False
                self.stop_calls = 0
                self.close_calls = 0

            def start(self):
                self.active = True

            def stop(self):
                self.stop_calls += 1
                self.active = False

            def close(self):
                self.close_calls += 1

        stream = FakeStream()
        listener = AudioListener(brain=None, device_index=0)
        with patch("audio.input.sd.check_input_settings"), patch(
                "audio.input.sd.InputStream", return_value=stream):
            listener.start(lambda result, error: None)
            listener.stop()
            listener.stop()

        self.assertEqual(stream.stop_calls, 1)
        self.assertEqual(stream.close_calls, 1)
        self.assertIsNone(listener.stream)
        self.assertIsNone(listener.callback)

    def test_failed_start_closes_created_stream(self):
        class FakeStream:
            active = False

            def __init__(self):
                self.close_calls = 0

            def start(self):
                raise RuntimeError("device unavailable")

            def close(self):
                self.close_calls += 1

        stream = FakeStream()
        listener = AudioListener(brain=None, device_index=0)
        with patch("audio.input.sd.check_input_settings"), patch(
                "audio.input.sd.InputStream", return_value=stream):
            with self.assertRaisesRegex(RuntimeError, "device unavailable"):
                listener.start(lambda result, error: None)

        self.assertEqual(stream.close_calls, 1)
        self.assertIsNone(listener.stream)
        self.assertIsNone(listener.callback)

    def test_stop_with_failed_stream_disposal_does_not_raise(self):
        class BrokenStream:
            def __init__(self):
                self.active = True

            def stop(self):
                raise RuntimeError("Cannot stop stream")

            def close(self):
                raise RuntimeError("Cannot close stream")

        listener = AudioListener(brain=None, device_index=0)
        listener.stream = BrokenStream()
        # Should not raise
        listener.stop()

    def test_start_after_stop_is_idempotent(self):
        class FakeStream:
            def __init__(self):
                self.active = False
                self.start_calls = 0

            def start(self):
                self.start_calls += 1
                self.active = True

            def stop(self):
                self.active = False

            def close(self):
                pass

        listener = AudioListener(brain=None, device_index=0)
        with patch("audio.input.sd.check_input_settings"), patch(
                "audio.input.sd.InputStream", return_value=FakeStream()):
            listener.start(lambda result, error: None)
            listener.stop()
            listener.start(lambda result, error: None)
            listener.stop()

    def test_shutdown_flag_prevents_callback_processing(self):
        class FakeBrain:
            def process(self, pitch):
                return {"note": "C4", "frequency": 261.63, "confidence": 0.9, "chord": None}

        brain = FakeBrain()
        listener = AudioListener(brain=brain)
        listener._shutdown_flag = True
        # Should not process audio when shutdown flag is set
        listener._audio_callback(np.ones((2048, 1), dtype=np.float32), 2048, None, None)
        # No exception should be raised

    def test_analysis_uses_overlapping_windows_with_half_window_hop(self):
        listener = AudioListener(brain=None)
        samples = np.arange(3072, dtype=np.float32)

        for start in range(0, 1536, 512):
            self.assertEqual(
                listener._collect_analysis_frames(samples[start:start + 512]),
                [],
            )
        first = listener._collect_analysis_frames(samples[1536:2048])
        self.assertEqual(len(first), 1)
        self.assertTrue(np.array_equal(first[0], samples[:2048]))

        self.assertEqual(listener._collect_analysis_frames(samples[2048:2560]), [])
        second = listener._collect_analysis_frames(samples[2560:3072])
        self.assertEqual(len(second), 1)
        self.assertTrue(np.array_equal(second[0], samples[1024:3072]))

    def test_large_audio_callback_produces_each_overlapping_window(self):
        listener = AudioListener(brain=None)
        samples = np.arange(4096, dtype=np.float32)

        frames = listener._collect_analysis_frames(samples)

        self.assertEqual(len(frames), 3)
        self.assertTrue(np.array_equal(frames[0], samples[:2048]))
        self.assertTrue(np.array_equal(frames[1], samples[1024:3072]))
        self.assertTrue(np.array_equal(frames[2], samples[2048:4096]))

    def test_multi_pitch_analysis_is_cached_between_refreshes(self):
        listener = AudioListener(brain=None)
        expected = [{"note": "A3", "frequency": 220.0}]
        with patch("audio.input.detect_multiple_pitches", return_value=expected) as detect:
            for _ in range(listener.multipitch_interval - 1):
                self.assertEqual(listener._voices_for_frame(np.zeros(2048)), [])
            result = listener._voices_for_frame(np.zeros(2048))
            self.assertIs(result, expected)
            self.assertEqual(listener._voices_for_frame(np.zeros(2048)), expected)

        detect.assert_called_once()

    def test_voiced_pitch_is_not_discarded_by_singing_classifier(self):
        class FakeBrain:
            def __init__(self):
                self.received = []

            def process(self, pitch):
                self.received.append(pitch)
                return {"note": pitch["note"], "frequency": pitch["frequency"],
                        "confidence": pitch["confidence"], "chord": None}

        brain = FakeBrain()
        listener = AudioListener(brain=brain)
        listener.preprocessor.process = lambda audio: (audio, 0.01)
        listener.vocal_analyzer.analyze = lambda *args: {
            "likely_singing": False,
            "state": "Voiced sound — checking",
            "voiced_ratio": 0.5,
        }
        pitch = {"note": "A3", "frequency": 220.0, "confidence": 0.8}
        with patch("audio.input.detect_pitch", return_value=pitch):
            listener._audio_callback(np.ones((2048, 1), dtype=np.float32),
                                     2048, None, None)

        self.assertEqual(brain.received, [pitch])

    def test_live_melody_uses_background_song_recognizer(self):
        class FakeBrain:
            def process(self, pitch):
                return {
                    "note": pitch["note"],
                    "frequency": pitch["frequency"],
                    "confidence": pitch["confidence"],
                    "stable": True,
                    "chord": None,
                }

        class FakeRecognizer:
            MIN_NOTES_FOR_MATCH = 8

            def __init__(self):
                self.called = Event()
                self.notes = None

            def recognize(self, notes):
                self.notes = notes
                self.called.set()
                return [{"title": "Synthetic tune", "confidence": 0.91}]

        notes = ["C4", "D4", "E4", "G4", "F4", "E4", "D4", "C4"]
        pitches = [
            {"note": note, "frequency": 260.0, "confidence": 0.9}
            for note in notes
        ]
        recognizer = FakeRecognizer()
        listener = AudioListener(FakeBrain(), recognizer=recognizer)
        listener.preprocessor.process = lambda audio: (audio, 0.01)
        listener.vocal_analyzer.analyze = lambda *args: {
            "likely_singing": True,
            "state": "Singing",
            "voiced_ratio": 1.0,
        }
        listener._voices_for_frame = lambda _audio: []
        listener._start_recognition_worker()
        try:
            with patch("audio.input.detect_pitch", side_effect=pitches):
                listener._audio_callback(
                    np.ones((2048, 1), dtype=np.float32), 2048, None, None
                )
                for _ in range(7):
                    listener._audio_callback(
                        np.ones((1024, 1), dtype=np.float32), 1024, None, None
                    )

            self.assertTrue(recognizer.called.wait(2.0))
            self.assertEqual(len(recognizer.notes), 8)
            self.assertEqual(listener._get_song_recognition()["status"], "candidate")
        finally:
            listener.stop()


if __name__ == "__main__":
    unittest.main()

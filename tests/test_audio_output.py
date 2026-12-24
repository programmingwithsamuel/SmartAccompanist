import unittest
from unittest.mock import patch

from audio.output import OrganSynth


class OrganSynthTests(unittest.TestCase):
    def test_start_and_stop_are_idempotent(self):
        class FakeStream:
            def __init__(self):
                self.active = False
                self.start_calls = 0
                self.stop_calls = 0
                self.close_calls = 0

            def start(self):
                self.start_calls += 1
                self.active = True

            def stop(self):
                self.stop_calls += 1
                self.active = False

            def close(self):
                self.close_calls += 1

        stream = FakeStream()
        synth = OrganSynth()
        with patch("audio.output.sd.OutputStream", return_value=stream):
            synth.start()
            synth.start()
            synth.stop()
            synth.stop()

        self.assertEqual(stream.start_calls, 1)
        self.assertEqual(stream.stop_calls, 1)
        self.assertEqual(stream.close_calls, 1)
        self.assertIsNone(synth.stream)

    def test_failed_start_closes_created_stream(self):
        class FakeStream:
            active = False

            def __init__(self):
                self.close_calls = 0

            def start(self):
                raise RuntimeError("output unavailable")

            def close(self):
                self.close_calls += 1

        stream = FakeStream()
        synth = OrganSynth()
        with patch("audio.output.sd.OutputStream", return_value=stream):
            with self.assertRaisesRegex(RuntimeError, "output unavailable"):
                synth.start()

        self.assertEqual(stream.close_calls, 1)
        self.assertIsNone(synth.stream)

    def test_stop_with_failed_stream_disposal_does_not_raise(self):
        class BrokenStream:
            def __init__(self):
                self.active = True

            def stop(self):
                raise RuntimeError("Cannot stop stream")

            def close(self):
                raise RuntimeError("Cannot close stream")

        synth = OrganSynth()
        synth.stream = BrokenStream()
        # Should not raise
        synth.stop()

    def test_shutdown_flag_prevents_duplicate_stop(self):
        synth = OrganSynth()
        with patch("audio.output.sd.OutputStream", return_value=FakeStreamForSynth()):
            synth.start()
            synth.stop()
            synth.stop()  # Should not raise or duplicate cleanup

    def test_rejects_non_finite_chord_frequencies(self):
        synth = OrganSynth()
        with self.assertRaisesRegex(ValueError, "finite and positive"):
            synth.set_chord([float("inf")])


# Helper for testing
class FakeStreamForSynth:
    def __init__(self):
        self.active = False
        self.start_calls = 0
        self.stop_calls = 0
        self.close_calls = 0

    def start(self):
        self.start_calls += 1
        self.active = True

    def stop(self):
        self.stop_calls += 1
        self.active = False

    def close(self):
        self.close_calls += 1


if __name__ == "__main__":
    unittest.main()

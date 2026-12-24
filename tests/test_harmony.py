import math
import unittest
from music.harmony import chord_candidates_for_note, chord_for_note, parse_chord_label
from music.voicing import voice_lead_chord

class ChordEngineTests(unittest.TestCase):
    def test_c_major_tonic_triad(self):
        chord = chord_for_note("C4", "C", "Major", "Pop")
        self.assertEqual(chord["label"], "C")
        self.assertEqual(len(chord["frequencies"]), 3)
        self.assertEqual(chord["bass"], "C2")

    def test_minor_key_harmonizes(self):
        chord = chord_for_note("A4", "A", "Minor", "Pop")
        self.assertEqual(chord["label"], "Am")
        self.assertEqual(len(chord["frequencies"]), 3)

    def test_jazz_adds_color_tones(self):
        chord = chord_for_note("C4", "C", "Major", "Jazz")
        self.assertEqual(chord["label"], "Cmaj9")
        self.assertGreaterEqual(len(chord["frequencies"]), 5)

    def test_highlife_uses_seventh_voicing(self):
        chord = chord_for_note("C4", "C", "Major", "Highlife")
        self.assertEqual(chord["label"], "Cmaj7")
        self.assertEqual(len(chord["frequencies"]), 4)

    def test_candidates_are_diatonic_chords_containing_melody_note(self):
        candidates = chord_candidates_for_note("E4", "C", "Major", "Pop")
        self.assertEqual([chord["label"] for chord in candidates], ["Em", "C", "Am"])

    def test_voice_leading_keeps_chord_tones_and_reduces_movement(self):
        previous = chord_for_note("C4", "C", "Major", "Pop")
        current = chord_for_note("G4", "C", "Major", "Pop")
        led = voice_lead_chord(current, previous)

        def midi(frequency):
            return round(69 + 12 * math.log2(frequency / 440.0))

        original_notes = sorted(midi(frequency) % 12 for frequency in current["frequencies"])
        led_notes = sorted(midi(frequency) % 12 for frequency in led["frequencies"])
        previous_midis = [midi(frequency) for frequency in previous["frequencies"]]
        original_midis = [midi(frequency) for frequency in current["frequencies"]]
        led_midis = [midi(frequency) for frequency in led["frequencies"]]

        self.assertEqual(led_notes, original_notes)
        self.assertLessEqual(
            sum(abs(new - old) for new, old in zip(led_midis, previous_midis)),
            sum(abs(new - old) for new, old in zip(original_midis, previous_midis)),
        )

    def test_voice_leading_across_different_chord_sizes(self):
        triad = chord_for_note("C4", "C", "Major", "Pop")
        seventh = chord_for_note("G4", "C", "Major", "Highlife")
        led = voice_lead_chord(seventh, triad)
        self.assertEqual(len(led["frequencies"]), 4)
        self.assertTrue(all(48 <= round(69 + 12 * math.log2(f / 440.0)) <= 84 for f in led["frequencies"]))

    def test_parse_chord_label_supports_slash_chords(self):
        slash = parse_chord_label("G/B", "C", "Major")
        self.assertIsNotNone(slash)
        self.assertEqual(slash["label"], "G/B")
        self.assertEqual(slash["bass"], "B2")
        self.assertIsNone(parse_chord_label("G/H", "C", "Major"))
        self.assertIsNone(parse_chord_label("G/B/D", "C", "Major"))

if __name__ == "__main__":
    unittest.main()

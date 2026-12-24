import math
from itertools import product

from music.harmony import midi_to_frequency, midi_to_name


def _frequency_to_midi(frequency):
    return int(round(69 + 12 * math.log2(frequency / 440.0)))


def _voicing_movement(candidate, previous):
    """Compute voice-leading distance even when chord sizes differ."""
    if len(candidate) == len(previous):
        return sum(abs(new - old) for new, old in zip(candidate, previous))
    return sum(min(abs(new - old) for old in previous) for new in candidate)


def voice_lead_chord(chord, previous_chord=None):
    """Choose a nearby octave/inversion layout without changing chord tones."""
    if not chord or not previous_chord:
        return chord

    base = [_frequency_to_midi(freq) for freq in chord["frequencies"]]
    previous = [
        _frequency_to_midi(freq) for freq in previous_chord["frequencies"]
    ]
    if not base or not previous:
        return chord

    best = None
    for shift_options in ((-12, 0, 12), (-24, -12, 0, 12, 24)):
        for shifts in product(shift_options, repeat=len(base)):
            candidate = sorted(note + shift for note, shift in zip(base, shifts))
            if len(set(candidate)) != len(candidate):
                continue
            if candidate[0] < 48 or candidate[-1] > 84:
                continue
            movement = _voicing_movement(candidate, previous)
            score = (movement, tuple(candidate))
            if best is None or score < best[0]:
                best = (score, candidate)
        if best is not None:
            break

    if best is None:
        return chord

    result = dict(chord)
    result["frequencies"] = [midi_to_frequency(note) for note in best[1]]
    result["notes"] = [midi_to_name(note) for note in best[1]]

    bass_midi = _frequency_to_midi(chord["bass_frequency"])
    previous_bass = _frequency_to_midi(previous_chord["bass_frequency"])
    bass_options = [
        note for note in range(36, 56) if note % 12 == bass_midi % 12
    ]
    if bass_options:
        selected_bass = min(
            bass_options,
            key=lambda note: (abs(note - previous_bass), abs(note - bass_midi)),
        )
        result["bass"] = midi_to_name(selected_bass)
        result["bass_frequency"] = midi_to_frequency(selected_bass)
    return result

"""Genre-aware diatonic chord voicings for the SmartAccompanist prototype."""
import re

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_ALIASES = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}
SCALES = {
    "Major": [0, 2, 4, 5, 7, 9, 11],
    "Minor": [0, 2, 3, 5, 7, 8, 10],
}

# Triad qualities are derived from the scale; genre changes the color/voicing,
# not the underlying key. This is a deterministic accompaniment guide, not
# automatic transcription of a complete recording.
GENRE_COLORS = {
    "Auto": "triad", "Pop": "triad", "Rock": "triad", "Country": "triad",
    "Folk": "triad", "Afrobeats": "seventh", "Highlife": "seventh",
    "Gospel / Worship": "seventh", "R&B / Soul": "ninth", "Jazz": "ninth",
    "Blues": "seventh", "Reggae": "seventh", "Classical": "triad",
}

CHORD_QUALITY_INTERVALS = {
    "major": (0, 4, 7),
    "minor": (0, 3, 7),
    "diminished": (0, 3, 6),
    "augmented": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "dominant7": (0, 4, 7, 10),
    "major7": (0, 4, 7, 11),
    "minor7": (0, 3, 7, 10),
    "diminished7": (0, 3, 6, 9),
    "half-diminished": (0, 3, 6, 10),
    "add9": (0, 4, 7, 14),
    "sixth": (0, 4, 7, 9),
    "ninth": (0, 4, 7, 10, 14),
    "major9": (0, 4, 7, 11, 14),
    "minor9": (0, 3, 7, 10, 14),
}

QUALITY_SUFFIXES = {
    "major": "", "minor": "m", "diminished": "dim", "augmented": "aug",
    "sus2": "sus2", "sus4": "sus4", "dominant7": "7",
    "major7": "maj7", "minor7": "m7", "diminished7": "dim7",
    "half-diminished": "m7b5", "add9": "add9", "sixth": "6",
    "ninth": "9", "major9": "maj9", "minor9": "m9",
}


def build_chord(root, quality="major", key="C", mode="Major", genre="Auto",
                inversion=0):
    """Build a complete chord object for a named root and supported quality."""
    root = normalize_note(root)
    quality = str(quality).strip().lower().replace(" ", "-")
    if root is None:
        raise ValueError("Chord root must be a valid note name")
    if quality not in CHORD_QUALITY_INTERVALS:
        raise ValueError(f"Unsupported chord quality: {quality}")

    root_pc = NOTE_NAMES.index(root)
    intervals = CHORD_QUALITY_INTERVALS[quality]
    midis = [60 + root_pc + interval for interval in intervals]
    for index in range(len(midis)):
        while midis[index] - midis[0] > 12:
            midis[index] -= 12

    if inversion:
        inversion %= len(midis)
        midis = midis[inversion:] + [midi + 12 for midi in midis[:inversion]]

    voicing = list(midis)
    while len(voicing) > 1 and voicing[-1] - voicing[0] > 19:
        voicing[-1] -= 12
    voicing.sort()
    bass_midi = midis[inversion % len(midis)] - 24
    label = f"{root}{QUALITY_SUFFIXES[quality]}"
    return {
        "root": root, "quality": quality, "label": label,
        "notes": [midi_to_name(m) for m in voicing],
        "frequencies": [midi_to_frequency(m) for m in voicing],
        "bass": midi_to_name(bass_midi),
        "bass_frequency": midi_to_frequency(bass_midi),
        "key": f"{key} {mode}", "genre": genre, "inversion": inversion,
    }


def normalize_note(name):
    value = str(name).strip().upper().replace("♭", "B").replace("♯", "#")
    value = NOTE_ALIASES.get(value, value)
    return value if value in NOTE_NAMES else None


def note_to_pc(note):
    if not note:
        return None
    match = re.match(r"^([A-G](?:#|B)?)", str(note).upper())
    if not match:
        return None
    normalized = normalize_note(match.group(1))
    return NOTE_NAMES.index(normalized) if normalized else None


def midi_to_name(midi):
    return f"{NOTE_NAMES[int(midi) % 12]}{int(midi) // 12 - 1}"


def midi_to_frequency(midi):
    return 440.0 * (2.0 ** ((float(midi) - 69.0) / 12.0))


def _scale_degree(melody_pc, root_pc, scale):
    return min(
        range(7),
        key=lambda i: min(
            (melody_pc - (root_pc + scale[i])) % 12,
            ((root_pc + scale[i]) - melody_pc) % 12,
        ),
    )


def _chord_for_degree(degree, key, mode, genre):
    """Build the diatonic chord rooted at a scale degree."""
    root_pc = normalize_note(key)
    if root_pc is None:
        root_pc = "C"
    root_pc = NOTE_NAMES.index(root_pc)
    scale = SCALES.get(mode, SCALES["Major"])
    degree %= len(scale)
    # Correct triad intervals from the scale's stacked thirds.
    chord_midis = [60 + root_pc + scale[(degree + step) % 7] + (12 if degree + step >= 7 else 0)
                   for step in (0, 2, 4)]
    # Root is positioned around C3-C4; create an easy-to-read chord symbol.
    pcs = [(root_pc + scale[(degree + step) % 7] + (12 if degree + step >= 7 else 0)) % 12
           for step in (0, 2, 4)]
    third = (pcs[1] - pcs[0]) % 12
    fifth = (pcs[2] - pcs[0]) % 12
    quality = "dim" if third == 3 and fifth == 6 else ("minor" if third == 3 else "major")
    suffix = {"major": "", "minor": "m", "dim": "dim"}[quality]

    color = GENRE_COLORS.get(genre, "triad")
    # Add a diatonic seventh for richer genres; ninth is a color tone.
    seventh_interval = None
    if color in ("seventh", "ninth"):
        seventh_pc = (root_pc + scale[(degree + 6) % 7] + (12 if degree + 6 >= 7 else 0)) % 12
        seventh_interval = (seventh_pc - pcs[0]) % 12
        seventh_midi = chord_midis[0] + seventh_interval
        chord_midis.append(seventh_midi)
        if color == "ninth":
            ninth_pc = (pcs[0] + 2) % 12
            chord_midis.append(chord_midis[0] + ((ninth_pc - pcs[0]) % 12))

    # Drop overly close upper notes into a comfortable organ voicing.
    voicing = [chord_midis[0] - 12, chord_midis[1], chord_midis[2]]
    if len(chord_midis) >= 4:
        voicing.append(chord_midis[3])
    if len(chord_midis) >= 5:
        voicing.append(chord_midis[4])
    label_root = NOTE_NAMES[pcs[0]]
    label = f"{label_root}{suffix}"
    if color == "seventh":
        if quality == "major" and seventh_interval == 11:
            label += "maj7"
        elif quality == "minor" and seventh_interval == 10:
            label += "m7"
        elif quality == "dim" and seventh_interval == 10:
            label += "m7b5"
        else:
            label += "7"
    elif color == "ninth":
        if quality == "major" and seventh_interval == 11:
            label += "maj9"
        elif quality == "minor" and seventh_interval == 10:
            label += "m9"
        else:
            label += "9"
    bass_midi = chord_midis[0] - 24
    return {
        "root": label_root, "quality": quality, "label": label,
        "notes": [midi_to_name(m) for m in voicing],
        "frequencies": [midi_to_frequency(m) for m in voicing],
        "bass": midi_to_name(bass_midi), "bass_frequency": midi_to_frequency(bass_midi),
        "key": f"{key} {mode}", "genre": genre,
    }


def chord_candidates_for_note(note, key="C", mode="Major", genre="Auto"):
    """Return diatonic triads containing the melody note, with the legacy choice first."""
    root_name = normalize_note(key) or "C"
    root_pc = NOTE_NAMES.index(root_name)
    scale = SCALES.get(mode, SCALES["Major"])
    melody_pc = note_to_pc(note)
    if melody_pc is None:
        return []

    degree = _scale_degree(melody_pc, root_pc, scale)
    root_degrees = [degree, (degree - 2) % 7, (degree - 4) % 7]
    return [
        _chord_for_degree(root_degree, root_name, mode, genre)
        for root_degree in root_degrees
    ]


def chord_for_note(note, key="C", mode="Major", genre="Auto"):
    """Harmonize a detected melody note with a diatonic chord in selected key."""
    candidates = chord_candidates_for_note(note, key, mode, genre)
    return candidates[0] if candidates else None


def parse_chord_label(label, key="C", mode="Major", genre="Auto"):
    """Parse a chord label string and return a chord structure.
    
    Args:
        label: Chord label like "C", "Am", "G7", "Fmaj7", etc.
        key: Key context
        mode: Mode context
        genre: Genre for voicing
    
    Returns:
        Chord dict or None if invalid
    
    Examples:
        >>> parse_chord_label("C", "C", "Major")
        {'root': 'C', 'quality': 'major', 'label': 'C', ...}
        >>> parse_chord_label("Am7", "C", "Major")
        {'root': 'A', 'quality': 'minor7', 'label': 'Am7', ...}
    """
    if not label:
        return None

    label = label.strip()
    bass_override = None
    if "/" in label:
        parts = label.split("/")
        if len(parts) != 2:
            return None
        label, bass_token = parts[0].strip(), parts[1].strip()
        bass_override = normalize_note(bass_token)
        if bass_override is None:
            return None

    # Match root note (C, C#, Bb, etc.)
    match = re.match(r'^([A-G](?:#|b)?)', label)
    if not match:
        return None

    root = normalize_note(match.group(1))
    if not root:
        return None

    suffix = label[len(match.group(1)):].strip()

    # Map suffixes to quality names
    quality_map = {
        '': 'major',
        'm': 'minor',
        'min': 'minor',
        'dim': 'diminished',
        'aug': 'augmented',
        '+': 'augmented',
        'sus2': 'sus2',
        'sus4': 'sus4',
        '7': 'dominant7',
        'maj7': 'major7',
        'M7': 'major7',
        'm7': 'minor7',
        'min7': 'minor7',
        'dim7': 'diminished7',
        'm7b5': 'half-diminished',
        'add9': 'add9',
        '6': 'sixth',
        '9': 'ninth',
        'maj9': 'major9',
        'M9': 'major9',
        'm9': 'minor9',
        'min9': 'minor9',
    }

    quality = quality_map.get(suffix)
    if quality is None:
        return None

    try:
        chord = build_chord(root, quality, key, mode, genre, inversion=0)
        if bass_override is not None:
            bass_pc = NOTE_NAMES.index(bass_override)
            bass_midi = 36 + bass_pc
            chord["bass"] = midi_to_name(bass_midi)
            chord["bass_frequency"] = midi_to_frequency(bass_midi)
            chord["label"] = f"{chord['label']}/{bass_override}"
        return chord
    except (ValueError, KeyError):
        return None

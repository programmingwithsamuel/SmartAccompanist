"""Conservative cross-source musical work matching."""
import re
import unicodedata


def normalize_title(title):
    if not title:
        return ""
    value = unicodedata.normalize("NFKD", str(title)).encode("ascii", "ignore").decode()
    value = value.lower()
    value = re.sub(r"\b(the|a|an)\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def interval_signature(notes):
    pitches = []
    for note in notes or []:
        try:
            pitches.append(int(note["pitch"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if len(pitches) < 2:
        return ()
    return tuple(right - left for left, right in zip(pitches, pitches[1:]))


def chord_signature(chords):
    return tuple(
        str(chord.get("chord") or chord.get("symbol") or "").strip().upper()
        for chord in (chords or [])
        if isinstance(chord, dict)
    )


def match_score(left, right):
    """Return 0..1 evidence score.  A title match alone never creates a match."""
    score = 0.0
    evidence = 0

    left_title = normalize_title(left.get("title"))
    right_title = normalize_title(right.get("title"))
    if left_title and left_title == right_title:
        score += 0.25
        evidence += 1

    left_people = {
        normalize_title(left.get("artist") or ""),
        normalize_title(left.get("composer") or ""),
    } - {""}
    right_people = {
        normalize_title(right.get("artist") or ""),
        normalize_title(right.get("composer") or ""),
    } - {""}
    if left_people and right_people and left_people & right_people:
        score += 0.25
        evidence += 1

    left_intervals = interval_signature(left.get("melody") or [])
    right_intervals = interval_signature(right.get("melody") or [])
    if left_intervals and right_intervals:
        size = min(len(left_intervals), len(right_intervals))
        if size:
            differences = sum(
                abs(a - b)
                for a, b in zip(left_intervals[:size], right_intervals[:size])
            )
            melody_score = max(0.0, 1.0 - differences / (size * 12.0))
            if melody_score >= 0.85:
                score += 0.35 * melody_score
                evidence += 1

    left_chords = chord_signature(left.get("chords") or left.get("chord_progression") or [])
    right_chords = chord_signature(right.get("chords") or right.get("chord_progression") or [])
    if left_chords and right_chords:
        size = min(len(left_chords), len(right_chords))
        exact = sum(a == b for a, b in zip(left_chords[:size], right_chords[:size]))
        chord_score = exact / size
        if chord_score >= 0.75:
            score += 0.15 * chord_score
            evidence += 1

    if evidence < 2:
        return 0.0
    return min(1.0, score)

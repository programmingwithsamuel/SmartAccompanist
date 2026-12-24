class MarkovProgressionModel:
    """Select among compatible chords using locally observed transition counts."""

    def __init__(self, memory):
        self.memory = memory

    def choose(self, candidates, previous_chord, key, mode, genre):
        if not candidates or not previous_chord:
            return candidates[0] if candidates else None

        counts = self.memory.chord_transition_counts(
            key, mode, genre, previous_chord
        )
        return max(
            enumerate(candidates),
            key=lambda item: (counts.get(item[1]["label"], 0), -item[0]),
        )[1]

    def observe(self, previous_chord, chord, key, mode, genre):
        if previous_chord and chord:
            self.memory.remember_chord_transition(
                key, mode, genre, previous_chord, chord
            )

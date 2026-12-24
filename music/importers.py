"""Offline import pipelines for MIDI, WAV/MP3 and PDF sources."""
import json
import os
import shutil
import subprocess
import tempfile
import wave
import xml.etree.ElementTree as ET
import zipfile
import re
from bisect import bisect_right
from pathlib import Path

import numpy as np

try:
    import mido
except ImportError:
    mido = None

from music.pitch import detect_pitch

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def estimate_key_from_notes(notes):
    """Estimate (key, mode) from duration-weighted pitch classes via Krumhansl-Schmuckler."""
    if not notes:
        return None, None
    histogram = np.zeros(12, dtype=np.float64)
    for note in notes:
        pitch = note.get("pitch")
        if pitch is None:
            continue
        dur = float(note.get("duration") or 0.25)
        histogram[int(pitch) % 12] += max(0.05, dur)
    if histogram.sum() <= 0 or np.std(histogram) < 1e-9:
        return None, None

    best_score = -2.0
    best_key, best_mode = None, None
    for shift in range(12):
        rotated = np.roll(histogram, -shift)
        for mode_name, profile in (("Major", _MAJOR_PROFILE), ("Minor", _MINOR_PROFILE)):
            corr = float(np.corrcoef(rotated, profile)[0, 1])
            if np.isfinite(corr) and corr > best_score:
                best_score = corr
                best_key = _NOTE_NAMES[shift]
                best_mode = mode_name
    return best_key, best_mode


def learn_chord_transitions(memory, representation, genre="Auto"):
    """Train MarkovProgressionModel memory from imported song chord timelines or chord lines."""
    if memory is None or not representation:
        return 0
    key = representation.get("key") or "C"
    mode = representation.get("mode") or "Major"
    learned = 0

    chords = [
        item.get("chord")
        for item in (representation.get("chords") or [])
        if isinstance(item, dict) and item.get("chord")
    ]
    if not chords:
        for line in (representation.get("lyrics") or []):
            if isinstance(line, dict):
                chords.extend(line.get("chords") or [])

    for prev_chord, next_chord in zip(chords, chords[1:]):
        if prev_chord and next_chord and prev_chord != next_chord:
            memory.remember_chord_transition(key, mode, genre, prev_chord, next_chord)
            learned += 1
    return learned


def unified_representation(source, file_format, **values):
    result = {
        "title": Path(source).stem if source else "Untitled",
        "original_source": str(source) if source else None,
        "file_format": file_format,
        "duration": None,
        "key": None,
        "mode": None,
        "tempo": None,
        "time_signature": None,
        "notes": [],
        "melody": [],
        "chords": [],
        "chord_progression": [],
        "bass_line": [],
        "instrument_tracks": [],
        "measures": [],
        "sections": [],
        "confidence": 0.0,
        "source_location": str(source) if source else None,
        "user_corrections": {},
        "analysis_version": "1.0",
        "learning_status": "inferred",
    }
    result.update(values)
    return result


def _derive_chord_timeline(notes, tempo, duration):
    """Derive an explicitly inferred, low-confidence chord timeline from MIDI pitches."""
    if not notes or not tempo or tempo <= 0 or duration <= 0:
        return []
    beat_seconds = 60.0 / float(tempo)
    segment_seconds = max(beat_seconds, 0.25)
    timeline = []
    end = float(duration)
    for start in np.arange(0.0, end, segment_seconds):
        segment_end = min(end, start + segment_seconds)
        pcs = {
            int(note["pitch"]) % 12
            for note in notes
            if float(note["start"]) < segment_end
            and float(note["start"]) + float(note["duration"]) > start
        }
        if len(pcs) < 2:
            continue

        qualities = {
            "": (0, 4, 7),
            "m": (0, 3, 7),
            "7": (0, 4, 7, 10),
            "m7": (0, 3, 7, 10),
            "dim": (0, 3, 6),
            "sus4": (0, 5, 7),
        }
        names = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
        best = None
        for root_pc in range(12):
            for suffix, intervals in qualities.items():
                expected = {(root_pc + interval) % 12 for interval in intervals}
                matched = len(pcs & expected)
                coverage = matched / len(pcs)
                precision = matched / len(expected)
                score = 0.75 * coverage + 0.25 * precision
                candidate = (score, names[root_pc] + suffix)
                if best is None or candidate[0] > best[0]:
                    best = candidate
        if best and best[0] >= 0.72:
            label = best[1]
            confidence = min(0.65, 0.35 + best[0] * 0.35)
            if timeline and timeline[-1]["chord"] == label:
                timeline[-1]["duration"] = segment_end - timeline[-1]["time"]
                timeline[-1]["confidence"] = max(
                    timeline[-1]["confidence"], confidence
                )
            else:
                timeline.append({
                    "time": round(float(start), 3),
                    "duration": round(float(segment_end - start), 3),
                    "chord": label,
                    "confidence": round(confidence, 3),
                    "source": "derived-midi-pitch-classes",
                })
    return timeline


def import_midi(source):
    if mido is None:
        raise RuntimeError("The mido package is required for MIDI import.")
    midi = mido.MidiFile(str(source))
    track_items = []
    tempo = None
    time_signature = None
    ticks_per_beat = midi.ticks_per_beat
    all_notes = []
    active = {}

    tempo_map = [(0, 500000)]
    absolute_tick = 0
    for message in mido.merge_tracks(midi.tracks):
        absolute_tick += message.time
        if message.type == "set_tempo":
            tempo_map.append((absolute_tick, message.tempo))
            if tempo is None:
                tempo = round(mido.tempo2bpm(message.tempo), 2)

    collapsed_tempos = {}
    for tick, microseconds_per_beat in tempo_map:
        collapsed_tempos[tick] = microseconds_per_beat
    tempo_points = []
    elapsed_seconds = 0.0
    last_tick = 0
    previous_tempo = 500000
    for tick, microseconds_per_beat in sorted(collapsed_tempos.items()):
        elapsed_seconds += (
            (tick - last_tick) * previous_tempo
            / (ticks_per_beat * 1_000_000.0)
        )
        tempo_points.append((tick, elapsed_seconds, microseconds_per_beat))
        last_tick = tick
        previous_tempo = microseconds_per_beat

    tempo_ticks = [point[0] for point in tempo_points]

    def tick_to_seconds(tick):
        index = max(0, bisect_right(tempo_ticks, tick) - 1)
        point_tick, point_seconds, point_tempo = tempo_points[index]
        return point_seconds + (
            (tick - point_tick) * point_tempo
            / (ticks_per_beat * 1_000_000.0)
        )

    for track_index, track in enumerate(midi.tracks):
        tick = 0
        track_notes = []
        track_name = track.name if hasattr(track, "name") else f"Track {track_index + 1}"
        instrument = None
        for message in track:
            tick += message.time
            if message.type == "time_signature":
                time_signature = f"{message.numerator}/{message.denominator}"
            elif message.type == "track_name" and getattr(message, "name", None):
                track_name = message.name
            elif message.type == "program_change":
                instrument = message.program
            elif message.type == "note_on" and message.velocity > 0:
                key = (track_index, getattr(message, "channel", 0), message.note)
                active.setdefault(key, []).append((tick, message.velocity))
            elif message.type == "note_off" or (
                    message.type == "note_on" and message.velocity == 0):
                key = (track_index, getattr(message, "channel", 0), message.note)
                if key in active and active[key]:
                    onset, velocity = active[key].pop(0)
                    if not active[key]:
                        del active[key]
                    item = {
                        "pitch": message.note,
                        "onset_tick": onset,
                        "duration_tick": max(0, tick - onset),
                        "start": tick_to_seconds(onset),
                        "duration": max(0.0, tick_to_seconds(tick) - tick_to_seconds(onset)),
                        "velocity": velocity,
                        "track": track_index,
                        "channel": getattr(message, "channel", 0),
                    }
                    track_notes.append(item)
                    all_notes.append(item)

        track_items.append({
            "name": track_name,
            "instrument": instrument,
            "notes": track_notes,
        })

    all_notes.sort(key=lambda note: (note["onset_tick"], note["pitch"]))
    melody = _select_melody_track(track_items)
    duration = midi.length
    key, mode = estimate_key_from_notes(all_notes)
    chord_timeline = _derive_chord_timeline(all_notes, tempo, duration)
    bass_line = [note for note in all_notes if int(note.get("pitch", 60)) < 52]
    confidence = 1.0 if all_notes else 0.0
    return unified_representation(
        source, "MIDI", duration=duration, tempo=tempo,
        key=key, mode=mode,
        time_signature=time_signature, notes=all_notes,
        melody=melody,
        chords=chord_timeline,
        chord_progression=chord_timeline,
        bass_line=bass_line,
        instrument_tracks=track_items,
        confidence=confidence,
        ticks_per_beat=ticks_per_beat,
        analysis_status="complete" if all_notes else "empty",
    )


def _select_melody_track(tracks):
    """Choose a likely monophonic lead track for matching, without altering source notes."""
    candidates = []
    for track in tracks:
        notes = [
            note for note in track["notes"]
            if note.get("channel") != 9 and note.get("pitch") is not None
        ]
        if len(notes) < 8:
            continue
        name = track.get("name", "").lower()
        name_bonus = 1.0 if any(word in name for word in ("melody", "lead", "vocal", "voice")) else 0.0
        median_pitch = sorted(note["pitch"] for note in notes)[len(notes) // 2]
        score = name_bonus * 100 + len(notes) + median_pitch * 0.1
        candidates.append((score, notes))

    if not candidates:
        return []

    notes = max(candidates, key=lambda item: item[0])[1]
    # At shared onsets keep the highest note as a conservative melody estimate.
    by_onset = {}
    for note in notes:
        onset = note["onset_tick"]
        if onset not in by_onset or note["pitch"] > by_onset[onset]["pitch"]:
            by_onset[onset] = note
    return sorted(by_onset.values(), key=lambda note: note["onset_tick"])


def _extract_melody_from_samples(samples, sample_rate):
    """Extract a conservative monophonic melody estimate with 1-frame flicker suppression."""
    frame_size = max(2048, int(sample_rate * 0.043))
    hop_size = max(1024, int(sample_rate * 0.0215))
    raw_frames = []
    for start in range(0, max(0, len(samples) - frame_size + 1), hop_size):
        pitch = detect_pitch(
            samples[start:start + frame_size],
            sample_rate=sample_rate,
            min_hz=70.0,
            max_hz=1000.0,
        )
        if not pitch:
            continue
        try:
            midi_match = int(round(69 + 12 * np.log2(pitch["frequency"] / 440.0)))
        except (TypeError, ValueError, OverflowError):
            continue
        if 0 <= midi_match <= 127:
            raw_frames.append((start / float(sample_rate), midi_match, float(pitch["confidence"])))

    # Suppress isolated 1-frame pitch flickers (e.g. brief vibrato/noise spikes)
    if len(raw_frames) >= 3:
        filtered = [raw_frames[0]]
        for idx in range(1, len(raw_frames) - 1):
            prev_p = filtered[-1][1]
            curr_p = raw_frames[idx][1]
            next_p = raw_frames[idx + 1][1]
            if curr_p != prev_p and prev_p == next_p:
                continue
            filtered.append(raw_frames[idx])
        filtered.append(raw_frames[-1])
    else:
        filtered = raw_frames

    detected = []
    hop_dur = hop_size / float(sample_rate)
    for time, midi_match, conf in filtered:
        if detected and detected[-1]["pitch"] == midi_match:
            detected[-1]["duration"] = time + hop_dur - detected[-1]["start"]
            detected[-1]["confidence"] = max(float(detected[-1]["confidence"]), conf)
        else:
            detected.append({
                "pitch": midi_match,
                "start": time,
                "duration": hop_dur,
                "confidence": conf,
            })

    if len(detected) < 8:
        return [], 0.0
    average_confidence = sum(item["confidence"] for item in detected) / len(detected)
    confidence = max(0.0, min(0.75, average_confidence * 0.75))
    return detected, confidence


def _estimate_tempo_from_onset_envelope(energies, frame_hop_sec):
    """Estimate BPM via autocorrelation of the half-wave rectified onset envelope."""
    if energies.size < 16 or frame_hop_sec <= 0:
        return None
    onset_env = np.maximum(0.0, np.diff(energies))
    if onset_env.size < 12 or np.max(onset_env) <= 1e-6:
        return None
    onset_env = onset_env - np.mean(onset_env)
    ac = np.correlate(onset_env, onset_env, mode="full")[onset_env.size - 1:]
    if ac[0] <= 1e-12:
        return None
    ac = ac / ac[0]

    min_lag = max(1, int(round((60.0 / 200.0) / frame_hop_sec)))
    max_lag = min(ac.size - 1, int(round((60.0 / 40.0) / frame_hop_sec)))
    if max_lag <= min_lag:
        return None
    best_lag = min_lag + int(np.argmax(ac[min_lag:max_lag + 1]))
    if ac[best_lag] < 0.15:
        return None
    bpm = 60.0 / (best_lag * frame_hop_sec)
    return round(min(220.0, max(40.0, bpm)), 1)


def _analyze_wav_samples(path):
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        frame_count = wav.getnframes()
        duration = frame_count / float(sample_rate)
        raw = wav.readframes(frame_count)

    if sample_width != 2:
        raise ValueError("WAV analysis currently requires 16-bit PCM audio.")
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    samples /= 32768.0

    # Compact RMS and onset-envelope analysis; no full recording is retained in SQLite.
    rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
    frame_size = max(256, int(sample_rate * 0.025))
    if samples.size < frame_size:
        energies = np.array([rms])
    else:
        sample_count = samples.size - samples.size % frame_size
        shaped = samples[:sample_count].reshape(-1, frame_size)
        energies = np.sqrt(np.mean(shaped * shaped, axis=1) + 1e-12)

    estimated_tempo = _estimate_tempo_from_onset_envelope(energies, frame_size / float(sample_rate))
    differences = np.abs(np.diff(energies))
    threshold = np.mean(differences) + 0.5 * np.std(differences) if differences.size else 0.0
    onsets = int(np.sum(differences > threshold))
    if estimated_tempo is None and duration > 0 and onsets > 1:
        estimated_tempo = round(min(240, max(30, 60.0 * onsets / duration)), 1)

    confidence = 0.7 if rms > 0.01 and (onsets > 1 or estimated_tempo is not None) else 0.35
    return sample_rate, duration, estimated_tempo, rms, confidence, samples


def import_wav(source):
    sample_rate, duration, tempo, rms, confidence, samples = _analyze_wav_samples(source)
    melody, melody_confidence = _extract_melody_from_samples(samples, sample_rate)
    key, mode = estimate_key_from_notes(melody)
    combined_confidence = min(0.75, max(confidence, melody_confidence))
    return unified_representation(
        source, "WAV", duration=duration, tempo=tempo,
        key=key, mode=mode,
        time_signature=None, rms=rms,
        notes=melody, melody=melody, bass_line=[],
        confidence=combined_confidence,
        analysis_status="estimated" if melody else "limited",
        limitation=(
            "Melody extraction is uncertain; no studio-quality transcription is claimed."
            if melody else "No sufficiently stable monophonic melody was detected."
        ),
    )


def import_mp3(source):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return unified_representation(
            source, "MP3", confidence=0.0,
            learning_status="blocked",
            analysis_status="limited",
            limitation="FFmpeg is not installed; MP3 analysis is unavailable.",
        )
    with tempfile.TemporaryDirectory() as temp_dir:
        wav_path = Path(temp_dir) / "analysis.wav"
        subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(source), "-ac", "1", "-ar", "48000",
             "-f", "wav", str(wav_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        result = import_wav(wav_path)
    result.update({
        "title": Path(source).stem,
        "original_source": str(source),
        "file_format": "MP3",
        "source_location": str(source),
        "analysis_status": "estimated",
    })
    return result


def import_pdf(source):
    executable = os.environ.get("SMARTACCOMPANIST_AUDIVERIS") or shutil.which("audiveris")
    if not executable:
        return unified_representation(
            source, "PDF", confidence=0.0, learning_status="blocked",
            analysis_status="limited",
            limitation=(
                "Audiveris is not configured. Install Audiveris and add it to PATH, "
                "or set SMARTACCOMPANIST_AUDIVERIS to its executable."
            ),
        )

    with tempfile.TemporaryDirectory(prefix="smartaccompanist_omr_") as temp_dir:
        output_dir = Path(temp_dir) / "output"
        output_dir.mkdir()
        command = [
            str(executable), "-batch", "-export", "-output",
            str(output_dir), str(source),
        ]
        if os.name == "nt" and Path(executable).suffix.lower() in (".bat", ".cmd"):
            command = ["cmd", "/c"] + command
        try:
            completed = subprocess.run(
                command, check=False, capture_output=True, text=True, timeout=180,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Audiveris timed out while processing the PDF.") from exc
        if completed.returncode:
            details = (completed.stderr or completed.stdout or "").strip()
            raise RuntimeError(
                "Audiveris could not recognize the PDF."
                + (f" Details: {details[-1000:]}" if details else "")
            )

        extension_priority = {".mxl": 0, ".musicxml": 1, ".xml": 2}
        score_paths = sorted(
            (
                path for path in output_dir.rglob("*")
                if path.suffix.lower() in extension_priority
                and path.name.lower() != "container.xml"
            ),
            key=lambda path: (extension_priority[path.suffix.lower()], str(path)),
        )
        if not score_paths:
            raise RuntimeError("Audiveris completed but did not export a MusicXML score.")
        return _import_musicxml(score_paths[0], source)


def _xml_child(element, name):
    return next(
        (child for child in element if child.tag.rsplit("}", 1)[-1] == name),
        None,
    )


def _xml_children(element, name):
    return [child for child in element if child.tag.rsplit("}", 1)[-1] == name]


def _read_musicxml(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            rootfile = next(
                (node for node in container.iter()
                 if node.tag.rsplit("}", 1)[-1] == "rootfile"),
                None,
            )
            if rootfile is None or not rootfile.get("full-path"):
                raise ValueError("Compressed MusicXML has no score document.")
            return ET.fromstring(archive.read(rootfile.get("full-path")))
    return ET.parse(path).getroot()


def _import_musicxml(score_path, source):
    root = _read_musicxml(score_path)
    parts = _xml_children(root, "part")
    if not parts:
        raise ValueError("The recognized MusicXML score contains no parts.")

    part_list = _xml_child(root, "part-list")
    part_names = {}
    if part_list is not None:
        for score_part in _xml_children(part_list, "score-part"):
            part_id = score_part.get("id")
            name = _xml_child(score_part, "part-name")
            if part_id and name is not None and name.text:
                part_names[part_id] = name.text

    tracks = []
    tempo_events = [(0.0, 120.0)]
    key = mode = time_signature = None
    harmony_events = []
    for part_index, part in enumerate(parts):
        track_name = part_names.get(part.get("id"), f"Part {part_index + 1}")
        divisions = 1.0
        measure_start = 0.0
        track_notes = []
        for measure in _xml_children(part, "measure"):
            cursor = 0.0
            measure_end = 0.0
            last_note_start = 0.0
            for element in measure:
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "attributes":
                    division_element = _xml_child(element, "divisions")
                    if division_element is not None and division_element.text:
                        divisions = float(division_element.text)
                        if divisions <= 0:
                            raise ValueError("MusicXML divisions must be positive.")
                    key_element = _xml_child(element, "key")
                    if key_element is not None:
                        fifths = _xml_child(key_element, "fifths")
                        key_mode = _xml_child(key_element, "mode")
                        if fifths is not None and fifths.text:
                            key, mode = _key_from_fifths(
                                int(fifths.text),
                                key_mode.text if key_mode is not None else "major",
                            )
                    time_element = _xml_child(element, "time")
                    if time_element is not None:
                        beats = _xml_child(time_element, "beats")
                        beat_type = _xml_child(time_element, "beat-type")
                        if beats is not None and beat_type is not None:
                            time_signature = f"{beats.text}/{beat_type.text}"
                elif tag == "direction":
                    sound = _xml_child(element, "sound")
                    if sound is not None and sound.get("tempo"):
                        tempo_events.append((
                            measure_start + cursor / divisions,
                            float(sound.get("tempo")),
                        ))
                elif tag == "harmony":
                    root = _xml_child(element, "root")
                    if root is not None:
                        step = _xml_child(root, "root-step")
                        alter = _xml_child(root, "root-alter")
                        kind = _xml_child(element, "kind")
                        if step is not None and step.text:
                            root_name = step.text
                            if alter is not None:
                                try:
                                    root_name += "#" if int(alter.text) > 0 else "b" if int(alter.text) < 0 else ""
                                except (TypeError, ValueError):
                                    pass
                            kind_text = (kind.text or "").strip() if kind is not None else "major"
                            suffix = {
                                "major": "",
                                "minor": "m",
                                "dominant": "7",
                                "major-seventh": "maj7",
                                "minor-seventh": "m7",
                                "diminished": "dim",
                                "diminished-seventh": "dim7",
                                "augmented": "aug",
                                "half-diminished": "m7b5",
                                "suspended-second": "sus2",
                                "suspended-fourth": "sus4",
                                "major-sixth": "6",
                                "minor-sixth": "m6",
                                "dominant-ninth": "9",
                            }.get(kind_text)
                            if suffix is not None:
                                bass_suffix = ""
                                bass_el = _xml_child(element, "bass")
                                if bass_el is not None:
                                    b_step = _xml_child(bass_el, "bass-step")
                                    b_alter = _xml_child(bass_el, "bass-alter")
                                    if b_step is not None and b_step.text:
                                        bass_name = b_step.text
                                        if b_alter is not None:
                                            try:
                                                bass_name += "#" if int(b_alter.text) > 0 else "b" if int(b_alter.text) < 0 else ""
                                            except (TypeError, ValueError):
                                                pass
                                        bass_suffix = f"/{bass_name}"
                                harmony_events.append({
                                    "beat": measure_start + cursor / divisions,
                                    "chord": f"{root_name}{suffix}{bass_suffix}",
                                    "confidence": 0.95,
                                    "source": "musicxml-harmony",
                                })
                elif tag in ("backup", "forward"):
                    duration = _xml_child(element, "duration")
                    amount = float(duration.text) / divisions if duration is not None else 0
                    cursor += amount if tag == "forward" else -amount
                elif tag == "note":
                    duration_element = _xml_child(element, "duration")
                    duration = (
                        float(duration_element.text) / divisions
                        if duration_element is not None else 0.0
                    )
                    note_start = last_note_start if _xml_child(element, "chord") is not None else cursor
                    if _xml_child(element, "rest") is None:
                        pitch_element = _xml_child(element, "pitch")
                        if pitch_element is not None:
                            step = _xml_child(pitch_element, "step")
                            octave = _xml_child(pitch_element, "octave")
                            alter = _xml_child(pitch_element, "alter")
                            if step is not None and octave is not None:
                                pitch = (
                                    (int(octave.text) + 1) * 12
                                    + {"C": 0, "D": 2, "E": 4, "F": 5,
                                       "G": 7, "A": 9, "B": 11}[step.text]
                                    + (int(alter.text) if alter is not None else 0)
                                )
                                if 0 <= pitch <= 127:
                                    track_notes.append({
                                        "pitch": pitch,
                                        "start_beat": measure_start + note_start,
                                        "duration_beat": max(0.0, duration),
                                        "velocity": 80,
                                        "track": part_index,
                                    })
                    if _xml_child(element, "chord") is None:
                        last_note_start = cursor
                        cursor += duration
                    measure_end = max(measure_end, cursor)
                measure_end = max(measure_end, cursor)
            measure_start += measure_end
        tracks.append({"name": track_name, "instrument": None, "notes": track_notes})

    tempo_map = {}
    for beat, bpm in tempo_events:
        if bpm <= 0:
            raise ValueError("MusicXML tempo must be positive.")
        tempo_map[beat] = bpm
    tempo_points = sorted(tempo_map.items())

    def beat_to_seconds(beat):
        seconds = 0.0
        previous_beat = 0.0
        bpm = tempo_points[0][1]
        for event_beat, event_bpm in tempo_points:
            if event_beat >= beat:
                break
            seconds += (event_beat - previous_beat) * 60.0 / bpm
            previous_beat = event_beat
            bpm = event_bpm
        return seconds + (beat - previous_beat) * 60.0 / bpm

    notes = []
    for track in tracks:
        for note in track["notes"]:
            start_beat = note.pop("start_beat")
            duration_beat = note.pop("duration_beat")
            note["start"] = beat_to_seconds(start_beat)
            note["duration"] = max(
                0.0,
                beat_to_seconds(start_beat + duration_beat) - note["start"],
            )
            note["onset_tick"] = round(note["start"] * 1000)
            notes.append(note)
    notes.sort(key=lambda note: (note["start"], note["pitch"]))
    melody = _select_melody_track(tracks)
    total_duration = max(
        (note["start"] + note["duration"] for note in notes), default=0.0
    )

    chord_timeline = []
    harmony_events.sort(key=lambda item: item["beat"])
    for index, event in enumerate(harmony_events):
        start = beat_to_seconds(event["beat"])
        if index + 1 < len(harmony_events):
            end = beat_to_seconds(harmony_events[index + 1]["beat"])
        else:
            end = total_duration
        duration_seconds = max(0.0, end - start)
        if duration_seconds <= 0:
            continue
        chord_timeline.append({
            "time": round(start, 3),
            "duration": round(duration_seconds, 3),
            "chord": event["chord"],
            "confidence": event["confidence"],
            "source": event["source"],
        })

    if not chord_timeline and notes:
        chord_timeline = _derive_chord_timeline(notes, tempo_points[0][1], total_duration)

    if not key:
        key, mode = estimate_key_from_notes(notes)

    return unified_representation(
        source, "PDF", duration=total_duration,
        tempo=tempo_points[0][1], key=key, mode=mode,
        time_signature=time_signature, notes=notes, melody=melody,
        chords=chord_timeline,
        chord_progression=chord_timeline,
        instrument_tracks=tracks, confidence=0.75 if notes else 0.0,
        analysis_status="complete" if notes else "empty",
        learning_status="inferred",
    )


def _key_from_fifths(fifths, key_mode):
    major_keys = {
        -7: "Cb", -6: "Gb", -5: "Db", -4: "Ab", -3: "Eb", -2: "Bb",
        -1: "F", 0: "C", 1: "G", 2: "D", 3: "A", 4: "E", 5: "B",
        6: "F#", 7: "C#",
    }
    minor_keys = {
        -7: "Ab", -6: "Eb", -5: "Bb", -4: "F", -3: "C", -2: "G",
        -1: "D", 0: "A", 1: "E", 2: "B", 3: "F#", 4: "C#",
        5: "G#", 6: "D#", 7: "A#",
    }
    if fifths not in major_keys:
        return None, None
    is_minor = key_mode.lower() == "minor"
    return (
        (minor_keys if is_minor else major_keys)[fifths],
        "Minor" if is_minor else "Major",
    )


def import_docx(source):
    """Extract DOCX paragraphs and tables without external packages or MIDI invention."""
    path = Path(source)
    if not zipfile.is_zipfile(path):
        raise ValueError("DOCX import requires a valid Office Open XML .docx file.")

    with zipfile.ZipFile(path) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))

    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines = []
    for paragraph in document.iter(namespace + "p"):
        text = "".join(
            node.text or ""
            for node in paragraph.iter(namespace + "t")
        ).strip()
        if text:
            lines.append(text)

    sections = []
    lyrics = []
    current_section = None
    chord_pattern = re.compile(r"\b[A-G](?:#|b)?(?:maj7|m7b5|m7|dim7|dim|aug|sus2|sus4|add9|m9|maj9|9|7|m|6)?(?:/[A-G](?:#|b)?)?\b")

    for line in lines:
        section_match = re.match(r"^\s*(verse(?:\s+\w+)?|chorus|bridge|refrain|intro|outro)\s*:?\s*$", line, re.I)
        if section_match:
            current_section = line.strip(" :")
            sections.append({"name": current_section, "start_line": len(lyrics)})
            continue

        tokens = line.split()
        chords = []
        if tokens:
            chord_tokens = [token for token in tokens if chord_pattern.fullmatch(token)]
            if len(chord_tokens) == len(tokens) and chord_tokens:
                chords = chord_tokens
        lyrics.append({
            "text": line,
            "section": current_section,
            "chords": chords,
        })

    return unified_representation(
        path, "DOCX",
        title=path.stem,
        lyrics=lyrics,
        sections=sections,
        melody=[],
        notes=[],
        chords=[],
        confidence=1.0 if lyrics else 0.0,
        learning_status="verified" if lyrics else "inferred",
        analysis_status="complete" if lyrics else "empty",
        analysis_version="2.0",
    )


def import_music(source):
    path = Path(source)
    suffix = path.suffix.lower()
    if suffix == ".mid" or suffix == ".midi":
        return import_midi(path)
    if suffix in (".musicxml", ".mxl", ".xml"):
        result = _import_musicxml(path, path)
        result["file_format"] = "MusicXML"
        result["import_format"] = "MusicXML"
        result["source_location"] = str(path)
        return result
    if suffix == ".docx":
        return import_docx(path)
    if suffix == ".wav":
        return import_wav(path)
    if suffix == ".mp3":
        return import_mp3(path)
    if suffix == ".pdf":
        return import_pdf(path)
    raise ValueError(f"Unsupported music format: {suffix or '(none)'}")

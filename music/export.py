"""Offline recording and accompaniment export helpers."""
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

try:
    import mido
except ImportError:
    mido = None


def export_wav(destination, audio, sample_rate=48000):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    samples = np.asarray(audio, dtype=np.float64).reshape(-1)
    samples = np.clip(samples, -1.0, 1.0)
    pcm = (samples * 32767).astype("<i2")
    with wave.open(str(destination), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sample_rate))
        wav.writeframes(pcm.tobytes())
    return str(destination)


def export_mp3(destination, wav_source, bitrate="192k"):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required for MP3 export.")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-i", str(wav_source),
         "-b:a", str(bitrate), str(destination)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not create a usable MP3 file.")
    return str(destination)


def export_midi(destination, chord_events, bpm=120):
    if mido is None:
        raise RuntimeError("The mido package is required for MIDI export.")
    midi = mido.MidiFile()
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(float(bpm)), time=0))
    ticks_per_second = midi.ticks_per_beat * float(bpm) / 60.0
    last_tick = 0
    for event in sorted(chord_events, key=lambda item: float(item.get("start", 0))):
        absolute_tick = int(round(float(event["start"]) * ticks_per_second))
        duration_ticks = max(1, int(round(float(event.get("duration", 0.25)) * ticks_per_second)))
        for note in event.get("notes", [event.get("midi")]):
            if note is None:
                continue
            track.append(mido.Message("note_on", note=int(note), velocity=80,
                                      time=max(0, absolute_tick - last_tick)))
            track.append(mido.Message("note_off", note=int(note), velocity=0,
                                      time=duration_ticks))
            last_tick = absolute_tick + duration_ticks
    midi.save(str(destination))
    return str(destination)

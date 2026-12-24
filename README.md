# SmartAccompanist

**Version 2.0 - Production-Quality Intelligent Music Companion**

A real-time AI music analysis and accompaniment system that listens to your singing, understands the musical context, and provides intelligent chord suggestions and playback.

![Version](https://img.shields.io/badge/version-2.0-blue)
![Tests](https://img.shields.io/badge/tests-69%20passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.15-blue)
![Platform](https://img.shields.io/badge/platform-Windows-lightgrey)

## ✨ What's New in v2.0

### Modern User Interface
- **Two-panel layout** with controls and real-time visualizations
- **Live waveform display** showing your audio input
- **Pitch tracking graph** with confidence visualization
- **Key and tempo indicators** with animated feedback
- **Performance monitoring** (latency, CPU, frame drops)
- **Professional menu bar** with keyboard shortcuts

### Enhanced Reliability
- **Background import worker** prevents UI freezes
- **Persistent settings** remember your preferences
- **Comprehensive error handling** with user-friendly messages
- **Thread-safe architecture** for smooth operation
- **Graceful shutdown** with proper resource cleanup

### Better User Experience
- Keyboard shortcuts for all major actions
- Status bar with contextual feedback
- Color-coded confidence indicators
- Window size/position persistence
- Non-blocking file operations

## 🎯 Features

### Core Audio Intelligence
- **Real-time pitch detection** using YIN algorithm
- **6-state vocal analysis** (silence, noise, speech, singing)
- **Speech accompaniment**: ordinary and uncertain speech hold a stable tonic chord
  instead of rapidly changing harmony from formant or noisy pitch estimates
- **Key estimation** via Krumhansl-Schmuckler algorithm
- **Tempo detection** from rhythmic patterns
- **Smart chord suggestions** with voice leading
- **Multi-pitch detection** (experimental polyphonic analysis)

### Music Theory Engine
- Diatonic chord progression analysis
- Genre-specific voicing (Pop, Jazz, Blues, Afrobeats, Gospel, etc.)
- Voice leading optimization
- Bass note suggestions
- Learned progression preferences

### Music Library
- Import MIDI, MusicXML/MXL, DOCX, WAV, MP3, and sheet-music PDF files
- Recognize PDFs locally through optional Audiveris OMR
- Correct recognized PDF melodies to improve local song matching
- SQLite-based library storage
- Metadata extraction
- Export to WAV, MIDI, and MP3

### Synthesis
- Real-time additive organ synthesis
- Smooth chord transitions
- Separate bass and chord volume controls
- Low-latency playback

## 🚀 Getting Started

### Prerequisites

- **Windows 10/11**
- **Python 3.9+** (tested on 3.15)
- **Microphone** for audio input
- **Speakers/Headphones** for playback (use headphones to avoid feedback)
- **FFmpeg** (optional, for MP3 support)

### Installation

1. **Clone or download** the repository:
   ```powershell
   cd C:\SmartAccompanist
   ```

2. **Create virtual environment** (if not exists):
   ```powershell
   python -m venv .venv
   ```

3. **Install dependencies**:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. **Run the application**:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```

### First Launch

On first launch, SmartAccompanist will:
- Create settings directory at `~/.smartaccompanist/`
- Initialize configuration with defaults
- Create assets directory for database files
- Display the main window

## 📖 Usage Guide

### Basic Workflow

1. **Select your microphone** from the Audio Input dropdown
2. **Choose musical settings**:
   - Song Key (C, D, E, F, G, A, B, etc.)
   - Scale (Major or Minor)
   - Style (Auto, Pop, Jazz, Blues, etc.)
3. **Click "▶ Start Listening"** (or press Ctrl+S)
4. **Sing or play notes** - watch the real-time analysis
5. **Enable chord playback** if desired (use headphones!)
6. **Click "⏹ Stop"** when finished (or press Ctrl+T)

### Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| **Ctrl+S** | Start listening |
| **Ctrl+T** | Stop listening |
| **Ctrl+I** | Import music file |
| **Ctrl+E** | Export (future) |
| **Ctrl+Q** | Exit application |

### Understanding the Display

#### Waveform
Shows your live audio input in real-time.

#### Pitch Graph
- **Blue line**: Your pitch over time
- **Opacity**: Indicates confidence (darker = more confident)
- Automatically scales to your vocal range

#### Key Indicator
- **Green**: High confidence key detection (>70%)
- **Yellow**: Medium confidence (50-70%)
- **Red**: Low confidence (<50%)
- **Gray**: Still detecting

#### Tempo Indicator
- Displays detected BPM (beats per minute)
- **Pulsing circle**: Animated beat indicator
- Confidence percentage shown

#### Performance Monitor
- **Latency**: Audio processing delay in milliseconds
- **CPU**: Estimated CPU usage percentage
- **Drops**: Frame drops (should be 0)

### Importing Music

1. **Click "📁 Import"** or press Ctrl+I
2. **Select file**: MIDI (.mid), WAV (.wav), MP3 (.mp3), or PDF (.pdf)
3. **Wait for analysis**: Progress shown in status
4. **View in library**: Count updates automatically

Supported formats:
- **MIDI**: Full analysis of notes, tempo, tracks
- **MusicXML/MXL**: Structured notation, tempo, key, time signature, and melody extraction
- **DOCX**: Lyrics, verse/chorus/bridge sections, and chord-like text lines; it does not invent melody
- **WAV**: Duration, tempo estimation
- **MP3**: Requires FFmpeg
- **PDF**: Requires Audiveris. Install it and add `audiveris` to `PATH`, or set
  `SMARTACCOMPANIST_AUDIVERIS` to its executable. Recognition runs locally and
  exports MusicXML for analysis.

After importing a PDF, use **Teach / correct PDF melody** to enter at least eight
correct note names (for example `C4 D4 E4 G4`). Corrections are stored separately
from the original score and indexed in the local song matcher. This improves local
matching; it does not retrain a general-purpose AI model or modify the PDF.

## 🔧 Configuration

Settings are automatically saved to `~/.smartaccompanist/config.json`.

### Configuration File Structure

```json
{
  "audio": {
    "device_index": null,
    "sample_rate": 48000,
    "master_volume": 1.0,
    "chord_volume": 1.0,
    "bass_volume": 1.0
  },
  "music": {
    "key": "C",
    "mode": "Major",
    "genre": "Auto"
  },
  "ui": {
    "window_width": 1100,
    "window_height": 800,
    "theme": "light",
    "visualization_enabled": true
  }
}
```

You can manually edit this file, or use the UI controls (changes are saved automatically).

## 🧪 Testing

Run the test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Expected output**: 69 tests passing

Test categories:
- Audio input/output lifecycle
- Pitch detection algorithms
- Key and tempo estimation
- Chord harmony engine
- Voice leading optimization
- Import/export functionality
- Vocal state analysis

## 🏗️ Architecture

### Component Overview

```
┌─────────────────────────────────────────────────┐
│                 Main Window (UI)                 │
│  ┌─────────────┐  ┌──────────────────────────┐ │
│  │  Controls   │  │   Visualizations         │ │
│  └──────┬──────┘  └──────────────────────────┘ │
│         │                                        │
└─────────┼────────────────────────────────────────┘
          │
    ┌─────▼─────┐
    │  Bridge   │ (Qt Signals)
    └─────┬─────┘
          │
┌─────────▼────────────────────────────────────────┐
│              Audio Pipeline                       │
│                                                   │
│  Mic → Listener → Pitch → Vocal → Key/Tempo     │
│           │                    │                  │
│           └────► MusicBrain ◄──┘                 │
│                      │                            │
│                 Chord Logic                       │
│                      │                            │
│                   Synth → Speakers                │
└───────────────────────────────────────────────────┘
```

### Threading Model

1. **Main UI Thread**: Qt event loop, user interactions, visualizations
2. **Audio Callback Thread**: Real-time microphone capture (sounddevice)
3. **Audio Output Thread**: Real-time synthesis (sounddevice)
4. **Import Worker Thread**: Background file import (QThread)
5. **Bridge**: Thread-safe Qt signal/slot communication

### Key Modules

- `ui/window.py` - Main application window
- `ui/visualizations.py` - Real-time visualization widgets
- `ui/settings.py` - Settings management
- `audio/input.py` - Microphone capture and analysis
- `audio/output.py` - Additive synthesis
- `music/pitch.py` - YIN pitch detection
- `music/vocal_analysis.py` - 6-state vocal classifier
- `music/key_estimation.py` - Krumhansl-Schmuckler key detection
- `music/tempo_estimator.py` - Onset-based tempo detection
- `music/harmony.py` - Chord generation and voice leading
- `engine/music_brain.py` - Musical decision engine
- `music/memory.py` - SQLite persistence

## 📊 Performance

### Typical Performance Metrics

- **Latency**: 20-50ms (depends on buffer size)
- **CPU Usage**: 10-25% (Intel i5 or equivalent)
- **Memory**: ~100MB
- **Frame Rate**: 20-40 analysis frames/second

### Optimization Tips

1. **Increase buffer size** for lower CPU (higher latency)
2. **Decrease buffer size** for lower latency (higher CPU)
3. **Use headphones** to avoid feedback loop
4. **Close other audio applications** to avoid conflicts
5. **Disable visualizations** if CPU is high (future feature)

## 🐛 Troubleshooting

### Microphone Not Detected

**Problem**: No devices in dropdown or "No default microphone" error

**Solutions**:
1. Check Windows sound settings (Microphone permissions)
2. Restart the application
3. Try running as administrator
4. Check if another application is using the microphone

### Audio Playback Issues

**Problem**: No sound or crackling during chord playback

**Solutions**:
1. **Use headphones** (speakers cause feedback)
2. Lower system volume
3. Try different audio buffer size
4. Check Windows audio output settings
5. Close other audio applications

### Import Fails

**Problem**: "Import failed" error when importing files

**Solutions**:
- **MP3 files**: Install FFmpeg and add to PATH
- **PDF files**: Install Audiveris, add it to PATH, or configure
  `SMARTACCOMPANIST_AUDIVERIS`; scanned score quality affects recognition
- **Corrupted files**: Try a different file
- **Permissions**: Check file read permissions

### High CPU Usage

**Problem**: CPU usage above 50%

**Solutions**:
1. Close unnecessary applications
2. Increase audio buffer size
3. Disable multi-pitch detection (future setting)
4. Update audio drivers

### Application Crashes

**Problem**: Application closes unexpectedly

**Solutions**:
1. Check logs in console output
2. Verify all dependencies installed
3. Try with different microphone
4. Report issue with log details

## 🤝 Contributing

This project is designed to be extended. Areas for contribution:

### High Priority
- Integrate `audio/worker.py` for better performance
- Implement full settings dialog
- Add export dialog with format options
- Dark mode theme

### Medium Priority
- Advanced visualizations (spectrogram, etc.)
- Session recording
- More genre styles
- Custom chord voicing preferences

### Low Priority  
- Plugin system
- Cloud sync
- Mobile app integration

## 📄 Documentation

- [UPGRADE_NOTES.md](UPGRADE_NOTES.md) - Detailed v2.0 changelog
- [FEATURE_STATUS.md](FEATURE_STATUS.md) - Current feature list and testing status
- [ARCHITECTURE.md](ARCHITECTURE.md) - Technical architecture details

## 🙏 Acknowledgments

Built with:
- **PySide6** - Qt6 bindings for Python
- **NumPy** - Numerical computing
- **sounddevice** - Real-time audio I/O
- **mido** - MIDI file handling

Algorithms:
- **YIN algorithm** for pitch detection
- **Krumhansl-Schmuckler** for key estimation
- **Additive synthesis** for organ sound

---

**SmartAccompanist v2.0** - Production-quality intelligent music accompaniment  
*Last updated: December 2026*

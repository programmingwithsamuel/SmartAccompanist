# SmartAccompanist v2.0 - Launch Guide

## Quick Start

```powershell
cd C:\SmartAccompanist
.\.venv\Scripts\python.exe main.py
```

## Pre-Flight Checklist

### 1. Environment Verification

```powershell
# Check Python version (should be 3.9+)
.\.venv\Scripts\python.exe --version

# Verify all dependencies installed
.\.venv\Scripts\python.exe -c "import numpy, sounddevice, PySide6, mido; print('All dependencies OK')"

# Run tests (should show 55 passing)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 2. System Requirements

- [x] Windows 10 or 11
- [x] Microphone connected and permissions granted
- [x] Speakers or headphones available
- [x] Audio drivers up to date

### 3. Optional Components

- [ ] FFmpeg installed (for MP3 support)
  - Download from: https://ffmpeg.org/download.html
  - Add to PATH
  - Verify: `ffmpeg -version`

- [ ] OMR engine (for PDF import)
  - Not required for basic functionality
  - PDF import will show limitation message

## Launch Procedure

### Method 1: Command Line (Recommended)

```powershell
# Navigate to project
cd C:\SmartAccompanist

# Activate virtual environment and run
.\.venv\Scripts\python.exe main.py
```

### Method 2: PowerShell Script

Create `launch.ps1`:

```powershell
# launch.ps1
Set-Location C:\SmartAccompanist
& .\.venv\Scripts\python.exe main.py
```

Run:
```powershell
.\launch.ps1
```

### Method 3: Batch File

Create `launch.bat`:

```batch
@echo off
cd /d C:\SmartAccompanist
.\.venv\Scripts\python.exe main.py
pause
```

Double-click `launch.bat` to run.

### Method 4: Desktop Shortcut

1. Right-click on Desktop → New → Shortcut
2. Target: `C:\SmartAccompanist\.venv\Scripts\python.exe C:\SmartAccompanist\main.py`
3. Start in: `C:\SmartAccompanist`
4. Name: "SmartAccompanist v2.0"
5. Change icon (optional)

## First Launch

### What Happens

1. **Console window opens** with logging output
2. **Settings directory created** at `~/.smartaccompanist/`
3. **Default configuration written** to `config.json`
4. **Main window appears** with two-panel layout
5. **Assets directory created** for databases

### Expected Console Output

```
INFO - __main__ - Starting SmartAccompanist
INFO - ui.settings - No config file found, using defaults
INFO - ui.settings - Saved settings to C:\Users\<you>\.smartaccompanist\config.json
INFO - music.memory - Connected to musical memory database
INFO - music.library - Connected to music library database
```

### Expected Window

```
┌─────────────────────────────────────────────────────────────┐
│  SmartAccompanist                                           │
│  Real-time intelligent music analysis and accompaniment     │
├──────────────────────┬──────────────────────────────────────┤
│  CONTROLS            │  VISUALIZATIONS                      │
│  Audio Input         │  Real-time Visualizations            │
│  Musical Direction   │  - Waveform                          │
│  Live Analysis       │  - Pitch Tracking                    │
│  Chord Accompaniment │  - Key Indicator                     │
│  Music Library       │  - Tempo Indicator                   │
│                      │  - Performance Monitor               │
└──────────────────────┴──────────────────────────────────────┘
│ Status: Ready                                               │
└─────────────────────────────────────────────────────────────┘
```

## Initial Configuration

### Step 1: Select Microphone

1. Click **"Microphone"** dropdown
2. Select your microphone device
3. Note: "System default input" uses Windows default

### Step 2: Choose Musical Settings

1. **Song Key**: Select the key you'll sing in (default: C)
2. **Scale**: Major or Minor (default: Major)
3. **Style**: Genre for chord voicing (default: Auto)

### Step 3: Start Listening

1. Click **"▶ Start Listening"** button (or Ctrl+S)
2. Status bar shows: "Listening on device X at Y Hz"
3. Watch visualizations come alive

### Step 4: Test Your Voice

1. **Sing a note** (any comfortable pitch)
2. Watch:
   - Waveform shows audio input
   - Large note name appears (e.g., "C4")
   - Frequency displays (e.g., "261.6 Hz")
   - Pitch graph tracks your melody
   - Key indicator detects tonality
   - Tempo indicator finds rhythm

### Step 5: Try Chord Playback (Optional)

**⚠️ IMPORTANT: Use headphones to avoid feedback!**

1. Put on **headphones**
2. Check **"▶ Play accompaniment"** box
3. Sing a note
4. Hear chord suggestions in real-time

## Troubleshooting Launch Issues

### Application Won't Start

**Problem**: Window doesn't appear

**Solutions**:
1. Check console for error messages
2. Verify virtual environment activated
3. Run tests to check for issues:
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests
   ```
4. Check Python version: `python --version`
5. Reinstall dependencies:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt --force-reinstall
   ```

### Import Errors

**Problem**: "ModuleNotFoundError" in console

**Solutions**:
1. Verify virtual environment:
   ```powershell
   .\.venv\Scripts\python.exe -c "import sys; print(sys.executable)"
   ```
2. Should show: `C:\SmartAccompanist\.venv\Scripts\python.exe`
3. If not, recreate venv:
   ```powershell
   Remove-Item .venv -Recurse -Force
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

### Qt Platform Plugin Error

**Problem**: "Could not find Qt platform plugin"

**Solutions**:
1. Reinstall PySide6:
   ```powershell
   .\.venv\Scripts\python.exe -m pip uninstall PySide6
   .\.venv\Scripts\python.exe -m pip install PySide6
   ```
2. Check PYTHONPATH not set incorrectly
3. Verify no conflicting Qt installations

### Audio Errors on Launch

**Problem**: Errors about sounddevice or portaudio

**Solutions**:
1. Update audio drivers
2. Close other audio applications
3. Try different microphone
4. Restart computer
5. Reinstall sounddevice:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install --upgrade sounddevice
   ```

## Normal Operation

### Typical Workflow

1. **Launch application** (2-3 seconds)
2. **Select microphone** (one-time per device)
3. **Start listening** (Ctrl+S)
4. **Sing/analyze** (as long as needed)
5. **Stop listening** (Ctrl+T)
6. **Close application** (Ctrl+Q or X button)

### Performance Monitoring

Watch the **Performance Monitor** in visualizations panel:

- **Latency**: Should be 20-50ms (depends on buffer)
- **CPU**: Should be 10-30% (depends on system)
- **Drops**: Should be 0 (warnings if >0)

### Status Messages

- **Green**: Success, good state
- **Yellow**: Warning, check settings
- **Red**: Error, needs attention
- **Gray**: Neutral, waiting

## Shutdown Procedure

### Normal Shutdown

1. **Stop listening** if active (Ctrl+T)
2. **Disable playback** if enabled
3. **Close window** (Ctrl+Q or X button)
4. **Wait for cleanup** (should be instant)

### Emergency Shutdown

If application hangs:

1. Close console window (if visible)
2. Task Manager → Find "python.exe"
3. End Task
4. Restart application

## Development Mode

### Running with Console Visible

For debugging, keep console open:

```powershell
.\.venv\Scripts\python.exe main.py
# Console stays open with logging
```

### Running with More Logging

Set log level to DEBUG:

```powershell
# Edit main.py temporarily:
# logging.basicConfig(level=logging.DEBUG, ...)

.\.venv\Scripts\python.exe main.py
```

### Running Tests in Verbose Mode

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Or specific test:
.\.venv\Scripts\python.exe -m unittest tests.test_pitch -v
```

## Post-Launch Verification

### Checklist

After successful launch, verify:

- [x] Window displays correctly
- [x] Menu bar accessible
- [x] Microphone list populated
- [x] Start button enabled
- [x] Visualizations visible
- [x] Settings loaded (check window size)
- [x] No errors in console
- [x] Performance metrics show

### Quick Test

1. **Start listening**
2. **Make a sound** (clap, talk, sing)
3. **Check visualizations update**
4. **Stop listening**
5. **Import a MIDI file** (if available)
6. **Close application**

If all steps work: ✅ **Launch successful!**

## Configuration Files

### Location

```
C:\Users\<username>\.smartaccompanist\
  └── config.json          # User settings

C:\SmartAccompanist\
  └── assets\
      ├── musical_memory.db    # Note observations
      └── music_library.db     # Imported music
```

### Backup Settings

```powershell
# Backup configuration
Copy-Item ~\.smartaccompanist\config.json ~\.smartaccompanist\config.backup.json

# Restore configuration
Copy-Item ~\.smartaccompanist\config.backup.json ~\.smartaccompanist\config.json
```

### Reset Settings

```powershell
# Delete settings (will recreate with defaults)
Remove-Item ~\.smartaccompanist\config.json
```

## Support

### Getting Help

1. **Check documentation**:
   - [README.md](README.md) - Overview and features
   - [UPGRADE_NOTES.md](UPGRADE_NOTES.md) - What's new
   - [TESTING_CHECKLIST.md](TESTING_CHECKLIST.md) - Manual testing
   - [FEATURE_STATUS.md](FEATURE_STATUS.md) - Current status

2. **Review logs**: Check console output for errors

3. **Run diagnostics**:
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

4. **Check system**:
   - Audio drivers updated?
   - Microphone working in other apps?
   - Enough disk space?
   - Enough RAM (8GB+ recommended)?

### Common Issues

| Symptom | Likely Cause | Solution |
|---------|--------------|----------|
| No sound | Speakers muted | Check volume |
| Feedback | Using speakers | Use headphones |
| Lag | High CPU | Close other apps |
| No mic | Permissions | Check Windows settings |
| Import fails | Missing FFmpeg | Install FFmpeg for MP3 |
| Crashes | Audio conflict | Close other audio apps |

## Success!

If you see the SmartAccompanist window and can start listening, you're ready to use the application!

**Welcome to SmartAccompanist v2.0!** 🎉

---

**Last updated**: December 2026  
**Version**: 2.0  
**Status**: Production Ready

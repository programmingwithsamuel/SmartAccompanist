import sys
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from PySide6.QtWidgets import QApplication
from engine.music_brain import MusicBrain
from audio.input import AudioListener
from audio.output import OrganSynth
from ui.window import MainWindow
from music.memory import MusicalMemory
from music.library import MusicLibrary
from music.melody_fingerprint import MelodyFingerprinter
from engine.song_recognizer import SongRecognizer

def _configure_logging(root: Path):
    """Configure console and rotating file logging with an unhandled-exception hook."""
    handlers = [logging.StreamHandler()]
    try:
        log_dir = root / "assets"
        log_dir.mkdir(exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_dir / "smartaccompanist.log",
                maxBytes=1_000_000,
                backupCount=3,
                encoding="utf-8",
            )
        )
    except OSError:
        pass

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=handlers,
    )

    def _handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logging.getLogger(__name__).critical(
            "Unhandled exception", exc_info=(exc_type, exc_value, exc_traceback)
        )

    sys.excepthook = _handle_exception


def main():
    root = Path(__file__).resolve().parent
    _configure_logging(root)
    app = QApplication(sys.argv)
    app.setApplicationName("SmartAccompanist")
    (root / "assets").mkdir(exist_ok=True)
    memory = MusicalMemory(root / "assets" / "musical_memory.db")
    library = MusicLibrary(root / "assets" / "music_library.db")
    fingerprinter = MelodyFingerprinter(library.path)
    recognizer = SongRecognizer(library.path)
    brain = MusicBrain(memory, stable_frames=2, key="C", mode="Major", genre="Auto")
    synth = OrganSynth()
    # Rebuild recognition patterns after upgrades or reimports.  This is bounded
    # per song and does not load dataset files or entire recordings into memory.
    reindex_result = library.reindex_melodies(fingerprinter)
    if reindex_result["failures"]:
        logging.getLogger(__name__).warning(
            "Melody re-index completed with %d failures",
            len(reindex_result["failures"]),
        )
    recognizer.refresh_index()
    # None means use the microphone selected in the frontend; no hard-coded device ID.
    listener = AudioListener(
        brain, device_index=None, sample_rate=48000, block_size=0,
        recognizer=recognizer,
    )
    window = MainWindow(
        listener, brain, synth, library, fingerprinter, recognizer
    )
    window.show()
    
    try:
        code = app.exec()
    finally:
        # Ensure proper cleanup order: listener -> synth -> memory
        cleanup_errors = []
        
        try:
            if listener:
                listener.stop()
        except Exception as exc:
            cleanup_errors.append(f"Microphone cleanup: {exc}")
        
        try:
            if synth:
                synth.stop()
        except Exception as exc:
            cleanup_errors.append(f"Audio output cleanup: {exc}")
        
        try:
            if recognizer:
                recognizer.close()
        except Exception as exc:
            cleanup_errors.append(f"Song recognizer cleanup: {exc}")

        try:
            if fingerprinter:
                fingerprinter.close()
        except Exception as exc:
            cleanup_errors.append(f"Melody fingerprinter cleanup: {exc}")

        try:
            if memory:
                memory.close()
        except Exception as exc:
            cleanup_errors.append(f"Memory cleanup: {exc}")
        try:
            if library:
                library.close()
        except Exception as exc:
            cleanup_errors.append(f"Music library cleanup: {exc}")
        
        if cleanup_errors:
            logger = logging.getLogger(__name__)
            for err in cleanup_errors:
                logger.warning(err)
    
    sys.exit(code)

if __name__ == "__main__":
    main()

"""Unified musical record helpers.

The application stores JSON representations as source-derived records.  These
helpers keep provenance and missing values explicit; they never infer or fill
musical data that is absent from the source.
"""
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Provenance:
    source: Optional[str] = None
    dataset: Optional[str] = None
    license: Optional[str] = None
    attribution: Optional[str] = None
    extraction_method: Optional[str] = None
    verification_status: str = "unverified"


@dataclass
class UnifiedMusicalRecord:
    song_id: Optional[str] = None
    title: str = "Untitled"
    artist: Optional[str] = None
    composer: Optional[str] = None
    alternative_titles: List[str] = field(default_factory=list)
    source: Optional[str] = None
    license: Optional[str] = None
    import_format: Optional[str] = None
    key: Optional[str] = None
    mode: Optional[str] = None
    tempo: Optional[float] = None
    time_signature: Optional[str] = None
    sections: List[Dict[str, Any]] = field(default_factory=list)
    measures: List[Dict[str, Any]] = field(default_factory=list)
    melody: List[Dict[str, Any]] = field(default_factory=list)
    chords: List[Dict[str, Any]] = field(default_factory=list)
    bass_line: List[Dict[str, Any]] = field(default_factory=list)
    arrangement: Dict[str, Any] = field(default_factory=dict)
    lyrics: List[Dict[str, Any]] = field(default_factory=list)
    provenance: Provenance = field(default_factory=Provenance)
    confidence: float = 0.0
    analysis_status: str = "inferred"
    learning_status: str = "inferred"

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "song_id": self.song_id,
            "title": self.title,
            "artist": self.artist,
            "composer": self.composer,
            "alternative_titles": deepcopy(self.alternative_titles),
            "source": self.source,
            "license": self.license,
            "import_format": self.import_format,
            "key": self.key,
            "mode": self.mode,
            "tempo": self.tempo,
            "time_signature": self.time_signature,
            "sections": deepcopy(self.sections),
            "measures": deepcopy(self.measures),
            "melody": deepcopy(self.melody),
            "chords": deepcopy(self.chords),
            "chord_progression": deepcopy(self.chords),
            "bass_line": deepcopy(self.bass_line),
            "arrangement": deepcopy(self.arrangement),
            "lyrics": deepcopy(self.lyrics),
            "provenance": {
                "original_source": self.provenance.source,
                "dataset": self.provenance.dataset,
                "license": self.provenance.license,
                "attribution": self.provenance.attribution,
                "extraction_method": self.provenance.extraction_method,
                "verification_status": self.provenance.verification_status,
            },
            "confidence": float(self.confidence),
            "analysis_status": self.analysis_status,
            "learning_status": self.learning_status,
        }
        return result


def normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize legacy and new representations without inventing musical values."""
    if not isinstance(record, dict):
        raise TypeError("Musical representation must be a dictionary.")
    source = record.get("source_location") or record.get("original_source")
    if source is not None:
        source = str(source)
    provenance = record.get("provenance") or {}
    normalized = UnifiedMusicalRecord(
        song_id=str(record["song_id"]) if record.get("song_id") is not None else None,
        title=str(record.get("title") or "Untitled"),
        artist=record.get("artist"),
        composer=record.get("composer"),
        alternative_titles=list(record.get("alternative_titles") or []),
        source=source,
        license=record.get("license") or provenance.get("license"),
        import_format=record.get("file_format") or record.get("import_format"),
        key=record.get("key"),
        mode=record.get("mode"),
        tempo=record.get("tempo"),
        time_signature=record.get("time_signature"),
        sections=list(record.get("sections") or []),
        measures=list(record.get("measures") or []),
        melody=list(record.get("melody") or []),
        chords=list(record.get("chords") or record.get("chord_progression") or []),
        bass_line=list(record.get("bass_line") or []),
        arrangement={
            "instrument_tracks": record.get("instrument_tracks") or [],
            "rhythmic_patterns": record.get("rhythmic_patterns") or [],
            "voicings": record.get("voicings") or [],
        },
        lyrics=list(record.get("lyrics") or []),
        provenance=Provenance(
            source=source,
            dataset=provenance.get("dataset"),
            license=record.get("license") or provenance.get("license"),
            attribution=provenance.get("attribution"),
            extraction_method=record.get("analysis_version") or provenance.get("extraction_method"),
            verification_status=record.get("verification_status")
            or provenance.get("verification_status", "unverified"),
        ),
        confidence=float(record.get("confidence") or 0.0),
        analysis_status=str(record.get("analysis_status") or "inferred"),
        learning_status=str(record.get("learning_status") or "inferred"),
    )
    result = normalized.to_dict()
    # Preserve import-specific fields needed by existing UI and tests.
    for key in (
        "duration", "notes", "instrument_tracks", "ticks_per_beat", "rms",
        "limitation", "recognition_ready", "fingerprint_count",
        "source_location", "original_source", "file_format",
        "analysis_status", "learning_status", "analysis_version",
    ):
        if key in record:
            value = record[key]
            if hasattr(value, "__fspath__"):
                value = str(value)
            result[key] = deepcopy(value)
    return result

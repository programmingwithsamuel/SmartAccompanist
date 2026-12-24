"""Offline-first catalog for external music datasets.

This module contains verified public source pages and metadata only.  It does
not invent APIs or automatically download files.  Implementations should use
the source's documented download mechanism and must preserve each license.
"""
from dataclasses import dataclass, field
from datetime import date
from threading import RLock
from typing import Dict, Iterable, List, Optional


@dataclass(frozen=True)
class DatasetDescriptor:
    name: str
    source_url: str
    license: str
    attribution: str
    supported_formats: tuple
    description: str
    import_status: str = "cataloged"
    retrieved_on: Optional[str] = None
    download_size: Optional[str] = None


PDMX = DatasetDescriptor(
    name="PDMX",
    source_url="https://github.com/pnlong/PDMX",
    license="Public domain metadata subset; verify per-record license_conflict fields",
    attribution="PDMX contributors",
    supported_formats=("MusicXML", "MXL", "MIDI", "PDF"),
    description="Large public-domain MusicXML dataset; dataset and selected subsets are distributed through Zenodo.",
    download_size="See Zenodo release",
)

LAKH_MIDI = DatasetDescriptor(
    name="Lakh MIDI",
    source_url="https://colinraffel.com/projects/lmd/",
    license="CC-BY 4.0 for the dataset; source works and MIDI content require separate review",
    attribution="Colin Raffel, Lakh MIDI Dataset",
    supported_formats=("MIDI",),
    description="176,581-file MIDI collection with full, matched, and aligned subsets.",
    download_size="Varies by subset",
)

MAESTRO = DatasetDescriptor(
    name="MAESTRO",
    source_url="https://magenta.tensorflow.org/datasets/maestro",
    license="Dataset license; review the dataset page and citation terms",
    attribution="Magenta and the International Piano-e-Competition",
    supported_formats=("MIDI", "WAV", "CSV", "JSON"),
    description="Aligned classical piano performance audio and MIDI.",
    download_size="V3 full ZIP 101 GB; MIDI-only 56 MB",
)

HYMN_MUSPY = DatasetDescriptor(
    name="Hymn/MusPy resources",
    source_url="https://github.com/muspy/muspy",
    license="Varies by source dataset; review before import",
    attribution="Source-dependent",
    supported_formats=("MIDI", "MusicXML", "ABC"),
    description="Catalog entry for MusPy hymn-resource discovery; no single downstream license is assumed.",
)

WIKIFONIA = DatasetDescriptor(
    name="Wikifonia",
    source_url="https://wikifonia.org/",
    license="Availability and terms vary; verify current rights before use",
    attribution="Wikifonia contributors",
    supported_formats=("Lead sheet", "MusicXML"),
    description="Lead-sheet resource discovery entry; access and licensing require live verification.",
)

MUSICBRAINZ = DatasetDescriptor(
    name="MusicBrainz",
    source_url="https://musicbrainz.org/",
    license="Metadata terms; recordings/scores/MIDI are not provided by MusicBrainz itself",
    attribution="MusicBrainz contributors",
    supported_formats=("Metadata", "JSON", "XML"),
    description="Music metadata infrastructure for artists, works, recordings, and releases.",
)


class DatasetManager:
    """In-memory catalog plus persistent status counters."""

    def __init__(self, db_path=None):
        self._lock = RLock()
        self.catalog: Dict[str, DatasetDescriptor] = {
            item.name: item for item in (
                PDMX, LAKH_MIDI, MAESTRO, HYMN_MUSPY, WIKIFONIA, MUSICBRAINZ
            )
        }
        self.status: Dict[str, Dict] = {
            name: {
                "import_status": descriptor.import_status,
                "imported_count": 0,
                "failed_count": 0,
                "retrieved_on": descriptor.retrieved_on,
                "download_size": descriptor.download_size,
            }
            for name, descriptor in self.catalog.items()
        }

    def list_datasets(self) -> List[Dict]:
        with self._lock:
            result = []
            for name, descriptor in self.catalog.items():
                status = dict(self.status[name])
                result.append({
                    "name": descriptor.name,
                    "source_url": descriptor.source_url,
                    "license": descriptor.license,
                    "attribution": descriptor.attribution,
                    "supported_formats": list(descriptor.supported_formats),
                    "description": descriptor.description,
                    **status,
                })
            return result

    def get_dataset(self, name: str) -> Optional[Dict]:
        return next((item for item in self.list_datasets()
                     if item["name"].lower() == name.lower()), None)

    def update_status(self, name: str, **changes):
        with self._lock:
            if name not in self.status:
                raise KeyError(f"Unknown dataset: {name}")
            self.status[name].update(changes)


"""Optional, read-only MusicBrainz metadata connector.

The connector performs no downloads and never substitutes metadata for authorized media.
"""
import json
import urllib.parse
import urllib.request


def search_musicbrainz(query, limit=10, timeout=8.0):
    if not query or not str(query).strip():
        return []
    params = urllib.parse.urlencode({"query": str(query).strip(), "fmt": "json", "limit": int(limit)})
    request = urllib.request.Request(
        "https://musicbrainz.org/ws/2/recording/?" + params,
        headers={"User-Agent": "SmartAccompanist/1.0 (offline-first desktop application)"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    results = []
    for recording in payload.get("recordings", []):
        artist = ", ".join(
            credit.get("name", "")
            for credit in recording.get("artist-credit", [])
            if isinstance(credit, dict)
        )
        results.append({
            "source": "MusicBrainz",
            "title": recording.get("title"),
            "artist": artist,
            "recording_id": recording.get("id"),
            "release": next(
                (release.get("title") for release in recording.get("releases", [])
                 if isinstance(release, dict)), None
            ),
            "licensed_download": False,
            "link": "https://musicbrainz.org/recording/" + str(recording.get("id", "")),
        })
    return results

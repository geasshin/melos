"""Daily mixes: at least three, by artist affinity and recency, renewed every day. OWNER: lot « mix et suivi ».

Contract (see docs/contrat.md § Mix quotidiens):

    ensure_today(app) -> list[dict]       # generates today's mixes once (local date), returns summaries
    generate(app, day: str, force=False) -> list[dict]
    list_mixes(app) -> {"day", "items": [MixSummary]}
    mix_detail(app, mix_id) -> {"mix": MixSummary, "tracks": [Track]}

    MixSummary = {id, slot, kind, name, subtitle, day, track_count, duration, covers: [≤4 cover urls],
                  seed_artist_id, hue (0-359, stable per seed artist, for the client's colour)}

Rules:
- Deterministic for a given (library, day): random.Random(f"{day}:{slot}").
- Artist affinity = Σ plays exp(-age_days/14) + 2·likes + 0.5·tracks added in the last 30 days
  (+ a small base per track so a fresh library still ranks artists).
- Slots 1..3 "Mix quotidien N": seeded by the top affinity artists (one seed per mix, distinct),
  each mixing the seed (~40 %), related artists present in the library (Deezer related_artists when
  the artist has a deezer_id and network is on; otherwise the next affinity artists) and recent likes.
  20 to 40 tracks, no track twice in one mix, no two tracks of the same artist back to back when avoidable.
  Name: "Mix quotidien N", subtitle "Seed, Other et plus".
- Slot 4 "Nouveautés" (kind 'recent'): tracks added in the last 21 days, newest first, if ≥ 5.
- Slot 5 "Redécouvertes" (kind 'rediscover'): liked or played tracks not played for 30 days, if ≥ 8.
- A library with fewer than 3 artists still yields three mixes (affinity, recent, random shuffle) as long
  as it has at least 6 tracks. An empty library yields [].
- Mixes of previous days are deleted when today's are generated.
"""
from __future__ import annotations


def ensure_today(app) -> list[dict]:
    return []


def generate(app, day: str, force: bool = False) -> list[dict]:
    raise NotImplementedError


def list_mixes(app) -> dict:
    raise NotImplementedError


def mix_detail(app, mix_id: int) -> dict:
    raise NotImplementedError

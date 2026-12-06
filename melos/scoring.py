"""Deterministic scoring of YouTube Music candidates. Pure functions, no I/O. OWNER: lot « recherche ».

Rules (see docs/00-cadrage.md and the melos-app skill, references/audio-pipeline.md):
- Score clamped to 0..100. Weights: base 15; title token coverage up to +30; an artist name
  of the candidate present in the query +20 (partial overlap +7); album present +4;
  ATV +8 / OMV +4 / UGC -4; duration gap vs reference ≤2 s +12, ≤5 s +6, ≤12 s +2, ≥25 s -18;
  each bad-version word -30; different artist with no token overlap -8.
- Bad-version detection runs on `fold()` (lowercase, no accents, KEEPS brackets) because
  `normalize()` removes bracketed text. Words: live, cover, remix, karaoke, sped up, slowed,
  nightcore, 8d, reaction, instrumental, mashup, medley, parody, ai cover, 1 hour, extended,
  "in the style of", "made famous", tribute, acoustic (only as a version marker), reverb.
  Never penalise a word that the query itself contains ("Live and Let Die" stays playable).
- `needs_choice` is True when the top score < 55, or the second is within 8 points with a
  different normalized title, or within 3 points with a different video id.
- Deduplicate on (normalized title, primary artist key, duration rounded to 2 s) before deciding.

API:
    normalize(text) -> str
    fold(text) -> str
    bad_hits(title: str, query: str) -> list[str]
    score_candidate(c: dict, query: str, title: str|None, artist: str|None, ref_duration: float|None)
        -> dict  # the candidate plus {score: int, reasons: [str], flags: [str]}
    rank(candidates, query, title=None, artist=None, ref_duration=None) -> list[dict]  # sorted, deduped
    needs_choice(ranked: list[dict]) -> bool
"""
from __future__ import annotations

CHOICE_THRESHOLD = 55


def normalize(text: str | None) -> str:
    raise NotImplementedError


def fold(text: str | None) -> str:
    raise NotImplementedError


def bad_hits(title: str, query: str) -> list[str]:
    raise NotImplementedError


def score_candidate(c: dict, query: str, title: str | None = None, artist: str | None = None,
                    ref_duration: float | None = None) -> dict:
    raise NotImplementedError


def rank(candidates: list[dict], query: str, title: str | None = None, artist: str | None = None,
         ref_duration: float | None = None) -> list[dict]:
    raise NotImplementedError


def needs_choice(ranked: list[dict]) -> bool:
    raise NotImplementedError

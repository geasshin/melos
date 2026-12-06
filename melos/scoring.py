"""Deterministic scoring of YouTube Music candidates. Pure functions, no I/O. OWNER: lot « recherche ».

Rules (see docs/00-cadrage.md and the melos-app skill, references/audio-pipeline.md):
- Score clamped to 0..100. Weights: base 15; title token coverage up to +30; an artist name
  of the candidate present in the query +20 (partial overlap +7); album present +4;
  ATV +8 / OMV +4 / UGC -4; duration gap vs reference ≤2 s +12, ≤5 s +6, ≤12 s +2,
  otherwise -6 at most, and no penalty beyond 30 s because the sources then contradict
  each other (Deezer 247 s against YouTube Music 291 s for « Au DD »); each bad-version
  word -30; different artist with no token overlap -8.
- Album version rule: +6 when the candidate album is the Deezer reference album (name_key),
  and -6 for a shortened version (radio edit, edit, single version, version courte) unless
  the query itself asks for that word.
- Bad-version detection runs on `fold()` (lowercase, no accents, KEEPS brackets) because
  `normalize()` removes bracketed text. Words: live, cover, remix, karaoke, sped up, slowed,
  nightcore, 8d, reaction, instrumental, mashup, medley, parody, ai cover, 1 hour, extended,
  "in the style of", "made famous", tribute, acoustic (only as a version marker), reverb.
  Never penalise a word that the query itself contains ("Live and Let Die" stays playable).
- `needs_choice` is True when the top score < 55, or the second is within 8 points with a
  different normalized title, or within 3 points with a different video id.
- Deduplicate on (normalized title, primary artist key, duration rounded to 2 s, version
  flags) before deciding; the version flags keep an album version and a radio edit of the
  same recording apart, which is the whole point of the album rule.

API:
    normalize(text) -> str
    fold(text) -> str
    bad_hits(title: str, query: str) -> list[str]
    score_candidate(c: dict, query: str, title: str|None, artist: str|None, ref_duration: float|None,
                    ref_album: str|None = None) -> dict
        # the candidate plus {score: int, reasons: [str], flags: [str]}
    rank(candidates, query, title=None, artist=None, ref_duration=None, ref_album=None)
        -> list[dict]  # sorted, deduped
    needs_choice(ranked: list[dict]) -> bool
"""
from __future__ import annotations

import re
import unicodedata

from .models import name_key

CHOICE_THRESHOLD = 55
BASE = 15
# Two public sources disagree by tens of seconds on real recordings. Past this gap the
# reference is not a reference any more, and the penalty is capped short of burying a
# correct candidate (it used to be -18 at 25 s, which lost « Au DD »).
DURATION_DIVERGENCE = 30.0
# Une version publiée peut être plus longue que celle de l’album sans être une autre prise : les
# clips officiels de PNL durent 50 à 60 s de plus que la piste (intro et outro de la vidéo). Refuser
# toute divergence supérieure à 10 s faisait passer quinze titres de « Deux frères » pour
# introuvables alors que leurs clips étaient là. En revanche, plus court que l’original, c’est un
# envoi tronqué : même 8 s de moins suffisent à refuser. Mesuré le 7 décembre 2026 :
# « Autre monde » 333 s contre 281 s de référence, « Blanka » 305 s contre 254 s.
PROVEN_SHORT = 8.0          # tolérance vers le bas, en secondes
PROVEN_LONG_ABS = 75.0      # tolérance vers le haut, plafond absolu
PROVEN_LONG_RATIO = 0.25    # et 25 % de la durée de référence, au-delà duquel ce n’est plus le morceau
DURATION_PENALTY = 6
UNKNOWN_DURATION_PENALTY = 12

# Words that never count as title tokens (they carry no identity, only grammar).
STOPWORDS = frozenset({
    "the", "a", "an", "of", "and", "or", "feat", "ft", "featuring", "with", "vs",
    "de", "la", "le", "les", "des", "du", "un", "une", "et", "en", "au", "aux",
})

# (flag, pattern searched in fold(title), words that exempt the query).
VERSION_WORDS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("ai cover", r"\bai cover\b", ("ai cover",)),
    ("in the style of", r"\bin the style of\b", ("in the style of",)),
    ("made famous", r"\bmade famous\b", ("made famous",)),
    ("sped up", r"\b(?:sped|speed) ?up\b", ("sped up", "speed up")),
    ("1 hour", r"\b(?:1|one) ?hour\b", ("1 hour", "one hour")),
    ("8d", r"\b8d\b", ("8d",)),
    ("live", r"\blive\b", ("live",)),
    ("cover", r"(?<!ai )\bcover\b", ("cover",)),
    ("remix", r"\bremix(?:ed|es)?\b", ("remix",)),
    ("karaoke", r"\bkaraoke\b", ("karaoke",)),
    ("slowed", r"\bslowed\b", ("slowed",)),
    ("nightcore", r"\bnightcore\b", ("nightcore",)),
    ("reaction", r"\breaction\b", ("reaction",)),
    ("instrumental", r"\binstrumental\b", ("instrumental",)),
    ("mashup", r"\bmash ?up\b", ("mashup", "mash up")),
    ("medley", r"\bmedley\b", ("medley",)),
    ("parody", r"\bparody\b", ("parody",)),
    ("extended", r"\bextended\b", ("extended",)),
    ("tribute", r"\btribute\b", ("tribute",)),
    ("reverb", r"\breverb\b", ("reverb",)),
    # acoustic only as a version marker: "(Acoustic)" or "Acoustic Version".
    ("acoustic", r"(?:[\(\[]\s*acoustic|\bacoustic (?:version|session|mix)\b)", ("acoustic",)),
)

# Shortened versions: -6, one marker at most (radio edit also contains "edit").
EDIT_WORDS: tuple[tuple[str, str], ...] = (
    ("radio edit", r"\bradio edit\b"),
    ("single version", r"\bsingle version\b"),
    ("version courte", r"\bversion courte\b"),
    ("edit", r"\bedit\b"),
)

EDIT_REASONS = {
    "radio edit": "version radio écartée",
    "single version": "version single écartée",
    "version courte": "version courte écartée",
    "edit": "version éditée écartée",
}

_BRACKETS_RE = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_FEAT_RE = re.compile(r"\b(?:feat|ft)\.?\s+.*$")


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize(text: str | None) -> str:
    """Comparison key for titles: lowercase, no accents, brackets and features removed."""
    if not text:
        return ""
    s = _strip_accents(str(text)).casefold().replace("’", "'").replace("&", " and ")
    s = _BRACKETS_RE.sub(" ", s)
    s = _FEAT_RE.sub(" ", s)
    s = re.sub(r"[^\w\s]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def fold(text: str | None) -> str:
    """Lowercase, no accents, brackets and punctuation kept: version words stay visible."""
    if not text:
        return ""
    s = _strip_accents(str(text)).casefold().replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def _mentioned(term: str, folded_text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded_text) is not None


def _contains_phrase(key: str, folded_text: str) -> bool:
    return bool(key) and re.search(rf"(?<!\w){re.escape(key)}(?!\w)", folded_text) is not None


def bad_hits(title: str, query: str) -> list[str]:
    """Version words present in the title but absent from the query."""
    folded_title, folded_query = fold(title), fold(query)
    hits = []
    for flag, pattern, query_words in VERSION_WORDS:
        if not re.search(pattern, folded_title):
            continue
        if any(_mentioned(word, folded_query) for word in query_words):
            continue
        hits.append(flag)
    return hits


def _edit_hit(title: str, query: str) -> str | None:
    folded_title, folded_query = fold(title), fold(query)
    for flag, pattern in EDIT_WORDS:
        if not re.search(pattern, folded_title):
            continue
        if _mentioned(flag, folded_query):
            continue
        return flag
    return None


def _tokens(text: str | None) -> list[str]:
    return [t for t in normalize(text).split() if t and t not in STOPWORDS]


def _artist_names(c: dict) -> list[str]:
    raw = c.get("artists") or []
    if isinstance(raw, str):
        raw = [raw]
    names: list[str] = []
    for value in raw:
        if isinstance(value, dict):
            value = value.get("name")
        if value and str(value).strip():
            names.append(str(value).strip())
    if not names and c.get("artist"):
        names.append(str(c["artist"]).strip())
    return names


def _title_target(query: str, title: str | None, names: list[str], artist: str | None) -> set[str]:
    """Tokens the candidate title is expected to cover (artist words taken out of the query)."""
    if title:
        tokens = _tokens(title)
        if tokens:
            return set(tokens)
    query_tokens = _tokens(query)
    artist_tokens: set[str] = set()
    for name in names:
        artist_tokens.update(_tokens(name))
    if artist:
        artist_tokens.update(_tokens(artist))
    remaining = [t for t in query_tokens if t not in artist_tokens]
    return set(remaining or query_tokens)


def score_candidate(c: dict, query: str, title: str | None = None, artist: str | None = None,
                    ref_duration: float | None = None, ref_album: str | None = None) -> dict:
    """Score one candidate against a query and an optional Deezer reference."""
    cand = dict(c)
    score = BASE
    reasons: list[str] = []
    names = _artist_names(cand)
    cand_title = cand.get("title") or ""

    bad = bad_hits(cand_title, query)
    edit = _edit_hit(cand_title, query)
    flags = bad + ([edit] if edit else [])

    # Title coverage, up to +30.
    target = _title_target(query, title, names, artist)
    cand_tokens = set(_tokens(cand_title))
    if target:
        ratio = len(target & cand_tokens) / len(target)
        score += int(round(30 * ratio))
        if ratio >= 0.999:
            reasons.append("titre exact")
        elif ratio >= 0.6:
            reasons.append("titre proche")

    # Artist, +20 exact / +7 partial / -8 when a different artist is known.
    folded_query = fold(query)
    cand_keys = {name_key(name) for name in names if name}
    is_reference_artist = bool(artist) and name_key(artist) in cand_keys
    in_query = any(_contains_phrase(name_key(name), folded_query) for name in names if name)
    if is_reference_artist or in_query:
        score += 20
        reasons.append("artiste présent")
    else:
        query_tokens = set(_tokens(query))
        expected = query_tokens | set(_tokens(artist)) if artist else query_tokens
        cand_artist_tokens = set()
        for name in names:
            cand_artist_tokens.update(_tokens(name))
        if cand_artist_tokens & expected:
            score += 7
            reasons.append("artiste partiellement présent")
        elif artist:
            score -= 8
            reasons.append("artiste différent")

    # Album, +4 when known, +6 when it is the reference album.
    cand_album = cand.get("album")
    if cand_album:
        score += 4
        reasons.append("album renseigné")
        if ref_album and name_key(cand_album) == name_key(ref_album):
            score += 6
            reasons.append("version album")

    # Channel / video kind.
    video_type = (cand.get("video_type") or "").upper()
    if video_type == "ATV":
        score += 8
        reasons.append("canal officiel (ATV)")
    elif video_type == "OMV":
        score += 4
        reasons.append("clip officiel (OMV)")
    elif video_type == "UGC":
        score -= 4
        reasons.append("envoi d’utilisateur (UGC)")

    # Duration against the reference: a hint, never a verdict.
    duration = cand.get("duration")
    if ref_duration and duration:
        gap = abs(float(duration) - float(ref_duration))
        if gap <= 2:
            score += 12
            reasons.append(f"durée à {gap:.0f} s de la référence")
        elif gap <= 5:
            score += 6
            reasons.append(f"durée à {gap:.0f} s de la référence")
        elif gap <= 12:
            score += 2
            reasons.append(f"durée à {gap:.0f} s de la référence")
        elif gap > DURATION_DIVERGENCE:
            reasons.append(f"durée de référence écartée ({gap:.0f} s d’écart)")
        else:
            score -= DURATION_PENALTY
            reasons.append(f"durée éloignée ({gap:.0f} s d’écart)")
    elif ref_duration and not duration:
        # Sans durée, impossible de dire si c'est la bonne version : le candidat ne doit pas
        # coiffer une version dont la durée colle. Mesuré sur « Menace » (PNL, 188 s) : un envoi
        # d'utilisateur sans durée gagnait avec 61 points et livrait une version tronquée.
        score -= UNKNOWN_DURATION_PENALTY
        reasons.append("durée inconnue, version à vérifier")

    # Version penalties.
    for flag in bad:
        score -= 30
        reasons.append(f"version {flag} écartée")
    if edit:
        score -= 6
        reasons.append(EDIT_REASONS[edit])

    score = max(0, min(100, int(round(score))))
    cand["score"] = score
    cand["reasons"] = reasons
    cand["flags"] = flags
    return cand


def _dedupe_key(c: dict) -> tuple:
    duration = c.get("duration")
    bucket = int(float(duration) // 2) if duration else None
    return (normalize(c.get("title")), name_key(c.get("artist")), bucket,
            tuple(sorted(c.get("flags") or ())))


def rank(candidates: list[dict], query: str, title: str | None = None, artist: str | None = None,
         ref_duration: float | None = None, ref_album: str | None = None) -> list[dict]:
    """Score every candidate, sort best first, drop duplicates (the best one survives)."""
    scored = [score_candidate(c, query, title, artist, ref_duration, ref_album)
              for c in (candidates or [])]
    scored.sort(key=lambda c: c["score"], reverse=True)  # stable: original order breaks ties
    seen: set[tuple] = set()
    ranked: list[dict] = []
    for cand in scored:
        key = _dedupe_key(cand)
        if key in seen:
            continue
        seen.add(key)
        ranked.append(cand)
    return ranked


def looks_like(candidate: dict, title: str | None, artist: str | None,
               ref_duration: float | None, tolerance: float = 10.0) -> bool:
    """Le candidat est-il vraiment le morceau demandé ?

    Le fichier téléchargé porte les métadonnées *demandées*, pas celles de la vidéo : une mauvaise
    vidéo donne donc un titre juste sur un audio faux, et rien ne le signale ensuite. On refuse
    d'accepter un candidat dont le titre ne contient pas le titre demandé, dont l'artiste n'apparaît
    nulle part, ou dont la durée s'écarte de plus de `tolerance` secondes de la référence.

    Un candidat sans durée connue reste acceptable si son titre et son artiste concordent.
    """
    if not candidate:
        return False
    cand_title = candidate.get("title") or ""
    key_title = normalize(title)
    key_cand = normalize(cand_title)
    if not key_title or not key_cand:
        return False
    if key_title not in key_cand and key_cand not in key_title:
        # tolère un mot de plus ou de moins dans le titre de la vidéo (« … (clip officiel) »)
        wanted = set(key_title.split())
        got = set(key_cand.split())
        if not wanted or len(wanted & got) / len(wanted) < 0.8:
            return False
    if artist:
        key_artist = normalize(artist)
        haystack = " ".join([key_cand, normalize(candidate.get("artist")),
                             normalize(" ".join(candidate.get("artists") or []))])
        tokens = [t for t in key_artist.split() if len(t) > 1]
        if tokens and not any(t in haystack for t in tokens):
            return False
    cand_duration = candidate.get("duration")
    if ref_duration and cand_duration:
        gap = float(cand_duration) - float(ref_duration)
        if gap < -max(tolerance, PROVEN_SHORT):
            return False  # plus court que l’original : envoi tronqué
        if gap > max(PROVEN_LONG_ABS, float(ref_duration) * PROVEN_LONG_RATIO):
            return False  # nettement plus long : autre version, autre morceau
    return True


def verified(candidates: list[dict], title: str | None, artist: str | None,
             ref_duration: float | None, tolerance: float = 10.0) -> bool:
    """Existe-t-il une version prouvable du morceau dans ces candidats ?

    Prouvable veut dire : le titre et l'artiste concordent, la durée est connue et colle à celle de
    Deezer à `tolerance` secondes près, et aucun drapeau ne signale un remix, une reprise, un
    ralenti. Sans durée, rien n'est prouvable : une vidéo muette ou tronquée passe pour le morceau.
    Mesuré sur « Menace » (PNL, 3 min 08) : le seul envoi disponible dure 2 min 51, aucune version
    ne peut être certifiée, et l'app ne doit donc rien garder.
    """
    if not ref_duration:
        return True  # rien pour vérifier : on ne refuse pas ce qu'on ne peut pas juger
    for candidate in candidates or []:
        if candidate.get("flags"):
            continue
        if not looks_like(candidate, title, artist, ref_duration, tolerance):
            continue
        duration = candidate.get("duration")
        try:
            if not duration:
                continue
            gap = float(duration) - float(ref_duration)
            if -max(tolerance, PROVEN_SHORT) <= gap <= max(PROVEN_LONG_ABS, float(ref_duration) * PROVEN_LONG_RATIO):
                return True
        except (TypeError, ValueError):
            continue
    return False


def needs_choice(ranked: list[dict], title: str | None = None, artist: str | None = None,
                 ref_duration: float | None = None) -> bool:
    """True when a human should pick: weak top, or a near-tie between different recordings.

    Un candidat qui ne porte pas le titre demandé ne fait jamais partie du choix : mesuré sur
    « Autre monde » (PNL), le clip officiel était opposé à « Le monde ou rien », un autre morceau
    du groupe, et l’app demandait de trancher entre deux chansons différentes.
    """
    if not ranked:
        return False
    if title or artist:
        ranked = [c for c in ranked if looks_like(c, title, artist, ref_duration)]
        if not ranked:
            return False
    top = ranked[0]
    if top.get("score", 0) < CHOICE_THRESHOLD:
        return True
    if len(ranked) > 1:
        second = ranked[1]
        gap = top.get("score", 0) - second.get("score", 0)
        if gap <= 8 and normalize(top.get("title")) != normalize(second.get("title")):
            return True
        if gap <= 3 and top.get("video_id") != second.get("video_id"):
            return True
    return False

"""Catalogue search and resolution of a (title, artist) into one YouTube Music video. OWNER: lot « recherche ».

    search_catalog(app, query: str, limit: int = 10, country: str | None = None) -> dict
        {"query", "reference": {"duration", "title", "artist", "source": "deezer"} | None,
         "best": Candidate | None, "needs_choice": bool, "candidates": [Candidate],
         "artists": [ArtistHit], "cached": bool}
        Candidate = ytmusic candidate + scoring {score, reasons, flags} + client fields:
            "thumbnail": proxied url (models.image_proxy_url of the big thumbnail),
            "thumbnail_raw": the original big url (sent back by the client when downloading),
            "in_library": track id if this video_id (or same artist+title) is already in the library, else None,
            "download": the active download {id, status, progress} for this video_id, else None.
        ArtistHit = {deezer_id, name, picture (proxied url), picture_raw, library_artist_id}: up to three Deezer
            artists whose normalized name contains the query or is contained in it, so a long query
            still finds the artist it names. A Deezer outage leaves `artists` empty without failing
            the search, and the cached answer carries them too.
        Raises HttpError(503) with a French message when the catalogue is unavailable.
        A result served by the ten-minute cache carries "cached": True.
        A candidate whose title and artists share no word with the query is dropped: a query with
        no lexical match answers with an empty candidates list, never with the catalogue's neighbours.

    resolve_track(app, title: str, artist: str | None, album: str | None = None,
                  duration: float | None = None, isrc: str | None = None) -> dict
        Used by batch flows (Spotify import, radar, album download), without a human.
        {"best": Candidate | None, "needs_choice": bool, "candidates": [Candidate (max 5)]}
        Query "<artist> <title>"; reference duration = `duration` if given, else Deezer (ISRC first).
        Raises ytmusic.CatalogUnavailable when the catalogue cannot be reached.

The Deezer reference is a convenience, never a dependency: a failed Deezer call leaves
`reference` to None, and a reference that names another song than the one asked for is dropped
before it can rank anything. The ranking simply runs without duration or album signals.
Identical queries reuse a bounded ten-minute in-memory cache (`search_cache.py`); a change in
the local library drops it. The local-field SQLite connection is opened only after every
network call has returned; the library revision is one short read before the cache lookup,
never held across the network.
"""
from __future__ import annotations

import logging

from . import dlqueue, scoring
from .http import HttpError
from .covers import bigger_thumbnail
from .models import image_proxy_url, name_key
from .search_cache import SearchCache, make_key
from .ytmusic import CatalogUnavailable

log = logging.getLogger("melos.search")

CATALOG_ERROR = "Le catalogue ne répond pas. Réessaie dans un instant."
MAX_SEARCH_ARTISTS = 3


def _cache(app) -> SearchCache:
    """One cache per app (tests create many apps in one process, so never a module global)."""
    cache = getattr(app, "_search_cache", None)
    if cache is None:
        cache = SearchCache()
        setattr(app, "_search_cache", cache)
    return cache


def cache_stats(app) -> dict[str, int]:
    """{'size', 'hits', 'misses'} of this app's catalogue cache, for tests and diagnostics."""
    return _cache(app).stats()


def invalidate_cache(app) -> None:
    """Forget every cached search. Also runs automatically when the library revision moves."""
    _cache(app).clear()


def _library_revision(app) -> tuple[int, int]:
    """Cheap fingerprint of the local rows search results point at (`in_library`).

    Adding or removing a track changes the count or the largest id, which is enough to drop
    entries that carry local identifiers. An in-place tag edit keeps both: it can stay up to
    the ten-minute TTL, the accepted limit of this cache.
    """
    with app.db() as conn:
        row = conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM tracks").fetchone()
    return int(row[0]), int(row[1])


def _names_the_query(title: str | None, query: str) -> bool:
    """False when Deezer answered with a song the query never mentions.

    Measured: « Tiakola Mele » comes back as « Mélo Décalé », and « Laylow Mauvais djo » as the
    catalogue of an artist literally named Mauvais djo. Using that title would rank candidates
    against the wrong song, so the whole reference is dropped instead.
    """
    wanted = set(scoring.normalize(query).split())
    found = set(scoring.normalize(title).split())
    return not wanted or bool(found & wanted)


# Plancher de pertinence : le score ne récompense une correspondance que par les mots du titre
# (jusqu’à +30) et de l’artiste (+20 ou +7), calculés sur normalize() ; sans aucun mot commun, un
# candidat ne garde que les signaux génériques (socle 15, album 4, chaîne 8, durée 12 au plus),
# 27 points sans référence Deezer et 37 au plus avec, quand une vraie correspondance d’artiste seule
# en vaut 34 : aucun seuil numérique ne sépare les deux, et le plancher se pose sur le partage d’au
# moins un mot, la condition même où le score peut marquer une identité. Une faute de frappe
# (« atllas » pour « Atlas ») ne partage aucun mot et tombe avec les voisins ; la tolérer
# demanderait un signal flou dans le score, qui n’en a pas.
def _words(text: str | None) -> set[str]:
    """Les mots du score : normalize() puis ses mots vides, comme `_title_target`."""
    return {word for word in scoring.normalize(text).split()
            if word and word not in scoring.STOPWORDS}


def _shares_a_word(candidate: dict, query: str) -> bool:
    """Le titre, l’artiste ou l’album du candidat porte-t-il un mot de la requête ?

    L’album compte : chercher « Homework » doit rendre les titres de « Homework », alors que la
    requête ne nomme aucun titre ni aucun artiste. Une requête sans mot commun avec rien (« zzzqqq »)
    ne rend rien, quels que soient les voisins que le catalogue propose.
    """
    wanted = _words(query)
    if not wanted:
        return True
    found = _words(candidate.get("title")) | _words(candidate.get("artist"))
    found |= _words(candidate.get("album"))
    for name in candidate.get("artists") or []:
        found |= _words(name.get("name") if isinstance(name, dict) else name)
    return bool(wanted & found)


def _reference(app, query: str) -> tuple[dict | None, str | None, str | None, str | None, float | None]:
    """Deezer's best guess for this query: (public reference, title, artist, album, duration)."""
    try:
        hits = app.deezer.search_track(query, limit=3) or []
    except Exception as exc:  # a broken Deezer must never fail a search
        log.info("deezer reference failed for %r: %s", query, exc)
        return None, None, None, None, None
    if not hits:
        return None, None, None, None, None
    first = hits[0]
    title, artist, album = first.get("title"), first.get("artist"), first.get("album")
    if not _names_the_query(title, query):
        log.info("deezer reference for %r names %r: ignored", query, title)
        return None, None, None, None, None
    duration = first.get("duration")
    reference = {"duration": duration, "title": title, "artist": artist, "source": "deezer"}
    if not artist or scoring.fold(artist) not in scoring.fold(query):
        # The reference names an artist the user did not type: keep its duration and album,
        # but do not force a title/artist identity the query never asked for.
        title = artist = None
    return reference, title, artist, album, duration


def _matching_artists(app, query: str) -> list[dict]:
    """Jusqu'à trois artistes Deezer dont le nom colle à la requête. Jamais d'échec.

    Le nom normalisé de l'artiste doit être contenu dans celui de la requête, ou l'inverse :
    « Daft Punk One More Time » propose « Daft Punk », « daft » aussi, « Daft Punk Tribute »
    en revanche ne sort pas d'une recherche sur le groupe. Deezer est appelé ici, hors de toute
    connexion SQLite : les ids locaux sont ajoutés plus tard, au rendu.
    """
    client = getattr(app, "deezer", None)
    if client is None:
        return []
    try:
        found = client.search_artist(query, limit=MAX_SEARCH_ARTISTS * 2) or []
    except Exception as exc:  # une panne Deezer ne fait jamais échouer une recherche
        log.info("deezer artist search failed for %r: %s", query, exc)
        return []
    wanted = name_key(query)
    artists: list[dict] = []
    for row in found:
        if not isinstance(row, dict) or not row.get("id") or not row.get("name"):
            continue
        found_key = name_key(row["name"])
        if not found_key or not (found_key in wanted or wanted in found_key):
            continue
        # Deezer porte parfois deux fiches pour un même nom (« PNL » et « Pnl ») : une seule pastille.
        if any(name_key(a["name"]) == found_key for a in artists):
            continue
        artists.append({
            "deezer_id": int(row["id"]),
            "name": str(row["name"]),
            "picture": image_proxy_url(row.get("picture")),
            "picture_raw": str(row.get("picture") or "") or None,
        })
        if len(artists) >= MAX_SEARCH_ARTISTS:
            break
    return artists


def _library_artist_id(conn, artist: dict) -> int | None:
    """L'artiste local qui porte ce deezer_id, sinon ce nom normalisé."""
    deezer_id = artist.get("deezer_id")
    if deezer_id is not None:
        row = conn.execute("SELECT id FROM artists WHERE deezer_id = ? LIMIT 1", (int(deezer_id),)).fetchone()
        if row is not None:
            return int(row[0])
    key = name_key(artist.get("name"))
    if not key:
        return None
    row = conn.execute("SELECT id FROM artists WHERE name_key = ?", (key,)).fetchone()
    return int(row[0]) if row is not None else None


def _attach_client_fields(app, candidates: list[dict], artists: list[dict] | None = None) -> None:
    """Add thumbnail proxies, library hits, active downloads and local artist ids. One short DB connection."""
    artists = artists if artists is not None else []
    if not candidates and not artists:
        return
    with app.db() as conn:
        for artist in artists:
            artist["library_artist_id"] = _library_artist_id(conn, artist)
        for cand in candidates:
            raw = cand.get("thumbnail")
            cand["thumbnail_raw"] = raw
            # The list shows 48-96 px covers: ask the proxy for 226 px, keep the big one to store.
            cand["thumbnail"] = image_proxy_url(bigger_thumbnail(raw, 226) if raw else raw)
            cand["in_library"] = dlqueue.find_existing_track(
                conn, video_id=cand.get("video_id"), title=cand.get("title"), artist=cand.get("artist"))
            active = dlqueue.active_download_for_video(conn, cand.get("video_id") or "")
            cand["download"] = ({"id": active["id"], "status": active["status"],
                                 "progress": active["progress"]} if active else None)


def _payload(app, query: str, reference: dict | None, candidates: list[dict], artists: list[dict], *,
             cached: bool) -> dict:
    """Final client shape. Client fields are recomputed on every call, cached or not, so
    `in_library`, active downloads and `library_artist_id` reflect the library at the moment of
    the response."""
    _attach_client_fields(app, candidates, artists)
    return {
        "query": query,
        "reference": reference,
        "best": candidates[0] if candidates else None,
        "needs_choice": scoring.needs_choice(candidates),
        "candidates": candidates,
        "artists": artists,
        "cached": cached,
    }


def search_catalog(app, query: str, limit: int = 10, country: str | None = None) -> dict:
    query = (query or "").strip()
    limit = max(1, int(limit))
    cache = _cache(app)
    cache.check_revision(_library_revision(app))
    market = country if country is not None else getattr(app, "search_country", None)
    key = make_key(query, limit, market)
    stored = cache.get(key)
    if stored is not None:
        return _payload(app, query, stored["reference"], stored["candidates"],
                        stored.get("artists") or [], cached=True)
    reference, ref_title, ref_artist, ref_album, ref_duration = _reference(app, query)
    try:
        raw = app.ytm.search_songs(query, limit=limit)
    except CatalogUnavailable as exc:
        raise HttpError(503, CATALOG_ERROR, "catalog_unavailable") from exc
    artists = _matching_artists(app, query)
    candidates = scoring.rank(raw, query, ref_title, ref_artist, ref_duration, ref_album=ref_album)
    # Le plancher de pertinence : un voisin qui ne partage aucun mot avec la requête ne sort pas.
    candidates = [candidate for candidate in candidates if _shares_a_word(candidate, query)]
    if candidates:
        # Never cache an error or an empty answer: an outage can look like "no result", and
        # re-running a genuinely empty query is cheap.
        cache.put(key, {"reference": reference, "candidates": candidates, "artists": artists})
    return _payload(app, query, reference, candidates, artists, cached=False)


def resolve_track(app, title: str, artist: str | None, album: str | None = None,
                  duration: float | None = None, isrc: str | None = None) -> dict:
    title = (title or "").strip()
    artist = (artist or "").strip() or None
    if not title and not artist:
        return {"best": None, "needs_choice": False, "candidates": []}
    query = " ".join(part for part in (artist, title) if part)
    ref_duration = duration
    if ref_duration is None:
        try:
            ref_duration = app.deezer.reference_duration(title, artist, isrc)
        except Exception as exc:  # never fail a resolution on Deezer
            log.info("deezer reference failed for %r: %s", query, exc)
            ref_duration = None
    raw = app.ytm.search_songs(query, limit=20)
    ranked = scoring.rank(raw, query, title or None, artist, ref_duration, ref_album=album)
    candidates = ranked[:5]
    _attach_client_fields(app, candidates)
    needs = scoring.needs_choice(candidates, title or None, artist, ref_duration)
    if candidates and not needs and not scoring.verified(candidates[:1], title or None, artist, ref_duration):
        # Le mieux noté n’est pas prouvable (souvent un clip plus long) mais une version prouvable
        # existe plus bas : elle part, pas l’à-peu-près.
        for cand in candidates[1:]:
            if scoring.verified([cand], title or None, artist, ref_duration):
                candidates = [cand] + [c for c in candidates if c is not cand]
                break
    if candidates and not scoring.looks_like(candidates[0], title or None, artist, ref_duration):
        # Un candidat qui ne ressemble pas au morceau ne part jamais tout seul : on le montre, mais
        # l'utilisateur tranche. C'est ce qui évite d'étiqueter « Autre monde » sur un autre titre.
        needs = True
        candidates[0] = {**candidates[0], "unsure": True}
    # Une absence véritable, c’est une recherche qui ne ramène personne, ou qui ramène des morceaux
    # qui ne portent même pas le titre demandé (« Uranus » pour « Celsius »). Une version du bon
    # morceau refusée pour sa durée n’est pas une absence : elle doit rester réessayable.
    absent = not candidates or not scoring.looks_like(
        candidates[0], title or None, artist, ref_duration)
    return {
        "best": candidates[0] if candidates else None,
        "needs_choice": needs,
        "absent": absent,
        "candidates": candidates,
        # Une version prouvable existe-t-elle ? Sinon, faire choisir serait une fausse question.
        "verifiable": scoring.verified(candidates, title or None, artist, ref_duration),
        "reference_duration": ref_duration,
    }

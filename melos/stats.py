"""Bilan d'écoute : totaux, classements et formes d'une période.

Règles (voir `docs/WRAPPED.md`, elles sont la référence, pas ce commentaire) :

- une ligne de `plays` n'existe que si le client a dépassé 30 s ou la moitié du titre : toute ligne
  compte, `completed` distingue seulement une écoute entière d'une écoute partielle ;
- le temps écouté est la somme des `seconds`, jamais la durée des titres ;
- une découverte est un premier passage **dans toute la base**, pas seulement dans la période ;
- une obsession est un titre écouté au moins cinq fois le même jour local ;
- la série en cours s'arrête à hier, sinon elle paraît cassée chaque matin ;
- tout est calculé en heure locale, telle que le serveur l'écrit dans `played_at`.

API :

    summary(app, year=2026, today=None) -> dict
    month_summary(app, "2026-11") -> dict
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .models import TRACK_COVER_SQL, cover_url, image_proxy_url

TOP = 5
TOP_PLAYLIST = 100
OBSESSION_MIN = 5


def _bounds(year: int) -> tuple[str, str]:
    return f"{year:04d}-01-01", f"{year + 1:04d}-01-01"


def _month_bounds(month: str) -> tuple[str, str]:
    """« 2026-11 » -> (« 2026-11-01 », « 2026-12-01 »)."""
    try:
        start = datetime.strptime(str(month), "%Y-%m").date()
    except ValueError as exc:
        raise ValueError("Mois attendu au format AAAA-MM.") from exc
    # strptime accepte « 2026-1 » ; le contrat, lui, veut deux chiffres.
    if f"{start.year:04d}-{start.month:02d}" != str(month):
        raise ValueError("Mois attendu au format AAAA-MM.")
    end = date(start.year + (start.month == 12), (start.month % 12) + 1, 1)
    return start.isoformat(), end.isoformat()


def _tops(conn, start: str, end: str) -> dict[str, list[dict]]:
    artists = conn.execute(
        f"""SELECT ar.id, ar.name, ar.image_url, COUNT(*) AS plays, SUM(p.seconds) AS seconds,
                  MAX({TRACK_COVER_SQL}) AS cover
           FROM plays p JOIN tracks t ON t.id = p.track_id JOIN artists ar ON ar.id = t.artist_id
           LEFT JOIN albums al ON al.id = t.album_id
           WHERE p.played_at >= ? AND p.played_at < ?
           GROUP BY ar.id ORDER BY plays DESC, seconds DESC, ar.name LIMIT ?""",
        (start, end, TOP)).fetchall()
    tracks = conn.execute(
        f"""SELECT t.id, t.title, ar.name AS artist, al.title AS album, {TRACK_COVER_SQL}, t.album_id,
                  COUNT(*) AS plays, SUM(p.seconds) AS seconds
           FROM plays p JOIN tracks t ON t.id = p.track_id
           JOIN artists ar ON ar.id = t.artist_id LEFT JOIN albums al ON al.id = t.album_id
           WHERE p.played_at >= ? AND p.played_at < ?
           GROUP BY t.id ORDER BY plays DESC, seconds DESC, t.title LIMIT ?""",
        (start, end, TOP)).fetchall()
    albums = conn.execute(
        """SELECT al.id, al.title, ar.name AS artist, al.cover, al.year,
                  COUNT(*) AS plays, SUM(p.seconds) AS seconds
           FROM plays p JOIN tracks t ON t.id = p.track_id
           JOIN albums al ON al.id = t.album_id JOIN artists ar ON ar.id = al.artist_id
           WHERE p.played_at >= ? AND p.played_at < ?
           GROUP BY al.id ORDER BY plays DESC, seconds DESC, al.title LIMIT ?""",
        (start, end, TOP)).fetchall()
    return {
        "artists": [{"id": r[0], "name": r[1], "image": image_proxy_url(r[2]), "cover": cover_url(r[5]),
                     "plays": r[3], "minutes": round((r[4] or 0) / 60, 1)} for r in artists],
        "tracks": [{"id": r[0], "title": r[1], "artist": r[2], "album": r[3], "cover": cover_url(r[4]),
                    "album_id": r[5], "plays": r[6], "minutes": round((r[7] or 0) / 60, 1)}
                   for r in tracks],
        "albums": [{"id": r[0], "title": r[1], "artist": r[2], "cover": cover_url(r[3]), "year": r[4],
                    "plays": r[5], "minutes": round((r[6] or 0) / 60, 1)} for r in albums],
    }


def _shapes(conn, start: str, end: str) -> dict[str, Any]:
    months = [0.0] * 12
    for row in conn.execute(
            """SELECT substr(played_at, 6, 2) AS m, SUM(seconds) FROM plays
               WHERE played_at >= ? AND played_at < ? GROUP BY m""", (start, end)):
        try:
            months[int(row[0]) - 1] = round((row[1] or 0) / 60, 1)
        except (TypeError, ValueError, IndexError):
            continue
    hours = [0.0] * 24
    for row in conn.execute(
            """SELECT substr(played_at, 12, 2) AS h, SUM(seconds) FROM plays
               WHERE played_at >= ? AND played_at < ? GROUP BY h""", (start, end)):
        try:
            hours[int(row[0])] = round((row[1] or 0) / 60, 1)
        except (TypeError, ValueError, IndexError):
            continue
    weekday = [0.0, 0.0]
    for row in conn.execute(
            """SELECT strftime('%w', played_at) AS w, COUNT(*) FROM plays
               WHERE played_at >= ? AND played_at < ? GROUP BY w""", (start, end)):
        index = 0 if row[0] in ("1", "2", "3", "4", "5") else 1
        weekday[index] += row[1] or 0
    total_days = weekday[0] + weekday[1]
    return {
        "months": months,
        "hours": hours,
        "weekday_share": round(weekday[0] / total_days, 3) if total_days else 0.0,
        "weekend_share": round(weekday[1] / total_days, 3) if total_days else 0.0,
    }


def _streaks(days: list[str], today: date) -> tuple[int, int]:
    """(série en cours jusqu'à hier, plus longue série de la période)."""
    parsed = sorted({date.fromisoformat(d) for d in days})
    longest = run = 0
    previous: date | None = None
    for day in parsed:
        run = run + 1 if previous and (day - previous).days == 1 else 1
        longest = max(longest, run)
        previous = day
    current = 0
    cursor = today - timedelta(days=1)
    present = set(parsed)
    while cursor in present:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


def _discoveries(conn, start: str, end: str) -> dict[str, Any]:
    known = {row[0] for row in conn.execute(
        "SELECT DISTINCT track_id FROM plays WHERE played_at < ?", (start,))}
    played = conn.execute(
        f"""SELECT t.id, t.title, ar.id, ar.name, COUNT(*) AS plays, {TRACK_COVER_SQL}
           FROM plays p JOIN tracks t ON t.id = p.track_id JOIN artists ar ON ar.id = t.artist_id
           LEFT JOIN albums al ON al.id = t.album_id
           WHERE p.played_at >= ? AND p.played_at < ?
           GROUP BY t.id ORDER BY plays DESC""", (start, end)).fetchall()
    fresh = [row for row in played if row[0] not in known]
    per_artist: dict[int, dict] = {}
    for row in fresh:
        entry = per_artist.setdefault(row[2], {"id": row[2], "name": row[3], "plays": 0})
        entry["plays"] += row[4]
    revelation = max(per_artist.values(), key=lambda a: a["plays"]) if per_artist else None
    if revelation is not None:
        cover = next((row[5] for row in fresh if row[2] == revelation["id"]), None)
        revelation = {**revelation, "cover": cover_url(cover)}
    return {"tracks": len(fresh), "artists": len(per_artist), "revelation": revelation,
            "first_track": ({"id": fresh[0][0], "title": fresh[0][1]} if fresh else None)}


def _obsessions(conn, start: str, end: str) -> list[dict]:
    rows = conn.execute(
        """SELECT p.track_id, substr(p.played_at, 1, 10) AS day, COUNT(*) AS n
           FROM plays p WHERE p.played_at >= ? AND p.played_at < ?
           GROUP BY p.track_id, day HAVING n >= ? ORDER BY n DESC, day DESC LIMIT 3""",
        (start, end, OBSESSION_MIN)).fetchall()
    result = []
    for track_id, day, count in rows:
        meta = conn.execute(
            f"""SELECT t.title, ar.name, {TRACK_COVER_SQL} FROM tracks t
               JOIN artists ar ON ar.id = t.artist_id LEFT JOIN albums al ON al.id = t.album_id
               WHERE t.id = ?""", (track_id,)).fetchone()
        if meta:
            result.append({"id": track_id, "title": meta[0], "artist": meta[1], "cover": cover_url(meta[2]),
                           "day": day, "plays": count})
    return result


def _monthly_artists(conn, start: str, end: str) -> list[dict]:
    rows = conn.execute(
        """WITH ranked AS (
             SELECT substr(p.played_at, 6, 2) AS month, ar.id, ar.name, COUNT(*) AS plays,
                    ROW_NUMBER() OVER (PARTITION BY substr(p.played_at, 6, 2)
                                       ORDER BY COUNT(*) DESC, SUM(p.seconds) DESC) AS rank
             FROM plays p JOIN tracks t ON t.id = p.track_id JOIN artists ar ON ar.id = t.artist_id
             WHERE p.played_at >= ? AND p.played_at < ?
             GROUP BY month, ar.id)
           SELECT month, id, name, plays FROM ranked WHERE rank = 1 ORDER BY month""",
        (start, end)).fetchall()
    by_month = {int(row[0]): {"id": row[1], "name": row[2], "plays": row[3]} for row in rows}
    return [by_month.get(m) for m in range(1, 13)]


def _aggregate(app, start: str, end: str, today: date) -> dict[str, Any]:
    with app.db() as conn:
        row = conn.execute(
            """SELECT COUNT(*), COALESCE(SUM(seconds), 0), COALESCE(SUM(completed), 0)
               FROM plays WHERE played_at >= ? AND played_at < ?""", (start, end)).fetchone()
        plays, seconds, completed = row[0] or 0, row[1] or 0, row[2] or 0
        counts = conn.execute(
            """SELECT COUNT(DISTINCT t.artist_id), COUNT(DISTINCT p.track_id),
                      COUNT(DISTINCT t.album_id)
               FROM plays p JOIN tracks t ON t.id = p.track_id
               WHERE p.played_at >= ? AND p.played_at < ?""", (start, end)).fetchone()
        days = [r[0] for r in conn.execute(
            "SELECT DISTINCT substr(played_at, 1, 10) FROM plays WHERE played_at >= ? AND played_at < ?",
            (start, end))]
        likes = conn.execute(
            "SELECT COUNT(*) FROM tracks WHERE liked = 1 AND liked_at >= ? AND liked_at < ?",
            (start, end)).fetchone()[0]
        tops = _tops(conn, start, end)
        shapes = _shapes(conn, start, end)
        discoveries = _discoveries(conn, start, end)
        obsessions = _obsessions(conn, start, end)
        monthly = _monthly_artists(conn, start, end)
    streak, longest = _streaks(days, today)
    return {
        "totals": {
            "minutes": round(seconds / 60, 1),
            "plays": plays,
            "artists": counts[0] or 0,
            "tracks": counts[1] or 0,
            "albums": counts[2] or 0,
            "days": len(days),
            "streak": streak,
            "longest_streak": longest,
            "completed_share": round(completed / plays, 3) if plays else 0.0,
            "likes": likes,
        },
        "top": tops,
        "shapes": {**shapes, "monthly_artists": monthly},
        "discoveries": discoveries,
        "obsessions": obsessions,
    }


MONTH_NAMES = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
               "octobre", "novembre", "décembre")


def month_label(month: str) -> str:
    """« 2026-12 » -> « décembre 2026 » (le mois est supposé déjà validé)."""
    year, number = str(month).split("-")
    return f"{MONTH_NAMES[int(number) - 1]} {int(year)}"


def _daily_minutes(conn, start: str, end: str) -> list[float]:
    """Minutes écoutées pour chaque jour de [start, end), dans l'ordre, y compris les jours vides."""
    first, stop = date.fromisoformat(start), date.fromisoformat(end)
    days = [0.0] * (stop - first).days
    for row in conn.execute(
            """SELECT substr(played_at, 1, 10) AS d, SUM(seconds) FROM plays
               WHERE played_at >= ? AND played_at < ? GROUP BY d""", (start, end)):
        try:
            days[(date.fromisoformat(row[0]) - first).days] = round((row[1] or 0) / 60, 1)
        except (TypeError, ValueError, IndexError):
            continue
    return days


def top_track_ids(app, year: int, limit: int = TOP_PLAYLIST) -> list[int]:
    """Les morceaux les plus écoutés d'une année, pour la playlist souvenir."""
    start, end = _bounds(int(year))
    return top_track_ids_between(app, start, end, limit)


def top_track_ids_between(app, start: str, end: str, limit: int = TOP_PLAYLIST) -> list[int]:
    """Les morceaux les plus écoutés entre deux dates (fin exclue)."""
    with app.db() as conn:
        rows = conn.execute(
            """SELECT p.track_id FROM plays p JOIN tracks t ON t.id = p.track_id
               WHERE p.played_at >= ? AND p.played_at < ?
               GROUP BY p.track_id ORDER BY COUNT(*) DESC, SUM(p.seconds) DESC, t.title
               LIMIT ?""", (start, end, int(limit))).fetchall()
    return [int(row[0]) for row in rows]


def summary(app, year: int, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    start, end = _bounds(int(year))
    payload = _aggregate(app, start, end, today)
    partial = int(year) == today.year
    return {
        "period": {"kind": "year", "year": int(year), "from": start, "to": end,
                   "partial": partial,
                   "days_covered": today.timetuple().tm_yday if partial else 365},
        **payload,
    }


def month_summary(app, month: str, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    start, end = _month_bounds(month)
    payload = _aggregate(app, start, end, today)
    # Un mois se lit jour par jour : la courbe des douze mois n'y aurait qu'une barre.
    with app.db() as conn:
        payload["shapes"]["days"] = _daily_minutes(conn, start, end)
    return {"period": {"kind": "month", "month": month, "from": start, "to": end,
                       "partial": start[:7] == today.strftime("%Y-%m"), "days_covered": None},
            **payload}

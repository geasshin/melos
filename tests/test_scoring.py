"""Scoring: version detection, album/radio-edit order, duration gaps, dedupe, choice thresholds."""
from __future__ import annotations

from melos import scoring


def candidate(**overrides) -> dict:
    data = {
        "video_id": "v1",
        "title": "One More Time",
        "artists": ["Daft Punk"],
        "artist": "Daft Punk",
        "album": "Discovery",
        "album_id": "a1",
        "duration": 320,
        "video_type": "ATV",
        "thumbnail": "https://lh3.googleusercontent.com/x=w544-h544",
        "is_explicit": False,
        "year": 2001,
    }
    data.update(overrides)
    return data


def test_normalize_and_fold():
    assert scoring.normalize("Beyoncé — Déjà Vu (feat. Jay-Z)") == "beyonce deja vu"
    assert scoring.normalize("One More Time (Radio Edit)") == "one more time"
    assert "(" in scoring.fold("Beyoncé (Live)")
    assert "(" not in scoring.normalize("Beyoncé (Live)")
    assert scoring.fold("Beyoncé") == "beyonce"


def test_live_in_query_is_not_a_version_flag():
    cand = candidate(title="Live and Let Die", artists=["Paul McCartney & Wings"],
                     artist="Paul McCartney & Wings", album="Live and Let Die", duration=190)
    query = "Paul McCartney Live and Let Die"
    assert scoring.bad_hits(cand["title"], query) == []
    scored = scoring.score_candidate(cand, query)
    assert scored["flags"] == []
    assert scored["score"] >= 55


def test_version_words_are_flagged_and_penalised():
    query = "Daft Punk One More Time"
    cases = {
        "One More Time (Live)": "live",
        "One More Time [Karaoke Version]": "karaoke",
        "One More Time (Sped Up)": "sped up",
        "One More Time (Nightcore)": "nightcore",
    }
    plain = scoring.score_candidate(candidate(), query)
    for title, flag in cases.items():
        scored = scoring.score_candidate(candidate(title=title), query)
        assert flag in scored["flags"]
        assert scored["score"] < plain["score"] - 20
        assert scored["score"] < scoring.CHOICE_THRESHOLD
        assert any("écartée" in reason for reason in scored["reasons"])


def test_album_version_beats_radio_edit():
    album = candidate(title="One More Time", album="Discovery", duration=321)
    edit = candidate(video_id="v2", title="One More Time (Radio Edit)", album="One More Time",
                     duration=321)
    ranked = scoring.rank([edit, album], "Daft Punk One More Time", "One More Time", "Daft Punk",
                          ref_duration=320.0, ref_album="Discovery")

    assert ranked[0]["album"] == "Discovery"
    assert ranked[0]["score"] > ranked[1]["score"]
    assert "version album" in ranked[0]["reasons"]
    assert "radio edit" in ranked[1]["flags"]


def test_radio_edit_kept_when_query_asks_for_it():
    scored = scoring.score_candidate(
        candidate(title="One More Time (Radio Edit)", duration=235),
        "Daft Punk One More Time Radio Edit", title="One More Time", artist="Daft Punk")
    assert "radio edit" not in scored["flags"]
    assert not any("radio" in reason for reason in scored["reasons"])


def test_duration_gaps():
    query = "Daft Punk One More Time"
    exact = scoring.score_candidate(candidate(duration=321), query, ref_duration=320)
    near = scoring.score_candidate(candidate(duration=324), query, ref_duration=320)
    close = scoring.score_candidate(candidate(duration=330), query, ref_duration=320)
    off = scoring.score_candidate(candidate(duration=340), query, ref_duration=320)

    assert "durée à 1 s de la référence" in exact["reasons"]
    assert exact["score"] - near["score"] == 6      # +12 vs +6
    assert near["score"] - close["score"] == 4      # +6 vs +2
    assert close["score"] - off["score"] == 8       # +2 vs -6 (the penalty is capped there)
    assert off["score"] < exact["score"]


def test_duration_penalty_is_dropped_when_the_sources_diverge():
    """Deezer says 247 s, YouTube Music 291 s for « Au DD »: 44 s apart, so no duration signal."""
    query = "PNL Au DD"
    clip = candidate(title="Au DD", artists=["PNL"], artist="PNL", album=None, album_id=None,
                     duration=291, video_type="OMV")
    disputed = scoring.score_candidate(clip, query, "Au DD", "PNL", 247.0)
    blind = scoring.score_candidate(clip, query, "Au DD", "PNL", None)
    assert disputed["score"] == blind["score"]
    assert any("référence écartée" in reason for reason in disputed["reasons"])

    # A 15 s gap stays doubtful but only costs the capped six points.
    doubtful = scoring.score_candidate(dict(clip, duration=262), query, "Au DD", "PNL", 247.0)
    assert blind["score"] - doubtful["score"] == 6


def test_doubtful_reference_does_not_bury_the_right_recording():
    clip = candidate(video_id="clip", title="Au DD", artists=["PNL"], artist="PNL",
                     album=None, album_id=None, duration=291, video_type="OMV")
    album_track = candidate(video_id="simba", title="Simba", artists=["PNL"], artist="PNL",
                            album="Deux frères", duration=243, video_type="ATV")
    ranked = scoring.rank([album_track, clip], "PNL Au DD", "Au DD", "PNL", 247.0)
    assert ranked[0]["video_id"] == "clip"
    assert any("référence écartée" in reason for reason in ranked[0]["reasons"])


def test_artist_signals():
    query = "Daft Punk One More Time"
    same = scoring.score_candidate(candidate(), query)
    other = scoring.score_candidate(candidate(video_id="v2", artists=["Some Band"], artist="Some Band"),
                                    query, artist="Daft Punk")
    assert "artiste présent" in same["reasons"]
    assert "artiste différent" in other["reasons"]
    assert same["score"] > other["score"]


def test_dedupe_keeps_one_recording():
    a = candidate(video_id="v1")
    b = candidate(video_id="v2")
    ranked = scoring.rank([a, b], "Daft Punk One More Time", "One More Time", "Daft Punk")
    assert len(ranked) == 1


def test_parasites_finish_far_behind():
    good = candidate(video_id="good", title="Monkeys Spinning Monkeys",
                     artists=["Kevin MacLeod"], artist="Kevin MacLeod",
                     album="Monkeys Spinning Monkeys", duration=120)
    parasites = [
        candidate(video_id="p1", title="Monkeys Spinning Monkeys (SPEED UP)",
                  artists=["TikTok Man"], artist="TikTok Man", album=None, duration=120),
        candidate(video_id="p2", title="Monkeys Spinning Monkeys (Sped Up)",
                  artists=["Speed Girl"], artist="Speed Girl", album=None, duration=118),
        candidate(video_id="p3", title="Monkeys Spinning Monkeys (TikTok Classics Version)",
                  artists=["TikTok Classics"], artist="TikTok Classics", album=None, duration=120),
    ]
    ranked = scoring.rank(parasites + [good], "Kevin MacLeod Monkeys Spinning Monkeys",
                          "Monkeys Spinning Monkeys", "Kevin MacLeod", ref_duration=120.0)
    assert ranked[0]["video_id"] == "good"
    for parasite in ranked[1:]:
        assert parasite["score"] <= ranked[0]["score"] - 20


def test_needs_choice_thresholds():
    assert scoring.needs_choice([]) is False
    assert scoring.needs_choice([{"score": 40, "title": "A", "video_id": "1"}]) is True
    near_title = [{"score": 80, "title": "Song", "video_id": "1"},
                  {"score": 74, "title": "Another Song", "video_id": "2"}]
    assert scoring.needs_choice(near_title) is True
    near_video = [{"score": 80, "title": "Song", "video_id": "1"},
                  {"score": 78, "title": "Song", "video_id": "2"}]
    assert scoring.needs_choice(near_video) is True
    clear = [{"score": 80, "title": "Song", "video_id": "1"},
             {"score": 70, "title": "Other", "video_id": "2"}]
    assert scoring.needs_choice(clear) is False
    same_video = [{"score": 80, "title": "Song", "video_id": "1"},
                  {"score": 79, "title": "Song", "video_id": "1"}]
    assert scoring.needs_choice(same_video) is False


# ---------------------------------------------------------------- cohérence du candidat retenu

def test_a_different_song_is_refused():
    cand = {"title": "Le monde ou rien", "artist": "PNL", "artists": ["PNL"], "duration": 256}
    assert scoring.looks_like(cand, "Autre monde", "PNL", 256) is False


def test_the_same_song_is_accepted():
    cand = {"title": "DA", "artist": "PNL", "artists": ["PNL"], "duration": 230}
    assert scoring.looks_like(cand, "DA", "PNL", 230) is True


def test_a_contradicting_duration_is_refused():
    cand = {"title": "Get Lucky", "artist": "Daft Punk", "duration": 249}
    assert scoring.looks_like(cand, "Get Lucky", "Daft Punk", 320) is False


def test_a_video_without_duration_stays_acceptable():
    cand = {"title": "La bandite", "artist": "JuL", "duration": None}
    assert scoring.looks_like(cand, "La bandite", "JuL", 178) is True


def test_another_artist_is_refused():
    cand = {"title": "DA", "artist": "Reprises en stock", "artists": [], "duration": 230}
    assert scoring.looks_like(cand, "DA", "PNL", 230) is False


def test_a_candidate_without_a_duration_does_not_beat_one_that_matches():
    """Mesuré sur « Menace » (PNL, 188 s) : un envoi d'utilisateur sans durée gagnait avec 61 points
    et livrait une version tronquée de 172 s. Sans durée, la version ne peut pas être vérifiée."""
    ranked = scoring.rank([
        candidate(title="Menace", artist="PNL", duration=None, video_type="UGC", video_id="nope"),
        candidate(title="Menace", artist="PNL", duration=188, video_type="ATV", video_id="right"),
    ], query="Menace PNL", title="Menace", artist="PNL", ref_duration=188)
    assert ranked[0]["video_id"] == "right"
    blind = [c for c in ranked if c["video_id"] == "nope"][0]
    assert any("durée inconnue" in r for r in blind["reasons"])


def test_a_sole_candidate_without_a_duration_asks_a_human():
    ranked = scoring.rank([candidate(title="Menace", artist="PNL", duration=None, video_type="UGC",
                                     video_id="nope")],
                          query="Menace PNL", title="Menace", artist="PNL", ref_duration=188)
    assert scoring.needs_choice(ranked)


def test_verified_requires_a_known_duration_close_to_the_reference():
    assert scoring.verified([candidate(title="Menace", artist="PNL", duration=188)], "Menace", "PNL", 188)
    assert not scoring.verified([candidate(title="Menace", artist="PNL", duration=None)], "Menace", "PNL", 188)
    assert not scoring.verified([candidate(title="Menace", artist="PNL", duration=171)], "Menace", "PNL", 188)
    assert not scoring.verified([candidate(title="MENACE - MATTRACH COVER", artist="PNL", duration=192,
                                           flags=["cover"])], "Menace", "PNL", 188)
    assert not scoring.verified([candidate(title="Autre temps", artist="PNL", duration=188)], "Menace", "PNL", 188)
    # Sans référence, on ne peut rien prouver : on ne refuse pas au hasard.
    assert scoring.verified([candidate(title="Menace", artist="PNL", duration=None)], "Menace", "PNL", None)

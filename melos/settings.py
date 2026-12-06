"""Settings: music folder, disk usage, yt-dlp version and updates, restart, addresses.
OWNER: lot « Spotify et réglages ».

Contract (see docs/contrat.md § Réglages):

    get_settings(app) -> Settings
    update_settings(app, data: dict) -> Settings
        music_dir: absolute path, created if missing, must be writable (else HttpError 422 code
        'music_dir_invalid'); app.set_music_dir(). Existing tracks are NOT moved.
        radar_days: int 7..365. spotify_client_id / spotify_client_secret: strings ('' clears).
    disk_usage(app) -> {"library_bytes", "managed_bytes", "track_count", "free_bytes", "total_bytes"}
    ytdlp_version() -> str | None                    # version of the yt_dlp module that is loaded
    installed_ytdlp_version(app) -> str | None       # version present in app.config.pylib_dir, if any
    start_ytdlp_update(app) -> dict                  # thread + JobBoard 'ytdlp'
        `python -m pip install --upgrade --target <pylib_dir> yt-dlp yt-dlp-ejs` with sys.executable.
        On success: "restart_required" True when the installed version differs from the loaded one.
    auto_update_ytdlp(app) -> None                   # weekly, from the scheduler; same, silent
    request_restart(app) -> None                     # app.restart_requested = True, then shuts the
                                                     # server down from a thread (server re-execs itself)
    addresses(app) -> [{"label", "url"}]             # http://127.0.0.1:PORT, Wi-Fi/LAN IPv4 (en0, en1…),
                                                     # Tailscale 100.64.0.0/10 address if any interface has one

    Settings = {"version", "music_dir", "data_dir", "radar_days", "disk": disk_usage(),
                "ytdlp": {"version", "installed", "restart_required", "job": JobBoard 'ytdlp'|None,
                          "last_update_at"},
                "tools": {"ffmpeg": path|None, "avconvert": path|None, "js_runtime": name|None},
                "spotify": {"configured": bool, "client_id": str|None},  # never return the secret
                "addresses": addresses(app)}
"""
from __future__ import annotations


def get_settings(app) -> dict:
    raise NotImplementedError


def update_settings(app, data: dict) -> dict:
    raise NotImplementedError


def auto_update_ytdlp(app) -> None:
    return None

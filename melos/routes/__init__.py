"""Importing this package registers every route on the global router (melos.http.router)."""
from . import (custom_mixes, downloads, follows, home, library, lyrics, media, mixes, player,  # noqa: F401
               playlists, search, service, settings, spotify, stats, updates)
from . import smart_playlists  # noqa: F401

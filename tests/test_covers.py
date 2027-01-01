"""La pochette d’un album : jamais une vignette de clip, toujours une image carrée.

Mesuré sur la bibliothèque réelle : « Deux frères » (PNL) affichait une vignette 400 × 225 tirée
d’une vidéo « Menace (Paroles) », enregistrée comme pochette au moment du téléchargement. Une
pochette d’album est carrée ; le serveur n’a pas d’imageur, il lit donc l’en-tête du fichier.
"""
import struct
import zlib

from melos import covers

WIDE = (400, 225)
SQUARE = (640, 640)


def _png(width: int, height: int) -> bytes:
    """Un PNG valide, sans dépendance : en-tête, IHDR, une bande de pixels, IEND."""
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * width for _ in range(height))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_image_size_reads_a_png_without_any_imaging_library():
    assert covers.image_size(_png(*WIDE)) == WIDE
    assert covers.image_size(_png(*SQUARE)) == SQUARE
    assert covers.image_size(b"") is None
    assert covers.image_size(b"pas une image du tout") is None


def test_a_wide_thumbnail_is_not_a_cover():
    assert covers.is_square_image(_png(*SQUARE)) is True
    assert covers.is_square_image(_png(1200, 1200)) is True
    assert covers.is_square_image(_png(*WIDE)) is False
    assert covers.is_square_image(b"") is False


def test_a_stored_cover_is_judged_by_its_file(tmp_path):
    (tmp_path / "large.png").write_bytes(_png(*WIDE))
    (tmp_path / "carree.png").write_bytes(_png(*SQUARE))

    assert covers.cover_is_square(tmp_path, "carree.png") is True
    assert covers.cover_is_square(tmp_path, "large.png") is False
    assert covers.cover_is_square(tmp_path, "absente.png") is False
    assert covers.cover_is_square(tmp_path, None) is False


def test_unwrap_proxy_url_decodes_relative_and_absolute_proxy_urls():
    direct = "https://cdn-images.dzcdn.net/images/cover/abc/1000x1000.jpg"
    proxied_rel = "/api/image?u=https%3A%2F%2Fcdn-images.dzcdn.net%2Fimages%2Fcover%2Fabc%2F1000x1000.jpg"
    proxied_abs = "https://melos-cloud.example.workers.dev" + proxied_rel

    assert covers.unwrap_proxy_url(proxied_rel) == direct
    assert covers.unwrap_proxy_url(proxied_abs) == direct
    assert covers.unwrap_proxy_url(direct) == direct
    assert covers.unwrap_proxy_url(None) is None
    assert covers.unwrap_proxy_url("") is None


def test_host_allowed_checks_unwrapped_host_against_allowlist():
    dz = "/api/image?u=https%3A%2F%2Fcdn-images.dzcdn.net%2Fimages%2Fcover%2Fabc%2F1000x1000.jpg"
    yt = "/api/image?u=https%3A%2F%2Flh3.googleusercontent.com%2Fx%3Dw120-h120-l90-rj"
    evil = "/api/image?u=https%3A%2F%2Fevil.example%2Fa.jpg"

    assert covers.host_allowed(dz) is True
    assert covers.host_allowed(yt) is True
    assert covers.host_allowed(evil) is False


def test_bigger_thumbnail_resizes_proxied_google_thumbnail():
    proxied = "/api/image?u=https%3A%2F%2Flh3.googleusercontent.com%2Fimg%3Dw120-h120-l90-rj"
    assert covers.bigger_thumbnail(proxied) == "https://lh3.googleusercontent.com/img=w544-h544-l90-rj"

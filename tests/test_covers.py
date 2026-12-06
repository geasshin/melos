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

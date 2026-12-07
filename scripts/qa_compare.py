#!/usr/bin/env python3
"""Compare une capture de géométrie Melos à sa référence, et nomme les écarts.

    # enregistrer (ou remplacer) la référence
    .venv/bin/python scripts/qa_compare.py --record docs/qa-reference.json <capture>

    # comparer une capture à la référence : sortie 0 si tout tient, 1 si un écart dépasse le seuil
    .venv/bin/python scripts/qa_compare.py docs/qa-reference.json <capture>

`<capture>` est le fichier écrit par :
    playwright-cli -s=qa-ref run-code --filename=scripts/qa_reference.js > <capture>
Le script sait retirer l’en-tête de playwright-cli (`### Result`), donc on peut lui donner la sortie
brute aussi bien qu’un JSON déjà extrait.

Un écart de géométrie se mesure en pixels : sous `TOLERANCE_PX` (2 px), il ne compte pas. Les
comptages et les listes de textes, eux, sont comparés exactement : un bouton retiré est un écart
même s’il ne déplace rien.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TOLERANCE_PX = 2.0
BOX_FIELDS = ("x", "y", "largeur", "hauteur")
SCROLL_FIELDS = (("w", "largeur de fenêtre"), ("h", "hauteur de fenêtre"),
                 ("sw", "scrollWidth"), ("sh", "scrollHeight"))
TEXT_FIELDS = (("titles", "titres"), ("actions", "boutons"), ("labels", "libellés"))


class CaptureError(Exception):
    """La capture n’a pas la forme attendue."""


# ------------------------------------------------------------------ lecture

def read_capture(path: Path) -> dict:
    """Lit un JSON de référence, ou la sortie brute de `playwright-cli run-code`."""
    text = path.read_text(encoding="utf-8")
    body = text.lstrip()
    if body.startswith("{"):
        return json.loads(body)
    marker = "### Result"
    if marker not in text:
        raise CaptureError(f"{path} : ni JSON ni sortie de playwright-cli (pas de « {marker} »).")
    payload = text.split(marker, 1)[1]
    for stop in ("### Ran Playwright code", "### Snapshot"):
        payload = payload.split(stop, 1)[0]
    payload = payload.strip()
    if not payload:
        raise CaptureError(f"{path} : la section « {marker} » est vide.")
    value = json.loads(payload)  # la valeur retournée est une chaîne JSON, doublement encodée
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise CaptureError(f"{path} : la capture n’est pas un objet JSON.")
    return value


def check_capture(doc: dict, path: Path) -> None:
    if doc.get("meta", {}).get("tool") != "melos-qa-reference":
        raise CaptureError(f"{path} : ce n’est pas une capture qa_reference.js "
                           f"(tool={doc.get('meta', {}).get('tool')!r}).")
    if doc.get("meta", {}).get("schema") != 1:
        raise CaptureError(f"{path} : schéma {doc.get('meta', {}).get('schema')!r}, attendu 1.")
    if not isinstance(doc.get("pages"), list) or not doc["pages"]:
        raise CaptureError(f"{path} : aucune mesure (`pages` vide).")


def index_pages(doc: dict) -> dict[tuple[str, str], dict]:
    pages = {}
    for page in doc["pages"]:
        pages[(page["route"], page["size"])] = page
    return pages


# ------------------------------------------------------------------ comparaison

def fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.1f}"
    return str(v)


def drift(value_ref, value_new, tolerance: float) -> bool:
    if isinstance(value_ref, (int, float)) and isinstance(value_new, (int, float)):
        return abs(float(value_new) - float(value_ref)) > tolerance
    return value_ref != value_new


def delta(value_ref, value_new) -> str:
    if isinstance(value_ref, (int, float)) and isinstance(value_new, (int, float)):
        d = float(value_new) - float(value_ref)
        return f"  ({d:+.1f} px)" if d else ""
    return ""


def compare_page(page_ref: dict, page_new: dict, tolerance: float) -> list[str]:
    """Les écarts d’une route et d’une taille, déjà mis en forme."""
    lines: list[str] = []

    def add(kind: str, value_ref, value_new, px: bool = False) -> None:
        lines.append(format_line(page_ref, kind, value_ref, value_new, px))

    for key, label in SCROLL_FIELDS:
        a, b = page_ref.get("scroll", {}).get(key), page_new.get("scroll", {}).get(key)
        if drift(a, b, tolerance):
            add(label, a, b, px=True)

    boxes_ref, boxes_new = page_ref.get("boxes", {}), page_new.get("boxes", {})
    for sel in list(boxes_ref) + [s for s in boxes_new if s not in boxes_ref]:
        a, b = boxes_ref.get(sel), boxes_new.get(sel)
        if a is None and b is None:
            continue
        if a is None:
            add(f"boîte {sel}", "absent", "présent")
            continue
        if b is None:
            add(f"boîte {sel}", [fmt(v) for v in a], "disparu")
            continue
        for i, field in enumerate(BOX_FIELDS):
            if drift(a[i], b[i], tolerance):
                add(f"boîte {sel} {field}", a[i], b[i], px=True)

    counts_ref, counts_new = page_ref.get("counts", {}), page_new.get("counts", {})
    for sel in list(counts_ref) + [s for s in counts_new if s not in counts_ref]:
        a, b = counts_ref.get(sel), counts_new.get(sel)
        if a != b:
            add(f"nombre {sel}", a, b)

    rows_ref, rows_new = page_ref.get("rows", {}), page_new.get("rows", {})
    for key, label in (("total", "lignes au total"), ("visible", "lignes dans le premier écran"),
                       ("height", "hauteur d’une ligne")):
        a, b = rows_ref.get(key), rows_new.get(key)
        if drift(a, b, tolerance):
            add(label, a, b, px=(key == "height"))

    for key, label in TEXT_FIELDS:
        a, b = page_ref.get(key) or [], page_new.get(key) or []
        for item in a:
            if item not in b:
                add(label, f"« {item} »", "disparu")
        for item in b:
            if item not in a:
                add(label, "—", f"« {item} » apparu")

    return lines


def format_line(page: dict, kind: str, value_ref, value_new, px: bool = False, width: int = 26) -> str:
    if isinstance(value_ref, list):
        value_ref = "[" + ", ".join(fmt(v) for v in value_ref) + "]"
    if isinstance(value_new, list):
        value_new = "[" + ", ".join(fmt(v) for v in value_new) + "]"
    left = f"{page['route']:<22} {page['size']:<9} {kind:<{width}}"
    return f"{left} {fmt(value_ref)} → {fmt(value_new)}{delta(value_ref, value_new) if px else ''}"


# ------------------------------------------------------------------ rendu

def report(doc_ref: dict, doc_new: dict, tolerance: float) -> tuple[list[str], int, set]:
    pages_ref = index_pages(doc_ref)
    pages_new = index_pages(doc_new)
    out: list[str] = []
    count = 0
    touched: set[tuple[str, str]] = set()

    for key in pages_ref:
        if key not in pages_new:
            route, size = key
            out.append(f"{route:<22} {size:<9} mesure absente de la capture")
            count += 1
            touched.add(key)
    for key in pages_new:
        if key not in pages_ref:
            route, size = key
            out.append(f"{route:<22} {size:<9} mesure absente de la référence")
            count += 1
            touched.add(key)

    for key, page_ref in pages_ref.items():
        page_new = pages_new.get(key)
        if page_new is None:
            continue
        lines = compare_page(page_ref, page_new, tolerance)
        if lines:
            out.extend(lines)
            count += len(lines)
            touched.add(key)

    # Les erreurs JavaScript ne sont pas de la géométrie, mais elles cassent la même promesse.
    errors_ref = {e["size"]: e.get("errors") or [] for e in doc_ref.get("jsErrors", [])}
    errors_new = {e["size"]: e.get("errors") or [] for e in doc_new.get("jsErrors", [])}
    for size, errors in errors_new.items():
        known = errors_ref.get(size, [])
        for error in errors:
            if error not in known:
                out.append(f"{size:<32} erreur JavaScript      « {error[:110]} »")
                count += 1

    return out, count, touched


def write_reference(doc: dict, path: Path, force: bool) -> int:
    if path.exists() and not force:
        print(f"{path} existe déjà. Une référence ne s’écrase pas en silence : relis le diff avec\n"
              f"  .venv/bin/python scripts/qa_compare.py {path} <capture>\n"
              f"puis, si les écarts sont voulus, ajoute --force et dis-le dans le commit.", file=sys.stderr)
        return 2
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    pages = doc["pages"]
    routes = len({p["route"] for p in pages})
    sizes = len({p["size"] for p in pages})
    print(f"Référence écrite : {path} ({len(pages)} mesures, {routes} routes × {sizes} tailles)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare une capture de géométrie Melos à sa référence.")
    parser.add_argument("reference", type=Path, help="référence JSON, ou fichier à écrire avec --record")
    parser.add_argument("capture", type=Path, help="sortie de qa_reference.js (brute ou JSON)")
    parser.add_argument("--record", action="store_true", help="écrit la référence à partir de la capture")
    parser.add_argument("--force", action="store_true", help="avec --record : remplace une référence existante")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE_PX,
                        help=f"écart de géométrie toléré en pixels (défaut {TOLERANCE_PX})")
    args = parser.parse_args(argv)

    try:
        doc_new = read_capture(args.capture)
        check_capture(doc_new, args.capture)
        if args.record:
            return write_reference(doc_new, args.reference, args.force)
        doc_ref = read_capture(args.reference)
        check_capture(doc_ref, args.reference)
    except CaptureError as err:
        print(f"qa_compare : {err}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as err:
        print(f"qa_compare : JSON illisible dans {err.doc[:40]!r} : {err}", file=sys.stderr)
        return 2

    lines, count, touched = report(doc_ref, doc_new, args.tolerance)
    pages = len(index_pages(doc_ref))
    meta_ref = doc_ref.get("meta", {})
    meta_new = doc_new.get("meta", {})
    if meta_ref.get("base") != meta_new.get("base"):
        print(f"note : la capture vient de {meta_new.get('base')}, "
              f"la référence de {meta_ref.get('base')} (la géométrie ne dépend pas du port).")

    if not count:
        print(f"Aucun écart : {pages} mesures identiques (tolérance {args.tolerance:g} px).")
        return 0

    for line in lines:
        print(line)
    pairs = len(touched)
    where = (f"{pairs} mesure{'s' if pairs > 1 else ''} touchée{'s' if pairs > 1 else ''}"
             if pairs else "hors géométrie")
    print(f"\n{count} écart{'s' if count > 1 else ''} sur {pages} mesures ({where}).")
    return 1


if __name__ == "__main__":
    sys.exit(main())

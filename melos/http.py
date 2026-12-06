"""Tiny HTTP layer on top of the standard library: router, request, responses, Range.

Route handlers are plain functions `handler(req: Request) -> Response | dict | list | None`.
A dict or list becomes a JSON 200. Raise `HttpError` for a JSON error.

    from ..http import route, HttpError

    @route("GET", "/api/tracks/<int:track_id>")
    def get_track(req):
        ...
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

CHUNK = 64 * 1024


class HttpError(Exception):
    def __init__(self, status: int, message: str, code: str | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code or {400: "bad_request", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
                             409: "conflict", 416: "range_not_satisfiable", 422: "invalid",
                             502: "upstream_error", 503: "unavailable"}.get(status, "error")
        self.extra = extra or {}

    def payload(self) -> dict:
        body = {"code": self.code, "message": self.message}
        body.update(self.extra)
        return {"error": body}


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: Any  # email.message.Message-like (case-insensitive .get)
    body: bytes
    app: Any = None
    params: dict[str, Any] = field(default_factory=dict)

    def q(self, name: str, default: Any = None, cast: Callable[[str], Any] | None = None) -> Any:
        values = self.query.get(name)
        if not values:
            return default
        value = values[-1]
        if cast is None:
            return value
        try:
            return cast(value)
        except (TypeError, ValueError):
            raise HttpError(400, f"Paramètre invalide : {name}")

    def json(self) -> dict:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise HttpError(400, "Corps JSON invalide.")
        if not isinstance(data, dict):
            raise HttpError(400, "Le corps JSON doit être un objet.")
        return data

    def text(self) -> str:
        try:
            return self.body.decode("utf-8-sig")
        except UnicodeDecodeError:
            return self.body.decode("latin-1")


@dataclass
class Response:
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    # Streaming a file slice instead of a body: (path, start, length)
    file: tuple[str, int, int] | None = None


def json_response(data: Any, status: int = 200, headers: dict[str, str] | None = None) -> Response:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    h = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
    if headers:
        h.update(headers)
    return Response(status=status, headers=h, body=body)


def error_response(err: HttpError) -> Response:
    return json_response(err.payload(), status=err.status)


def text_response(text: str, status: int = 200, content_type: str = "text/plain; charset=utf-8") -> Response:
    return Response(status=status, headers={"Content-Type": content_type}, body=text.encode("utf-8"))


EXTRA_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".aif": "audio/aiff",
    ".aiff": "audio/aiff",
    ".txt": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
}


def guess_type(path: str | Path) -> str:
    ext = os.path.splitext(str(path))[1].lower()
    return EXTRA_TYPES.get(ext) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"


_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def parse_range(header: str | None, size: int) -> tuple[int, int] | None | str:
    """Return (start, end_inclusive), None when absent, or 'invalid' for a 416.

    Only the first range of a multi-range request is honoured (Safari asks for one).
    """
    if not header:
        return None
    first = header.split(",")[0].strip()
    m = _RANGE_RE.match(first)
    if not m:
        return "invalid"
    start_s, end_s = m.groups()
    if start_s == "" and end_s == "":
        return "invalid"
    if start_s == "":
        suffix = int(end_s)
        if suffix == 0:
            return "invalid"
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s else size - 1
        end = min(end, size - 1)
    if size == 0 or start >= size or start > end:
        return "invalid"
    return (start, end)


def file_response(req: Request, path: str | Path, content_type: str | None = None,
                  cache_control: str = "no-cache") -> Response:
    """Serve a file with ETag, HEAD and single-range support (206 / 416)."""
    path = str(path)
    try:
        st = os.stat(path)
    except OSError:
        raise HttpError(404, "Fichier introuvable.", "file_missing")
    size = st.st_size
    etag = f'W/"{size:x}-{int(st.st_mtime):x}"'
    headers = {
        "Content-Type": content_type or guess_type(path),
        "Accept-Ranges": "bytes",
        "ETag": etag,
        "Cache-Control": cache_control,
    }
    rng = parse_range(req.headers.get("Range"), size)
    if rng == "invalid":
        headers["Content-Range"] = f"bytes */{size}"
        headers["Content-Length"] = "0"
        return Response(status=416, headers=headers)
    if rng is None:
        inm = req.headers.get("If-None-Match")
        if inm and etag in [t.strip() for t in inm.split(",")]:
            return Response(status=304, headers={"ETag": etag, "Cache-Control": cache_control})
        headers["Content-Length"] = str(size)
        return Response(status=200, headers=headers, file=(path, 0, size))
    assert isinstance(rng, tuple)
    start, end = rng
    length = end - start + 1
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(length)
    return Response(status=206, headers=headers, file=(path, start, length))


# ---------------------------------------------------------------- routing

_CONVERTERS = {
    "int": (r"\d+", int),
    "str": (r"[^/]+", str),
    "path": (r".+", str),
}
_PARAM_RE = re.compile(r"<(?:(int|str|path):)?([a-zA-Z_][a-zA-Z0-9_]*)>")


@dataclass
class _Route:
    methods: tuple[str, ...]
    pattern: str
    regex: re.Pattern
    casts: dict[str, Callable[[str], Any]]
    handler: Callable[[Request], Any]


class Router:
    def __init__(self) -> None:
        self.routes: list[_Route] = []

    def add(self, methods: str | tuple[str, ...], pattern: str, handler: Callable[[Request], Any]) -> None:
        if isinstance(methods, str):
            methods = (methods,)
        methods = tuple(m.upper() for m in methods)
        casts: dict[str, Callable[[str], Any]] = {}
        regex_parts = []
        pos = 0
        for m in _PARAM_RE.finditer(pattern):
            regex_parts.append(re.escape(pattern[pos:m.start()]))
            kind = m.group(1) or "str"
            name = m.group(2)
            rx, cast = _CONVERTERS[kind]
            regex_parts.append(f"(?P<{name}>{rx})")
            casts[name] = cast
            pos = m.end()
        regex_parts.append(re.escape(pattern[pos:]))
        regex = re.compile("^" + "".join(regex_parts) + "$")
        for existing in self.routes:
            if existing.pattern == pattern and set(existing.methods) & set(methods):
                raise ValueError(f"Route already registered: {methods} {pattern}")
        self.routes.append(_Route(methods, pattern, regex, casts, handler))

    def route(self, methods: str | tuple[str, ...], pattern: str):
        def decorator(fn):
            self.add(methods, pattern, fn)
            return fn
        return decorator

    def resolve(self, method: str, path: str) -> tuple[Callable[[Request], Any], dict[str, Any]]:
        allowed: set[str] = set()
        for r in self.routes:
            m = r.regex.match(path)
            if not m:
                continue
            methods = set(r.methods)
            if "GET" in methods:
                methods.add("HEAD")
            if method in methods:
                params = {k: r.casts[k](v) for k, v in m.groupdict().items()}
                return r.handler, params
            allowed |= methods
        if allowed:
            raise HttpError(405, "Méthode non autorisée.", extra={"allowed": sorted(allowed)})
        raise HttpError(404, "Route inconnue.")


router = Router()


def route(methods: str | tuple[str, ...], pattern: str):
    """Register a handler on the global router."""
    return router.route(methods, pattern)


def parse_query(qs: str) -> dict[str, list[str]]:
    return parse_qs(qs, keep_blank_values=True)


def as_response(result: Any) -> Response:
    if isinstance(result, Response):
        return result
    if result is None:
        return Response(status=204)
    return json_response(result)

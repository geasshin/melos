from ..http import Request, Response, route
from .. import verify


@route("GET", "/api/library/verify")
def library_verify(req: Request) -> Response:
    """Compare la bibliothèque aux vidéos d'origine. Coûte un appel réseau par morceau."""
    limit = req.q("limit", 100, int)
    return Response.json(verify.review(req.app, limit=min(max(int(limit), 1), 500)))

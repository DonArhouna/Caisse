"""Ordre des routes : aucune route fixe n'est masquée par une route paramétrée.

Starlette évalue les routes dans l'ordre de déclaration. Une route
`/purchase-orders/{order_id}` déclarée avant `/purchase-orders/{order_id}.pdf`
capture `2.pdf` comme identifiant (422). Ce test compare chaque route
paramétrée à toutes celles déclarées après elle et échoue si le motif de la
première accepte une des routes suivantes plus spécifiques.
"""

from __future__ import annotations

import re

from app.main import app

_PARAM = re.compile(r"\{[^}]+\}")


def _matcher(path: str) -> re.Pattern[str]:
    """Motif équivalent à celui que Starlette compile pour `path`."""
    parts = re.split(r"(\{[^}]+\})", path)
    body = "".join("[^/]+" if part.startswith("{") else re.escape(part) for part in parts)
    return re.compile(f"^{body}$")


def _example(path: str) -> str:
    """Chemin concret d'une route, un paramètre devenant `1`."""
    return _PARAM.sub("1", path)


def test_no_fixed_route_is_masked_by_an_earlier_parameterized_route() -> None:
    routes = [
        (route.path, set(route.methods) - {"HEAD"})
        for route in app.routes
        if getattr(route, "methods", None) and getattr(route, "path", "").startswith("/api/v1")
    ]
    masked: list[str] = []
    for index, (path, methods) in enumerate(routes):
        if "{" not in path:
            continue
        matcher = _matcher(path)
        for later_path, later_methods in routes[index + 1 :]:
            if later_path == path or not methods & later_methods:
                continue
            if matcher.match(_example(later_path)):
                shared = ",".join(sorted(methods & later_methods))
                masked.append(f"{shared} {later_path} masquée par {path}")
    assert masked == [], "Routes fixes masquées par une route paramétrée déclarée avant :\n" + "\n".join(masked)

"""Smoke test HTTP contre une API lancée avec le rôle applicatif `casse_app`.

But : détecter un GRANT manquant sur le schéma initial unique. Parcourt un flux
réel (login, liste articles, ajustement de stock, réception de BC) ; toute
permission SQL absente remonte en HTTP 500.

Usage :
    SMOKE_API_URL=http://127.0.0.1:8090 python scripts/smoke_app_role.py
    SMOKE_EMAIL=admin@e2e.local SMOKE_PASSWORD='E2eAdmin!2026' ...
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

API = os.environ.get("SMOKE_API_URL", "http://127.0.0.1:8090").rstrip("/")
EMAIL = os.environ.get("SMOKE_EMAIL", "admin@e2e.local")
PASSWORD = os.environ.get("SMOKE_PASSWORD", "E2eAdmin!2026")


def call(
    method: str,
    path: str,
    token: str | None = None,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read().decode()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def expect(step: str, status: int, body: Any, expected: int) -> Any:
    if status != expected:
        print(f"❌ {step} : HTTP {status} (attendu {expected})")
        print(body)
        raise SystemExit(1)
    print(f"✅ {step}")
    return body


def main() -> int:
    status, body = call("POST", "/api/v1/auth/login", payload={"email": EMAIL, "password": PASSWORD})
    token = expect("login", status, body, 200)["access_token"]

    # Site actif obligatoire pour les achats : le login ne le fixe pas toujours.
    status, body = call("GET", "/api/v1/auth/contexts", token=token)
    contexts = expect("contextes disponibles", status, body, 200)
    context = next((c for c in contexts if c["sites"]), None)
    if context is None:
        print("❌ aucun site actif : base non seedée")
        return 1
    status, body = call(
        "POST",
        "/api/v1/auth/context",
        token=token,
        payload={"company_id": context["company_id"], "site_id": context["sites"][0]["id"]},
    )
    token = expect("contexte société/site", status, body, 200)["access_token"]

    status, body = call("GET", "/api/v1/products?page=1&page_size=5", token=token)
    products = expect("liste articles", status, body, 200)["items"]
    if not products:
        print("❌ liste articles vide : base non seedée")
        return 1

    status, body = call("GET", "/api/v1/stock/levels?page=1&page_size=5", token=token)
    levels = expect("niveaux de stock", status, body, 200)["items"]
    if not levels:
        print("❌ aucun niveau de stock : base non seedée")
        return 1
    product_id = levels[0]["product_id"]
    warehouse_id = levels[0]["warehouse_id"]

    status, body = call(
        "POST",
        "/api/v1/stock/adjustments",
        token=token,
        payload={"product_id": product_id, "warehouse_id": warehouse_id, "quantity": 1, "notes": "smoke"},
    )
    expect("ajustement de stock", status, body, 201)

    status, body = call(
        "POST",
        "/api/v1/suppliers",
        token=token,
        payload={"code": f"SMOKE-{int(time.time())}", "name": "Fournisseur smoke"},
    )
    supplier_id = expect("création fournisseur", status, body, 201)["id"]

    status, body = call(
        "POST",
        "/api/v1/purchase-orders",
        token=token,
        payload={
            "supplier_id": supplier_id,
            "warehouse_id": warehouse_id,
            "lines": [{"product_id": product_id, "quantity": 2, "unit_price": 100}],
        },
    )
    order = expect("création bon de commande", status, body, 201)

    status, body = call(
        "POST",
        f"/api/v1/purchase-orders/{order['id']}/transition",
        token=token,
        payload={"status": "sent"},
    )
    expect("envoi bon de commande", status, body, 200)

    status, body = call(
        "POST",
        f"/api/v1/purchase-orders/{order['id']}/receipts",
        token=token,
        payload={"lines": [{"purchase_order_line_id": order["lines"][0]["id"], "quantity_received": 2}]},
    )
    receipt = expect("création réception", status, body, 201)

    status, body = call("POST", f"/api/v1/receipts/{receipt['id']}/validate", token=token)
    expect("validation réception", status, body, 200)

    print("OK : flux complet accepté avec la connexion casse_app")
    return 0


if __name__ == "__main__":
    sys.exit(main())

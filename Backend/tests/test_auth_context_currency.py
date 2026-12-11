"""Contexte d'authentification : devise et décimales de la société exposées.

Le frontend formate les montants avec ces valeurs : il n'a pas besoin d'un
endpoint d'organisation, donc aucun droit `companies:view` n'est requis.
"""

from __future__ import annotations

import pytest

from tests.factories import ensure_currency, headers, login_token, make_company, make_site, make_user


@pytest.mark.asyncio
async def test_me_contexts_expose_company_currency(api_client, db_session):
    currency = await ensure_currency(db_session, "XOF", 0)
    company = await make_company(db_session, "CUR-CTX", currency="XOF", decimals=0)
    site = await make_site(db_session, company)
    user = await make_user(db_session, "currency@test.local", company=company, site=site, is_superuser=True)
    token = await login_token(api_client, user.email)

    response = await api_client.get("/api/v1/auth/me", headers=headers(token))

    assert response.status_code == 200, response.text
    context = next(item for item in response.json()["contexts"] if item["company_id"] == company.id)
    assert context["currency_code"] == "XOF"
    assert context["currency_symbol"] == currency.symbol
    assert context["currency_decimals"] == 0

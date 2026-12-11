"""« Mot de passe oublié » : réponse strictement identique et jeton jamais renvoyé."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.auth import PasswordResetToken
from tests.factories import make_user


@pytest.mark.asyncio
async def test_forgot_password_response_is_identical_for_known_and_unknown_email(api_client, db_session):
    await make_user(db_session, "known@exemple.com")

    known = await api_client.post("/api/v1/auth/forgot-password", json={"email": "known@exemple.com"})
    unknown = await api_client.post("/api/v1/auth/forgot-password", json={"email": "nobody@exemple.com"})

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert "token" not in known.json()
    assert set(known.json()) == {"message"}


@pytest.mark.asyncio
async def test_reset_token_is_created_but_not_returned(api_client, db_session):
    await make_user(db_session, "token@exemple.com")
    response = await api_client.post("/api/v1/auth/forgot-password", json={"email": "token@exemple.com"})
    assert response.status_code == 200

    rows = (await db_session.execute(select(PasswordResetToken))).scalars().all()
    # La table peut contenir des jetons d'autres tests non commités : on filtre sur notre utilisateur.
    from app.models.users import User

    user = (await db_session.execute(select(User).where(User.email == "token@exemple.com"))).scalar_one()
    assert any(row.user_id == user.id for row in rows)

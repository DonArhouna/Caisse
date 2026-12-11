"""Codes-barres EAN-13 : chiffre de contrôle, validation, séquence atomique et concurrence."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.organization import Company
from app.services.barcodes import (
    BarcodeError,
    build_body,
    build_ean13,
    ean13_check_digit,
    is_valid_ean13,
    next_ean13,
    validate_barcode,
    with_check_digit,
)
from tests.factories import ensure_currency


def test_check_digit_known_values() -> None:
    # Exemples canoniques EAN-13.
    assert ean13_check_digit("400638133393") == 1
    assert with_check_digit("400638133393") == "4006381333931"
    assert ean13_check_digit("200000000001") == 5
    assert is_valid_ean13("4006381333931") is True


def test_invalid_ean13_detected() -> None:
    assert is_valid_ean13("4006381333932") is False
    assert is_valid_ean13("40063813339") is False
    assert is_valid_ean13("400638133393X") is False
    with pytest.raises(BarcodeError):
        ean13_check_digit("123")


def test_build_body_pads_sequence_after_prefix() -> None:
    assert build_body("20", 1) == "200000000001"
    assert build_body("1234567", 1) == "123456700001"
    assert build_ean13("20", 1) == "2000000000015"
    with pytest.raises(BarcodeError):
        build_body("12345678", 1)  # préfixe trop long
    with pytest.raises(BarcodeError):
        build_body("20", 0)


def test_validate_barcode_accepts_expected_formats() -> None:
    assert validate_barcode(" 4006381333931 ") == "4006381333931"
    assert validate_barcode("SKU-001") == "SKU-001"
    assert validate_barcode("12345670") == "12345670"
    with pytest.raises(BarcodeError):
        validate_barcode("")
    with pytest.raises(BarcodeError):
        validate_barcode("4006381333932")  # chiffre de contrôle faux
    with pytest.raises(BarcodeError):
        validate_barcode("code avec espaces")


@pytest.mark.asyncio
async def test_next_ean13_is_sequential(db_session):
    company = await make_company(db_session, "BAR-SEQ")
    first = await next_ean13(db_session, company.id)
    second = await next_ean13(db_session, company.id)
    assert is_valid_ean13(first) and is_valid_ean13(second)
    assert first != second
    assert int(second[-2]) == int(first[-2]) + 1


@pytest.mark.asyncio
async def test_next_ean13_concurrent_generates_unique_codes(migrated_test_database):
    """20 créations parallèles, **une connexion distincte par création** : zéro doublon.

    On n'utilise pas la session de test partagée (une seule transaction) : chaque
    tâche ouvre sa propre session sur son propre moteur, comme 20 requêtes HTTP
    simultanées. Si la séquence n'était pas atomique, deux tâches liraient le
    même `barcode_sequence` et produiraient le même code.
    """
    engine = create_async_engine(migrated_test_database, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    parallel = 20
    try:
        async with factory() as setup:
            await ensure_currency(setup)
            company = Company(code="BAR-CONC", name="Concurrence", currency_code="XOF", barcode_prefix="99")
            setup.add(company)
            await setup.commit()
            company_id = company.id

        async def grab() -> tuple[str, int]:
            # Session et connexion dédiées : aucune transaction partagée.
            async with factory() as session:
                code = await next_ean13(session, company_id)
                await session.commit()
                return code, session.info.get("connection_id", id(session))

        results = await asyncio.gather(*(grab() for _ in range(parallel)))
        codes = [code for code, _ in results]
        assert len(codes) == parallel
        assert len(set(codes)) == parallel, f"Doublons détectés : {codes}"
        assert all(is_valid_ean13(code) for code in codes)

        # La séquence a bien été incrémentée exactement 20 fois (aucun trou).
        async with factory() as check:
            prefix, sequence = (
                await check.execute(
                    Company.__table__.select()
                    .with_only_columns(Company.__table__.c.barcode_prefix, Company.__table__.c.barcode_sequence)
                    .where(Company.__table__.c.id == company_id)
                )
            ).one()
            assert int(sequence) == parallel
            assert prefix == "99"
            assert {build_ean13(prefix, index) for index in range(1, parallel + 1)} == set(codes)

        async with factory() as cleanup:
            await cleanup.execute(delete(Company).where(Company.id == company_id))
            await cleanup.commit()
    finally:
        await engine.dispose()


async def make_company(session, code: str):
    await ensure_currency(session)
    company = Company(code=code, name=code, currency_code="XOF", barcode_prefix="77")
    session.add(company)
    await session.flush()
    return company

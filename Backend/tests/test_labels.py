"""Étiquettes : rendu PDF, planches, quantités."""

from __future__ import annotations

import pytest

from app.services.labels import (
    SHEET_FORMATS,
    LabelData,
    LabelError,
    get_sheet_format,
    render_labels_pdf,
)


def sample_labels(count: int = 3) -> list[LabelData]:
    return [
        LabelData(name=f"Article {index}", price_text="1 500 FCFA", barcode="2000000000017") for index in range(count)
    ]


def test_default_sheet_format_is_known() -> None:
    assert get_sheet_format(None).code in SHEET_FORMATS
    with pytest.raises(LabelError):
        get_sheet_format("planche-inconnue")


def test_renders_valid_pdf() -> None:
    pdf = render_labels_pdf(sample_labels(3), sheet="a4_3x8")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_many_labels_paginate() -> None:
    per_page = SHEET_FORMATS["a4_2x5"].columns * SHEET_FORMATS["a4_2x5"].rows
    pdf = render_labels_pdf(sample_labels(per_page * 2 + 1), sheet="a4_2x5")
    assert pdf.startswith(b"%PDF")


def test_empty_labels_are_rejected() -> None:
    with pytest.raises(LabelError):
        render_labels_pdf([], sheet="a4_3x8")

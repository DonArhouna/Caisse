"""Packs de configuration activables (devise + fiscalité), jamais codés en dur dans la logique."""

CONFIG_PACKS: dict[str, dict] = {
    "xof_tva18": {
        "label": "Zone UEMOA — XOF, TVA 18 %",
        "currency": {
            "code": "XOF",
            "name": "Franc CFA (UEMOA)",
            "symbol": "FCFA",
            "decimals": 0,
            "thousands_sep": " ",
            "decimal_sep": ",",
        },
        "country": {
            "code": "CIV",
            "name": "Côte d'Ivoire",
            "currency_code": "XOF",
        },
        "taxes": [
            {"code": "TVA18", "name": "TVA 18 %", "rate": 0.18, "type": "vat", "is_recoverable": True},
            {"code": "EXO", "name": "Exonéré", "rate": 0.0, "type": "vat", "is_recoverable": False},
        ],
        "regime": {
            "code": "NORMAL",
            "name": "Régime normal",
            "description": "Assujetti TVA au taux normal",
            "default_tax_codes": ["TVA18"],
        },
    },
    "eur": {
        "label": "Zone euro — EUR, TVA 20 %",
        "currency": {
            "code": "EUR",
            "name": "Euro",
            "symbol": "€",
            "decimals": 2,
            "thousands_sep": " ",
            "decimal_sep": ",",
        },
        "country": {"code": "FRA", "name": "France", "currency_code": "EUR"},
        "taxes": [
            {"code": "TVA20", "name": "TVA 20 %", "rate": 0.20, "type": "vat", "is_recoverable": True},
            {"code": "TVA55", "name": "TVA 5,5 %", "rate": 0.055, "type": "vat", "is_recoverable": True},
        ],
        "regime": {
            "code": "NORMAL",
            "name": "Régime normal",
            "description": "Assujetti TVA au taux normal",
            "default_tax_codes": ["TVA20"],
        },
    },
    "cad": {
        "label": "Canada — CAD, TPS 5 % + TVQ 9,975 %",
        "currency": {
            "code": "CAD",
            "name": "Dollar canadien",
            "symbol": "$",
            "decimals": 2,
            "thousands_sep": ",",
            "decimal_sep": ".",
        },
        "country": {"code": "CAN", "name": "Canada", "currency_code": "CAD"},
        "taxes": [
            {"code": "TPS", "name": "TPS 5 %", "rate": 0.05, "type": "sales_tax", "is_recoverable": True},
            {"code": "TVQ", "name": "TVQ 9,975 %", "rate": 0.09975, "type": "sales_tax", "is_recoverable": True},
        ],
        "regime": {
            "code": "QC",
            "name": "Québec — TPS/TVQ",
            "description": "Taxes de vente combinées",
            "default_tax_codes": ["TPS", "TVQ"],
        },
    },
}

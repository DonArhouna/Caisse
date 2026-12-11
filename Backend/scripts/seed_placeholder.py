"""
Placeholder de seed.

À compléter avec les packs configurables (XOF/FCFA + TVA 18°, EUR + TVA FR, CAD + TPS/TVQ).
Ce fichier est à instrumenter pour créer en une fois :
  - legalization_countries (pays)
  - currencies + taux de change
  - tax_codes
  - tax_regimes
  - payment_methods
  - numbering_series par société
  - société de démo, site, dépôt, caisse
  - super-admin
S故 disant la connexion à la base et les modèles SQLAlchemy.
"""

import asyncio
import logging

logger = logging.getLogger(__name__)


async def seed() -> None:
    logger.info("seed placeholder — à implémenter avec les packs de données configurables")


if __name__ == "__main__":
    asyncio.run(seed())

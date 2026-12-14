import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    logger.warning(
        "HTTP error",
        extra={"method": request.method, "path": request.url.path, "status": exc.status_code, "detail": exc.detail},
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "type": "http_error", "status_code": exc.status_code},
    )


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Pydantic ValidationError via FastAPI ; extrait les messages lisibles.
    from pydantic import ValidationError as _PV

    errors: list[dict[str, Any]] = []
    if isinstance(exc, _PV):
        for err in exc.errors():
            location = err.get("loc", [])
            errors.append({"loc": list(location), "msg": err.get("msg"), "type": err.get("type")})
    else:
        errors.append({"msg": str(exc)})

    logger.warning("Validation error", extra={"method": request.method, "path": request.url.path, "errors": errors})
    return JSONResponse(
        status_code=422,
        content={"detail": "Erreur de validation", "errors": errors, "type": "validation_error"},
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled exception", exc_info=True, extra={"method": request.method, "path": request.url.path})
    return JSONResponse(
        status_code=500,
        content={"detail": "Une erreur interne est survenue", "type": "internal_error"},
    )


async def domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Erreur métier (stock, achats) : requête refusée, transaction annulée."""
    logger.warning(
        "Domain error",
        extra={"method": request.method, "path": request.url.path, "detail": str(exc)},
    )
    return JSONResponse(
        status_code=400,
        content={"detail": str(exc), "type": "domain_error", "status_code": 400},
    )


def register_error_handlers(app: FastAPI) -> None:
    from app.services.customers import CustomerError
    from app.services.purchasing import PurchaseError
    from app.services.stock import StockError
    from app.services.suppliers import SupplierError

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(CustomerError, domain_error_handler)
    app.add_exception_handler(StockError, domain_error_handler)
    app.add_exception_handler(PurchaseError, domain_error_handler)
    app.add_exception_handler(SupplierError, domain_error_handler)
    # FastAPI lève HTTPException pour les erreurs 404/405 ; on remplace le handler par défaut.
    app.add_exception_handler(Exception, unhandled_exception_handler)

    # Validation pydantic : FastAPI appelle ValidationErrorHandler interne, mais on override pour la forme uniforme.
    from pydantic import ValidationError as _PV

    app.add_exception_handler(_PV, validation_exception_handler)

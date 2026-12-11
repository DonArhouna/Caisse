from fastapi import APIRouter

from app.api.v1.routes import (
    auth,
    cash,
    categories,
    customer,
    invoice,
    jobs,
    media,
    organization,
    products,
    roles,
    sage,
    sale,
    stock,
    suppliers,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(organization.router)
api_router.include_router(categories.router)
api_router.include_router(products.router)
api_router.include_router(media.router)
api_router.include_router(jobs.router)
api_router.include_router(cash.router)
api_router.include_router(stock.router)
api_router.include_router(suppliers.router)
api_router.include_router(customer.router)

api_router.include_router(sale.router)
api_router.include_router(invoice.router)
api_router.include_router(sage.router)

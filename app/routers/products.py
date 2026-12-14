from contextlib import closing

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.core.errors import db_errors
from app.core.security import get_current_admin
from app.db.sqlite_client import get_sqlite_connection
from app.schemas.product import (
    ProductCreate,
    ProductOut,
    ProductPage,
    ProductSort,
    ProductUpdate,
)
from app.services import products as product_service
from app.services.products import InvalidProduct, ProductExists, ProductNotFound

router = APIRouter(prefix="/products", tags=["products"])

PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100


def _db():
    return closing(get_sqlite_connection())


def _not_found(product_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Product {product_id} not found",
    )


# NOTE: /search and /category/{category} are declared before /{product_id},
# otherwise FastAPI would treat "search" and "category" as product ids.


@router.get("", response_model=ProductPage, summary="List products")
async def list_products(
    q: str | None = Query(default=None, max_length=100, description="Search text"),
    category: str | None = Query(default=None, max_length=60),
    in_stock: bool = Query(default=False, description="Only buyable products"),
    sort: ProductSort = Query(default=ProductSort.newest),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=PAGE_SIZE_MAX),
) -> ProductPage:
    with db_errors("load products"):
        with _db() as client:
            return product_service.list_products(
                client,
                q=q,
                category=category,
                in_stock_only=in_stock,
                sort=sort.value,
                page=page,
                page_size=page_size,
            )


@router.get("/search", response_model=ProductPage, summary="Search products")
async def search_products(
    q: str = Query(min_length=1, max_length=100),
    in_stock: bool = Query(default=False),
    sort: ProductSort = Query(default=ProductSort.newest),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=PAGE_SIZE_MAX),
) -> ProductPage:
    with db_errors("search products"):
        with _db() as client:
            return product_service.list_products(
                client,
                q=q,
                category=None,
                in_stock_only=in_stock,
                sort=sort.value,
                page=page,
                page_size=page_size,
            )


@router.get(
    "/category/{category}",
    response_model=ProductPage,
    summary="List products in a category",
)
async def products_by_category(
    category: str,
    in_stock: bool = Query(default=False),
    sort: ProductSort = Query(default=ProductSort.newest),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=PAGE_SIZE_DEFAULT, ge=1, le=PAGE_SIZE_MAX),
) -> ProductPage:
    with db_errors("load products by category"):
        with _db() as client:
            return product_service.list_products(
                client,
                q=None,
                category=category,
                in_stock_only=in_stock,
                sort=sort.value,
                page=page,
                page_size=page_size,
            )


@router.get("/{product_id}", response_model=ProductOut, summary="Get a product")
async def get_product(product_id: str) -> ProductOut:
    with db_errors("load product"):
        with _db() as client:
            try:
                return product_service.get_product(client, product_id)
            except ProductNotFound as exc:
                raise _not_found(product_id) from exc


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a product (admin only)",
)
async def create_product(
    payload: ProductCreate,
    _admin=Depends(get_current_admin),
) -> ProductOut:
    # Pydantic already rejected a discount that is not below the price.
    with db_errors("create product"):
        with _db() as client:
            try:
                return product_service.create_product(client, payload)
            except ProductExists as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A product named '{exc.args[0]}' already exists",
                ) from exc
            except InvalidProduct as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(exc),
                ) from exc


@router.put(
    "/{product_id}",
    response_model=ProductOut,
    summary="Update a product (admin only)",
)
async def update_product(
    product_id: str,
    payload: ProductUpdate,
    _admin=Depends(get_current_admin),
) -> ProductOut:
    with db_errors("update product"):
        with _db() as client:
            try:
                return product_service.update_product(client, product_id, payload)
            except ProductNotFound as exc:
                raise _not_found(product_id) from exc
            except ProductExists as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A product named '{exc.args[0]}' already exists",
                ) from exc
            except InvalidProduct as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(exc),
                ) from exc


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a product (admin only)",
)
async def delete_product(product_id: str, _admin=Depends(get_current_admin)) -> Response:
    with db_errors("delete product"):
        with _db() as client:
            try:
                product_service.delete_product(client, product_id)
            except ProductNotFound as exc:
                raise _not_found(product_id) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)

from pydantic import BaseModel


class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
    pages: int

    @classmethod
    def from_count(cls, items: list, total: int, page: int, page_size: int) -> "PaginatedResponse":
        pages = max(1, (total + page_size - 1) // page_size) if page_size else 1
        return cls(items=items, total=total, page=page, page_size=page_size, pages=pages)


class SortParam(BaseModel):
    field: str
    direction: str = "asc"


def parse_sort(raw: str | None) -> list[dict[str, str]] | None:
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    result = []
    for p in parts:
        if ":" in p:
            field, direction = p.split(":", 1)
            direction = direction.lower()
            if direction not in ("asc", "desc"):
                direction = "asc"
            result.append({"field": field.strip(), "direction": direction})
        else:
            result.append({"field": p, "direction": "asc"})
    return result or None


class FilterParam(BaseModel):
    field: str
    op: str  # eq, ne, gt, gte, lt, lte, contains, in
    value: object


def parse_filters(raw: str | None) -> list[dict[str, object]] | None:
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    result = []
    for p in parts:
        if ":" not in p or len(p.split(":", 2)) != 3:
            continue
        field, op, value_raw = p.split(":", 2)
        value_raw = value_raw.strip()
        # valeurs multiples pour 'in'
        value = [v.strip() for v in value_raw.split(",")] if op == "in" and "," in value_raw else value_raw
        result.append({"field": field.strip(), "op": op.strip(), "value": value})
    return result or None

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Iterable, Optional

from beanie import PydanticObjectId

from app.schemas.filter_schema import FilterOption


class FilterOptionService:
    @staticmethod
    def keyword_filter(kw: Optional[str], fields: Iterable[str]) -> dict[str, Any]:
        keyword = (kw or "").strip()
        if not keyword:
            return {}
        pattern = re.escape(keyword)
        return {
            "$or": [{field: {"$regex": pattern, "$options": "i"}} for field in fields]
        }

    @staticmethod
    def option(
        doc: Any,
        *,
        label: str,
        value: Optional[Any] = None,
        name: Optional[Any] = None,
        code: Optional[Any] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> FilterOption:
        doc_id = str(getattr(doc, "id"))
        return FilterOption(
            id=doc_id,
            label=label,
            value=str(FilterOptionService._json_safe(value))
            if value is not None
            else doc_id,
            name=(
                str(FilterOptionService._json_safe(name)) if name is not None else None
            ),
            code=(
                str(FilterOptionService._json_safe(code)) if code is not None else None
            ),
            extra=FilterOptionService._json_safe(extra or {}),
        )

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if isinstance(value, PydanticObjectId):
            return str(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        if isinstance(value, list):
            return [FilterOptionService._json_safe(item) for item in value]
        if isinstance(value, tuple):
            return [FilterOptionService._json_safe(item) for item in value]
        if isinstance(value, dict):
            return {
                str(key): FilterOptionService._json_safe(item)
                for key, item in value.items()
            }
        return value

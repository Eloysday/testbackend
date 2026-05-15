from datetime import datetime, timezone
from typing import Any, Optional

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, IndexModel


class StatisticsCache(Document):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="租户ID")
    cache_key: str = Field(..., description="缓存键")
    payload: Any = Field(..., description="缓存内容")
    generated_at: datetime = Field(..., description="统计生成时间")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "statistics_cache"
        indexes = [
            IndexModel(
                [("tenant_id", ASCENDING), ("cache_key", ASCENDING)],
                name="uniq_tenant_cache_key",
                unique=True,
            ),
            IndexModel([("generated_at", -1)], name="generated_at_-1"),
        ]

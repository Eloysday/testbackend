from datetime import datetime, timezone
from typing import Optional
from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, IndexModel


class Tenant(Document):
    name: str = Field(..., description="组织", example="鹿明苏州")
    code: Optional[str] = Field(None, description="组织代号", example="lumos_suzhou")
    remark: Optional[str] = Field(None, description="备注", example="鹿明苏州数采厂")
    logo: Optional[str] = Field(
        None,
        description="组织 Logo",
        example="tenant_logo/20260603T120000Z_xxx_logo.png",
    )
    theme_color: Optional[str] = Field(
        None,
        description="组织主题色字符串",
        example="blue",
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: Optional[str] = Field(
        default="NORMAL", description="状态(NORMAL, COMPLETE, CANCEL, DELETE)"
    )

    class Settings:
        name = "tenant"
        indexes = [
            IndexModel([("name", ASCENDING)], name="name_1", unique=True),
            IndexModel(
                [("code", ASCENDING)],
                name="code_1",
                unique=True,
                partialFilterExpression={"code": {"$type": "string"}},
            ),
        ]

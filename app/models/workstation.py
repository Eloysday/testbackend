from datetime import datetime, timezone
from typing import Optional
from beanie import Document, Indexed
from pydantic import Field


class Workstation(Document):
    """工位主文档（Beanie）"""

    sn: Indexed(str, unique=True) = Field(description="工位号", example="1")
    name: Optional[str] = Field(None, description="工位名称", example="数采1组1号工位")
    computer_sn: Optional[str] = Field(None, description="主机号", example="s01")
    remark: Optional[str] = Field(None, description="备注", example="产线-3")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "workstation"

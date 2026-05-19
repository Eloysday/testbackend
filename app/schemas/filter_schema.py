from typing import Any, Optional

from pydantic import BaseModel, Field


class FilterOption(BaseModel):
    id: str = Field(..., description="数据ID")
    label: str = Field(..., description="下拉展示文本")
    value: str = Field(..., description="下拉选中值")
    name: Optional[str] = Field(None, description="名称")
    code: Optional[str] = Field(None, description="编码")
    extra: dict[str, Any] = Field(default_factory=dict, description="补充核心字段")

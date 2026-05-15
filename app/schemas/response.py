from datetime import datetime
from typing import Generic, TypeVar, Optional, List
from pydantic import BaseModel, Field

T = TypeVar("T")


class ResponseModel(BaseModel, Generic[T]):
    code: int = Field(0, description="业务状态码，0=成功")
    data: Optional[T] = Field(None, description="业务数据")
    msg: str = Field("success", description="提示信息")
    generated_at: Optional[datetime] = Field(
        None, description="数据生成时间，统计缓存接口返回"
    )

    @classmethod
    def ok(
        cls,
        data: Optional[T] = None,
        msg: str = "success",
        generated_at: Optional[datetime] = None,
    ) -> "ResponseModel[T]":
        return cls(code=0, data=data, msg=msg, generated_at=generated_at)

    @classmethod
    def err(cls, msg: str = "error", code: int = -1) -> "ResponseModel[T]":
        return cls(code=code, data=None, msg=msg)


class PaginationModel(BaseModel, Generic[T]):
    total: int = Field(..., description="总条数", example=100)
    current: int = Field(..., description="当前页", example=1)
    size: int = Field(..., description="每页条数", example=20)
    items: List[T] = Field(default_factory=list, description="业务数据")

    class Config:
        arbitrary_types_allowed = True

from typing import Generic, TypeVar, Optional
from pydantic.generics import GenericModel
from pydantic import Field

T = TypeVar("T")


class ResponseModel(GenericModel, Generic[T]):
    code: int = Field(0, description="业务状态码，0=成功")
    data: Optional[T] = Field(None, description="业务数据")
    msg: str = Field("success", description="提示信息")

    @classmethod
    def ok(cls, data: Optional[T] = None, msg: str = "success") -> "ResponseModel[T]":
        return cls(code=0, data=data, msg=msg)

    @classmethod
    def err(cls, msg: str = "error", code: int = -1) -> "ResponseModel[T]":
        return cls(code=code, data=None, msg=msg)

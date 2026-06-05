from typing import Optional
from datetime import datetime
import re

from pydantic import BaseModel, Field, ConfigDict, field_validator
from beanie import PydanticObjectId

TENANT_CODE_PATTERN = r"^[A-Z0-9]{2,15}$"


class TenantCreate(BaseModel):
    name: str = Field(..., description="组织名称", example="鹿明苏州")
    code: str = Field(..., description="组织代号，系统内唯一", example="LS01")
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

    @field_validator("name", "code", mode="before")
    @classmethod
    def normalize_required_text(cls, value) -> str:
        normalized = "" if value is None else str(value).strip()
        if not normalized:
            raise ValueError("不能为空")
        return normalized

    @field_validator("logo", mode="before")
    @classmethod
    def normalize_create_logo(cls, value) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("theme_color", mode="before")
    @classmethod
    def normalize_create_theme_color(cls, value) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if not re.fullmatch(TENANT_CODE_PATTERN, value):
            raise ValueError("组织代号必须为2-15位大写字母或数字组合")
        return value


class TenantRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_encoders={PydanticObjectId: str}
    )

    id: PydanticObjectId = Field(
        ..., description="组织id", example="64b2f9a8d65f9a0012345678"
    )
    name: str = Field(..., description="组织名称", example="鹿明苏州")
    code: Optional[str] = Field(None, description="组织代号", example="LS01")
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
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="修改时间")


class TenantUpdate(BaseModel):
    code: Optional[str] = Field(
        None, description="组织代号，仅历史组织为空时允许补充", example="LS01"
    )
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

    @field_validator("code", mode="before")
    @classmethod
    def normalize_optional_code(cls, value) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("logo", mode="before")
    @classmethod
    def normalize_optional_logo(cls, value) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("theme_color", mode="before")
    @classmethod
    def normalize_optional_theme_color(cls, value) -> Optional[str]:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        if not re.fullmatch(TENANT_CODE_PATTERN, value):
            raise ValueError("组织代号必须为2-15位大写字母或数字组合")
        return value

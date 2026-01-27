from typing import List, Optional
from pydantic import BaseModel, Field
from datetime import datetime
from beanie import PydanticObjectId


class PartnerCreate(BaseModel):
    name: str
    roles: Optional[List[str]] = []
    permissions: Optional[List[str]] = []
    organisation_id: PydanticObjectId


class PartnerRead(BaseModel):
    id: PydanticObjectId = Field(alias="id")
    client_id: str
    name: str
    roles: List[str]
    permissions: List[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime
    organisation_id: PydanticObjectId

    class Config:
        json_encoders = {PydanticObjectId: str}
        from_attributes = True


class TokenRequest(BaseModel):
    client_id: str
    client_secret: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # 秒数或者以你系统为准

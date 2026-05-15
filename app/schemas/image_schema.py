from typing import Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, Field


class GenericImageDirectUploadPrepareRequest(BaseModel):
    directory_prefix: str = Field(
        ...,
        description="最终图片存储目录前缀，例如 product_images",
        example="product_images",
    )
    filename: str = Field(..., description="原始文件名", example="sample.png")
    content_type: Optional[str] = Field(
        None, description="文件类型", example="image/png"
    )
    size_bytes: Optional[int] = Field(
        None, description="文件大小(字节)", example=102400
    )


class GenericImageDirectUploadPrepareRead(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    bucket: str = Field(..., description="上传目标桶")
    directory_prefix: str = Field(..., description="归一化后的目录前缀")
    object_key: str = Field(..., description="最终图片对象 key")
    image_url: str = Field(..., description="最终图片访问路径后缀，不包含 CDN 域名")
    upload_url: str = Field(..., description="预签名上传地址")
    method: str = Field(default="PUT", description="上传方法")
    content_type: str = Field(..., description="要求上传的文件类型")
    expires_in_seconds: int = Field(..., description="上传地址有效期(秒)")
    max_file_size_bytes: int = Field(..., description="允许上传的最大文件大小")

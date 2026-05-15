from typing import Optional

from beanie import PydanticObjectId
from pydantic import BaseModel, Field


class GenericVideoDirectUploadPrepareRequest(BaseModel):
    directory_prefix: str = Field(
        ...,
        description="最终视频存储目录前缀，例如 product_videos",
        example="product_videos",
    )
    filename: str = Field(..., description="原始文件名", example="demo_video.mov")
    content_type: Optional[str] = Field(
        None, description="文件类型", example="video/quicktime"
    )
    size_bytes: Optional[int] = Field(
        None, description="文件大小(字节)", example=314572800
    )


class GenericVideoDirectUploadPrepareRead(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    bucket: str = Field(..., description="上传目标桶")
    directory_prefix: str = Field(..., description="归一化后的目录前缀")
    source_object_key: str = Field(..., description="原始视频上传对象 key")
    upload_url: str = Field(..., description="预签名上传地址")
    method: str = Field(default="PUT", description="上传方法")
    content_type: str = Field(..., description="要求上传的文件类型")
    expires_in_seconds: int = Field(..., description="上传地址有效期(秒)")
    max_file_size_bytes: int = Field(..., description="允许上传的最大文件大小")


class GenericVideoDirectUploadConfirmRequest(BaseModel):
    source_object_key: str = Field(..., description="已上传的原始视频对象 key")
    directory_prefix: Optional[str] = Field(
        None, description="最终视频存储目录前缀；不传则从 source_object_key 推导"
    )


class GenericVideoDirectUploadConfirmRead(BaseModel):
    tenant_id: Optional[PydanticObjectId] = Field(None, description="组织ID")
    bucket: str = Field(..., description="最终视频所在桶")
    source_object_key: str = Field(..., description="原始视频对象 key")
    final_object_key: str = Field(..., description="最终 mp4 对象 key")
    video_url: str = Field(..., description="最终视频访问路径后缀，不包含 CDN 域名")
    transcode_status: str = Field(default="processing", description="后台转码状态")

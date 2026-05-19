from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from typing import Optional, List
from beanie import PydanticObjectId

from app.models.tag import Tag
from app.schemas.tag_schema import TagCreate, TagRead, TagUpdate, TagTreeNode
from app.schemas.response import ResponseModel, PaginationModel
from app.services.tag_service import TagService
from app.core.permissions import require_permissions
from app.core.dal import get_tenant_id_or_None, get_tenant_id
from app.schemas.filter_schema import FilterOption
from app.services.filter_option_service import FilterOptionService

router = APIRouter(prefix="/tag", tags=["标签管理"])


@router.post(
    "/",
    summary="新增标签",
    description="创建新标签。权限要求：`tag:add`",
    response_model=ResponseModel[TagRead],
    dependencies=[Depends(require_permissions("tag:add"))],
)
async def create_tag(
    data: TagCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        tag = await TagService.create_tag(data)
        return ResponseModel.ok(tag)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/",
    summary="分页查询标签列表",
    description="支持关键字筛选，返回分页结构。权限要求：`tag:list`",
    response_model=ResponseModel[PaginationModel[TagRead]],
)
async def list_tags(
    current: int = Query(1, ge=1, description="第几页，从 1 开始", example=1),
    size: int = Query(20, ge=1, le=200, description="每页条数", example=20),
    kw: str = Query("", description="关键字, 模糊匹配名字或编码", example="场景"),
    parent_id: Optional[PydanticObjectId] = Query(None, description="父级标签ID"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("tag:list")),
):
    try:
        if not tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        data = await TagService.list_tags(
            tenant_id=tenant_id, size=size, current=current, kw=kw, parent_id=parent_id
        )
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/filter",
    summary="快速筛选标签",
    description="支持关键字筛选，不分页，最多返回20条。权限要求：`tag:filter`",
    response_model=ResponseModel[List[FilterOption]],
)
async def filter_tags(
    limit: int = Query(20, ge=1, le=20, description="返回条数上限"),
    kw: str = Query("", description="关键词，模糊匹配标签名称/编码/路径"),
    parent_id: Optional[PydanticObjectId] = Query(None, description="父级标签ID"),
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("tag:filter")),
):
    try:
        if not tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        filter_dict = {
            "tenant_id": tenant_id,
            "status": {"$ne": "DELETE"},
        }
        if parent_id is not None:
            filter_dict["parent_id"] = parent_id
        filter_dict.update(
            FilterOptionService.keyword_filter(kw, ["name", "code", "path"])
        )
        docs = (
            await Tag.find(filter_dict)
            .sort([("level", 1), ("sort", 1), ("created_at", -1)])
            .limit(limit)
            .to_list()
        )
        items = [
            FilterOptionService.option(
                tag,
                label=tag.path or tag.name,
                name=tag.name,
                code=tag.code,
                extra={
                    "parent_id": tag.parent_id,
                    "path": tag.path,
                    "level": tag.level,
                    "sort": tag.sort,
                    "status": tag.status,
                },
            )
            for tag in docs
        ]
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/tree",
    summary="获取标签树",
    description="返回当前租户的标签树。权限要求：`tag:list`",
    response_model=ResponseModel[List[TagTreeNode]],
)
async def get_tag_tree(
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
    user=Depends(require_permissions("tag:list")),
):
    try:
        data = await TagService.list_tree(tenant_id)
        return ResponseModel.ok(data)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/{tag_id}",
    summary="修改标签",
    description="修改指定标签。权限要求：`tag:update`",
    response_model=ResponseModel[TagRead],
    dependencies=[Depends(require_permissions("tag:update"))],
)
async def update_tag(
    tag_id: PydanticObjectId = Path(..., description="标签id"),
    data: TagUpdate = Body(..., description="要修改的标签信息"),
):
    try:
        tag = await TagService.update_tag(tag_id, data)
        return ResponseModel.ok(tag)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/{tag_id}",
    summary="删除标签",
    description="删除指定标签。权限要求：`tag:delete`",
    response_model=ResponseModel[bool],
    dependencies=[Depends(require_permissions("tag:delete"))],
)
async def delete_tag(
    tag_id: PydanticObjectId = Path(..., description="标签id"),
):
    try:
        ok = await TagService.delete_tag(tag_id)
        return ResponseModel.ok(ok)
    except HTTPException as e:
        return ResponseModel.err(str(e.detail))
    except Exception as e:
        return ResponseModel.err(str(e))

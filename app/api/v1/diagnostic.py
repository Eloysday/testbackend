from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Path, Body, HTTPException
from beanie import PydanticObjectId
from app.schemas.diagnostic_schema import (
    CategoryCreate,
    CategoryUpdate,
    CategoryRead,
    CategoryTreeNode,
    ProblemCreate,
    ProblemUpdate,
    ProblemRead,
)
from app.schemas.response import ResponseModel, PaginationModel
from app.services.diagnostic_service import (
    DiagnosticCategoryService,
    DiagnosticProblemService,
    _build_problem_read,
)
from app.core.permissions import require_permissions
from app.core.dal import get_tenant_id, get_tenant_id_or_None

router = APIRouter(prefix="/diagnostic", tags=["智能诊断库"])


@router.post(
    "/category",
    summary="新增问题分类",
    response_model=ResponseModel[CategoryRead],
)
async def create_category(
    data: CategoryCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("diagnostic:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        doc = await DiagnosticCategoryService.create(data)
        return ResponseModel.ok(CategoryRead.model_validate(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/category/tree",
    summary="获取分类",
    response_model=ResponseModel[List[CategoryTreeNode]],
    dependencies=[Depends(require_permissions("diagnostic:list"))],
)
async def category_tree(
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        tree = await DiagnosticCategoryService.tree(tenant_id)
        return ResponseModel.ok(tree)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/category/{category_id_main}",
    summary="分类详情-问题列表",
    response_model=ResponseModel[List[ProblemRead]],
    dependencies=[Depends(require_permissions("diagnostic:read"))],
)
async def get_category(
    category_id_main: PydanticObjectId = Path(..., description="主分类id"),
    category_id_sub: Optional[PydanticObjectId] = Query(None, description="子分类id"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        items = await DiagnosticProblemService.list_by_category(
            tenant_id=tenant_id,
            category_id_main=category_id_main,
            category_id_sub=category_id_sub,
        )
        return ResponseModel.ok(items)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/category/{category_id}",
    summary="修改分类",
    response_model=ResponseModel[CategoryRead],
    dependencies=[Depends(require_permissions("diagnostic:update"))],
)
async def update_category(
    category_id: PydanticObjectId = Path(..., description="分类id"),
    data: CategoryUpdate = Body(...),
):
    try:
        doc = await DiagnosticCategoryService.update(category_id, data)
        return ResponseModel.ok(CategoryRead.model_validate(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/category/{category_id}",
    summary="删除分类",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("diagnostic:delete"))],
)
async def delete_category(
    category_id: PydanticObjectId = Path(..., description="分类id"),
):
    try:
        await DiagnosticCategoryService.delete(category_id)
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/problem",
    summary="新增问题条目",
    response_model=ResponseModel[ProblemRead],
)
async def create_problem(
    data: ProblemCreate,
    tenant_id: Optional[PydanticObjectId] = Depends(get_tenant_id_or_None),
    user=Depends(require_permissions("diagnostic:add")),
):
    try:
        if tenant_id:
            data.tenant_id = tenant_id
        if not data.tenant_id:
            raise HTTPException(status_code=400, detail="未指定 tenant_id")
        doc = await DiagnosticProblemService.create(
            data, created_by=getattr(user, "email", None)
        )
        return ResponseModel.ok(_build_problem_read(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/problem",
    summary="分页查询问题列表",
    response_model=ResponseModel[PaginationModel[ProblemRead]],
    dependencies=[Depends(require_permissions("diagnostic:list"))],
)
async def list_problems(
    current: int = Query(1, ge=1, description="页码"),
    size: int = Query(20, ge=1, le=200, description="每页条数"),
    kw: str = Query("", description="关键字，模糊匹配标题"),
    category_id: Optional[PydanticObjectId] = Query(None, description="按分类筛选"),
    status: Optional[str] = Query(None, description="状态筛选: active / archived"),
    tenant_id: PydanticObjectId = Depends(get_tenant_id),
):
    try:
        result = await DiagnosticProblemService.list_problems(
            tenant_id=tenant_id,
            category_id=category_id,
            kw=kw,
            status=status,
            size=size,
            current=current,
        )
        return ResponseModel.ok(result)
    except Exception as e:
        return ResponseModel.err(str(e))


@router.get(
    "/problem/{problem_id}",
    summary="问题详情",
    response_model=ResponseModel[ProblemRead],
    dependencies=[Depends(require_permissions("diagnostic:read"))],
)
async def get_problem(
    problem_id: PydanticObjectId = Path(..., description="问题id"),
):
    try:
        doc = await DiagnosticProblemService.get(problem_id)
        if not doc:
            return ResponseModel.err("问题条目未找到")
        return ResponseModel.ok(_build_problem_read(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.put(
    "/problem/{problem_id}",
    summary="修改问题条目",
    response_model=ResponseModel[ProblemRead],
    dependencies=[Depends(require_permissions("diagnostic:update"))],
)
async def update_problem(
    problem_id: PydanticObjectId = Path(..., description="问题id"),
    data: ProblemUpdate = Body(...),
):
    try:
        doc = await DiagnosticProblemService.update(problem_id, data)
        return ResponseModel.ok(_build_problem_read(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.post(
    "/problem/{problem_id}/status",
    summary="切换问题状态（归档/启用）",
    response_model=ResponseModel[ProblemRead],
    dependencies=[Depends(require_permissions("diagnostic:update"))],
)
async def toggle_problem_status(
    problem_id: PydanticObjectId = Path(..., description="问题id"),
    status: str = Body(..., embed=True, description="目标状态: active / archived"),
):
    try:
        doc = await DiagnosticProblemService.set_status(problem_id, status)
        return ResponseModel.ok(_build_problem_read(doc))
    except Exception as e:
        return ResponseModel.err(str(e))


@router.delete(
    "/problem/{problem_id}",
    summary="删除问题条目",
    response_model=ResponseModel[dict],
    dependencies=[Depends(require_permissions("diagnostic:delete"))],
)
async def delete_problem(
    problem_id: PydanticObjectId = Path(..., description="问题id"),
):
    try:
        await DiagnosticProblemService.delete(problem_id)
        return ResponseModel.ok({"deleted": True})
    except Exception as e:
        return ResponseModel.err(str(e))

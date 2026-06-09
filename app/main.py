from contextlib import asynccontextmanager, suppress
import asyncio
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from beanie import init_beanie
from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings
from app.models.user import User
from app.models.workstation import Workstation
from app.models.role import Role
from app.models.permission import Permission
from app.models.project import Project
from app.models.task import Task
from app.models.task_gt import TaskGT
from app.models.sub_task import SubTask
from app.models.data import Data
from app.models.pipeline_run_history import PipelineRunHistory
from app.models.data_collection_stats import SubTaskStats, TaskStats
from app.models.scene import Scene
from app.models.company import Company
from app.models.tenant import Tenant
from app.models.tos_config import TOSConfig
from app.models.delivery import Delivery, DeliveryRecord
from app.models.offline_delivery import OfflineDelivery, OfflineDeliveryRecord
from app.models.public_query_export_record import PublicQueryExportRecord
from app.models.public_query_vepfs_download_task import PublicQueryVepfsDownloadTask
from app.models.statistics_cache import StatisticsCache
from app.models.tag import Tag
from app.models.team import Team
from app.models.task_dispatch_binding import TaskDispatchBinding
from app.models.audit_log import AuditLog
from app.models.diagnostic import (
    DiagnosticCategory,
    DiagnosticProblem,
    DiagnosticUsageRecord,
)
from app.models.ticket import Ticket
from app.models.ticket_notify_state import TicketNotifyState
from app.models.task_close_notify import TaskCloseNotify
from app.models.accessory import Accessory
from app.models.device_model import DeviceModel, UrdfOffsetConfig
from app.models.device import Device
from app.api.v1 import (
    auth,
    workstation,
    user,
    role,
    permission,
    project,
    user_admin,
    task,
    task_gt,
    sub_task,
    data,
    pipeline,
    statistics,
    personal_statistics,
    scene,
    company,
    tenant,
    delivery,
    offline_delivery,
    tag,
    tos_config,
    team,
    download,
    diagnostic,
    ticket,
    websocket,
    video,
    image,
    audit_log,
    accessory,
    device_model,
    device,
)
from app.core.logging_config import setup_logging, logger
from app.schemas.response import ResponseModel
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
import traceback
from slowapi import _rate_limit_exceeded_handler
from slowapi.middleware import SlowAPIMiddleware
from slowapi.errors import RateLimitExceeded
from app.core.scheduled_jobs import start_scheduler, shutdown_scheduler
from app.core.public_query_vepfs_worker import (
    shutdown_public_query_vepfs_worker,
    start_public_query_vepfs_worker,
)
from app.core.rate_limit import limiter
from app.core.exceptions import BusinessException
from app.services.audit_service import AuditService
from app.services.ticket_service import TicketService
import jwt
import time


def _format_validation_error_message(exc: RequestValidationError) -> str:
    fields: list[str] = []
    for error in exc.errors():
        loc = ".".join(str(part) for part in error.get("loc", []) if part != "body")
        if loc:
            fields.append(loc)

    if not fields:
        return "请求参数验证失败"

    unique_fields = list(dict.fromkeys(fields))
    return f"请求参数验证失败：{', '.join(unique_fields)}"


def _get_request_tenant_id(request: Request) -> str:
    tenant_id = request.query_params.get("tenant_id")
    if tenant_id:
        return tenant_id
    header_tenant_id = request.headers.get("X-Tenant-ID")
    return header_tenant_id or "-"


def _get_request_user_id(request: Request) -> str:
    auth_header = request.headers.get("Authorization") or ""
    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return "-"
    try:
        payload = jwt.decode(token, options={"verify_signature": False})
    except Exception:
        return "-"
    return str(payload.get("sub") or "-")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    skip_indexes = not settings.auto_create_indexes
    logger.info(
        "🚀 Application started successfully! debug={} auto_create_indexes={} skip_indexes={}",
        settings.debug,
        settings.auto_create_indexes,
        skip_indexes,
    )

    client = AsyncIOMotorClient(settings.mongo_url, uuidRepresentation="standard")
    database = client.get_database()
    await init_beanie(
        database=database,
        document_models=[
            User,
            Workstation,
            Role,
            Permission,
            Project,
            Task,
            TaskGT,
            SubTask,
            Data,
            PipelineRunHistory,
            TaskStats,
            SubTaskStats,
            Scene,
            Company,
            Tenant,
            TOSConfig,
            Delivery,
            DeliveryRecord,
            OfflineDelivery,
            OfflineDeliveryRecord,
            PublicQueryExportRecord,
            PublicQueryVepfsDownloadTask,
            StatisticsCache,
            Tag,
            Team,
            TaskDispatchBinding,
            AuditLog,
            DiagnosticCategory,
            DiagnosticProblem,
            DiagnosticUsageRecord,
            Ticket,
            TicketNotifyState,
            TaskCloseNotify,
            Accessory,
            DeviceModel,
            UrdfOffsetConfig,
            Device,
        ],
        skip_indexes=skip_indexes,
    )
    logger.info("Database initialized.")
    pending_notify_task = asyncio.create_task(TicketService.run_pending_notify_loop())
    start_public_query_vepfs_worker()
    if settings.enable_scheduler:
        start_scheduler()
    yield
    pending_notify_task.cancel()
    with suppress(asyncio.CancelledError):
        await pending_notify_task
    await shutdown_public_query_vepfs_worker()
    client.close()
    if settings.enable_scheduler:
        shutdown_scheduler()
    logger.info("Application is shutting down.")


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    redirect_slashes=True,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

logger.info("open CORS")
origins = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(user.router, prefix="/api/v1")
app.include_router(role.router, prefix="/api/v1")
app.include_router(permission.router, prefix="/api/v1")
app.include_router(user_admin.router, prefix="/api/v1")
app.include_router(tenant.router, prefix="/api/v1")
app.include_router(project.router, prefix="/api/v1")
app.include_router(workstation.router, prefix="/api/v1")
app.include_router(scene.router, prefix="/api/v1")
app.include_router(company.router, prefix="/api/v1")
app.include_router(task.router, prefix="/api/v1")
app.include_router(task_gt.router, prefix="/api/v1")
app.include_router(sub_task.router, prefix="/api/v1")
app.include_router(data.router, prefix="/api/v1")
app.include_router(pipeline.router, prefix="/api/v1")
app.include_router(statistics.router, prefix="/api/v1")
app.include_router(personal_statistics.router, prefix="/api/v1")
app.include_router(delivery.router, prefix="/api/v1")
app.include_router(offline_delivery.router, prefix="/api/v1")
app.include_router(tag.router, prefix="/api/v1")
app.include_router(tos_config.router, prefix="/api/v1")
app.include_router(team.router, prefix="/api/v1")
app.include_router(download.router, prefix="/api/v1")
app.include_router(diagnostic.router, prefix="/api/v1")
app.include_router(websocket.router, prefix="/api/v1")
app.include_router(ticket.router, prefix="/api/v1")
app.include_router(video.router, prefix="/api/v1")
app.include_router(image.router, prefix="/api/v1")
app.include_router(audit_log.router, prefix="/api/v1")
app.include_router(accessory.router, prefix="/api/v1")
app.include_router(device_model.router, prefix="/api/v1")
app.include_router(device.router, prefix="/api/v1")


@app.get("/api/healthz")
async def healthz():
    return {"status": "ok"}


delivery_dir = Path(__file__).parent.parent / "delivery_downloads"
app.mount(
    "/delivery_downloads",
    StaticFiles(directory=delivery_dir),
    name="delivery_downloads",
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    tenant_id = _get_request_tenant_id(request)
    user_id = _get_request_user_id(request)
    started_at = time.perf_counter()

    with logger.contextualize(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        tenant_id=tenant_id,
        user_id=user_id,
    ):
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            logger.exception("Request failed duration_ms={}", duration_ms)
            raise

        duration_ms = int((time.perf_counter() - started_at) * 1000)
        logger.info(
            "Request completed status_code={} duration_ms={}",
            response.status_code,
            duration_ms,
        )
        response.headers["X-Request-ID"] = request_id
        return response


@app.middleware("http")
async def audit_request_middleware(request: Request, call_next):
    if not AuditService.should_audit(request):
        return await call_next(request)

    request.state.audit_request_body = await AuditService._extract_request_body(request)
    started_at = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = int((time.perf_counter() - started_at) * 1000)
        await AuditService.create_request_audit_log(
            request=request,
            status_code=500,
            duration_ms=duration_ms,
        )
        raise

    duration_ms = int((time.perf_counter() - started_at) * 1000)
    await AuditService.create_request_audit_log(
        request=request,
        status_code=response.status_code,
        duration_ms=duration_ms,
    )
    return response


# 对 HTTPException（常见如 404/403）做统一处理
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    # 打日志（可选：打印堆栈，但通常 HTTPException 不需要完整堆栈）
    logger.warning(f"HTTPException for request {request.url} : {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content=ResponseModel.err(str(exc.detail), code=exc.status_code).model_dump(),
    )


# 请求验证错误
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.error(f"Validation error for request {request.url} errors={exc.errors()}")
    return JSONResponse(
        status_code=422,
        content=ResponseModel.err(
            _format_validation_error_message(exc), code=422
        ).model_dump(),
    )


@app.exception_handler(BusinessException)
async def business_exception_handler(request: Request, exc: BusinessException):
    logger.warning(
        "BusinessException for request {} : code={} status_code={} message={}",
        request.url,
        exc.code,
        exc.status_code,
        exc.message,
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=ResponseModel.err(exc.message, code=exc.code).model_dump(),
    )


# 未捕获的其它异常（500）
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # 打出完整堆栈
    tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    logger.error(f"Unhandled error for request {request.url}\n{tb_str}")
    return JSONResponse(
        status_code=500,
        content=ResponseModel.err("服务器内部错误", code=500).model_dump(),
    )

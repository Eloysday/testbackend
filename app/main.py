from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from beanie import init_beanie
from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings
from app.models.user import User
from app.models.device import Device
from app.models.role import Role
from app.models.permission import Permission
from app.models.partner import Partner
from app.models.organisation import Organisation
from app.models.release import Release
from app.models.metrics import Metrics
from app.api.v1 import (
    auth,
    device,
    user,
    role,
    permission,
    partner,
    partner_auth,
    organisation,
    user_admin,
    release,
    metrics,
)
from app.core.logging_config import setup_logging, logger
from app.core.mqtt_client import mqtt_manager
from app.schemas.response import ResponseModel
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
import traceback
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_ipaddr
from slowapi.middleware import SlowAPIMiddleware
from slowapi.errors import RateLimitExceeded


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("🚀 Application started successfully!")

    client = AsyncIOMotorClient(settings.mongo_url, uuidRepresentation="standard")
    database = client.get_database()
    await init_beanie(
        database=database,
        document_models=[
            User,
            Device,
            Role,
            Permission,
            Partner,
            Organisation,
            Release,
            Metrics,
        ],
    )
    logger.info("Database initialized.")

    try:
        await mqtt_manager.start()
        logger.info("MQTT client connected")
    except Exception as e:
        logger.error(f"MQTT connection failed: {e}")

    yield
    client.close()
    await mqtt_manager.disconnect()
    logger.info("Application is shutting down.")


limiter = Limiter(key_func=get_ipaddr, default_limits=["2/second"])

app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
    redirect_slashes=True,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

if settings.debug:
    logger.info("debug mode, open CORS")
    origins = [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(auth.router, prefix="/api/v1")
app.include_router(device.router, prefix="/api/v1")
app.include_router(user.router, prefix="/api/v1")
app.include_router(role.router, prefix="/api/v1")
app.include_router(permission.router, prefix="/api/v1")
app.include_router(partner.router, prefix="/api/v1")
app.include_router(partner_auth.router, prefix="/api/v1")
app.include_router(organisation.router, prefix="/api/v1")
app.include_router(user_admin.router, prefix="/api/v1")
app.include_router(release.router, prefix="/api/v1")
app.include_router(metrics.router, prefix="/api/v1")

frontend_dir = Path(__file__).parent.parent / "web"
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


# 对 HTTPException（常见如 404/403）做统一处理
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    # 打日志（可选：打印堆栈，但通常 HTTPException 不需要完整堆栈）
    logger.warning(f"HTTPException for request {request.url} : {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content=ResponseModel.err(str(exc.detail), code=exc.status_code).dict(),
    )


# 请求验证错误
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # 打日志，加 input/body 信息
    body = await request.body()
    logger.error(
        f"Validation error for request {request.url} body={body} errors={exc.errors()}"
    )
    return JSONResponse(
        status_code=422, content=ResponseModel.err("请求参数验证失败", code=400).dict()
    )


# 未捕获的其它异常（500）
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    # 打出完整堆栈
    tb_str = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    logger.error(f"Unhandled error for request {request.url}\n{tb_str}")
    return JSONResponse(
        status_code=500, content=ResponseModel.err("服务器内部错误", code=500).dict()
    )

import sys
from loguru import logger
from pathlib import Path

# 日志目录
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

# 移除默认的 logger（防止重复输出）
logger.remove()


def _patch_record(record):
    extra = record["extra"]
    extra.setdefault("request_id", "-")
    extra.setdefault("method", "-")
    extra.setdefault("path", "-")
    extra.setdefault("tenant_id", "-")
    extra.setdefault("user_id", "-")


logger.configure(patcher=_patch_record)


def _format_record(record):
    extra = record["extra"]
    request_context = ""
    if extra.get("request_id") != "-":
        request_context = (
            "req={extra[request_id]} | "
            "{extra[method]} {extra[path]} | "
            "tenant={extra[tenant_id]} user={extra[user_id]} | "
        )
    return (
        "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
        "<level>{level: <8}</level> | "
        f"{request_context}"
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>\n"
        "{exception}"
    )


# 控制台输出
logger.add(
    sys.stdout,
    format=_format_record,
    level="DEBUG",  # 开发阶段为 DEBUG，生产可改为 INFO
    enqueue=True,
    backtrace=True,
    diagnose=False,
)

# 文件输出（按天切割，不压缩）
logger.add(
    LOG_DIR / "app_{time:YYYYMMDD}.log",
    rotation="00:00",  # 每天创建新文件
    retention="30 days",  # 保留30天
    format=_format_record,
    level="INFO",
    enqueue=True,
    backtrace=False,
    diagnose=False,
)


# 适配 uvicorn / FastAPI 的日志系统
def setup_logging():
    """
    重定向 uvicorn 的默认日志到 loguru。
    """
    import logging
    from uvicorn.config import LOGGING_CONFIG

    class InterceptHandler(logging.Handler):
        def emit(self, record):
            try:
                level = logger.level(record.levelname).name
            except ValueError:
                level = record.levelno
            logger_opt = logger.opt(depth=6, exception=record.exc_info)
            logger_opt.log(level, record.getMessage())

    # 替换 uvicorn 默认的 logging handler
    logging.root.handlers = [InterceptHandler()]
    for name in logging.root.manager.loggerDict.keys():
        logging.getLogger(name).handlers = []

    # 替换 fastapi / uvicorn 的默认日志配置
    LOGGING_CONFIG["disable_existing_loggers"] = False
    logging.basicConfig(handlers=[InterceptHandler()], level=0)

    logger.info("✅ Loguru logging initialized successfully.")


__all__ = ["logger", "setup_logging"]

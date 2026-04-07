from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


SECRET_PREFIX = "enc::"


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    key = (settings.tos_config_master_key or "").strip()
    if not key:
        raise RuntimeError("未配置 tos_config_master_key，无法加解密 TOS 敏感字段")
    try:
        return Fernet(key.encode())
    except Exception as exc:
        raise RuntimeError("tos_config_master_key 非法，需要使用 Fernet key") from exc


def encrypt_secret(value: str) -> str:
    if value == "":
        return ""
    if value.startswith(SECRET_PREFIX):
        return value
    token = _get_fernet().encrypt(value.encode()).decode()
    return f"{SECRET_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    if value == "":
        return ""
    result = value
    while result.startswith(SECRET_PREFIX):
        token = result[len(SECRET_PREFIX) :]
        try:
            result = _get_fernet().decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise RuntimeError(
                "TOS 敏感字段解密失败，主密钥不正确或数据已损坏"
            ) from exc
    return result

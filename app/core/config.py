from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator


INSECURE_SECRET_VALUES = {
    "",
    "CHANGE_ME",
    "CHANGE_ME_RANDOM_STRING",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "lumos_fastumi_manager"
    debug: bool = False
    auto_create_indexes: bool = False
    host: str = "0.0.0.0"
    port: int = 8001
    mongo_url: str = "mongodb://mongo:27017/lumos_fastumi_manager"
    enable_scheduler: bool = False
    jwt_secret: str = "CHANGE_ME"
    jwt_lifetime: int = 3600 * 16
    jwt_refresh_lifetime: int = 3600 * 24 * 30
    jwt_algorithm: str = "HS256"
    baidu_key: str = ""
    baidu_appid: str = ""
    tos_config_master_key: str = ""
    vepfs_base_path: str = "/lumos_fastumi_manager_data"
    vepfs_session_concurrency: int = 32
    enable_public_query_vepfs_worker: bool = True
    public_query_vepfs_worker_poll_interval_seconds: float = 2.0
    public_query_vepfs_worker_lock_path: str = "/tmp/public_query_vepfs_worker.lock"
    public_query_vepfs_download_lease_seconds: int = 1800
    public_query_vepfs_download_max_retries: int = 3
    public_query_vepfs_download_wait_timeout_seconds: int = 86400
    volc_sts_duration_seconds: int = 3600
    volc_sts_http_timeout_seconds: int = 10
    volc_sts_session_name_prefix: str = "fastumi"

    @model_validator(mode="after")
    def validate_production_secrets(self):
        if self.debug:
            return self

        insecure_fields = []
        if (self.jwt_secret or "").strip() in INSECURE_SECRET_VALUES:
            insecure_fields.append("JWT_SECRET")
        if (self.tos_config_master_key or "").strip() in INSECURE_SECRET_VALUES:
            insecure_fields.append("TOS_CONFIG_MASTER_KEY")

        if insecure_fields:
            names = ", ".join(insecure_fields)
            raise ValueError(f"生产环境配置不安全，请设置有效的密钥环境变量: {names}")
        return self


settings = Settings()

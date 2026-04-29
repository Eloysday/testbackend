from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "lumos_fastumi_manager"
    debug: bool = False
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
    volc_sts_duration_seconds: int = 3600
    volc_sts_http_timeout_seconds: int = 10
    volc_sts_session_name_prefix: str = "fastumi"


settings = Settings()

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
    storage_type: str = "TOS"
    tos_ak: str = ""
    tos_sk: str = ""
    tos_role_trn: str = ""
    tos_src_bucket_prefix: str = "all_raw_data"
    tos_dis_bucket_prefix: str = "delivery"
    tos_src_bucket: str = "onestar-tos-vla"
    tos_dis_bucket: str = "lumos-fastumi-manager-publish"
    tos_cdn: str = "https://delivery.lumosbot.tech"
    tos_region: str = "cn-beijing"
    tos_endpoint: str = "https://tos-cn-beijing.ivolces.com"
    tos_endpoint_public: str = "https://tos-cn-beijing.volces.com"
    oss_ak: str = ""
    oss_sk: str = ""
    oss_role_arn: str = ""
    oss_src_bucket_prefix: str = "all_raw_data"
    oss_dis_bucket_prefix: str = "delivery"
    oss_src_bucket: str = ""
    oss_dis_bucket: str = ""
    oss_cdn: str = ""
    oss_region: str = ""
    oss_endpoint: str = ""
    oss_endpoint_public: str = ""
    vepfs_base_path: str = "/lumos_fastumi_manager_data"
    vepfs_session_concurrency: int = 32
    volc_sts_duration_seconds: int = 3600
    volc_sts_http_timeout_seconds: int = 10
    volc_sts_session_name_prefix: str = "fastumi"
    evaluate_dispatch_urls: str = "http://192.168.65.86:2870/evaluate"
    evaluate_per_machine_per_hour: int = 800


settings = Settings()

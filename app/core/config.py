from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "lumos_fastumi_manager"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8001
    mongo_url: str = "mongodb://localhost:27017/lumos_fastumi_manager"
    jwt_secret: str = "CHANGE_ME"
    jwt_lifetime: int = 3600 * 16
    jwt_algorithm: str = "HS256"
    baidu_key: str = ""
    baidu_appid: str = ""
    tos_ak: str = ""
    tos_sk: str = ""

    class Config:
        env_file = ".env"


settings = Settings()

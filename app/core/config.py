from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "lumos_fastumi_manager"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    mongo_url: str = "mongodb://localhost:27017/lumos_fastumi_manager"
    jwt_secret: str = "CHANGE_ME"
    jwt_lifetime: int = 3600 * 16
    mqtt_broker_url: str = "127.0.0.1"
    mqtt_broker_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    partner_jwt_secret: str = "CHANGE_ME"
    partner_jwt_lifetime: int = 3600 * 24
    jwt_algorithm: str = "HS256"

    class Config:
        env_file = ".env"


settings = Settings()

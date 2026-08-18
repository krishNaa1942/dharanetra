from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Dharanetra"
    version: str = "0.1.0"
    database_url: str = "sqlite:///./dharanetra.db"
    open_meteo_latitude: float = 17.3850
    open_meteo_longitude: float = 78.4867
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    mqtt_enabled: bool = True
    mqtt_broker: str = "localhost"
    mqtt_port: int = 1883
    mqtt_topic_prefix: str = "dharanetra"
    mqtt_tls: bool = False
    mqtt_ca_cert: str = ""
    mqtt_client_cert: str = ""
    mqtt_client_key: str = ""
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_keepalive: int = 60
    ml_model_dir: str = ""
    retention_days: int = 90
    retention_check_hours: int = 24
    auto_retrain_enabled: bool = False
    auto_retrain_check_hours: float = 6.0
    twin_freshness_margin_seconds: int = 120


settings = Settings()
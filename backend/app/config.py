from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Transformer Drying Backend"
    database_url: str = "sqlite:///./monitoring.db"

    mqtt_enabled: bool = True
    mqtt_host: str = "broker.hivemq.com"
    mqtt_port: int = 1883
    mqtt_client_id: str = "drying-demo-backend"
    mqtt_topic_sensor: str = "advent/demo/chamber/+/telemetry"

    # Demo defaults: start with one chamber, scale to 4 by changing this value
    configured_chambers: int = 1


settings = Settings()

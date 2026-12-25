from typing import Any, Literal

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)

from app.config.database import PostgresDatabaseConfig
from app.config.paths import PathsConfig


class Settings(BaseSettings):
    db: PostgresDatabaseConfig | None = Field(default=None)
    paths: PathsConfig = Field(
        default_factory=PathsConfig
    )
    fernet_key: str = ""
    environment: Literal[
        "development", "production"
    ] = "development"
    cors_origins: str = "*"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.deepseek.com/v1"
    openai_model: str = "deepseek-flash"
    demo_mode_only: bool = False
    pi_enabled: bool = False
    duckdb_path: str = ":memory:"
    rate_limit_rpm: int = 30
    full_models: dict[str, dict] = Field(default_factory=dict)
    full_cost_limit_micro: int | None = Field(default=None, ge=0)
    disabled_tools: str = ""
    full_dsn: str = ""
    full_schema: str = Field(default="xingfan", pattern=r"^[a-z][a-z0-9_]{0,47}$")
    full_space: str = "default"
    full_redis_url: str = ""
    knowledge_enabled: bool = True
    knowledge_amqp: str = ""
    knowledge_endpoint: str = ""
    knowledge_access: str = ""
    knowledge_secret: str = ""
    knowledge_tls: bool = True
    knowledge_timezone: str = "Asia/Shanghai"
    knowledge_otlp: str = ""
    observability_export_enabled: bool = False
    observability_export_url: str = ""
    observability_export_destination: str = "otlp"
    workbench_db: str = "data/workbench.sqlite3"
    workbench_mode: Literal["auto", "accounts"] = "auto"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_nested_delimiter="__",
    )

    def model_post_init(self, __context: Any) -> None:
        load_dotenv(dotenv_path=".env")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def parsed_cors_origins(self) -> list[str]:
        return [
            o.strip()
            for o in self.cors_origins.split(",")
            if o.strip()
        ]

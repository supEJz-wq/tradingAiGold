from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="GoldAI")
    app_version: str = Field(default="1.4.0")
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000)
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    db_server: str = Field(default="localhost")
    db_name: str = Field(default="GoldAI_DB")
    db_driver: str = Field(default="ODBC Driver 18 for SQL Server")
    db_trusted_connection: bool = Field(default=True)
    db_trust_server_certificate: bool = Field(default=True)
    db_user: str = Field(default="")
    db_password: str = Field(default="")

    mt5_terminal_path: str = Field(default="")
    mt5_symbol_hint: str = Field(default="XAUUSD")
    mt5_history_years: int = Field(default=5, ge=1, le=20)
    mt5_broker_utc_offset_hours: int = Field(default=0, ge=-12, le=14)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def build_odbc_connection_string(self, database: str | None = None) -> str:
        """Build an ODBC connection string for SQL Server without logging secrets."""
        target_db = database or self.db_name
        parts = [
            f"DRIVER={{{self.db_driver}}}",
            f"SERVER={self.db_server}",
            f"DATABASE={target_db}",
        ]
        if self.db_trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            if not self.db_user or not self.db_password:
                raise ValueError(
                    "DB_USER and DB_PASSWORD are required when DB_TRUSTED_CONNECTION is false."
                )
            parts.append(f"UID={self.db_user}")
            parts.append(f"PWD={self.db_password}")

        if self.db_trust_server_certificate:
            parts.append("TrustServerCertificate=yes")
        return ";".join(parts) + ";"

    @property
    def sqlalchemy_database_url(self) -> str:
        odbc_str = self.build_odbc_connection_string()
        return f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc_str)}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


import pytest

from app.core.config import Settings


def test_settings_build_trusted_odbc_connection_string():
    settings = Settings(
        db_server="localhost",
        db_name="GoldAI_DB",
        db_driver="ODBC Driver 18 for SQL Server",
        db_trusted_connection=True,
        db_trust_server_certificate=True,
    )
    conn_str = settings.build_odbc_connection_string()
    assert "DRIVER={ODBC Driver 18 for SQL Server}" in conn_str
    assert "SERVER=localhost" in conn_str
    assert "DATABASE=GoldAI_DB" in conn_str
    assert "Trusted_Connection=yes" in conn_str
    assert "TrustServerCertificate=yes" in conn_str


def test_settings_require_credentials_when_not_trusted():
    settings = Settings(
        db_trusted_connection=False,
        db_user="",
        db_password="",
    )
    with pytest.raises(ValueError, match="DB_USER and DB_PASSWORD are required"):
        settings.build_odbc_connection_string()


def test_cors_origin_list_parsing():
    settings = Settings(cors_origins="http://localhost:5173, http://127.0.0.1:5173 ")
    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

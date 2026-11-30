from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    timestamp_utc: datetime


class DatabaseHealthResponse(BaseModel):
    status: str
    database: str
    database_name: str
    timestamp_utc: datetime
    detail: str | None = None


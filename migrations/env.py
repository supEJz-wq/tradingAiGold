from logging.config import fileConfig

import app.models.ai  # noqa: F401  # Register Phase 3 & 4 models
import app.models.backtesting  # noqa: F401  # Register Phase 5 models
import app.models.demo_trading  # noqa: F401  # Register Phase 9 models
import app.models.market_data  # noqa: F401  # Register Phase 2 models
import app.models.risk  # noqa: F401  # Register Phase 6 models
import app.models.signals  # noqa: F401  # Register Phase 8 models
import app.models.system  # noqa: F401  # Register Phase 1 models
from alembic import context
from app.core.config import get_settings
from app.database.base import Base
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option(
    "sqlalchemy.url",
    settings.sqlalchemy_database_url.replace("%", "%%"),
)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

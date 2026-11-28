import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app.models  # noqa: F401
from app.core.config import settings
from app.core.database import Base

# No PostgreSQL cada serviço tem o seu schema (ADR 016); a tabela de versão fica nele também
SCHEMA = "auth"

config = context.config
# As migrações rodam com a role dona das tabelas (nivelo_migracao); a aplicação, com a nivelo_auth
# O configparser do Alembic interpreta "%": uma senha ou opção com "%" precisa ir escapada
URL = os.environ.get("MIGRACAO_DATABASE_URL") or settings.DATABASE_URL
config.set_main_option("sqlalchemy.url", URL.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    no_postgres = (url or "").startswith("postgresql")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema=SCHEMA if no_postgres else None,
    )
    with context.begin_transaction():
        if no_postgres:
            context.execute(f"SET search_path TO {SCHEMA}")
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        no_postgres = connection.dialect.name == "postgresql"
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema=SCHEMA if no_postgres else None,
        )
        with context.begin_transaction():
            if no_postgres:
                context.execute(f"SET search_path TO {SCHEMA}")
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

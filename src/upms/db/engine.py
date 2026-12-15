from __future__ import annotations

from sqlalchemy import URL, Engine, create_engine

from upms.config import DatabaseConfig


def database_url(config: DatabaseConfig) -> URL:
    return URL.create(
        "mysql+pymysql",
        username=config.user,
        password=config.password.value,
        host=config.host,
        port=config.port,
        database=config.name,
        query={"charset": "utf8mb4"},
    )


def create_db_engine(url: URL | str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=3600,
        pool_size=2,
        max_overflow=2,
        connect_args={"connect_timeout": 5, "read_timeout": 30, "write_timeout": 30},
    )

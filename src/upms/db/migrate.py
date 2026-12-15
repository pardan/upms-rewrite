from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from upms.config import DEFAULT_CONFIG_PATH, DEFAULT_SECRETS_PATH, load_config
from upms.db.engine import create_db_engine, database_url

PACKAGED_MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"
SOURCE_MIGRATIONS = Path(__file__).resolve().parents[3] / "migrations"
MIGRATIONS_DIR = PACKAGED_MIGRATIONS if PACKAGED_MIGRATIONS.is_dir() else SOURCE_MIGRATIONS


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    return config


def upgrade(engine: Engine, revision: str = "head") -> None:
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def downgrade(engine: Engine, revision: str) -> None:
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, revision)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="upms-migrate")
    parser.add_argument("action", choices=["upgrade", "downgrade"])
    parser.add_argument("revision", nargs="?", default="head")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--secrets", type=Path, default=DEFAULT_SECRETS_PATH)
    args = parser.parse_args(argv)

    engine = create_db_engine(
        database_url(load_config(args.config, args.secrets, service="migrate").database)
    )
    try:
        if args.action == "upgrade":
            upgrade(engine, args.revision)
        else:
            downgrade(engine, args.revision)
    finally:
        engine.dispose()


def cli() -> None:
    main(sys.argv[1:])


if __name__ == "__main__":
    cli()

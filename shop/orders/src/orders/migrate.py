"""Run database migrations: `python -m orders.migrate` (uses ORDERS_DATABASE_URL)."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config


def upgrade(database_url: str) -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.attributes["database_url"] = database_url
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    upgrade(os.environ["ORDERS_DATABASE_URL"])

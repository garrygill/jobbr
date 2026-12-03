"""Alembic environment. Run `alembic upgrade head` from backend/, or let the API/worker migrate on start."""
from alembic import context
from sqlalchemy import create_engine

from jobbr import models  # noqa: F401  (registers tables)
from jobbr.config import get_settings
from jobbr.db import Base

target_metadata = Base.metadata


def run():
    url = get_settings().db_url
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=conn.dialect.name == "sqlite", compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()

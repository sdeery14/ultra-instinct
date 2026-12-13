"""Alembic environment.

Migrations are run by ``ultra_instinct.storage.database.upgrade`` and ``downgrade``, which
pass an open connection in. Batch mode is always on: SQLite cannot alter most things in
place, so Alembic rebuilds the table (ADR-001).
"""

from alembic import context

from ultra_instinct.storage import schema

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError(
        "run migrations through ultra_instinct.storage.database, which supplies the connection"
    )

context.configure(
    connection=connection,
    target_metadata=schema.metadata,
    render_as_batch=True,
)
with context.begin_transaction():
    context.run_migrations()

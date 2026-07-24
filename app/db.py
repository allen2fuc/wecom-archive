import json

from sqlmodel import Session, SQLModel, create_engine

from app.chat_view import compute_conv_key
from app.config import settings

engine = create_engine(settings.database_url, echo=False)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    _migrate_conv_key()


def _migrate_conv_key() -> None:
    """conv_key was added after messages already existed in production - add
    the column/index if missing and backfill any rows written before it
    existed. create_all() only creates missing tables, not missing columns
    on an existing table, so this has to be done by hand."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(messages)")}
        if "conv_key" not in cols:
            conn.exec_driver_sql("ALTER TABLE messages ADD COLUMN conv_key VARCHAR")
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_messages_conv_key ON messages (conv_key)"
            )

        rows = conn.exec_driver_sql(
            "SELECT seq, roomid, from_user, to_list FROM messages WHERE conv_key IS NULL"
        ).fetchall()
        for seq, roomid, from_user, to_list_json in rows:
            to_list = json.loads(to_list_json) if to_list_json else []
            key = compute_conv_key(roomid, from_user, to_list)
            conn.exec_driver_sql(
                "UPDATE messages SET conv_key = ? WHERE seq = ?", (key, seq)
            )


def get_session():
    with Session(engine) as session:
        yield session

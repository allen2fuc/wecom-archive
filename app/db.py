import json

from sqlmodel import Session, SQLModel, create_engine

from app.chat_view import compute_conv_key, extract_searchable_content
from app.config import settings

engine = create_engine(settings.database_url, echo=False)

# msgtype values extract_searchable_content() can actually produce text for -
# used to avoid rescanning image/voice/video/system rows on every startup,
# since their content column correctly stays NULL forever.
SEARCHABLE_MSGTYPES = ("text", "file", "link")


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    _migrate_conv_key()
    _migrate_content()
    _migrate_msgtime_index()


def _migrate_msgtime_index() -> None:
    """msgtime gained index=True in models.py after the table already
    existed - create_all() won't add indexes to an existing table either."""
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_messages_msgtime ON messages (msgtime)"
        )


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


def _migrate_content() -> None:
    """Same story as conv_key: content is a search index added after rows
    already existed, so it needs a column/backfill migration by hand."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(messages)")}
        if "content" not in cols:
            conn.exec_driver_sql("ALTER TABLE messages ADD COLUMN content VARCHAR")
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_messages_content ON messages (content)"
            )

        placeholders = ",".join("?" * len(SEARCHABLE_MSGTYPES))
        rows = conn.exec_driver_sql(
            f"SELECT seq, raw_json FROM messages "
            f"WHERE content IS NULL AND msgtype IN ({placeholders})",
            SEARCHABLE_MSGTYPES,
        ).fetchall()
        for seq, raw_json_str in rows:
            raw_json = json.loads(raw_json_str) if raw_json_str else {}
            content = extract_searchable_content(raw_json)
            if content:
                conn.exec_driver_sql(
                    "UPDATE messages SET content = ? WHERE seq = ?", (content, seq)
                )


def get_session():
    with Session(engine) as session:
        yield session

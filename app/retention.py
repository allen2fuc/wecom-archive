from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, select

from app.chat_view import MEDIA_EXT
from app.config import settings
from app.models import ArchivedMessage


def cleanup_old_messages(session: Session, days: int) -> dict:
    """Delete messages (and their media files) older than `days` days."""
    cutoff_ms = int((datetime.now() - timedelta(days=days)).timestamp() * 1000)

    rows = session.execute(
        select(ArchivedMessage.seq, ArchivedMessage.msgid, ArchivedMessage.msgtype).where(
            ArchivedMessage.msgtime < cutoff_ms
        )
    ).all()

    deleted_files = 0
    for seq, msgid, msgtype in rows:
        ext = MEDIA_EXT.get(msgtype)
        if not ext:
            continue
        path = settings.media_dir / f"{seq}_{msgid}.{ext}"
        if path.exists():
            path.unlink()
            deleted_files += 1

    result = session.execute(delete(ArchivedMessage).where(ArchivedMessage.msgtime < cutoff_ms))
    session.commit()

    return {
        "days": days,
        "cutoff_ms": cutoff_ms,
        "deleted_messages": result.rowcount,
        "deleted_files": deleted_files,
    }

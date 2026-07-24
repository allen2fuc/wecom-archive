"""Groups archived messages into conversations and renders them for the Jinja2 UI.

Conversation grouping happens at write time (see compute_conv_key, used by
archive.py when inserting a row) and is stored in ArchivedMessage.conv_key,
so both queries below can group/filter/paginate in SQL instead of loading
the whole table into Python on every page view.
"""

from typing import Optional

from sqlalchemy import func
from sqlalchemy import select as sa_select
from sqlmodel import Session, select

from app.config import settings
from app.models import ArchivedMessage

MEDIA_EXT = {"image": "jpg", "voice": "amr", "video": "mp4", "file": "bin"}

LABELS = {
    "revoke": "撤回了一条消息",
    "agree": "同意存档",
    "disagree": "不同意存档",
}


def compute_conv_key(roomid: Optional[str], from_user: Optional[str], to_list: list[str]) -> str:
    if roomid:
        return roomid
    participants = sorted({p for p in [from_user, *to_list] if p})
    return "dm:" + "|".join(participants)


def extract_searchable_content(raw_json: Optional[dict]) -> Optional[str]:
    """The subset of a message that's meaningful to substring-search on."""
    data = raw_json or {}
    msgtype = data.get("msgtype")
    if msgtype == "text":
        return data.get("text", {}).get("content") or None
    if msgtype == "file":
        return data.get("file", {}).get("filename") or None
    if msgtype == "link":
        link = data.get("link", {})
        parts = [link.get("title", ""), link.get("description", "")]
        joined = " ".join(p for p in parts if p)
        return joined or None
    return None


def _preview(raw_json: Optional[dict]) -> str:
    data = raw_json or {}
    msgtype = data.get("msgtype")
    if msgtype == "text":
        return data.get("text", {}).get("content", "")[:40]
    display_labels = {"image": "[图片]", "voice": "[语音]", "video": "[视频]", "file": "[文件]"}
    return display_labels.get(msgtype, LABELS.get(msgtype, f"[{msgtype}]"))


def count_conversations(session: Session) -> int:
    return session.exec(
        select(func.count(func.distinct(ArchivedMessage.conv_key)))
    ).one()


def list_conversations_page(session: Session, offset: int, limit: int) -> list[dict]:
    """One row per conv_key (the most recent message in it), newest first."""
    row_number = (
        func.row_number()
        .over(partition_by=ArchivedMessage.conv_key, order_by=ArchivedMessage.seq.desc())
        .label("rn")
    )
    msg_count = (
        func.count().over(partition_by=ArchivedMessage.conv_key).label("msg_count")
    )
    subq = sa_select(ArchivedMessage, row_number, msg_count).subquery()

    stmt = (
        sa_select(subq)
        .where(subq.c.rn == 1)
        .order_by(subq.c.msgtime.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = session.execute(stmt).all()

    return [
        {
            "key": row.conv_key,
            "is_room": bool(row.roomid),
            "roomid": row.roomid,
            "count": row.msg_count,
            "last_msgtime": row.msgtime,
            "last_preview": _preview(row.raw_json),
        }
        for row in rows
    ]


def count_conversation_messages(session: Session, conv_key: str) -> int:
    return session.exec(
        select(func.count()).where(ArchivedMessage.conv_key == conv_key)
    ).one()


def get_conversation_messages_page(
    session: Session, conv_key: str, offset: int, limit: int
) -> list[ArchivedMessage]:
    stmt = (
        select(ArchivedMessage)
        .where(ArchivedMessage.conv_key == conv_key)
        .order_by(ArchivedMessage.seq)
        .offset(offset)
        .limit(limit)
    )
    return session.exec(stmt).all()


def _search_conditions(keyword: Optional[str], start_ms: Optional[int], end_ms: Optional[int]) -> list:
    conditions = []
    if keyword:
        conditions.append(ArchivedMessage.content.like(f"%{keyword}%"))
    if start_ms is not None:
        conditions.append(ArchivedMessage.msgtime >= start_ms)
    if end_ms is not None:
        conditions.append(ArchivedMessage.msgtime <= end_ms)
    return conditions


def count_search_results(
    session: Session, keyword: Optional[str], start_ms: Optional[int], end_ms: Optional[int]
) -> int:
    stmt = select(func.count()).select_from(ArchivedMessage)
    for cond in _search_conditions(keyword, start_ms, end_ms):
        stmt = stmt.where(cond)
    return session.exec(stmt).one()


def search_messages_page(
    session: Session,
    keyword: Optional[str],
    start_ms: Optional[int],
    end_ms: Optional[int],
    offset: int,
    limit: int,
) -> list[ArchivedMessage]:
    stmt = select(ArchivedMessage)
    for cond in _search_conditions(keyword, start_ms, end_ms):
        stmt = stmt.where(cond)
    stmt = stmt.order_by(ArchivedMessage.seq.desc()).offset(offset).limit(limit)
    return session.exec(stmt).all()


def _media_url(seq: int, msgid: Optional[str], msgtype: str) -> Optional[str]:
    ext = MEDIA_EXT.get(msgtype)
    if not ext:
        return None
    return f"{settings.root_path}/static/media/{seq}_{msgid}.{ext}"


def render_message(msg: ArchivedMessage) -> dict:
    data = msg.raw_json or {}
    msgtype = data.get("msgtype")

    if msgtype == "text":
        display = {"kind": "text", "text": data.get("text", {}).get("content", "")}
    elif msgtype in ("image", "voice", "video"):
        display = {"kind": msgtype, "url": _media_url(msg.seq, msg.msgid, msgtype)}
    elif msgtype == "file":
        filename = data.get("file", {}).get("filename", "文件")
        display = {"kind": "file", "url": _media_url(msg.seq, msg.msgid, msgtype), "filename": filename}
    elif msgtype == "link":
        link = data.get("link", {})
        display = {
            "kind": "link",
            "title": link.get("title", ""),
            "desc": link.get("description", ""),
            "url": link.get("link_url", ""),
        }
    elif msgtype in LABELS:
        display = {"kind": "system", "text": LABELS[msgtype]}
    else:
        display = {"kind": "unknown", "label": msgtype}

    return {
        "seq": msg.seq,
        "from_user": msg.from_user,
        "msgtime": msg.msgtime,
        "msgtype": msgtype,
        "display": display,
    }

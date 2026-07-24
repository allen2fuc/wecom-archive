"""Groups archived messages into conversations and renders them for the Jinja2 UI."""

from collections import defaultdict
from typing import Optional

from sqlmodel import Session, select

from app.models import ArchivedMessage

MEDIA_EXT = {"image": "jpg", "voice": "amr", "video": "mp4", "file": "bin"}

LABELS = {
    "revoke": "撤回了一条消息",
    "agree": "同意存档",
    "disagree": "不同意存档",
}


def conversation_key(msg: ArchivedMessage) -> str:
    if msg.roomid:
        return msg.roomid
    to_list = msg.to_list or []
    participants = sorted({p for p in [msg.from_user, *to_list] if p})
    return "dm:" + "|".join(participants)


def _preview(msg: ArchivedMessage) -> str:
    data = msg.raw_json or {}
    msgtype = data.get("msgtype")
    if msgtype == "text":
        return data.get("text", {}).get("content", "")[:40]
    display_labels = {"image": "[图片]", "voice": "[语音]", "video": "[视频]", "file": "[文件]"}
    return display_labels.get(msgtype, LABELS.get(msgtype, f"[{msgtype}]"))


def list_conversations(session: Session) -> list[dict]:
    all_messages = session.exec(select(ArchivedMessage)).all()
    groups: dict[str, list[ArchivedMessage]] = defaultdict(list)
    for m in all_messages:
        groups[conversation_key(m)].append(m)

    conversations = []
    for key, msgs in groups.items():
        msgs.sort(key=lambda m: m.seq)
        last = msgs[-1]
        conversations.append(
            {
                "key": key,
                "is_room": bool(last.roomid),
                "roomid": last.roomid,
                "count": len(msgs),
                "last_msgtime": last.msgtime,
                "last_preview": _preview(last),
            }
        )
    conversations.sort(key=lambda c: c["last_msgtime"] or 0, reverse=True)
    return conversations


def _media_url(seq: int, msgid: Optional[str], msgtype: str) -> Optional[str]:
    ext = MEDIA_EXT.get(msgtype)
    if not ext:
        return None
    return f"/static/media/{seq}_{msgid}.{ext}"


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

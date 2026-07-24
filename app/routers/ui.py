from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app.chat_view import conversation_key, list_conversations, render_message
from app.db import get_session
from app.models import ArchivedMessage

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def _fmt_time(ms) -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


@router.get("/ui", response_class=HTMLResponse)
def ui_rooms(request: Request, session: Session = Depends(get_session)):
    conversations = list_conversations(session)
    for c in conversations:
        c["last_time_str"] = _fmt_time(c["last_msgtime"])
    return templates.TemplateResponse(
        request, "rooms.html", {"conversations": conversations}
    )


@router.get("/ui/chat/{key}", response_class=HTMLResponse)
def ui_chat(key: str, request: Request, session: Session = Depends(get_session)):
    all_messages = session.exec(select(ArchivedMessage)).all()
    filtered = [m for m in all_messages if conversation_key(m) == key]
    filtered.sort(key=lambda m: m.seq)

    rendered = []
    for m in filtered:
        r = render_message(m)
        r["time_str"] = _fmt_time(m.msgtime)
        rendered.append(r)

    return templates.TemplateResponse(
        request, "chat.html", {"messages": rendered, "key": key}
    )

import math
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app.chat_view import (
    count_conversation_messages,
    count_conversations,
    get_conversation_messages_page,
    list_conversations_page,
    render_message,
)
from app.db import get_session

router = APIRouter()
templates = Jinja2Templates(directory="templates")

ROOMS_PAGE_SIZE = 30
CHAT_PAGE_SIZE = 50


def _fmt_time(ms) -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


@router.get("/ui", response_class=HTMLResponse)
def ui_rooms(
    request: Request,
    session: Session = Depends(get_session),
    page: int = Query(1, ge=1),
):
    total = count_conversations(session)
    total_pages = max(1, math.ceil(total / ROOMS_PAGE_SIZE))
    page = min(page, total_pages)

    conversations = list_conversations_page(session, (page - 1) * ROOMS_PAGE_SIZE, ROOMS_PAGE_SIZE)
    for c in conversations:
        c["last_time_str"] = _fmt_time(c["last_msgtime"])

    return templates.TemplateResponse(
        request,
        "rooms.html",
        {"conversations": conversations, "page": page, "total_pages": total_pages},
    )


@router.get("/ui/chat/{key}", response_class=HTMLResponse)
def ui_chat(
    key: str,
    request: Request,
    session: Session = Depends(get_session),
    page: int = Query(None, ge=1),
):
    total = count_conversation_messages(session, key)
    total_pages = max(1, math.ceil(total / CHAT_PAGE_SIZE))
    # Default to the last page so a fresh visit shows the most recent messages.
    page = min(page, total_pages) if page is not None else total_pages

    messages = get_conversation_messages_page(session, key, (page - 1) * CHAT_PAGE_SIZE, CHAT_PAGE_SIZE)

    rendered = []
    for m in messages:
        r = render_message(m)
        r["time_str"] = _fmt_time(m.msgtime)
        rendered.append(r)

    return templates.TemplateResponse(
        request,
        "chat.html",
        {"messages": rendered, "key": key, "page": page, "total_pages": total_pages},
    )

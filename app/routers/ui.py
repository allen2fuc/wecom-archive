import math
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app.chat_view import (
    count_conversation_messages,
    count_conversations,
    count_search_results,
    get_conversation_messages_page,
    list_conversations_page,
    render_message,
    search_messages_page,
)
from app.config import settings
from app.db import get_session

router = APIRouter()
templates = Jinja2Templates(directory="templates")
templates.env.globals["ROOT_PATH"] = settings.root_path

ROOMS_PAGE_SIZE = 30
CHAT_PAGE_SIZE = 50
SEARCH_PAGE_SIZE = 50


def _fmt_time(ms) -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def _parse_local_dt(value: str) -> Optional[int]:
    """Parse an <input type="datetime-local"> value ("2026-07-24T10:00") into
    a Unix ms timestamp, interpreted in the server's local time (matching how
    msgtime is displayed via _fmt_time)."""
    if not value:
        return None
    try:
        return int(datetime.fromisoformat(value).timestamp() * 1000)
    except ValueError:
        return None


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


@router.get("/ui/search", response_class=HTMLResponse)
def ui_search(
    request: Request,
    session: Session = Depends(get_session),
    q: str = "",
    start: str = "",
    end: str = "",
    page: int = Query(1, ge=1),
):
    start_ms = _parse_local_dt(start)
    end_ms = _parse_local_dt(end)
    has_query = bool(q or start_ms is not None or end_ms is not None)

    results = []
    total = 0
    total_pages = 1
    if has_query:
        total = count_search_results(session, q or None, start_ms, end_ms)
        total_pages = max(1, math.ceil(total / SEARCH_PAGE_SIZE))
        page = min(page, total_pages)

        messages = search_messages_page(
            session, q or None, start_ms, end_ms, (page - 1) * SEARCH_PAGE_SIZE, SEARCH_PAGE_SIZE
        )
        for m in messages:
            r = render_message(m)
            r["time_str"] = _fmt_time(m.msgtime)
            r["conv_key"] = m.conv_key
            results.append(r)

    return templates.TemplateResponse(
        request,
        "search.html",
        {
            "results": results,
            "q": q,
            "start": start,
            "end": end,
            "has_query": has_query,
            "total": total,
            "page": page,
            "total_pages": total_pages,
        },
    )

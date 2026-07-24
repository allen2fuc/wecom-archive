from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlmodel import Session, select

from app.archive import run_sync
from app.db import get_session
from app.models import ArchivedMessage, SyncState
from app.retention import cleanup_old_messages
import logging
import time
router = APIRouter()

logger = logging.getLogger(__name__)

@router.post("/sync")
def sync(request: Request, session: Session = Depends(get_session)):
    # 计算耗时
    start_time = time.time()
    try:
        # Serialize access to the single shared sdk instance - the vendor
        # SDK isn't safe for concurrent calls from multiple threads.
        with request.app.state.sdk_lock:
            return run_sync(session, request.app.state.sdk)
    except Exception as e:
        logger.error(f"Sync failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        end_time = time.time()
        logger.info(f"Sync completed in {end_time - start_time} seconds")


@router.get("/messages", response_model=list[ArchivedMessage])
def list_messages(
    session: Session = Depends(get_session),
    limit: int = Query(50, le=500),
    offset: int = 0,
    roomid: Optional[str] = None,
    from_user: Optional[str] = None,
):
    stmt = select(ArchivedMessage)
    if roomid:
        stmt = stmt.where(ArchivedMessage.roomid == roomid)
    if from_user:
        stmt = stmt.where(ArchivedMessage.from_user == from_user)
    stmt = stmt.order_by(ArchivedMessage.seq.desc()).offset(offset).limit(limit)
    return session.exec(stmt).all()


@router.get("/messages/{seq}", response_model=ArchivedMessage)
def get_message(seq: int, session: Session = Depends(get_session)):
    msg = session.get(ArchivedMessage, seq)
    if not msg:
        raise HTTPException(status_code=404, detail="not found")
    return msg


@router.get("/status")
def status(session: Session = Depends(get_session)):
    state = session.get(SyncState, 1)
    return {"last_seq": state.last_seq if state else 0}


@router.post("/cleanup")
def cleanup(days: int = Query(..., gt=0), session: Session = Depends(get_session)):
    try:
        return cleanup_old_messages(session, days)
    except Exception as e:
        logger.error(f"Cleanup failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

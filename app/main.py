from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import init_db
from app.routers import messages, ui


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="WeCom Chat Archive", lifespan=lifespan)
app.include_router(messages.router, prefix="/api", tags=["messages"])
app.include_router(ui.router, tags=["ui"])
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/health")
def health():
    return {"status": "ok"}

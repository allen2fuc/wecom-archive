import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import init_db
from app.routers import messages, ui
from app.wecom_sdk import WeComFinanceSDK


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    settings.media_dir.mkdir(parents=True, exist_ok=True)

    # Load the vendored .so exactly once here, at startup, in a single-threaded
    # context. Its statically-linked libstdc++ runs C++ static initializers on
    # every dlopen(); reloading it per-request from FastAPI's threadpool
    # crashes (SIGABRT inside std::locale::_Impl::_M_install_facet -> free()).
    # The vendor also documents the sdk instance itself as not safe for
    # concurrent use, so sdk_lock serializes calls across requests.
    app.state.sdk = WeComFinanceSDK(settings.so_path, settings.corpid, settings.secret)
    app.state.sdk_lock = threading.Lock()
    try:
        yield
    finally:
        app.state.sdk.close()


app = FastAPI(title="WeCom Chat Archive", lifespan=lifespan)
app.include_router(messages.router, prefix="/api", tags=["messages"])
app.include_router(ui.router, tags=["ui"])
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/health")
def health():
    return {"status": "ok"}

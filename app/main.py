import threading

from app.config import settings
from app.wecom_sdk import WeComFinanceSDK, preload_library

# Must happen before importing anything below that pulls in SQLAlchemy/
# SQLModel (which imports greenlet). The vendored .so statically links
# libstdc++ and runs C++ static initializers on dlopen(); if greenlet has
# already been imported by then, those initializers corrupt the heap and
# crash (SIGSEGV inside std::locale::_Impl::_M_install_facet -> free()).
# Confirmed by bisecting imports and inspecting the crash core dump with gdb.
# Do not let a formatter/isort reorder these imports.
preload_library(settings.so_path)

from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.db import init_db  # noqa: E402
from app.routers import messages, ui  # noqa: E402
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s:%(lineno)d - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    settings.media_dir.mkdir(parents=True, exist_ok=True)

    # One shared sdk instance for the process lifetime. The vendor docs say
    # the sdk isn't safe for concurrent calls from multiple threads, so
    # sdk_lock serializes access across requests (FastAPI runs sync `def`
    # endpoints in a threadpool).
    app.state.sdk = WeComFinanceSDK(settings.so_path, settings.corpid, settings.secret)
    app.state.sdk_lock = threading.Lock()
    try:
        yield
    finally:
        app.state.sdk.close()


app = FastAPI(title="WeCom Chat Archive", lifespan=lifespan)
app.include_router(messages.router, prefix=f"{settings.root_path}/api", tags=["messages"])
app.include_router(ui.router, prefix=settings.root_path, tags=["ui"])
app.mount(f"{settings.root_path}/static", StaticFiles(directory="static"), name="static")


@app.get(f"{settings.root_path}/health")
def health():
    return {"status": "ok"}

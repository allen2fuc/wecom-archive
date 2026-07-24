"""ctypes bindings for Tencent's WeWorkFinanceSdk_C (会话内容存档 C SDK).

The vendored .so at sdk/C_sdk/libWeWorkFinanceSdk_C.so is built for Linux
x86_64 only (Tencent does not ship a macOS/arm64 build). ctypes.CDLL() will
raise OSError on any other platform - this module must run on the target
Linux server/container, not on a Mac dev machine.

IMPORTANT - import-order hazard: the .so statically links libstdc++ and runs
C++ static initializers (std::ios_base::Init) on dlopen(). If `greenlet`
(pulled in by SQLAlchemy/SQLModel) has already been imported anywhere in the
process by that point, those initializers crash with SIGSEGV/"free(): invalid
pointer" inside std::locale::_Impl::_M_install_facet - confirmed by bisecting
imports and by gdb on the core dump. greenlet's stack-switching corrupts
state that libstdc++'s magic-static guards rely on. The fix is load order,
not code: call preload_library() before anything that imports sqlmodel/
sqlalchemy/greenlet - see the top of app/main.py. Once dlopen has completed
once, later WeComFinanceSDK(...) construction (NewSdk/Init) is safe even
after greenlet is loaded, and repeat calls reuse the cached handle below
instead of dlopen-ing again.
"""

import ctypes
from pathlib import Path

_lib_cache: dict[str, ctypes.CDLL] = {}


def preload_library(so_path: Path) -> None:
    """Load the .so now, before greenlet/sqlalchemy get imported. Call this
    as the very first thing in the app's entrypoint - see app/main.py."""
    _get_lib(so_path)


def _get_lib(so_path: Path):
    key = str(so_path)
    lib = _lib_cache.get(key)
    if lib is not None:
        return lib
    lib = _configure(ctypes.CDLL(key))
    _lib_cache[key] = lib
    return lib


class Slice(ctypes.Structure):
    _fields_ = [("buf", ctypes.c_void_p), ("len", ctypes.c_int)]


class MediaData(ctypes.Structure):
    _fields_ = [
        ("outindexbuf", ctypes.c_void_p),
        ("out_len", ctypes.c_int),
        ("data", ctypes.c_void_p),
        ("data_len", ctypes.c_int),
        ("is_finish", ctypes.c_int),
    ]


def _slice_bytes(slice_ptr) -> bytes:
    s = slice_ptr.contents
    return ctypes.string_at(s.buf, s.len) if s.buf else b""


def _configure(lib):
    lib.NewSdk.restype = ctypes.c_void_p

    lib.Init.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.Init.restype = ctypes.c_int

    lib.GetChatData.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_uint,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.POINTER(Slice),
    ]
    lib.GetChatData.restype = ctypes.c_int

    lib.DecryptData.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(Slice)]
    lib.DecryptData.restype = ctypes.c_int

    lib.GetMediaData.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.POINTER(MediaData),
    ]
    lib.GetMediaData.restype = ctypes.c_int

    lib.NewSlice.restype = ctypes.POINTER(Slice)
    lib.FreeSlice.argtypes = [ctypes.POINTER(Slice)]

    lib.NewMediaData.restype = ctypes.POINTER(MediaData)
    lib.FreeMediaData.argtypes = [ctypes.POINTER(MediaData)]

    lib.DestroySdk.argtypes = [ctypes.c_void_p]

    return lib


class WeComFinanceSDK:
    def __init__(self, so_path: Path, corpid: str, secret: str):
        self._lib = _get_lib(so_path)
        self._sdk = self._lib.NewSdk()
        ret = self._lib.Init(self._sdk, corpid.encode(), secret.encode())
        if ret != 0:
            raise RuntimeError(f"SDK Init failed, ret={ret}")

    def get_chat_data(self, seq: int, limit: int, timeout: int) -> bytes:
        chat_slice = self._lib.NewSlice()
        try:
            ret = self._lib.GetChatData(self._sdk, seq, limit, b"", b"", timeout, chat_slice)
            if ret != 0:
                raise RuntimeError(f"GetChatData failed, ret={ret}")
            return _slice_bytes(chat_slice)
        finally:
            self._lib.FreeSlice(chat_slice)

    def decrypt_data(self, aes_key: bytes, encrypt_chat_msg: str) -> bytes:
        # aes_key is the RSA-decrypted encrypt_random_key (done by the caller,
        # this SDK function only performs the AES decrypt of the message body).
        msg_slice = self._lib.NewSlice()
        try:
            ret = self._lib.DecryptData(aes_key, encrypt_chat_msg.encode(), msg_slice)
            if ret != 0:
                raise RuntimeError(f"DecryptData failed, ret={ret}")
            return _slice_bytes(msg_slice)
        finally:
            self._lib.FreeSlice(msg_slice)

    def get_media_data(self, sdkfileid: str, save_path: Path, timeout: int) -> None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        index = b""
        with open(save_path, "wb") as f:
            while True:
                media_ptr = self._lib.NewMediaData()
                try:
                    ret = self._lib.GetMediaData(
                        self._sdk, index, sdkfileid.encode(), b"", b"", timeout, media_ptr
                    )
                    if ret != 0:
                        raise RuntimeError(f"GetMediaData failed, ret={ret}")
                    m = media_ptr.contents
                    f.write(ctypes.string_at(m.data, m.data_len))
                    index = ctypes.string_at(m.outindexbuf, m.out_len)
                    finished = bool(m.is_finish)
                finally:
                    self._lib.FreeMediaData(media_ptr)
                if finished:
                    return

    def close(self) -> None:
        self._lib.DestroySdk(self._sdk)

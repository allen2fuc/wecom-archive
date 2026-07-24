"""ctypes bindings for Tencent's WeWorkFinanceSdk_C (会话内容存档 C SDK).

The vendored .so at sdk/C_sdk/libWeWorkFinanceSdk_C.so is built for Linux
x86_64 only (Tencent does not ship a macOS/arm64 build). ctypes.CDLL() will
raise OSError on any other platform - this module must run on the target
Linux server/container, not on a Mac dev machine.
"""

import ctypes
from pathlib import Path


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


class WeComFinanceSDK:
    def __init__(self, so_path: Path, corpid: str, secret: str):
        self._lib = self._load(so_path)
        self._sdk = self._lib.NewSdk()
        ret = self._lib.Init(self._sdk, corpid.encode(), secret.encode())
        if ret != 0:
            raise RuntimeError(f"SDK Init failed, ret={ret}")

    @staticmethod
    def _load(so_path: Path):
        lib = ctypes.CDLL(str(so_path))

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

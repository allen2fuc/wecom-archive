import base64
import json
import logging

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from sqlmodel import Session

from app.chat_view import compute_conv_key, extract_searchable_content
from app.config import settings
from app.models import ArchivedMessage, SyncState
from app.wecom_sdk import WeComFinanceSDK

logger = logging.getLogger(__name__)

MEDIA_EXT = {"image": "jpg", "voice": "amr", "video": "mp4", "file": "bin"}


def _load_private_key():
    with open(settings.private_key_path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def _rsa_decrypt_key(private_key, encrypt_random_key_b64: str) -> bytes:
    # Each message ships its own AES key, RSA-encrypted with the public key
    # uploaded to the WeCom admin console. It must be decrypted per-message -
    # keys are not reusable across messages.
    encrypted = base64.b64decode(encrypt_random_key_b64)
    return private_key.decrypt(encrypted, padding.PKCS1v15())


def _get_last_seq(session: Session) -> int:
    state = session.get(SyncState, 1)
    return state.last_seq if state else 0


def _save_last_seq(session: Session, seq: int) -> None:
    state = session.get(SyncState, 1)
    if state is None:
        state = SyncState(id=1, last_seq=seq)
    else:
        state.last_seq = seq
    session.add(state)
    session.commit()


def _process_message(sdk: WeComFinanceSDK, private_key, session: Session, item: dict) -> None:
    seq = item["seq"]
    aes_key = _rsa_decrypt_key(private_key, item["encrypt_random_key"])
    plain = sdk.decrypt_data(aes_key, item["encrypt_chat_msg"])
    msg = json.loads(plain)

    from_user = msg.get("from")
    to_list = msg.get("tolist", [])
    roomid = msg.get("roomid")

    # merge (not add) so a retry after a partial failure - e.g. the media
    # download below raising before the seq cursor gets saved - overwrites
    # the existing row instead of hitting a UNIQUE constraint on seq.
    session.merge(
        ArchivedMessage(
            seq=seq,
            msgid=msg.get("msgid"),
            action=msg.get("action"),
            from_user=from_user,
            to_list=to_list,
            roomid=roomid,
            conv_key=compute_conv_key(roomid, from_user, to_list),
            msgtime=msg.get("msgtime"),
            msgtype=msg.get("msgtype"),
            raw_json=msg,
            content=extract_searchable_content(msg),
        )
    )
    session.commit()

    msgtype = msg.get("msgtype")
    if msgtype in MEDIA_EXT:
        sdkfileid = msg.get(msgtype, {}).get("sdkfileid")
        if sdkfileid:
            save_path = settings.media_dir / f"{seq}_{msg.get('msgid')}.{MEDIA_EXT[msgtype]}"
            try:
                sdk.get_media_data(sdkfileid, save_path, settings.timeout_sec)
            except Exception:
                # Don't let a media download failure block the seq cursor
                # from advancing - the message metadata is already saved,
                # and this exact file can't be retried without redoing the
                # whole message (sdkfileid tokens expire), so log and move on.
                logger.exception(f"GetMediaData failed for seq={seq}, sdkfileid={sdkfileid}")


def run_sync(session: Session, sdk: WeComFinanceSDK) -> dict:
    """Pull new messages from the last saved seq cursor until caught up.

    `sdk` must be the single long-lived instance created at app startup (see
    app/wecom_sdk.py's module docstring for why: greenlet must not be
    imported before the .so is first loaded, and the vendor also documents
    the sdk instance itself as unsafe for concurrent calls).
    """
    private_key = _load_private_key()
    total = 0
    while True:
        seq = _get_last_seq(session)
        raw = sdk.get_chat_data(seq, settings.pull_limit, settings.timeout_sec)
        resp = json.loads(raw)
        if resp.get("errcode") != 0:
            raise RuntimeError(f"GetChatData error: {resp}")

        chatdata = resp.get("chatdata", [])
        for item in chatdata:
            _process_message(sdk, private_key, session, item)
            _save_last_seq(session, item["seq"])
        total += len(chatdata)

        if len(chatdata) < settings.pull_limit:
            break

    return {"pulled": total, "last_seq": _get_last_seq(session)}

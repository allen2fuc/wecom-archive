from typing import Optional

from typing import Annotated
from sqlmodel import Field, SQLModel, Column, String, JSON, Integer


class ArchivedMessage(SQLModel, table=True):
    __tablename__ = "messages"

    seq: Annotated[int, Field(sa_column=Column(Integer, primary_key=True, comment="序号"))]
    msgid: Annotated[Optional[str], Field(default=None, sa_column=Column(String, index=True, nullable=True, comment="消息ID"))]
    action: Annotated[Optional[str], Field(default=None, sa_column=Column(String, nullable=True, comment="操作类型"))]
    from_user: Annotated[Optional[str], Field(default=None, sa_column=Column(String, nullable=True, comment="发送者用户ID"))]
    to_list: Annotated[list[str], Field(default_factory=list, sa_column=Column(JSON, nullable=True, comment="接收者列表"))]
    roomid: Annotated[Optional[str], Field(default=None, sa_column=Column(String, nullable=True, comment="聊天室ID"))]
    conv_key: Annotated[Optional[str], Field(default=None, sa_column=Column(String, index=True, nullable=True, comment="会话分组key，群聊=roomid，私聊=参与者拼接"))]
    msgtime: Annotated[Optional[int], Field(default=None, sa_column=Column(Integer, index=True, nullable=True, comment="消息时间"))]
    msgtype: Annotated[Optional[str], Field(default=None, sa_column=Column(String, nullable=True, comment="消息类型"))]
    raw_json: Annotated[Optional[dict], Field(default=None, sa_column=Column(JSON, nullable=True, comment="原始消息JSON"))]
    content: Annotated[Optional[str], Field(default=None, sa_column=Column(String, index=True, nullable=True, comment="可搜索的文本内容(文字/文件名/链接标题等)"))]


class SyncState(SQLModel, table=True):
    __tablename__ = "sync_state"

    id: Annotated[int, Field(sa_column=Column(Integer, primary_key=True, default=1, comment="ID"))]
    last_seq: Annotated[int, Field(sa_column=Column(Integer, nullable=False, default=0, comment="最后序号"))]

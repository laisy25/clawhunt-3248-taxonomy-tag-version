"""请求体模型：只在 API 边界做形状校验，业务规则留在 service 里。"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class TagCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    definition: str | None = Field(default=None, max_length=2000)
    parent_id: uuid.UUID | None = None
    aliases: list[str] = Field(default_factory=list, max_length=20)


class TagUpdate(BaseModel):
    """部分更新：只传要改的字段；``expected_version`` 用于乐观并发控制。"""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    definition: str | None = Field(default=None, max_length=2000)
    parent_id: uuid.UUID | None = None
    aliases: list[str] | None = Field(default=None, max_length=20)
    expected_version: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=200)


class TagRevert(BaseModel):
    to_version: int = Field(ge=1)
    expected_version: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=200)

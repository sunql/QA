"""通用字典配置 API（2026-12-02）。

  GET    /api/v1/dictionaries/{dictType}/items   读启用项（登录用户）；
                                                 admin 传 includeDisabled=true 拿全量
  POST   /api/v1/dictionaries/{dictType}/items   新增项（admin）
  PUT    /api/v1/dictionaries/items/{itemId}     改项（admin）
  DELETE /api/v1/dictionaries/items/{itemId}     删项（admin）

路由挂载：app.include_router(dictionaries.router, prefix="/api/v1/dictionaries", ...)
—— **main.py 与 _testapp.py 都要挂**（双注册，既有红线）。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getAdminOnlyActor, getCurrentUser, getDb
from app.schemas.dictionary import (
    DictionaryItemCreate,
    DictionaryItemList,
    DictionaryItemRead,
    DictionaryItemUpdate,
)
from app.services.dictionary_service import DictionaryService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dictionaries"])


def _svc() -> DictionaryService:
    return DictionaryService()


@router.get("/{dict_type}/items", response_model=DictionaryItemList)
async def listDictionaryItems(
    dict_type: str,
    include_disabled: bool = Query(default=False, alias="includeDisabled"),
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemList:
    """列出某字典类型的项（按 sortOrder 升序）。

    默认只回**启用项**（下拉消费方契约不变）；admin 传
    ``includeDisabled=true`` 拿全量（配置页需要看到禁用项才能重新启用）。
    非 admin 传了该参数也只回启用项——防信息泄露最小化。
    """
    isAdmin = "admin" in (_user.roles or ())
    onlyEnabled = not (include_disabled and isAdmin)
    rows = await _svc().listItems(
        session, dictType=dict_type, onlyEnabled=onlyEnabled
    )
    return DictionaryItemList(
        items=[DictionaryItemRead.model_validate(r) for r in rows]
    )


@router.post("/{dict_type}/items", response_model=DictionaryItemRead, status_code=201)
async def createDictionaryItem(
    dict_type: str,
    dto: DictionaryItemCreate,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemRead:
    """新增字典项（admin）。"""
    row = await _svc().createItem(
        session, dictType=dict_type, dto=dto, actor=_admin.userId
    )
    await session.commit()
    return DictionaryItemRead.model_validate(row)


@router.put("/items/{item_id}", response_model=DictionaryItemRead)
async def updateDictionaryItem(
    item_id: int,
    dto: DictionaryItemUpdate,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> DictionaryItemRead:
    """改字典项（admin）；code/dictType 不可改。"""
    row = await _svc().updateItem(
        session, itemId=item_id, dto=dto, actor=_admin.userId
    )
    await session.commit()
    return DictionaryItemRead.model_validate(row)


@router.delete("/items/{item_id}", status_code=204)
async def deleteDictionaryItem(
    item_id: int,
    _admin: CurrentUser = Depends(getAdminOnlyActor),
    session: AsyncSession = Depends(getDb),
) -> None:
    """删字典项（admin）。"""
    await _svc().deleteItem(session, itemId=item_id, actor=_admin.userId)
    await session.commit()

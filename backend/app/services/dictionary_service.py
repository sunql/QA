"""通用字典配置 service（2026-12-02）。

字典表是**运行时 SSOT**：文档类型等可选取值的权威清单。
service 层不做业务语义判断，只保证「唯一约束 + 启用过滤 + 存在性」。
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DocumentType
from app.domain.exceptions import ConflictError, NotFoundError
from app.models.dictionary_models import SystemDictionary, SystemDictionaryItem
from app.schemas.dictionary import (
    DictionaryItemCreate,
    DictionaryItemUpdate,
)

logger = logging.getLogger(__name__)


class DictionaryService:
    """字典类型与字典项的读写。"""

    async def listDictTypes(self, session: AsyncSession) -> list[SystemDictionary]:
        result = await session.execute(
            select(SystemDictionary)
            .where(SystemDictionary.enabled.is_(True))
            .order_by(SystemDictionary.dict_type)
        )
        return list(result.scalars().all())

    async def listItems(
        self,
        session: AsyncSession,
        *,
        dictType: str,
        onlyEnabled: bool = True,
    ) -> list[SystemDictionaryItem]:
        stmt = select(SystemDictionaryItem).where(
            SystemDictionaryItem.dict_type == dictType
        )
        if onlyEnabled:
            stmt = stmt.where(SystemDictionaryItem.enabled.is_(True))
        result = await session.execute(
            stmt.order_by(
                SystemDictionaryItem.sort_order, SystemDictionaryItem.id
            )
        )
        return list(result.scalars().all())

    async def getItem(
        self, session: AsyncSession, *, itemId: int
    ) -> SystemDictionaryItem:
        row = await session.get(SystemDictionaryItem, itemId)
        if row is None:
            raise NotFoundError(f"字典项不存在：{itemId}")
        return row

    async def createItem(
        self,
        session: AsyncSession,
        *,
        dictType: str,
        dto: DictionaryItemCreate,
        actor: str,
    ) -> SystemDictionaryItem:
        # 规范化（strip+upper）后再做唯一性比对与落库——与文档类型门
        # （ensureDocumentTypeInDictionary）同口径，避免「SOP 」绕过唯一约束。
        itemCode = dto.item_code.strip().upper()
        exists = (
            await session.execute(
                select(SystemDictionaryItem).where(
                    SystemDictionaryItem.dict_type == dictType,
                    SystemDictionaryItem.item_code == itemCode,
                )
            )
        ).scalars().first()
        if exists is not None:
            raise ConflictError(f"字典项已存在：{dictType}/{itemCode}")
        row = SystemDictionaryItem(
            dict_type=dictType,
            item_code=itemCode,
            item_name=dto.item_name,
            sort_order=dto.sort_order,
            enabled=True,
            remark=dto.remark,
        )
        session.add(row)
        try:
            await session.flush()
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError(
                f"字典项已存在：{dictType}/{itemCode}"
            ) from exc
        logger.info(
            "dictionary item created: %s/%s by %s", dictType, itemCode, actor
        )
        return row

    async def updateItem(
        self,
        session: AsyncSession,
        *,
        itemId: int,
        dto: DictionaryItemUpdate,
        actor: str,
    ) -> SystemDictionaryItem:
        row = await self.getItem(session, itemId=itemId)
        # 不可变字段：item_code / dict_type 不可改（引用它们的数据会断裂）
        if dto.item_name is not None:
            row.item_name = dto.item_name
        if dto.sort_order is not None:
            row.sort_order = dto.sort_order
        if dto.enabled is not None:
            row.enabled = dto.enabled
        if dto.remark is not None:
            row.remark = dto.remark
        await session.flush()
        logger.info("dictionary item updated: %s by %s", itemId, actor)
        return row

    async def deleteItem(
        self, session: AsyncSession, *, itemId: int, actor: str
    ) -> None:
        row = await self.getItem(session, itemId=itemId)
        await session.delete(row)
        await session.flush()
        logger.info("dictionary item deleted: %s by %s", itemId, actor)

    async def isAllowedDocumentType(
        self, session: AsyncSession, *, code: str
    ) -> bool:
        """文档类型是否在字典内且启用（写入门）。"""
        normalized = (code or "").strip().upper()
        if not normalized:
            return False
        found = (
            await session.execute(
                select(SystemDictionaryItem.id).where(
                    SystemDictionaryItem.dict_type == "DOCUMENT_TYPE",
                    SystemDictionaryItem.item_code == normalized,
                    SystemDictionaryItem.enabled.is_(True),
                )
            )
        ).scalars().first()
        return found is not None


async def ensureDocumentTypeInDictionary(
    session: AsyncSession, document_type: str | None, *, default: str = "OTHER"
) -> str:
    """文档类型字典门（四条写路径共用：POST / PUT / 同步 upload / upload-async）。

    规范化（strip+upper）→ 查字典 enabled 项；字典没有（或未启用）⇒ 400
    「文档类型未配置：X」。字典有、枚举白名单没有 ⇒ 允许但 warning（提醒同步
    枚举/前端）。返回规范化后的类型字符串。

    HTTP 耦合说明：本函数**有意**直接抛 ``fastapi.HTTPException``——它是
    API 边界校验（与 ``document_receive`` 的先例一致），不是业务语义判断。
    """
    normalized = (document_type or default).strip().upper()
    if not await DictionaryService().isAllowedDocumentType(session, code=normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文档类型未配置：{normalized}",
        )
    if normalized not in {t.value for t in DocumentType}:
        logger.warning(
            "文档类型 %s 在字典但不在已知白名单（DocumentType），"
            "请评估是否同步枚举与前端下拉",
            normalized,
        )
    return normalized

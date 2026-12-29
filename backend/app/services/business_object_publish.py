"""业务对象**发布指针**与发布状态派生（UI-B03 · V1.3 NAV）。

## 权威来源

``business_object.published_release_id`` → ``semantic_release.status``。

指针列由**发布写路径**（``SemanticReleaseService.activate``）写入；
读侧**只读指针**，**绝不**用「对象是否出现在 ACTIVE manifest 里」推导发布状态
（那条路既会漏也会留：发布后才建的对象不在旧快照里、已删对象仍在历史快照里）。

## 状态派生表（**唯一**映射，不新造生命周期）

发布状态的取值**全部来自既有** ``semantic_release.status``
（``DRAFT / VALIDATED / ACTIVE / ARCHIVED``）；下表把它们**映射**到既有卡片
语义（``ui03.objectStatus.*``），是**呈现映射**，不是新状态机。

| ``semantic_release.status`` | 对外 ``publishStatus`` | 卡片文案（既有 i18n key） | 语义 |
|---|---|---|---|
| ``ACTIVE``      | ``PUBLISHED`` | ``ui03.objectStatus.PUBLISHED``（已发布）   | 该对象在**当前生效**的发布里 |
| ``ARCHIVED``    | ``ARCHIVED``  | ``ui03.objectStatus.ARCHIVED``（已归档）    | 它所属的发布已被下线/顶替 |
| ``VALIDATED``   | ``PENDING``   | ``ui03.objectStatus.PENDING``（待维护）     | 已校验待激活（指针只在激活时写 ⇒ 实际不可达，保留兜底） |
| ``DRAFT``       | ``DRAFT``     | ``ui03.objectStatus.DRAFT``（草稿）         | 草稿态（指针只在激活时写 ⇒ 实际不可达，保留兜底） |
| 指针为空        | ``null``      | 卡片回退 ``nav05.objectCard.pending``        | **从未发布 / 未知**（不得回落成「已发布」） |

⚠️ 指针为空的行是**未知**，不是「未发布」也不是「已发布」⇒ 展示层按既有
「待维护」回退，不猜测。

## 写入路径

``activate(release)`` 成功（状态机走到 ACTIVE）时，把该发布 manifest 里的
业务对象逐个指向该发布：

```
UPDATE business_object SET published_release_id = <release.id>
WHERE code IN (<manifest.businessObjects[].code>)
```

- 同一事务内完成（与状态迁移一起提交）⇒ 不会出现「已 ACTIVE 但指针没写」的中间态；
- 激活失败路径（闸门 / 基线漂移 / 影响未知）**不写**指针；
- 归档（``archive``）**不写**指针：指针指向的发布状态自动变成 ``ARCHIVED``
  ⇒ 读模型自然派生为「已归档」；
- 上一版被顶替时，**不在新版 manifest 里**的对象**保留**指向旧版 ⇒ 旧版已
  ``ARCHIVED`` ⇒ 派生为「已归档」（不会被误标成「已发布」）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import SemanticReleaseStatus
from app.domain.models import BusinessObject
from app.domain.semantic_release_models import SemanticRelease

logger = logging.getLogger(__name__)

#: 对外卡片状态取值（与既有 ``ui03.objectStatus.*`` 的 key **同名**）。
PUBLISH_STATUS_PUBLISHED = "PUBLISHED"
PUBLISH_STATUS_ARCHIVED = "ARCHIVED"
PUBLISH_STATUS_DRAFT = "DRAFT"
PUBLISH_STATUS_PENDING = "PENDING"

#: ``semantic_release.status`` → 对外卡片状态（**唯一**映射表）。
PUBLISH_STATUS_BY_RELEASE_STATUS: dict[str, str] = {
    SemanticReleaseStatus.ACTIVE.value: PUBLISH_STATUS_PUBLISHED,
    SemanticReleaseStatus.ARCHIVED.value: PUBLISH_STATUS_ARCHIVED,
    SemanticReleaseStatus.VALIDATED.value: PUBLISH_STATUS_PENDING,
    SemanticReleaseStatus.DRAFT.value: PUBLISH_STATUS_DRAFT,
}


def derivePublishStatus(releaseStatus: str | None) -> str | None:
    """发布状态（``semantic_release.status``）→ 对外卡片状态。

    未知状态字面量 ⇒ ``None``（**未知保持未知**：不回落成「已发布」，也不吞掉）。
    """
    if releaseStatus is None:
        return None
    return PUBLISH_STATUS_BY_RELEASE_STATUS.get(releaseStatus)


@dataclass(frozen=True, slots=True)
class PublishInfo:
    """单个业务对象的发布信息（不可变快照）。"""

    #: 对外卡片状态（PUBLISHED / ARCHIVED / DRAFT / PENDING / None=未知）
    status: str | None = None
    #: 权威发布指针（``semantic_release.id``）
    releaseId: int | None = None
    #: 发布版本号（``semantic_release.version``，展示用）
    releaseVersion: str | None = None


def manifestBusinessObjectCodes(manifest: object) -> list[str]:
    """从发布快照里取出业务对象编码列表（容错：结构异常 ⇒ 空列表）。

    快照是**自包含**的（发布那一刻编译出来的），所以「哪些对象被这次发布覆盖」
    就是 manifest 的 ``businessObjects[].code``。
    """
    if not isinstance(manifest, dict):
        return []
    items = manifest.get("businessObjects")
    if not isinstance(items, list):
        return []
    codes: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        if not isinstance(code, str) or not code:
            continue
        if code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


async def writePublishPointers(
    session: AsyncSession, release: SemanticRelease
) -> int:
    """把「该发布覆盖的业务对象」的发布指针指向该发布（**批量**，无 N+1）。

    返回被写入指针的对象行数（对象已从注册表删除 ⇒ 不计入）。
    """
    codes = manifestBusinessObjectCodes(release.manifest_json)
    if not codes:
        return 0
    result = await session.execute(
        update(BusinessObject)
        .where(BusinessObject.code.in_(codes))
        .values(published_release_id=release.id)
        .execution_options(synchronize_session=False)
    )
    written = int(result.rowcount or 0)
    logger.info(
        "语义发布 %s 已写入 %s 个业务对象的发布指针",
        release.id,
        written,
    )
    return written


async def resolvePublishInfos(
    session: AsyncSession, rows: Sequence[BusinessObject]
) -> dict[str, PublishInfo]:
    """批量解析业务对象的发布信息（**至多 1 条 SQL**，与对象数无关）。"""
    releaseIds = {
        row.published_release_id
        for row in rows
        if row.published_release_id is not None
    }
    if not releaseIds:
        return {}
    releaseRows = (
        await session.execute(
            select(
                SemanticRelease.id,
                SemanticRelease.version,
                SemanticRelease.status,
            ).where(SemanticRelease.id.in_(releaseIds))
        )
    ).all()
    byId = {
        releaseId: (version, status)
        for releaseId, version, status in releaseRows
    }
    result: dict[str, PublishInfo] = {}
    for row in rows:
        releaseId = row.published_release_id
        if releaseId is None:
            result[row.code] = PublishInfo()
            continue
        found = byId.get(releaseId)
        if found is None:
            # 指针指向的发布行不见了（FK RESTRICT 下不应发生）⇒ 未知，不猜。
            result[row.code] = PublishInfo(releaseId=releaseId)
            continue
        version, status = found
        result[row.code] = PublishInfo(
            status=derivePublishStatus(status),
            releaseId=releaseId,
            releaseVersion=version,
        )
    return result

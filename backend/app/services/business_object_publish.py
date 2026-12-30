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

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import SemanticReleaseStatus
from app.domain.models import BusinessObject, BusinessObjectReleasePublication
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

    ## 两套指针同时写（0235 起）

    1. **单指针列** ``published_release_id``（0234）：**保持原样**继续写
       ⇒ 0234 的迁移契约与既有回归不受影响。
    2. **关系表** ``business_object_release_publication``（0235）：按
       (对象, 发布) 逐行 ``INSERT … ON CONFLICT DO NOTHING``
       ⇒ **任意多个作用域**都能如实记录「谁覆盖了该对象」。

    为什么需要第 2 套：单指针「后写者赢」装不下「全局 + 多个域同时覆盖同一对象」
    （5433 实测三作用域交叠）⇒ 后激活的域发布归档后，对象派生 ``ARCHIVED``，
    **尽管其它作用域仍有 ACTIVE 发布覆盖它**（D-B01-01）。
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

    # 0235：关系表按 (对象, 发布) 落行。对象已从注册表删除 ⇒ FK RESTRICT 会拦，
    # 故先筛出仍存在的对象（与单指针的 rowcount 口径一致：不计入已删对象）。
    existingCodes = (
        (
            await session.execute(
                select(BusinessObject.code).where(BusinessObject.code.in_(codes))
            )
        )
        .scalars()
        .all()
    )
    if existingCodes:
        await session.execute(
            pg_insert(BusinessObjectReleasePublication)
            .values(
                [
                    {"bo_code": code, "release_id": release.id}
                    for code in existingCodes
                ]
            )
            .on_conflict_do_nothing(index_elements=["bo_code", "release_id"])
        )

    logger.info(
        "语义发布 %s 已写入 %s 个业务对象的发布指针（关系表 %s 行）",
        release.id,
        written,
        len(existingCodes),
    )
    return written


def _pickCoverage(candidates: Sequence[tuple[int, str, str, str | None]]) -> PublishInfo:
    """从「一个对象被哪些发布覆盖」里挑出对外发布信息。

    ``candidates`` 每项 = ``(releaseId, version, status, domainCode)``。

    判定顺序（**读侧不读 manifest**，只看关系表 + 发布自身的既有状态）：

    1. **任一 ACTIVE ⇒ ``PUBLISHED`**（D-B01-01 的核心：其它作用域仍生效时
       不得因某一个作用域归档而误报「已归档」）。多条 ACTIVE 时取
       **域优先于全局**、再按 releaseId 大者（新）⇒ 展示版本号稳定可复现。
    2. 否则取**域优先于全局**、再按 releaseId 大者派生既有映射
       （``ARCHIVED`` / ``PENDING`` / ``DRAFT``）。
    3. 未知状态字面量 ⇒ ``status=None``（**未知保持未知**，不回落成「已发布」）。
    """
    if not candidates:
        return PublishInfo()

    def sortKey(item: tuple[int, str, str, str | None]) -> tuple[int, int, int]:
        releaseId, _version, status, domainCode = item
        isActive = 1 if status == SemanticReleaseStatus.ACTIVE.value else 0
        isDomain = 1 if domainCode is not None else 0
        return (isActive, isDomain, releaseId)

    releaseId, version, status, _domainCode = max(candidates, key=sortKey)
    return PublishInfo(
        status=derivePublishStatus(status),
        releaseId=releaseId,
        releaseVersion=version,
    )


async def resolvePublishInfos(
    session: AsyncSession, rows: Sequence[BusinessObject]
) -> dict[str, PublishInfo]:
    """批量解析业务对象的发布信息（**至多 1 条 SQL**，与对象数无关）。

    0235 起读**关系表**（多作用域覆盖）；关系表为空时**回退单指针列**
    （0234 存量行：迁移前已发布的对象关系表里没有行 ⇒ 仍按单指针派生，
    不会因为「关系表空」而把已知状态退化成未知）。
    """
    if not rows:
        return {}
    codes = [row.code for row in rows]

    # **单条 SQL**（保 ≤1 次的批查契约）：关系表覆盖 ∪ 关系表无覆盖行的对象的
    # 0234 存量单指针。用 UNION ALL 而不是「先查关系表再查单指针」⇒ 否则存量行
    # 存在时退化成 2 条 SQL，破坏既有批查契约与 SQL 计数断言。
    coverageSelect = (
        select(
            BusinessObjectReleasePublication.bo_code.label("bo_code"),
            SemanticRelease.id.label("release_id"),
            SemanticRelease.version.label("version"),
            SemanticRelease.status.label("status"),
            SemanticRelease.domain_code.label("domain_code"),
        )
        .join(
            SemanticRelease,
            SemanticRelease.id == BusinessObjectReleasePublication.release_id,
        )
        .where(BusinessObjectReleasePublication.bo_code.in_(codes))
    )
    legacySelect = (
        select(
            BusinessObject.code.label("bo_code"),
            SemanticRelease.id.label("release_id"),
            SemanticRelease.version.label("version"),
            SemanticRelease.status.label("status"),
            SemanticRelease.domain_code.label("domain_code"),
        )
        .join(SemanticRelease, SemanticRelease.id == BusinessObject.published_release_id)
        .where(BusinessObject.code.in_(codes))
        .where(
            ~exists(
                select(BusinessObjectReleasePublication.bo_code).where(
                    BusinessObjectReleasePublication.bo_code == BusinessObject.code
                )
            )
        )
    )
    coverageRows = (await session.execute(coverageSelect.union_all(legacySelect))).all()

    candidatesByCode: dict[str, list[tuple[int, str, str, str | None]]] = {}
    for boCode, releaseId, version, status, domainCode in coverageRows:
        candidatesByCode.setdefault(boCode, []).append(
            (releaseId, version, status, domainCode)
        )

    result: dict[str, PublishInfo] = {}
    for row in rows:
        result[row.code] = _pickCoverage(candidatesByCode.get(row.code, ()))
    return result

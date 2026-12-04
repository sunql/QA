"""原文源件按「引用当时版本」取（`/source?versionId=`）集成测试（Task 2）。

覆盖 brief §Step 1 五项 + 审查加固项：

1. **不传 versionId ⇒ 现状行为**（当前版源件，字节逐字相同；加性红线）；
2. **传本 catalog 的有效 versionId ⇒ 该版本的源件字节**（两版本不同字节
   ⇒ 断言返回的是「当时版本」而不是当前版）；
3. **跨文档 versionId ⇒ 404**（最关键的安全用例：不泄露他人源件字节；
   且「不存在」与「属于他人」不可区分 ⇒ 无侧信道）；
4. **不存在的 versionId ⇒ 404**；版本行缺 source_key ⇒ 404；
5. **存储不可用 ⇒ 503**（三档语义不变）；
6. **密级闸先于版本解析**（L3 文档 ⇒ 403；**且不存在的 versionId 也 403**
   ⇒ 证明是「密级闸先」而不是「版本解析后仍被 ACL 拦」）；
7. **裸对象名形态**（``source_key`` 非 ``s3://`` URL）⇒ 也能取到字节，
   且**下载文件名**取版本自己的（不张冠李戴成当前版文件名）。

打桩形态：真实 PG（catalog + document_version 行）+ 假 MinIO（按
(bucket, objectName) 存字节）+ 真 HTTP 链路（``client`` 夹具）。

⚠️ **与引用侧用例分文件**：引用侧（``test_citation_version_anchor.py``）
与源件侧（本文件）共用同一批次主题，但拆开是为了守住「单文件 < 800 行」
上限（Task 3 还要往引用侧追加历史回放用例）。
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_BUCKET = "qa-knowledge-sources"
_SOURCE_PATH = "/api/v1/documents/{key}/source"

_CURRENT_BYTES = "当前版正文（catalog 的 storage_url 指向它）。".encode()
_V1_BYTES = "第一版正文（历史引用当时看到的原件）。".encode()
_V2_BYTES = "第二版正文（另一历史版本）。".encode()
_OTHER_BYTES = "他人文档正文（**绝不可**经跨文档 versionId 泄露）。".encode()


class _FakeMinioVersions:
    """最小 MinIO 替身：按 ``(bucket, objectName)`` 存字节。

    与 ``test_document_source_api`` 的替身同款语义（读不到 ⇒
    ``NoSuchKey: not found``），但**不共享实例**（两个文件各自独立）。

    ⚠️ **含 ``://`` 的键抛「非法对象名」而非「不存在」**（复刻**真实** MinIO
    行为）：真实 MinIO 对 ``sync://DOC-1`` 这类伪键抛
    ``XMinioInvalidObjectName: Object name contains unsupported characters``
    ——它**不是** NoSuchKey ⇒ ``_isNotFound`` 不匹配 ⇒ 服务层会把它当
    「基础设施故障」冒泡（⇒ **503**）。

    若替身对**任何**未知键都抛 NoSuchKey，伪键路径在测试里就「照样 404」⇒
    **假存储掩盖真实漏洞**（删掉服务层的伪键判定也全绿）。⇒ 本替身必须
    区分「非法对象名」与「对象不存在」两种错。
    """

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.getError: Exception | None = None

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def get_object(self, bucket: str, objectName: str):
        if self.getError is not None:
            raise self.getError
        if "://" in objectName:
            # 真实 MinIO：伪键（sync://…）⇒ 非法对象名（**不是** NoSuchKey）
            raise RuntimeError(
                "XMinioInvalidObjectName: Object name contains "
                "unsupported characters"
            )
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        outer = self

        class _Resp:
            def read(self) -> bytes:
                return outer.objects[(bucket, objectName)]

            def close(self) -> None:
                pass

            def release_conn(self) -> None:
                pass

        return _Resp()

    def stat_object(self, bucket: str, objectName: str):
        data = self.objects[(bucket, objectName)]
        return type("Stat", (), {"size": len(data)})()


@pytest.fixture
def fakeVersionStorage(
    monkeypatch: pytest.MonkeyPatch,
) -> _FakeMinioVersions:
    """假 MinIO（内容寻址键与生产一致：``sources/<hash[:2]>/<hash>/<name>``）。"""
    fake = _FakeMinioVersions()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


def _putObject(
    fake: _FakeMinioVersions, content: bytes, filename: str
) -> str:
    """写入假 MinIO ⇒ 返回 ``s3://<bucket>/<objectName>``（生产同形状）。"""
    digest = hashlib.sha256(content).hexdigest()
    objectName = f"sources/{digest[:2]}/{digest}/{filename}"
    fake.objects[(_BUCKET, objectName)] = content
    return f"s3://{_BUCKET}/{objectName}"


async def _seedCatalogWithVersions(
    dbSession: AsyncSession,
    fake: _FakeMinioVersions,
    *,
    documentId: str,
    securityLevel: str = "L1",
    versionSourceKey: str | None = None,
) -> dict[str, Any]:
    """造一份「catalog 行 + 2 个版本行 + 3 份不同字节的源对象」。

    ``versionSourceKey`` 覆盖某个版本的 source_key（用于造「版本行缺
    source_key」）；缺省三个版本各有自己的字节。
    """
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    currentUrl = _putObject(fake, _CURRENT_BYTES, "current.md")
    v1Url = _putObject(fake, _V1_BYTES, "v1.md")
    v2Url = _putObject(fake, _V2_BYTES, "v2.md")

    catalog = DocumentCatalog(
        document_id=documentId,
        document_name="current.md",
        document_type="OTHER",
        version="v2.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=currentUrl,
        content_hash=hashlib.sha256(_CURRENT_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_CURRENT_BYTES),
        preview_kind="MARKDOWN",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)

    v1 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=versionSourceKey if versionSourceKey is not None else v1Url,
        sha256=hashlib.sha256(_V1_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_V1_BYTES),
        status="SUPERSEDED",
    )
    v2 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=2,
        version_label="v2.0",
        source_key=v2Url,
        sha256=hashlib.sha256(_V2_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_V2_BYTES),
        status="PUBLISHED",
    )
    dbSession.add(v1)
    dbSession.add(v2)
    await dbSession.commit()
    await dbSession.refresh(v1)
    await dbSession.refresh(v2)
    catalog.published_version_id = v2.id
    await dbSession.commit()
    return {
        "catalogId": catalog.id,
        "documentId": documentId,
        "v1Id": v1.id,
        "v2Id": v2.id,
    }


async def _seedOtherCatalog(
    dbSession: AsyncSession,
    fake: _FakeMinioVersions,
    *,
    documentId: str,
) -> dict[str, Any]:
    """造一份**他人**文档 + 它的版本行（跨文档越权用例的靶子）。"""
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    otherUrl = _putObject(fake, _OTHER_BYTES, "other.md")
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name="other.md",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
        storage_url=otherUrl,
        content_hash=hashlib.sha256(_OTHER_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_OTHER_BYTES),
        preview_kind="MARKDOWN",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=otherUrl,
        sha256=hashlib.sha256(_OTHER_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_OTHER_BYTES),
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.commit()
    await dbSession.refresh(version)
    return {"catalogId": catalog.id, "versionId": version.id}


# ---------------------------------------------------------------------------
# (1) 不传 versionId ⇒ 现状行为（当前版源件，字节逐字相同）
# ---------------------------------------------------------------------------


async def test_source_without_version_id_returns_current_bytes(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """不传 versionId ⇒ 取 catalog 当前版（``storage_url``）的字节。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-CUR"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"])
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _CURRENT_BYTES
    # 加性红线：不传参数时行为与现状**完全一致**（含 MIME / 文件名）
    assert resp.headers["content-type"].startswith("text/markdown")


# ---------------------------------------------------------------------------
# (2) 传本 catalog 的有效 versionId ⇒ 返回**该版本**的源件字节
# ---------------------------------------------------------------------------


async def test_source_with_version_id_returns_that_version_bytes(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """有效 versionId ⇒ 返回该版本自己的源件字节（≠ 当前版字节）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-HIT"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _V1_BYTES
    # 关键：拿到的**不是**当前版字节（否则「按版本取」没生效）
    assert resp.content != _CURRENT_BYTES

    # 另一个版本 ⇒ 各自的字节（版本之间不串）
    resp2 = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v2Id"]},
    )
    assert resp2.status_code == 200, resp2.text
    assert resp2.content == _V2_BYTES


async def test_versions_api_rejects_cross_catalog_version_id(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """**版本归属规则的单一事实源**：API 层版本端点也拒跨目录 versionId。

    审查 F3：API 层 ``document_versions._loadVersionForCatalog`` 已改为
    **委托**服务层 ``resolveVersionForCatalog``（归属判定只有一份实现）。
    本用例从**另一个端点**（``GET /{catalogId}/versions/{versionId}/runs``）
    验证同一条规则仍生效。

    ⚠️ **本用例守的是「规则本身」，不是「实现形态」**：把 API 层改回修复前
    的自带实现（**含** catalog 约束）⇒ 本用例**仍绿**（两条实现语义等价）；
    真正能打红的是「自带实现且**放松了 catalog 约束**」⇒ 此时跨目录
    versionId 会被放行（200）⇒ 用例红。

    ⇒ 「实现形态去重」靠**代码审查**保证（不是测试能保证的）；本用例保证
    **行为**不因实现形态改变而放松。
    """
    mine = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-OWN-MINE"
    )
    other = await _seedOtherCatalog(
        dbSession, fakeVersionStorage, documentId="DOC-OWN-OTHER"
    )

    resp = await client.get(
        f"/api/v1/documents/{mine['catalogId']}/versions/"
        f"{other['versionId']}/runs"
    )

    assert resp.status_code == 404, resp.text
    assert _OTHER_BYTES.decode("utf-8") not in resp.text


# ---------------------------------------------------------------------------
# (3) 跨文档 versionId ⇒ 404（**不泄露他人源件**）—— 最关键的安全用例
# ---------------------------------------------------------------------------


async def test_source_with_cross_document_version_id_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """拿 B 文档的 versionId 来读 A 文档 ⇒ 404，且**不泄露 B 的源件字节**。

    越权防护的落点在「版本解析带 catalog 归属约束」⇒ 跨文档版本一律
    查不到（404），与「版本不存在」**不可区分**（无侧信道）。
    """
    mine = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-MINE"
    )
    other = await _seedOtherCatalog(
        dbSession, fakeVersionStorage, documentId="DOC-VER-OTHER"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=mine["catalogId"]),
        params={"versionId": other["versionId"]},
    )

    assert resp.status_code == 404, resp.text
    # 绝不返回他人源件的任何字节
    assert _OTHER_BYTES not in resp.content
    assert _OTHER_BYTES.decode("utf-8") not in resp.text


# ---------------------------------------------------------------------------
# (4) 不存在的 versionId ⇒ 404；版本行缺 source_key ⇒ 404
# ---------------------------------------------------------------------------


async def test_source_with_unknown_version_id_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """不存在的 versionId ⇒ 404（与跨文档版本**同码**，不泄露存在性）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-UNKNOWN"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": 99999999},
    )

    assert resp.status_code == 404, resp.text


def test_objectNameFromSourceKey_rejects_pseudo_keys() -> None:
    """**纯函数**护栏：伪键（``sync://…``）判为不可解析 ⇒ None。

    ⚠️ 审查 F1：端点路径的伪键用例**曾被假存储掩盖**——假 MinIO 对**任何**
    未知键都抛 ``NoSuchKey: not found`` ⇒ 伪键在测试里「照样 404」；
    而**真实** MinIO 对 ``sync://DOC-1`` 抛
    ``XMinioInvalidObjectName``（**不是** NoSuchKey）⇒ 若服务层不显式
    拦伪键，真实环境会产出 **503**（错语义）而不是 404。

    ⇒ 本用例**直接断言纯函数的判定**（不依赖任何存储替身行为）⇒ 删掉服务层
    的伪键判定时**必红**。端点路径的护栏见下一条用例（替身已改成对含
    ``://`` 的键抛「非法对象名」）。
    """
    from app.services.document_source_service import objectNameFromSourceKey

    # 伪键（同步链兜底写法的伪键）⇒ 不可解析
    assert objectNameFromSourceKey("sync://DOC-1") is None
    assert objectNameFromSourceKey("s3://bucket/sources/a/b/c.md") == (
        "sources/a/b/c.md"
    )
    # 裸对象名（可解析形态）⇒ 解析出对象名
    assert objectNameFromSourceKey("sources/a/b/c.md") == "sources/a/b/c.md"
    # 空值 ⇒ 不可解析
    assert objectNameFromSourceKey(None) is None
    assert objectNameFromSourceKey("") is None


async def test_source_with_version_missing_source_key_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """版本行缺 source_key（伪键）⇒ **404**（不是 503）。

    ⚠️ 这里必须是 **404** 而非 503：伪键背后没有真实对象 ⇒「该版本没有
    源件」；若把它当「基础设施故障」冒泡 ⇒ 503 ⇒ 客户端会把「这个版本
    没文件」误判成「存储故障，请重试」⇒ 处置动作完全不同（三档语义）。

    护栏有效性依赖本文件的假 MinIO 对含 ``://`` 的键抛
    ``XMinioInvalidObjectName``（真实 MinIO 行为）⇒ 服务层若不拦伪键，
    这里会拿到 **503** ⇒ 用例必红。
    """
    seeded = await _seedCatalogWithVersions(
        dbSession,
        fakeVersionStorage,
        documentId="DOC-VER-NOKEY",
        versionSourceKey="sync://DOC-VER-NOKEY",
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 404, resp.text


async def test_source_with_version_bare_object_key_is_200(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """版本行 source_key 是**裸对象名**（非 s3:// URL）⇒ 也能取到字节。

    ``document_version.source_key`` 在落库路径上有两种形态：
    ``received.object_url``（``s3://<bucket>/<object>``）与同步链的
    ``sync://<id>`` 伪键；本用例钉死「能解析的裸对象名 ⇒ 200」，
    避免将来只认 URL 形态 ⇒ 静默 404。
    """
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-BAREKEY"
    )
    bareKey = _putObject(fakeVersionStorage, _V1_BYTES, "bare.md")
    objectName = bareKey.split(f"{_BUCKET}/", 1)[1]
    version = (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.id == seeded["v1Id"]
            )
        )
    ).scalars().one()
    version.source_key = objectName
    await dbSession.commit()

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _V1_BYTES
    # 断言改动生效（避免 catalog 行被误改）
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.id == seeded["catalogId"]
            )
        )
    ).scalars().one()
    assert catalog.storage_url != objectName
    # **下载名取版本自己的**（审查 F5）：不能张冠李戴成 catalog 的当前版名
    # （catalog.document_name = "current.md"；该版本的文件名是 "bare.md"）
    assert "bare.md" in resp.headers["content-disposition"]
    assert "current.md" not in resp.headers["content-disposition"]


async def test_source_with_version_url_source_key_uses_version_filename(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """``s3://`` URL 形态的 source_key ⇒ 下载名取**版本自己的**文件名。

    与上一条（裸对象名形态）对照：两种 source_key 形态下，下载名都必须
    是「当时版本」的文件名，而不是 catalog 当前版的投影名。
    """
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-NAME"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _V1_BYTES
    # 版本 v1 的对象名尾段是 "v1.md"（catalog 当前版是 "current.md"）
    assert "v1.md" in resp.headers["content-disposition"]
    assert "current.md" not in resp.headers["content-disposition"]


# ---------------------------------------------------------------------------
# (5) 存储不可用 ⇒ 503（三档语义不变）
# ---------------------------------------------------------------------------


async def test_source_with_version_id_storage_failure_is_503(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """对象存储故障 ⇒ 503（基础设施问题，不是「文件没了」）。"""
    from app.infrastructure.object_storage import ObjectStorageError

    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-503"
    )
    fakeVersionStorage.getError = ObjectStorageError("connection refused")

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 503, resp.text


# ---------------------------------------------------------------------------
# (6) 密级闸先于版本解析（ACL 不降级）
# ---------------------------------------------------------------------------


async def test_source_with_version_id_denied_for_l3_document(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """L3 文档 + **存在的** versionId ⇒ 403，且**不泄露该版本的字节**。

    ⚠️ 审查 F2：迁移到独立文件时**丢了一条断言**——「端点返 403 但泄露了
    请求版本的字节」这一场景无测试捕获（「未知 versionId」用例覆盖不到：
    那里请求的版本根本不存在 ⇒ 本就没有字节可泄露）。

    ⇒ 这里补回 ``_V1_BYTES not in resp.text``：**403 必须是空响应体**
    （密级闸拦下 ⇒ 一个字节都不回）。
    """
    seeded = await _seedCatalogWithVersions(
        dbSession,
        fakeVersionStorage,
        documentId="DOC-VER-L3",
        securityLevel="L3",
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 403, resp.text
    # 403 ⇒ **一个字节都不回**（请求的版本真实存在，其字节不得泄露）
    assert _V1_BYTES.decode("utf-8") not in resp.text
    assert _V1_BYTES not in resp.content


async def test_source_with_l3_document_and_unknown_version_id_is_403(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """**L3 文档 + 不存在的 versionId ⇒ 403（不是 404）**——证明「密级闸先」。

    ⚠️ 审查 F1：原用例（L3 + **存在的** versionId ⇒ 403）**区分不了**
    「密级闸先于版本解析」与「版本解析成功后仍被 ACL 拦」——两者都 403。

    本用例用**不存在的 versionId**：若端点先做版本解析，它会先命中
    「版本查不到 ⇒ 404」⇒ 响应码会是 404；只有**密级闸先执行**才会是
    403。⇒ 顺序被钉死，且顺带证明「403 不泄露版本是否存在」。
    """
    seeded = await _seedCatalogWithVersions(
        dbSession,
        fakeVersionStorage,
        documentId="DOC-VER-L3-UNKNOWN",
        securityLevel="L3",
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": 99999999},
    )

    assert resp.status_code == 403, resp.text
    assert _V1_BYTES.decode("utf-8") not in resp.text

"""催货单导出端点契约（真实 PostgreSQL + 完整 HTTP 链路）。

覆盖（每条都是会咬人的失败模式）：

1. **200 + 附件**：xlsx / docx 两种格式都真的产出文件（不是空 body）；
2. **404**：催货单不存在（含**非法单号** —— 不能打成 500）；
3. **400**：``format`` 非法；
4. **401**：凭证无效（token 无效 ⇒ 身份无法确认）；
5. **403**：非 admin 登录（``requireAdmin`` 生效）；
6. **公司法定名称未配置 ⇒ 仍可导出**（记 warning，不阻塞）；
7. **文件名/抬头优先用业务单号**：新单（``chase_no`` 有值）⇒ 文件名（ASCII 回退名 +
   RFC5987 中文名）与催货函抬头都是**业务单号**；存量单（``chase_no`` 为 NULL）
   ⇒ 回落 **UUID 前 8 位**（文件名与抬头同口径）。

夹具**现场建**：一个 admin 账号（``qa_export_admin``）+ 一个普通账号 + 一张催货单
（+2 行明细）。**不重置 / 不覆盖任何已有账号**（项目规则「测试身份新建账号」）。

关于 401：平台口径是「**身份无法确认 ⇒ 401**（token 无效/过期/已吊销）；
「身份确认但权限不足 ⇒ 403」。匿名 stub 兜底（``AUTH_MODE=stub`` 的开发期
便利）会让无凭证请求拿到默认角色 ⇒ 与其它催货端点同口径，故此处用
**无效 Bearer token** 断言 401。
"""

from __future__ import annotations

import io
import logging
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

import bcrypt
import pytest
from httpx import AsyncClient
from sqlalchemy import Column, String, Text, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import declarative_base

from app.domain.procurement_chase_models import (
    ProcurementChaseDraft,
    ProcurementChaseLine,
)
from app.models.rbac import Role, User, UserRole
from app.services.procurement_chase_export_service import COMPANY_NAME_CONFIG_KEY

#: 仓库根（读源码做启动链守卫用；同 `test_branding_service.py` 的口径）
_REPO_ROOT = Path(__file__).resolve().parents[4]

ADMIN_USERNAME = "qa_export_admin"
ADMIN_PASSWORD = "QaExport@2026"
VIEWER_USERNAME = "qa_export_viewer"
VIEWER_PASSWORD = "QaExport@2026"

#: bcrypt cost（与生产同档；建账号只在本文件内，不碰任何已有账号）
BCRYPT_ROUNDS = 12

SUPPLIER_CODE = "Q1630"

#: 业务单号（催货单号）—— 导出抬头/文件名**优先**用它
CHASE_NO = "202611280001"


# ---------------------------------------------------------------------------
# 夹具：账号 / 催货单
# ---------------------------------------------------------------------------


async def _ensureRole(dbSession: AsyncSession, code: str) -> Role:
    role = (
        await dbSession.execute(select(Role).where(Role.code == code))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code=code, name=code, description=None)
        dbSession.add(role)
        await dbSession.flush()
    return role


async def _createUser(
    dbSession: AsyncSession, *, username: str, password: str, roleCode: str
) -> User:
    """**新建**测试账号（不重置/覆盖任何已有账号）。"""
    role = await _ensureRole(dbSession, roleCode)
    user = User(
        username=username,
        display_name=username,
        email=None,
        enabled=True,
        password_hash=bcrypt.hashpw(
            password.encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
        ).decode(),
        # 必须为 False：mustChangePasswordGuard 会把非白名单端点一律 403
        must_change_password=False,
    )
    dbSession.add(user)
    await dbSession.flush()
    dbSession.add(UserRole(user_id=user.id, role_id=role.id))
    await dbSession.commit()
    return user


@pytest.fixture()
async def exportUsers(dbSession: AsyncSession) -> None:
    """现场建两个测试账号：admin + 普通用户。"""
    await _createUser(
        dbSession,
        username=ADMIN_USERNAME,
        password=ADMIN_PASSWORD,
        roleCode="admin",
    )
    await _createUser(
        dbSession,
        username=VIEWER_USERNAME,
        password=VIEWER_PASSWORD,
        roleCode="user",
    )


async def _createChaseDraft(
    dbSession: AsyncSession, *, chaseNo: str | None = None
) -> str:
    """造一张 DRAFT 催货单 + 两行明细（真实 ORM 行）⇒ 返回 chase_draft_id。

    ``chaseNo=None`` ⇒ **存量单形态**（迁移 0174 之前创建的单：该列是 NULL）；
    给了值 ⇒ **新单形态**（带业务单号）。
    """
    chaseDraftId = str(uuid.uuid4())
    draft = ProcurementChaseDraft(
        chase_draft_id=uuid.UUID(chaseDraftId),
        version=1,
        status="DRAFT",
        request_id=f"CHASE-{chaseDraftId[:8]}",
        chase_no=chaseNo,
        supplier_enterprise_key=900123456,
        supplier_code=SUPPLIER_CODE,
        expected_reply_deadline=datetime.now(UTC) + timedelta(days=7),
        notes="催货单导出测试",
        payload_json={"lines": []},
        payload_hash="0" * 64,
        idempotency_key=f"export-test-{chaseDraftId}",
        created_by=ADMIN_USERNAME,
    )
    dbSession.add(draft)
    await dbSession.flush()
    dbSession.add_all(
        [
            ProcurementChaseLine(
                chase_draft_id=uuid.UUID(chaseDraftId),
                po_no="PO-EXP-1",
                po_line_no="1",
                material_code="M001",
                material_desc="测试物料一",
                ordered_qty=Decimal("12"),
                received_qty=Decimal("2"),
                open_qty=Decimal("10"),
                expected_date=date(2026, 11, 20),
                overdue_days=5,
                is_dirty=False,
            ),
            ProcurementChaseLine(
                chase_draft_id=uuid.UUID(chaseDraftId),
                po_no="PO-EXP-2",
                po_line_no="1",
                material_code="M002",
                material_desc="测试物料二",
                ordered_qty=Decimal("8"),
                received_qty=Decimal("3"),
                open_qty=Decimal("5"),
                expected_date=date(2026, 11, 22),
                overdue_days=3,
                is_dirty=False,
            ),
        ]
    )
    await dbSession.commit()
    return chaseDraftId


@pytest.fixture()
async def seededChaseDraft(dbSession: AsyncSession) -> tuple[str, str]:
    """造一张 DRAFT 催货单 + 两行明细（真实 ORM 行）—— **存量单**（`chase_no` 为 NULL）。"""
    chaseDraftId = await _createChaseDraft(dbSession, chaseNo=None)
    return chaseDraftId, SUPPLIER_CODE


@pytest.fixture()
async def seededChaseDraftWithNo(dbSession: AsyncSession) -> tuple[str, str]:
    """造一张**带业务单号**（`chase_no`）的催货单 —— 新单形态。"""
    chaseDraftId = await _createChaseDraft(dbSession, chaseNo=CHASE_NO)
    return chaseDraftId, SUPPLIER_CODE


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


async def _login(client: AsyncClient, username: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["accessToken"]


def _exportUrl(chaseDraftId: str, format: str = "xlsx") -> str:
    return f"/api/v1/procurement/chase/drafts/{chaseDraftId}/export?format={format}"


def _utf8Filename(disposition: str) -> str:
    """从 RFC 5987 头里取出 **UTF-8 文件名原文**（百分号解码后）。

    头里有两段文件名：ASCII 回退名（``filename="chase-xxx.xlsx"``）与
    ``filename*=UTF-8''…``（真实中文名）。断言文件名必须看**后者**。
    """
    marker = "filename*=UTF-8''"
    assert marker in disposition, f"缺少 RFC5987 文件名：{disposition}"
    return unquote(disposition.split(marker, 1)[1])


def _missingConfigModel():
    """declarative 替身：映射到一张**不存在**的表。

    用途：让「读配置」这一步产生**真正的 PG 错误**（UndefinedTable）——
    只有真错误才会把 PG 事务置为 aborted；Python 层异常（如属性访问失败）
    根本不会发 SQL，事务毫发无损 ⇒ 用例**区分不出有没有 savepoint**。
    """
    base = declarative_base()

    class BrokenConfig(base):
        __tablename__ = "system_config_definitely_not_exist"
        key = Column(String(64), primary_key=True)
        value = Column(Text)

    return BrokenConfig


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------


class TestChaseLetterConfigStartupChain:
    """启动链守卫：**抬头配置键必须被播种**（admin 才改得了抬头）。

    失败来历（2026-11-28 实测）：`PUT /api/v1/admin/system-config/{key}` 对**不存在的
    key** 抛 404 ⇒ 键不存在时 admin 在后台**根本改不了抬头**（种子函数本身绿，
    但 admin 失去了入口 ⇒ 催货函永远没有抬头）。
    """

    def test_startup_chain_seeds_chase_letter_config(self) -> None:
        """启动链必须**调用**抬头种子（断言的是**调用点**而不是 import）。

        只留 import、删掉调用 ⇒ 守卫照样绿 ⇒ 键不会被播种。
        （同款守卫见 `test_branding_service.py::test_startup_chain_seeds_brand_config`。）
        """
        mainSource = (_REPO_ROOT / "backend" / "app" / "main.py").read_text(
            encoding="utf-8"
        )
        assert "await seed_chase_letter_config(" in mainSource, (
            "启动链未调用 seed_chase_letter_config"
            f"（{COMPANY_NAME_CONFIG_KEY} 不会被播种 ⇒ admin 改不了抬头）"
        )

    def test_seed_function_does_not_overwrite_admin_value(self) -> None:
        """抬头种子走**内容型**通道（只刷 description，value 一个字都不动）。

        阈值种子（`CHART_CONFIG_SEEDS`）的冲突路径是 DO UPDATE set value ⇒
        抬头若混进去，每次发版都会把 admin 改好的公司名打回原形。
        """
        from scripts.seed_system_config import (
            CHART_CONFIG_SEEDS,
            CHASE_LETTER_CONFIG_SEEDS,
        )

        chartKeys = {key for key, _, _ in CHART_CONFIG_SEEDS}
        chaseKeys = {key for key, _, _ in CHASE_LETTER_CONFIG_SEEDS}
        assert COMPANY_NAME_CONFIG_KEY in chaseKeys, "抬头键没有被种子覆盖"
        assert COMPANY_NAME_CONFIG_KEY not in chartKeys, (
            "抬头键混进了阈值种子（冲突路径会覆盖 value ⇒ 发版重置 admin 的抬头）"
        )


class TestChaseExport:
    async def test_export_xlsx_returns_attachment(
        self, client: AsyncClient, exportUsers, seededChaseDraft, caplog
    ) -> None:
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        with caplog.at_level(logging.WARNING, logger="app.api.v1.procurement_chase"):
            resp = await client.get(
                _exportUrl(chaseDraftId), headers={"Authorization": f"Bearer {token}"}
            )
        assert resp.status_code == 200, resp.text
        disposition = resp.headers.get("content-disposition", "")
        assert "attachment" in disposition
        # RFC 5987：ASCII 回退名 + 中文名的 UTF-8 百分号编码
        assert "filename*=UTF-8''" in disposition
        assert resp.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml"
        )
        assert len(resp.content) > 0
        # **必须是合法 OOXML**（不是「有内容」就算数）：zip 魔数 + xl/workbook.xml
        assert resp.content[:2] == b"PK", "xlsx 是 zip（OOXML 打包格式）"
        with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
            names = archive.namelist()
            assert "xl/workbook.xml" in names, (
                f"xlsx 缺少 xl/workbook.xml，不是合法 OOXML：{names[:10]}"
            )
        # Excel 的信息 Sheet 没有公司名行 ⇒ xlsx 不该读配置、更不该打「抬头留空」warning
        assert COMPANY_NAME_CONFIG_KEY not in caplog.text, (
            f"xlsx 导出不应产生公司名 warning，实际日志：{caplog.text}"
        )

    async def test_export_docx_returns_attachment(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml"
        )
        assert resp.content[:2] == b"PK", "docx 是 zip"

    async def test_export_unknown_draft_404(
        self, client: AsyncClient, exportUsers
    ) -> None:
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        resp = await client.get(
            _exportUrl("00000000-0000-0000-0000-000000000000"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 404, resp.text

    async def test_export_malformed_draft_id_404(
        self, client: AsyncClient, exportUsers
    ) -> None:
        """单号不是 UUID ⇒ 404（不是 500：语义上就是「不存在」）。"""
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        resp = await client.get(
            _exportUrl("does-not-exist"), headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code == 404, resp.text

    async def test_both_404_shapes_are_identical(
        self, client: AsyncClient, exportUsers
    ) -> None:
        """两条 404（不存在 / 非法单号）走**同一个异常类型** ⇒ 响应体形状一致。

        否则前端会看到两种错误包络（`{"detail": ...}` vs 统一包络）⇒ 分支代码。
        """
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        missing = await client.get(
            _exportUrl("00000000-0000-0000-0000-000000000000"),
            headers={"Authorization": f"Bearer {token}"},
        )
        malformed = await client.get(
            _exportUrl("does-not-exist"), headers={"Authorization": f"Bearer {token}"}
        )
        assert missing.status_code == malformed.status_code == 404
        assert set(missing.json()) == set(malformed.json()), (
            f"两条 404 的响应体形状不一致：{missing.json()} vs {malformed.json()}"
        )

    async def test_export_bad_format_400(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "pdf"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 400, resp.text

    async def test_export_requires_valid_credentials_401(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        """无效 Bearer token ⇒ 401（身份无法确认）。"""
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId),
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        assert resp.status_code == 401, resp.text

    async def test_export_non_admin_403(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        """非 admin 登录 ⇒ 403（requireAdmin 生效）。"""
        token = await _login(client, VIEWER_USERNAME, VIEWER_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId), headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code == 403, resp.text

    async def test_export_without_company_name_still_succeeds(
        self, client: AsyncClient, exportUsers, seededChaseDraft, caplog
    ) -> None:
        """公司法定名称**未配置** ⇒ 仍可导出，且服务端记 warning（不阻塞）。"""
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        with caplog.at_level(logging.WARNING, logger="app.api.v1.procurement_chase"):
            resp = await client.get(
                _exportUrl(chaseDraftId, "docx"),
                headers={"Authorization": f"Bearer {token}"},
            )
        assert resp.status_code == 200, resp.text
        assert len(resp.content) > 0
        assert COMPANY_NAME_CONFIG_KEY in caplog.text, (
            f"未配置公司名时应记 warning，实际日志：{caplog.text}"
        )

    async def test_export_uses_configured_company_name(
        self, client: AsyncClient, exportUsers, seededChaseDraft, dbSession
    ) -> None:
        """配置了公司法定名称 ⇒ 出现在催货函抬头（读 system_config）。"""
        from app.models.system_config import SystemConfig

        dbSession.add(
            SystemConfig(
                key=COMPANY_NAME_CONFIG_KEY,
                value="测试采购有限公司",
                description="催货函抬头",
            )
        )
        await dbSession.commit()

        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        from docx import Document

        document = Document(io.BytesIO(resp.content))
        texts = [paragraph.text for paragraph in document.paragraphs]
        assert "测试采购有限公司" in texts

    async def test_export_falls_back_to_supplier_code(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        """MDM 查不到供应商名 ⇒ 回落编码，导出**不被阻塞**。"""
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        from docx import Document

        document = Document(io.BytesIO(resp.content))
        texts = [paragraph.text for paragraph in document.paragraphs]
        assert any(supplierCode in text for text in texts)

    async def test_export_uses_mdm_supplier_name(
        self, client: AsyncClient, exportUsers, seededChaseDraft, dbSession
    ) -> None:
        """MDM 目录命中 ⇒ 催货函抬头用供应商全名（不是编码）。"""
        from app.domain.models import EntityMapping

        dbSession.add(
            EntityMapping(
                entity_type="SUPPLIER",
                enterprise_key=900123456,
                enterprise_code=SUPPLIER_CODE,
                source_system="ERP",
                source_key=SUPPLIER_CODE,
                source_code=SUPPLIER_CODE,
                match_rule="MAPPING",
                name="测试供应商有限公司",
            )
        )
        await dbSession.commit()

        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        from docx import Document

        document = Document(io.BytesIO(resp.content))
        texts = [paragraph.text for paragraph in document.paragraphs]
        assert any("测试供应商有限公司" in text for text in texts)

    async def test_export_survives_config_read_failure(
        self, client: AsyncClient, exportUsers, seededChaseDraft, dbSession, monkeypatch
    ) -> None:
        """配置读取炸了 ⇒ 导出**不被阻塞**，且后续查询仍可用（savepoint 隔离）。

        故障必须是**真正的 PG 错误**（读一张不存在的表 ⇒ UndefinedTable）——
        只有真错误才会把 PG 事务置为 aborted；Python 层异常（如属性访问失败）
        根本不会发 SQL，事务毫发无损 ⇒ 这样的用例**区分不出有没有 savepoint**。

        若配置读取失败把事务打成 aborted，后续的 MDM 查询会连环失败 ⇒
        供应商名会静默退化成编码。此用例用「供应商名仍然解析得到」守住这一点。
        """
        import app.api.v1.procurement_chase as chaseApi
        from app.domain.models import EntityMapping

        dbSession.add(
            EntityMapping(
                entity_type="SUPPLIER",
                enterprise_key=900123456,
                enterprise_code=SUPPLIER_CODE,
                source_system="ERP",
                source_key=SUPPLIER_CODE,
                source_code=SUPPLIER_CODE,
                match_rule="MAPPING",
                name="测试供应商有限公司",
            )
        )
        await dbSession.commit()

        monkeypatch.setattr(chaseApi, "SystemConfig", _missingConfigModel())

        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        from docx import Document

        document = Document(io.BytesIO(resp.content))
        texts = [paragraph.text for paragraph in document.paragraphs]
        assert any("测试供应商有限公司" in text for text in texts)

    async def test_export_filename_prefers_chase_no(
        self, client: AsyncClient, exportUsers, seededChaseDraftWithNo
    ) -> None:
        """新单（有 ``chase_no``）⇒ 文件名**用业务单号**（ASCII 回退名 + RFC5987 中文名）。

        这是「抬头/文件名用业务单号」的**端到端**断言：只断言单元级函数
        （``displayChaseNo``）不够 —— 端点可能压根没把 payload 的号带进文件名。
        """
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraftWithNo
        resp = await client.get(
            _exportUrl(chaseDraftId), headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code == 200, resp.text
        disposition = resp.headers.get("content-disposition", "")
        assert f'filename="chase-{CHASE_NO}.xlsx"' in disposition, disposition
        assert _utf8Filename(disposition) == f"催货单_{CHASE_NO}.xlsx", disposition

    async def test_export_filename_falls_back_to_uuid_prefix(
        self, client: AsyncClient, exportUsers, seededChaseDraft
    ) -> None:
        """存量单（``chase_no`` 为 NULL）⇒ 文件名回落 **UUID 前 8 位**。"""
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraft
        resp = await client.get(
            _exportUrl(chaseDraftId), headers={"Authorization": f"Bearer {token}"}
        )
        assert resp.status_code == 200, resp.text
        disposition = resp.headers.get("content-disposition", "")
        stem = chaseDraftId[:8]
        assert f'filename="chase-{stem}.xlsx"' in disposition, disposition
        assert _utf8Filename(disposition) == f"催货单_{stem}.xlsx", disposition

    async def test_export_body_uses_chase_no(
        self, client: AsyncClient, exportUsers, seededChaseDraftWithNo
    ) -> None:
        """催货函抬头也用业务单号（与文件名**同一口径** ⇒ 供应商对得上账）。"""
        token = await _login(client, ADMIN_USERNAME, ADMIN_PASSWORD)
        chaseDraftId, _supplierCode = seededChaseDraftWithNo
        resp = await client.get(
            _exportUrl(chaseDraftId, "docx"),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200, resp.text

        from docx import Document

        document = Document(io.BytesIO(resp.content))
        texts = [paragraph.text for paragraph in document.paragraphs]
        assert f"催货单号：{CHASE_NO}" in texts, texts
        # 内部主键**不得**再出现在抬头里（业务单号才是对外单号）
        assert not any(chaseDraftId in text for text in texts), texts

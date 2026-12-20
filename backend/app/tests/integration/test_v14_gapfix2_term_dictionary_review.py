"""V1.4 缺口修复线 2 · 术语字典候选 / 待审流程（ONT-06 缺口 C11）集成测试。

真实 PostgreSQL（专用测试库）+ 完整 API 链路：

- ``POST /api/v1/term-dictionary/candidates``：提交候选 ⇒ ``PENDING_REVIEW``；
- 候选**不进 NL2SQL prompt**（既有读口与 prompt 渲染都不含它）；
- ``GET /api/v1/term-dictionary/candidates``：待审队列**限 admin**；
- ``POST /api/v1/term-dictionary/{id}/confirm|reject|rollback``：**默认关闭**
  （``ENABLE_TERM_DICTIONARY_REVIEW``），确认必须**绑定评测编号**；
- 版本 / 生效日 / 回滚：新版本确认后旧版本 ``SUPERSEDED``，回滚恢复旧版本；
- **既有 admin 直写语义不变**：``POST /api/v1/term-dictionary`` 仍然「建了就生效」。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.services.term_dictionary_service import TermDictionaryService

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
USER_HEADERS = {"X-User-Id": "normal-user", "X-User-Roles": "user"}

TERM_PATH = "/api/v1/term-dictionary"
CANDIDATES_PATH = "/api/v1/term-dictionary/candidates"

#: 候选词条（ONT-06 gap-ticket.md §3 给出的口径建议示例；**本包不提交它**）。
CANDIDATE_TERM = "逾交未交齐"
CANDIDATE_DEFINITION = "承诺到货日期已过且未交数量>0 的订单行"


@pytest.fixture()
async def reviewEnabled() -> AsyncIterator[None]:
    """打开术语评审开关（确认 / 拒绝 / 回滚入口）。"""
    previous = os.environ.get("ENABLE_TERM_DICTIONARY_REVIEW")
    os.environ["ENABLE_TERM_DICTIONARY_REVIEW"] = "1"
    getSettings.cache_clear()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("ENABLE_TERM_DICTIONARY_REVIEW", None)
        else:
            os.environ["ENABLE_TERM_DICTIONARY_REVIEW"] = previous
        getSettings.cache_clear()


async def _submitCandidate(
    client: AsyncClient, *, term: str = CANDIDATE_TERM, headers: dict | None = None
) -> dict:
    response = await client.post(
        CANDIDATES_PATH,
        json={"term": term, "definition": CANDIDATE_DEFINITION},
        headers=headers or ADMIN_HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _promptText(dbSession: AsyncSession) -> str:
    """计划 prompt 的术语词典段（与 chat 计划阶段读的是同一份）。"""
    text = await TermDictionaryService().buildDictionaryText(dbSession)
    return text or ""


async def test_candidate_is_not_visible_in_published_terms(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """候选**不进 prompt**，也不出现在已发布词条读口。"""
    created = await _submitCandidate(client)

    assert created["status"] == "PENDING_REVIEW"
    assert created["version"] == 1
    assert created["submittedAt"] is not None
    assert created["reviewedAt"] is None

    listed = await client.get(TERM_PATH, headers=USER_HEADERS)
    assert listed.status_code == 200, listed.text
    assert CANDIDATE_TERM not in listed.text

    prompt = await _promptText(dbSession)
    assert CANDIDATE_TERM not in prompt


async def test_pending_queue_is_admin_only(client: AsyncClient) -> None:
    """待审队列限 admin（普通用户看到候选会当成结论）。"""
    await _submitCandidate(client)

    forbidden = await client.get(CANDIDATES_PATH, headers=USER_HEADERS)
    assert forbidden.status_code == 403, forbidden.text

    allowed = await client.get(CANDIDATES_PATH, headers=ADMIN_HEADERS)
    assert allowed.status_code == 200, allowed.text
    assert CANDIDATE_TERM in allowed.text


async def test_candidate_submit_requires_admin(client: AsyncClient) -> None:
    """提交候选是治理写动作 ⇒ admin。"""
    response = await client.post(
        CANDIDATES_PATH,
        json={"term": CANDIDATE_TERM, "definition": CANDIDATE_DEFINITION},
        headers=USER_HEADERS,
    )

    assert response.status_code == 403, response.text


async def test_confirm_is_closed_by_default(client: AsyncClient) -> None:
    """确认入口**留好但默认不开放**（评审开关默认关）。"""
    created = await _submitCandidate(client)

    response = await client.post(
        f"{TERM_PATH}/{created['id']}/confirm",
        json={"evaluationRef": "ONT-06-C11"},
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 422, response.text
    assert "ENABLE_TERM_DICTIONARY_REVIEW" in response.text


async def test_confirm_publishes_and_binds_evaluation_ref(
    client: AsyncClient, dbSession: AsyncSession, reviewEnabled: None
) -> None:
    """开关打开后：确认必须绑定评测编号；确认后词条才进 prompt。"""
    created = await _submitCandidate(client)

    withoutRef = await client.post(
        f"{TERM_PATH}/{created['id']}/confirm",
        json={"evaluationRef": "   "},
        headers=ADMIN_HEADERS,
    )
    assert withoutRef.status_code == 422, withoutRef.text

    confirmed = await client.post(
        f"{TERM_PATH}/{created['id']}/confirm",
        json={"evaluationRef": "ONT-06-C11", "note": "按制度第二条口径"},
        headers=ADMIN_HEADERS,
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "APPROVED"
    assert body["evaluationRef"] == "ONT-06-C11"
    assert body["reviewedBy"] == "test-admin"
    assert body["reviewedAt"] is not None
    assert body["effectiveFrom"] is not None

    listed = await client.get(TERM_PATH, headers=USER_HEADERS)
    assert CANDIDATE_TERM in listed.text

    prompt = await _promptText(dbSession)
    assert CANDIDATE_TERM in prompt


async def test_reject_keeps_candidate_out_of_prompt(
    client: AsyncClient, dbSession: AsyncSession, reviewEnabled: None
) -> None:
    """拒绝后候选永不进 prompt。"""
    created = await _submitCandidate(client)

    rejected = await client.post(
        f"{TERM_PATH}/{created['id']}/reject",
        json={"note": "口径与制度第二条不一致"},
        headers=ADMIN_HEADERS,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"

    prompt = await _promptText(dbSession)
    assert CANDIDATE_TERM not in prompt


async def test_new_version_supersedes_old_and_rollback_restores_it(
    client: AsyncClient, dbSession: AsyncSession, reviewEnabled: None
) -> None:
    """版本 / 回滚：新版本确认后旧版本被顶替，回滚恢复旧版本。"""
    legacy = await client.post(
        TERM_PATH,
        json={"term": "供货量", "definition": "到货数量（标准单位）"},
        headers=ADMIN_HEADERS,
    )
    assert legacy.status_code == 201, legacy.text
    legacyId = legacy.json()["id"]

    candidate = await _submitCandidate(client, term="供货量")
    assert candidate["version"] == 2, candidate
    confirmed = await client.post(
        f"{TERM_PATH}/{candidate['id']}/confirm",
        json={"evaluationRef": "ONT-06-C11"},
        headers=ADMIN_HEADERS,
    )
    assert confirmed.status_code == 200, confirmed.text

    history = await client.get(
        f"{CANDIDATES_PATH}?status=SUPERSEDED", headers=ADMIN_HEADERS
    )
    assert history.status_code == 200, history.text
    superseded = {item["id"]: item for item in history.json()}
    assert legacyId in superseded
    assert superseded[legacyId]["status"] == "SUPERSEDED"
    assert superseded[legacyId]["effectiveTo"] is not None
    assert superseded[legacyId]["supersededById"] == candidate["id"]

    rolled = await client.post(
        f"{TERM_PATH}/rollback",
        json={"term": "供货量", "note": "回滚到上一版"},
        headers=ADMIN_HEADERS,
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["id"] == legacyId
    assert rolled.json()["status"] == "APPROVED"

    listed = await client.get(TERM_PATH, headers=USER_HEADERS)
    terms = [item["term"] for item in listed.json()]
    assert terms.count("供货量") == 1


async def test_legacy_direct_write_keeps_publishing_immediately(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """**既有 admin 直写语义不变**：仍然「建了就生效」（不擅自降级为候选）。"""
    created = await client.post(
        TERM_PATH,
        json={"term": "占比", "definition": "某值占总量的比例"},
        headers=ADMIN_HEADERS,
    )

    assert created.status_code == 201, created.text
    assert created.json()["status"] == "APPROVED"
    assert created.json()["version"] == 1

    prompt = await _promptText(dbSession)
    assert "占比" in prompt

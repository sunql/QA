"""D04 · P1-07 用量对账（V1.3）—— 真实 PostgreSQL + 完整 API 链路。

任务书 D04.04 / §4 验收矩阵：

- **P1-07.V13-02**　断流与失败有记录，计费成功调用无漏记或双计
- **P1-07.X08**　　 失败一次后成功再重放记录 ⇒ 实际尝试可追踪，账单不重计

对账口径（**可执行判据**，不是描述）：

1. **不双计**：一次 chat 的账本 token 之和必须**等于**响应里报告的
   ``tokensUsed``（多 1 个就是重复记，少 1 个就是漏记）；
2. **不漏记**：失败 / 降级尝试也要有留痕行（``failed_*`` / ``fallback_*``），
   但它们是**另一次尝试**，不是成功调用的重复；
3. **可归并**：同一轮（同一执行号）的多次调用挂在同一把号上；
4. **跨账本不冒领**：chat 的调用只进会话账本，**不得**同时出现在 wiki 账本。

不使用 sqlite、不直接调 service：全部经 ``POST /api/v1/chat``。
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.domain.wiki_learning_models import WikiTokenUsage
from app.services.usage_reconciliation_service import (
    diffAgainstReported,
    loadUsageRows,
    reconcileUsageRows,
)
from app.tests.integration.test_chat_api import (
    _chat_payload,
    _FakeAdapter,
    _PipelineLlm,
    _StubEmbeddingService,
)
from app.tests.integration.test_v13_d04_route_policy import (
    _CountingLlm,
    _installChatFakes,
    _seedDatasource,
    _seedModel,
    _seedOntologyClass,
)


class TestLedgerMatchesReportedUsage:
    async def test_ledger_tokens_equal_reported_tokens(
        self, client, dbSession, monkeypatch
    ) -> None:
        """V13-02：账本 token 之和 == 响应报告的 tokensUsed（不双计、不漏记）。"""
        await _seedModel(dbSession, modelName="ext-model")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s1")
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()

        rows = await loadUsageRows(dbSession, sessionId="rec-s1")
        assert rows, "成功调用必须落计量行"

        diff = diffAgainstReported(
            rows,
            reportedTokens=int(body["tokensUsed"]),
            reportedCost=Decimal(str(body["cost"])),
        )
        assert diff.tokenDelta == 0, (
            f"账本与报告不一致（疑似重复或漏记）：{diff.tokenDelta}"
        )
        assert diff.isConsistent is True

    async def test_execution_id_is_stamped_on_usage_rows(
        self, client, dbSession, monkeypatch
    ) -> None:
        """D04.04：计量行挂上**执行号** ⇒ 同一轮可归并。"""
        await _seedModel(dbSession, modelName="ext-model")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s2")
        )
        assert resp.status_code == 200, resp.text

        rows = await loadUsageRows(dbSession, sessionId="rec-s2")
        stamped = [r for r in rows if r.execution_id is not None]
        assert stamped, "至少一行必须挂上执行号"
        # 同一轮 ⇒ 同一把号（不得出现两把号）
        executionIds = {str(r.execution_id) for r in stamped}
        assert len(executionIds) == 1, f"同一轮只应有一把执行号，实际 {executionIds}"

        # 按执行号回查 ⇒ 拿到同一批行
        byExecution = await loadUsageRows(
            dbSession, executionId=stamped[0].execution_id
        )
        assert len(byExecution) == len(stamped)

    async def test_second_round_uses_a_new_execution_id(
        self, client, dbSession, monkeypatch
    ) -> None:
        """第二轮 = 新的执行（新的号）⇒ 归并不会把两轮混成一把。"""
        await _seedModel(dbSession, modelName="ext-model")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        first = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s3")
        )
        assert first.status_code == 200, first.text
        second = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s3")
        )
        assert second.status_code == 200, second.text

        rows = await loadUsageRows(dbSession, sessionId="rec-s3")
        executionIds = {
            str(r.execution_id) for r in rows if r.execution_id is not None
        }
        assert len(executionIds) == 2, f"两轮应是两把执行号，实际 {executionIds}"

    async def test_ledger_does_not_leak_into_wiki_ledger(
        self, client, dbSession, monkeypatch
    ) -> None:
        """跨账本不冒领：chat 的调用只进会话账本，wiki 账本必须为空。"""
        await _seedModel(dbSession, modelName="ext-model")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s4")
        )
        assert resp.status_code == 200, resp.text

        wikiRows = list(
            (await dbSession.execute(select(WikiTokenUsage))).scalars().all()
        )
        assert wikiRows == [], "chat 的调用不得冒领 wiki 账本"
        assert llm.calls > 0


class TestFailedAttemptIsAuditedNotDoubleCounted:
    async def test_failed_then_fallback_keeps_ledger_consistent(
        self, client, dbSession, monkeypatch
    ) -> None:
        """X08：失败一次后成功 ⇒ 两次尝试都有留痕，但账单**不重复**。

        口径：失败尝试记 ``fallback_<purpose>`` 留痕行（token 取异常里能测得的，
        取不到就是 0/0），成功尝试记实际业务 purpose ⇒ **同一批 token 不会被
        记两次**。这里断言：留痕行存在 + 账本合计 == 响应报告值。
        """
        from app.domain.exceptions import LlmClientError

        failing = await _seedModel(
            dbSession, modelName="cheap-ext", costInput=0.0001
        )
        await _seedModel(dbSession, modelName="allowed-ext", costInput=0.004)
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)

        class _Failing:
            def __init__(self) -> None:
                self.calls = 0

            async def complete(self, messages: list, **kwargs) -> object:
                self.calls += 1
                raise LlmClientError("provider 503", provider="test")

        spy = _Failing()

        def _factory(config):
            return spy if config.id == failing.id else _PipelineLlm()

        import app.api.v1.chat as chat_module
        from app.config import Settings
        from app.services.model_router_service import ModelRouterService

        monkeypatch.setattr(
            chat_module._service,
            "_modelRouter",
            ModelRouterService(settings=Settings(SESSION_BUDGET=0), affinityTurns=0),
        )
        monkeypatch.setattr(chat_module._service, "_llmFactory", _factory)
        monkeypatch.setattr(
            chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter()
        )
        monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "rec-s5")
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()

        rows = await loadUsageRows(dbSession, sessionId="rec-s5")
        reconciliation = reconcileUsageRows(rows)
        assert reconciliation.auditRowCount >= 1, "失败尝试必须有留痕行"

        diff = diffAgainstReported(
            rows,
            reportedTokens=int(body["tokensUsed"]),
            reportedCost=Decimal(str(body["cost"])),
        )
        assert diff.tokenDelta == 0, (
            f"降级路径下账本与报告不一致（疑似双计）：{diff.tokenDelta}"
        )
        # 失败尝试的真实调用次数有界：一次 chat 最多 4 个 LLM 阶段
        # （nl2sql / 图表标签 / answer / 计划）× 每阶段 ≤ RETRY_MAX_ATTEMPTS 次
        # ⇒ 总数有上界（不是无限重试）。
        from app.services.llm_retry_policy import RETRY_MAX_ATTEMPTS

        assert 0 < spy.calls <= RETRY_MAX_ATTEMPTS * 4, (
            f"失败尝试次数应受限，实际 {spy.calls}"
        )


class TestUsageDiffEmission:
    """把一次真实 chat 的**对账结果**打成 CSV（供 D04 交接件 ``usage-diff.csv``）。

    这是**取证型**用例：它不判定对错，只把账本与报告值的差异**按行**吐出来，
    便于下游（A02 / B01 / D07）拿同一份数据做横向对照。
    """

    async def test_emit_usage_diff_rows(
        self, client, dbSession, monkeypatch
    ) -> None:
        await _seedModel(dbSession, modelName="ext-model")
        ds = await _seedDatasource(dbSession, controlled=False)
        await _seedOntologyClass(dbSession)
        llm = _CountingLlm()
        _installChatFakes(monkeypatch, llm=llm)

        resp = await client.post(
            "/api/v1/chat", json=_chat_payload("各供应商收货量", ds.id, "diff-s1")
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()

        rows = await loadUsageRows(dbSession, sessionId="diff-s1")
        diff = diffAgainstReported(
            rows,
            reportedTokens=int(body["tokensUsed"]),
            reportedCost=Decimal(str(body["cost"])),
        )

        print("USAGE_DIFF_BEGIN")
        print("sessionId,purpose,modelName,promptTokens,completionTokens,cost,costSource,executionId")
        for row in rows:
            print(
                ",".join(
                    [
                        row.session_id,
                        str(row.purpose or ""),
                        str(row.model_name or ""),
                        str(row.prompt_tokens),
                        str(row.completion_tokens),
                        str(row.cost),
                        str(row.cost_source or ""),
                        str(row.execution_id or ""),
                    ]
                )
            )
        print(
            f"TOTAL,{diff.ledgerTokens and len(rows) or len(rows)},{diff.ledgerTokens},{diff.ledgerCost},{diff.reportedTokens},{diff.reportedCost},{diff.tokenDelta}"
        )
        print("USAGE_DIFF_END")

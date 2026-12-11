"""对话流式接口（SSE）集成测试（5.6）。

验证 HTTP 契约：
- POST /api/v1/chat/stream 返回 text/event-stream
- 事件序列：meta → sql → chart → token* → done
- token 增量可拼接为完整回答；done 携带累计 token/成本
- chitchat：meta(chitchat) → token(问候) → done(0 token)
- 数据源不存在 → meta + error 事件
"""

from __future__ import annotations

import json

from app.infrastructure.llm.base_client import StreamChunk
from app.services.messages_zh import (
    MSG_FIELD_HINT_HEADING,
    MSG_FIELD_HINT_MISSING_LABEL,
    MSG_FIELD_HINT_MISSING_UNIT,
)
from app.services.stream_events import (
    EVENT_CHART,
    EVENT_CLASS_RECALL,
    EVENT_DONE,
    EVENT_ERROR,
    EVENT_META,
    EVENT_MULTI_STEP_PLAN,
    EVENT_PLAN,
    EVENT_SQL,
    EVENT_STEP_PLAN,
    EVENT_STEP_RESULT,
    EVENT_TOKEN,
)
from app.tests.integration.test_chat_api import _FakeAdapter, _RouterFor, _seed, _StubEmbeddingService

# `_seed` 的 NAME / QTY 都没有别名、QTY 没有单位 ⇒ 回答末尾的提示是确定性的
# （Task 6：字段治理提示随正文下发并入落库文本）。
# 文案 SSOT 在 messages_zh（标题现已改为「### 治理优化」章节）；这里用常量拼装，
# 避免散落硬编码在文案改版后再次漂移（本断言曾因标题改名而假红）。
_BODY_ANSWER = "查询完成，共 2 条记录。"
_HINT_SUFFIX = (
    f"\n\n{MSG_FIELD_HINT_HEADING}\n"
    + MSG_FIELD_HINT_MISSING_LABEL.format(fields="NAME、QTY")
    + "\n"
    + MSG_FIELD_HINT_MISSING_UNIT.format(fields="QTY")
)


class _StreamingPipelineLlm:
    """非流式 complete() 供计划/SQL/chart；流式 completeStream() 供回答。"""

    async def complete(self, messages: list, **kwargs) -> object:
        system = messages[0].content
        user = messages[1].content

        class _Resp:
            content = ""
            modelName = "test-model"
            promptTokens = 10
            completionTokens = 5

        if "图表类型" in user:
            _Resp.content = '{"title":{"text":"t"},"series":[{"type":"bar","data":[1,2]}]}'
        elif "解析为查询计划" in system:
            _Resp.content = '{"target":"各供应商的收货数量汇总","selectedClasses":["PRECEIPT"]}'
        elif "生成 SQL 时必须" in system:
            _Resp.content = (
                "```sql\nSELECT NAME, SUM(QTY) AS TOTAL_QTY FROM ZJTH.PRECEIPT "
                "GROUP BY NAME FETCH FIRST 10 ROWS ONLY\n```"
            )
        else:
            _Resp.content = "查询完成，共 2 条记录，各供应商收货量分布如下。"
        return _Resp()

    async def completeStream(self, messages: list, **kwargs):
        """回答流：两段增量 + 末块携带 token 统计。"""
        for piece in ("查询完成，", "共 2 条记录。"):
            yield StreamChunk(
                content=piece, isDone=False, promptTokens=0, completionTokens=0, modelName="test-model"
            )
        yield StreamChunk(
            content="", isDone=True, promptTokens=10, completionTokens=5, modelName="test-model"
        )


def _installStreamFakes(monkeypatch, config) -> None:
    """用流式 fake 替换 ChatService 的路由 / LLM / 适配器 / embedding。"""
    import app.api.v1.chat as chat_module

    monkeypatch.setattr(chat_module._service, "_modelRouter", _RouterFor(config))
    monkeypatch.setattr(chat_module._service, "_llmFactory", lambda c: _StreamingPipelineLlm())
    monkeypatch.setattr(chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter())
    monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())


def _parseFrames(text: str) -> list[tuple[str, dict]]:
    """解析 SSE 帧：event: X / data: {json}，按空行分隔。"""
    frames: list[tuple[str, dict]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        event: str | None = None
        data: dict | None = None
        for line in block.split("\n"):
            if line.startswith("event: "):
                event = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        frames.append((event or "", data or {}))
    return frames


class TestChatStreamApi:
    async def test_streams_full_pipeline_events(self, client, dbSession, monkeypatch) -> None:
        config, ds = await _seed(dbSession)
        _installStreamFakes(monkeypatch, config)

        resp = await client.post(
            "/api/v1/chat/stream",
            json={"sessionId": "s1", "question": "各供应商的收货数量汇总", "datasourceId": ds.id},
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("text/event-stream")

        frames = _parseFrames(resp.text)
        events = [e for e, _ in frames]
        # 2026-08-16：单步查询也下发执行计划事件：
        # meta → class_recall → multi_step_plan → step_plan → plan → sql → chart
        # → token×2（正文）+ [字段治理提示帧] → step_result → done
        assert events[0] == EVENT_META
        assert events[1] == EVENT_CLASS_RECALL
        assert events[2] == EVENT_MULTI_STEP_PLAN
        assert frames[2][1]["steps"][0]["stepIndex"] == 0
        assert events[3] == EVENT_STEP_PLAN
        assert events[4] == EVENT_PLAN
        assert events[5] == EVENT_SQL
        assert events[6] == EVENT_CHART
        assert events[-1] == EVENT_DONE
        # step_result 在 done 之前（携带 sql/数据/摘要）
        stepResultFrames = [f for f in frames if f[0] == EVENT_STEP_RESULT]
        assert len(stepResultFrames) == 1
        assert stepResultFrames[0][1]["sql"] is not None
        tokenEvents = [f for f in frames if f[0] == EVENT_TOKEN]
        # 正文两段 + 一段确定性的字段治理提示（Task 6）——多/少一帧都要红
        assert len(tokenEvents) == 3

        metaData = dict(frames[0][1])
        assert metaData["intent"] == "query"
        assert frames[4][1]["plan"]["target"] == "各供应商的收货数量汇总"
        assert "PRECEIPT" in frames[5][1]["sql"]
        chartData = frames[6][1]
        # 期望 bar 而非 pie：决策引擎（2026-09-30 重写，chart-rendering.md）里
        # 「占比」图型由 R02 按 **plan 的 formula** 决定，而本用例的假计划是
        # `{"target": ..., "selectedClasses": ["PRECEIPT"]}` —— 没有 aggregations
        # 就没有 formula，R02 不可达，落到 R12（1 维 + 1 指标）⇒ 柱状。
        # 这里的 pie 是引擎重写前的旧期望（当时图型由 LLM 写 option 决定），
        # 别照着改回去。
        assert chartData["chartType"] == "bar"
        assert chartData["chartOption"] is not None
        assert len(chartData["data"]) == 2
        # token 增量拼接为完整回答：正文 + 确定性的字段治理提示后缀
        answer = "".join(d["content"] for e, d in tokenEvents)
        assert answer == _BODY_ANSWER + _HINT_SUFFIX
        # done 携带累计 token（计划/SQL 30 + chart 15 + answer 15）
        doneData = frames[-1][1]
        assert doneData["tokensUsed"] == 60
        assert doneData["cost"] > 0

    async def test_single_step_chart_and_step_result_carry_table_and_rationale(
        self, client, dbSession, monkeypatch
    ) -> None:
        """可视化输出策略（case ①）：流式单步的 chart 事件与 step_result 帧都带
        tableOption/visualRationale，且 params.kind 是客户端收到的线格式裸字符串 "bar"。

        单步流式发两条帧（chart + step_result 收尾），两条帧的字段同口径——
        漏一条就是「计划卡里没依据」。
        """
        config, ds = await _seed(dbSession)
        _installStreamFakes(monkeypatch, config)

        resp = await client.post(
            "/api/v1/chat/stream",
            json={
                "sessionId": "s1",
                "question": "各供应商的收货数量汇总",
                "datasourceId": ds.id,
                "chartType": "bar",
            },
        )
        assert resp.status_code == 200, resp.text
        frames = _parseFrames(resp.text)
        chartFrames = [f for f in frames if f[0] == EVENT_CHART]
        assert len(chartFrames) == 1
        chartData = chartFrames[0][1]
        assert chartData["chartType"] == "bar"
        assert chartData["tableOption"]["columns"] == ["NAME", "QTY"]
        assert chartData["tableOption"]["truncated"] is False
        assert chartData["visualRationale"]["code"] == "R_FORCED_CLIENT"
        # 关键钉死：线格式契约 —— 客户端收到裸字符串 "bar"，不是 "ChartType.BAR"
        assert chartData["visualRationale"]["params"]["kind"] == "bar"

        stepResultFrames = [f for f in frames if f[0] == EVENT_STEP_RESULT]
        assert len(stepResultFrames) == 1
        sr = stepResultFrames[0][1]
        assert sr["tableOption"] == chartData["tableOption"]
        assert sr["visualRationale"] == chartData["visualRationale"]
        assert sr["visualRationale"]["params"]["kind"] == "bar"

    async def test_stream_records_answer_usage_and_session_messages(
        self, client, dbSession, monkeypatch
    ) -> None:
        config, ds = await _seed(dbSession)
        _installStreamFakes(monkeypatch, config)
        resp = await client.post(
            "/api/v1/chat/stream",
            json={"sessionId": "s1", "question": "各供应商的收货数量汇总", "datasourceId": ds.id},
        )
        assert resp.status_code == 200, resp.text

        from sqlalchemy import select

        from app.domain.models import SessionMessage, SessionTokenUsage

        usages = list((await dbSession.execute(select(SessionTokenUsage))).scalars().all())
        assert sorted(r.purpose for r in usages) == ["answer", "chart", "nl2sql"]

        msgs = list((await dbSession.execute(select(SessionMessage).order_by(SessionMessage.id))).scalars().all())
        assert len(msgs) == 2
        assert msgs[1].role == "assistant"
        # 未治理字段 ⇒ 落库正文必须精确等于「正文 + 确定性提示后缀」
        storedAnswer = msgs[1].content
        assert storedAnswer == _BODY_ANSWER + _HINT_SUFFIX
        # 落库与流式所见逐字一致（同一份 answerPieces）
        streamedAnswer = "".join(
            d["content"] for e, d in _parseFrames(resp.text) if e == EVENT_TOKEN
        )
        assert streamedAnswer == storedAnswer
        # 0105 图表进最终报告：图必须**真的落进库**。只测 schema 与读路径会漏掉
        # 这一层 —— 多处 `_storeSessionMessages` 调用点任何一个漏传，读取侧照样
        # 全绿（读到 None 而已），而导出 PDF 与历史回放会整批没有图。
        assert msgs[1].chart_type == "bar", "落库契约：chart_type 列存裸字符串 \"bar\"（不是 \"ChartType.BAR\" 枚举名）"
        assert msgs[1].chart_option is not None
        assert msgs[0].chart_type is None, "user 行不该带图"
        # 0107：表负载 + 判断依据同轮落库 —— 回放/导出要能离线重建，不能只活在实时响应。
        assert msgs[1].table_option is not None, "表负载必须落进库"
        assert msgs[1].table_option["columns"] == ["NAME", "QTY"]
        assert msgs[1].visual_rationale is not None, "判断依据必须落进库"
        assert msgs[1].visual_rationale["code"] == "R12_CATEGORY_BAR"
        assert msgs[0].table_option is None, "user 行不该带表"
        assert msgs[0].visual_rationale is None, "user 行不该带依据"

    async def test_chitchat_streams_greeting(self, client, dbSession) -> None:
        resp = await client.post(
            "/api/v1/chat/stream",
            json={"sessionId": "s1", "question": "你好", "datasourceId": 1},
        )
        assert resp.status_code == 200, resp.text
        frames = _parseFrames(resp.text)
        events = [e for e, _ in frames]
        assert events[0] == EVENT_META
        assert dict(frames[0][1])["intent"] == "chitchat"
        assert events[1] == EVENT_TOKEN
        assert "智能问答助手" in frames[1][1]["content"]
        assert events[2] == EVENT_DONE
        assert frames[2][1]["tokensUsed"] == 0
        # 无 sql / chart 事件
        assert EVENT_SQL not in events
        assert EVENT_CHART not in events
        # 4-4：闲聊轮也持久化消息（user + assistant），历史链不断
        from sqlalchemy import select

        from app.domain.models import SessionMessage

        msgs = list((await dbSession.execute(select(SessionMessage))).scalars().all())
        assert len(msgs) == 2
        assert {m.role for m in msgs} == {"user", "assistant"}

    async def test_datasource_missing_emits_error_event(self, client, dbSession) -> None:
        resp = await client.post(
            "/api/v1/chat/stream",
            json={"sessionId": "s1", "question": "查询各供应商收货数量", "datasourceId": 99999},
        )
        assert resp.status_code == 200, resp.text
        frames = _parseFrames(resp.text)
        events = [e for e, _ in frames]
        assert events[0] == EVENT_META  # 先告知意图，再报错
        assert events[1] == EVENT_ERROR
        assert "不存在" in frames[1][1]["error"]
        assert frames[1][1]["errorType"] == "domain"  # 4-1：NotFoundError 属领域错误
        # 4-4：出错轮也持久化消息（user + assistant）
        from sqlalchemy import select

        from app.domain.models import SessionMessage

        msgs = list((await dbSession.execute(select(SessionMessage))).scalars().all())
        assert len(msgs) == 2
        assert {m.role for m in msgs} == {"user", "assistant"}

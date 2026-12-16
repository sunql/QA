"""对话流水线的 fake 依赖（模型路由 / LLM / 业务库适配器 / embedding）。

从 ``test_chat_api.py`` 抽出，供**P1-01 旧链路基线录制**与其它对话契约用例共用
（避免在多个测试文件里各抄一份 ⇒ 行为漂移时只改一处）。

⚠️ 为什么需要 fake：避免 tiktoken 编码下载与真实外部调用（DeepSeek / Oracle）
⇒ 基线录制必须**确定性**可重放（同一 SHA 跑三次要得到同一份基线）。
"""

from __future__ import annotations

from decimal import Decimal

from app.domain.models import DataSource, LlmConfig, OntologyClass, OntologyProperty
from app.infrastructure.llm.base_client import StreamChunk
from app.infrastructure.security.crypto import encryptApiKey

#: 业务库假数据（形状贴近真实：Oracle 的大写列名 + Decimal）
ROWS = [{"NAME": "A", "QTY": Decimal(10)}, {"NAME": "B", "QTY": Decimal(20)}]


class _PipelineLlm:
    """按 prompt 内容路由回复：计划 / SQL / 图表 JSON / 回答；记录每次调用消息。"""

    def __init__(self) -> None:
        self.calls: list[list[tuple[str, str]]] = []

    async def complete(self, messages: list, **kwargs) -> object:
        self.calls.append([(m.role, m.content) for m in messages])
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
            _Resp.content = (
                '{"target":"各供应商的收货数量汇总","selectedClasses":["PRECEIPT"],'
                '"selectedProperties":["NAME","QTY"],"groupBy":["NAME"]}'
            )
        elif "生成 SQL 时必须" in system:
            _Resp.content = (
                "```sql\nSELECT NAME, SUM(QTY) AS TOTAL_QTY FROM ZJTH.PRECEIPT "
                "GROUP BY NAME FETCH FIRST 10 ROWS ONLY\n```"
            )
        else:
            _Resp.content = "查询完成，共 2 条记录，各供应商收货量分布如下。"
        return _Resp()


    async def completeStream(self, messages: list, *, model: str | None = None, **kwargs):
        """流式补全（fake）：按 complete 的路由产出正文，分两块吐出 + 末块带 token。

        ⚠️ 流式链路（``/chat/stream``）走的是 ``client.completeStream`` ⇒ 没有它
        就会 AttributeError ⇒ SSE 收一个 ``error`` 帧（基线会录到「失败形状」，
        等于把 bug 固化进基线）。
        """
        resp = await self.complete(messages, **kwargs)
        text = str(resp.content or "")
        half = max(1, len(text) // 2)
        yield StreamChunk(
            content=text[:half],
            isDone=False,
            promptTokens=10,
            completionTokens=3,
            modelName="test-model",
        )
        yield StreamChunk(
            content=text[half:],
            isDone=False,
            promptTokens=10,
            completionTokens=5,
            modelName="test-model",
        )
        yield StreamChunk(
            content="",
            isDone=True,
            promptTokens=10,
            completionTokens=5,
            modelName="test-model",
        )


class _FakeAdapter:
    async def execute_read_only(self, sql: str) -> list[dict]:
        return ROWS


async def seedChatFixture(session) -> tuple[LlmConfig, DataSource]:
    """写入模型配置、数据源与本体类，返回 (config, ds)。"""
    config = LlmConfig(
        model_name="test-model",
        provider="openai",
        cost_per_1k_input=Decimal("0.001"),
        cost_per_1k_output=Decimal("0.002"),
    )
    ds = DataSource(
        name="ZJTH",
        type="oracle",
        host="h",
        port=1521,
        database_name="svc",
        username="u",
        password_encrypted=encryptApiKey("secret"),
        is_active=True,
        is_default=True,
    )
    cls = OntologyClass(
        class_name="PRECEIPT",
        class_alias="收货单",
        source_table="ZJTH.PRECEIPT",
        properties=[
            OntologyProperty(property_name="NAME", data_type="STRING", source_column="NAME"),
            OntologyProperty(property_name="QTY", data_type="DECIMAL", source_column="QTY"),
        ],
    )
    session.add_all([config, ds, cls])
    await session.commit()
    await session.refresh(config)
    await session.refresh(ds)
    return config, ds


class _RouterFor:
    """固定返回指定模型配置的假路由。"""

    def __init__(self, config: LlmConfig) -> None:
        self._config = config

    def selectModel(self, configs, prompt, ctx) -> LlmConfig:
        return self._config

    def selectFallbackModel(self, configs, excludeId) -> LlmConfig | None:
        return None


class _StubEmbeddingService:
    """embedding 的占位实现：不触达真实 embedding API。

    ⚠️ **两个方法都要有**：写入（``storeQueryEmbedding``，fire-and-forget）
    与**检索**（``searchSimilarQueries``，few-shot 相似历史查询）——
    少一个 ⇒ 链路走到那里直接 AttributeError ⇒ 基线会把「失败形状」录进去。
    """

    async def storeQueryEmbedding(self, **kwargs) -> None:
        return None

    async def searchSimilarQueries(self, *args, **kwargs) -> list:
        return []


def installChatFakes(monkeypatch, config: LlmConfig) -> _PipelineLlm:
    """用 fake 替换 ChatService 的模型路由 / LLM 工厂 / 适配器 / embedding。

    返回 LLM fake（可断言调用次数：重试/多轮会多调）。
    """
    import app.api.v1.chat as chat_module

    llm = _PipelineLlm()
    monkeypatch.setattr(chat_module._service, "_modelRouter", _RouterFor(config))
    monkeypatch.setattr(chat_module._service, "_llmFactory", lambda c: llm)
    monkeypatch.setattr(chat_module._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter())
    monkeypatch.setattr(chat_module._service, "_embedding", _StubEmbeddingService())
    return llm


def chatPayload(
    question: str, datasourceId: int = 1, sessionId: str = "s1"
) -> dict:
    return {"sessionId": sessionId, "question": question, "datasourceId": datasourceId}

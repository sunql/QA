"""D10 · 知识文档（Harness/wiki）↔ 程序定义 对齐守卫。

**背景**：V27–V35 九项发现全部属「文档 / 注释漂移」——代码行为本身是对的，
错的是 wiki 与代码注释。本用例把其中**可机器判定**的部分钉成回归：

| 编号 | wiki | 守卫点 |
|---|---|---|
| V28 | `agent-loop.md` | `AgentLoopResult` 字段集 == dataclass 实际字段；`max_iterations` 默认值 == 函数签名默认值 |
| V29 | `agent-runtime.md` | 路径 A 六步链路里「绑定缓存」必须排在「status」之前；只读白名单个数 == 代码常量 |
| V31 | `data-model.md` | Milvus 实际集合名（代码常量）必须出现；Neo4j 节点身份写 `unified_id` |
| V32 | `chat-service-assessment.md` / `agent-loop.md` | 不得再宣称「L4 由 AGENT_RUN 单独触发」 |
| V33 | `agent-tool-maintenance.md` | 快照里的 handler / extractor 个数 == 代码字典长度 |
| V34 | `Harness/wiki/**` | 不得再宣称「/preview 的 302 会丢 query」（后端已保留 versionId） |

**口径**：所有期望值**从程序定义推导**（``dataclasses.fields`` / ``inspect.signature``
/ 字典长度 / 常量表），wiki 里的数字只作为被校验对象 ⇒ wiki 漂移即红。
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from pathlib import Path

import pytest

from app.services.agent_orchestration_validation import READ_ONLY_HANDLER_REFS
from app.services.agent_runtime_service import AgentLoopResult, run_agent_loop
from app.services.agent_tools import ARG_EXTRACTORS, BUILTIN_HANDLERS, NL2SQL_HANDLERS
from app.infrastructure import milvus_collections as collectionsModule

_ROOT = Path(__file__).resolve().parents[4]
_WIKI_DIR = _ROOT / "Harness" / "wiki"


def _wiki(name: str) -> str:
    return (_WIKI_DIR / name).read_text(encoding="utf-8")


class TestAgentLoopDocAlignment:
    def test_agent_loop_result_fields_match_dataclass(self) -> None:
        """wiki 里贴的 AgentLoopResult 字段集必须等于 dataclass 实际字段集。"""
        doc = _wiki("agent-loop.md")
        blockStart = doc.index("class AgentLoopResult:")
        tail = doc[blockStart:]
        blockEnd = tail.index("```")
        block = tail[:blockEnd]

        docFields = set(re.findall(r"^\s{4}(\w+)\s*:", block, flags=re.MULTILINE))
        actualFields = {f.name for f in dataclasses.fields(AgentLoopResult)}

        assert docFields, "未能从 agent-loop.md 解析出 AgentLoopResult 字段"
        assert docFields == actualFields, (
            f"agent-loop.md 的字段集与 dataclass 不一致；"
            f"多出：{sorted(docFields - actualFields)}；缺少：{sorted(actualFields - docFields)}"
        )

    def test_max_iterations_default_matches_doc(self) -> None:
        """wiki 写的 max_iterations 默认值必须等于函数签名默认值（当前 10）。"""
        default = inspect.signature(run_agent_loop).parameters["max_iterations"].default
        doc = _wiki("agent-loop.md")
        assert re.search(rf"max_iterations[^\n]*\b{default}\b", doc), (
            f"agent-loop.md 未写明 max_iterations 默认值 {default}"
        )


class TestAgentRuntimeDocAlignment:
    def test_binding_cache_precedes_status_in_run_chain(self) -> None:
        """路径 A：绑定缓存检查在前、status 检查在后（与代码一致）。"""
        doc = _wiki("agent-runtime.md")
        cachePos = doc.index("bindingCache.getToolName")
        statusPos = doc.index("status ≠ ACTIVE")
        assert cachePos < statusPos, (
            "agent-runtime.md 的六步链路顺序与代码相反（代码：绑定缓存 → status）"
        )

    def test_read_only_handler_count_matches_constant(self) -> None:
        """wiki 里「只读白名单 N 个 handler」的 N 必须等于代码常量长度。"""
        doc = _wiki("agent-runtime.md")
        matched = re.search(r"只读白名单\s*(\d+)\s*个 handler", doc)
        assert matched is not None, "agent-runtime.md 未写明只读白名单个数"
        assert int(matched.group(1)) == len(READ_ONLY_HANDLER_REFS), (
            f"wiki 说 {matched.group(1)} 个，代码常量是 {len(READ_ONLY_HANDLER_REFS)} 个"
        )


class TestToolMaintenanceDocAlignment:
    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("BUILTIN handler", len(BUILTIN_HANDLERS)),
            ("NL2SQL handler", len(NL2SQL_HANDLERS)),
            ("arg_extractor", len(ARG_EXTRACTORS)),
        ],
    )
    def test_snapshot_counts_match_code(self, label: str, expected: int) -> None:
        """wiki 快照里的 handler / extractor 个数必须等于代码字典长度。"""
        doc = _wiki("agent-tool-maintenance.md")
        numbers = [
            int(n)
            for n in re.findall(rf"{re.escape(label)}\D{{0,4}}?（(\d+)", doc)
        ]
        assert numbers, f"agent-tool-maintenance.md 未找到「{label}（N）」写法"
        for number in numbers:
            assert number == expected, (
                f"agent-tool-maintenance.md 的「{label}」写 {number}，代码实际 {expected}"
            )


class TestDataModelDocAlignment:
    @pytest.mark.parametrize(
        "constantName",
        [
            "CLASS_COLLECTION_NAME",
            "PROPERTY_COLLECTION_NAME",
            "METRIC_COLLECTION_NAME",
            "KPI_COLLECTION_NAME",
            "DOCUMENT_EMBEDDINGS_COLLECTION",
            "DOCUMENT_EMBEDDINGS_V2_COLLECTION",
        ],
    )
    def test_milvus_collection_names_are_documented(self, constantName: str) -> None:
        """data-model.md 必须写出代码里真实存在的 Milvus 集合名。"""
        collectionName = getattr(collectionsModule, constantName)
        doc = _wiki("data-model.md")
        assert collectionName in doc, (
            f"data-model.md 缺 Milvus 集合 {collectionName}（{constantName}）"
        )

    def test_neo4j_node_identity_uses_unified_id(self) -> None:
        """本体图节点身份是 unified_id（不是自增 id）。"""
        doc = _wiki("data-model.md")
        graphSection = doc[doc.index("## 本体图（Neo4j）"):]
        graphSection = graphSection[: graphSection.index("\n## ")]
        assert "unified_id" in graphSection, "data-model.md 的 Neo4j 节未写 unified_id"


class TestL4TriggerDocAlignment:
    def test_chat_assessment_does_not_claim_agent_run_triggers_l4(self) -> None:
        """L4 由探索性关键词触发；AGENT_RUN 意图走的是「指名 Agent 单工具直跑」。"""
        doc = _wiki("chat-service-assessment.md")
        assert "由 `IntentType.AGENT_RUN` **单独触发**" not in doc, (
            "chat-service-assessment.md 仍宣称 L4 由 AGENT_RUN 单独触发（与代码冲突）"
        )
        assert "探索性关键词" in doc, "chat-service-assessment.md 未写明 L4 的关键词触发条件"

    def test_agent_loop_doc_does_not_claim_agent_run_triggers_l4(self) -> None:
        """agent-loop.md 同样不得宣称 L4 由 AGENT_RUN 单独触发。"""
        doc = _wiki("agent-loop.md")
        assert "L4 由 `IntentType.AGENT_RUN` 意图**单独触发**" not in doc, (
            "agent-loop.md 仍宣称 L4 由 AGENT_RUN 单独触发（与代码冲突）"
        )


class TestPreviewRedirectDocAlignment:
    @pytest.mark.parametrize(
        "wikiName",
        [
            "document-center.md",
            "document-pipeline.md",
            "document-review.md",
        ],
    )
    def test_no_stale_claim_that_preview_302_drops_query(self, wikiName: str) -> None:
        """`/preview` 的 302 已保留 versionId ⇒ wiki 不得再宣称「会丢 query」。"""
        doc = _wiki(wikiName)
        for stale in ("302 会丢 query", "302 丢参", "会丢弃 query 参数", "302 **会丢 query**"):
            assert stale not in doc, f"{wikiName} 仍宣称「{stale}」（后端已保留 versionId）"

"""V1.5 INT-03 主记录（在 A05 主记录之上补**生成与引用**维度）。

## 为什么另立主记录

A05 的 :class:`scripts.eval.fusion.main_record.MainRecord` 覆盖的是
**数据路径**（期望/实测/开关/执行号/SQL 摘要/耗时）。INT-03 还要记录
**生成阶段**：实际服务模型、Token 与成本、注入的文档依据、逐条引用、
解析出的数值、候选版本、重试序号。

⇒ V1.5 主记录 = A05 主记录字段 **∪** 生成字段（**不改** A05 的契约，
A05 的既有归档与测试不受影响）。

## 唯一性口径

``(batch, 题号, 模式, 候选版本)`` 下 **attempt == 1** 唯一；
``attempt >= 2`` 为重试旁证（另存，不覆盖主记录）。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

__all__ = [
    "V15_RECORD_STATUSES",
    "V15MainRecord",
    "newV15ExecutionId",
]

#: 主记录状态词表（**只有 PASS 可计成功**）。
V15_RECORD_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "TIMEOUT")


def newV15ExecutionId() -> str:
    """新执行号（每条记录独立取号，严禁跨模式/跨记录复用）。"""
    return str(uuid.uuid4())


@dataclass(frozen=True)
class V15MainRecord:
    """一条 V1.5 融合问答主记录（不可变）。"""

    batch: str
    candidateVersion: str
    sha: str
    sampleId: str
    mode: str
    attempt: int
    principalAlias: str
    snapshotHash: str
    flagsEffective: dict[str, str]
    executionId: str
    sessionId: str
    sqlDigest: str
    evidenceIds: tuple[str, ...]
    outcome: str
    latencyMs: int
    taskId: str
    caseId: str
    commit: str
    environment: str
    fixtureHash: str
    expected: dict[str, Any]
    observed: dict[str, Any]
    status: str
    evidence: tuple[str, ...]
    owner: str
    # ── 生成阶段（V1.5 新增）──
    modelRef: str = ""
    modelConfigId: int | None = None
    modelAllowedForControlledData: bool = False
    promptTokens: int = 0
    completionTokens: int = 0
    cost: str = "0"
    documentContextInjected: bool = False
    documentContextChars: int = 0
    citations: tuple[str, ...] = ()
    values: tuple[dict[str, Any], ...] = ()
    answerText: str = ""
    error: str = ""
    createdAt: str = ""
    # ── V1.5.2 INT-03 增补（可追溯性：提示版本 / 召回结果 / 行键 / 原件定位）──
    #: 实际使用的 **system prompt 指纹**（sha256 前 16 位）⇒ 提示版本可核。
    promptVersion: str = ""
    #: **实际召回结果**的文档引用（生产检索返回的 ref；页级优先）⇒ 与模型引用区分。
    retrievalRefs: tuple[str, ...] = ()
    #: 实际召回证据的版本/定位审计串（版本未知记 ``unknown``；O-5/O-10）。
    retrievalVersions: tuple[str, ...] = ()
    #: **行键**（数据面证据引用的行标识，如 ``PROC-D1``）⇒ 可回查原件。
    rowKeys: tuple[str, ...] = ()
    #: **原件定位**（文档面证据引用，如 ``DOC-EVAL-001#p1``）。
    originalLocator: tuple[str, ...] = ()
    #: 数值来源类型（``data`` / ``document``）。
    sourceKind: str = "data"
    #: 规则命中原因（01 / 11 模式的获准规则追溯；无登记册 ⇒ 不可追溯）。
    ruleTrace: str = ""

    def __post_init__(self) -> None:
        if self.status not in V15_RECORD_STATUSES:
            raise ValueError(
                f"status 取值非法：{self.status!r}（允许 {V15_RECORD_STATUSES}）"
            )
        if self.attempt < 1:
            raise ValueError("attempt 非法（≥1）")

    @property
    def recordKey(self) -> tuple[str, str, str, str]:
        """唯一主记录键（批次, 题号, 模式, 候选版本）。"""
        return (self.batch, self.sampleId, self.mode, self.candidateVersion)

    @property
    def dedupeKey(self) -> str:
        """去重键（题号 × 模式 × 候选版本）。"""
        return f"{self.sampleId}#{self.mode}@{self.candidateVersion}"

    def toDict(self) -> dict[str, Any]:
        """序列化（键序固定 ⇒ diff 稳定）。"""
        return {
            "batch": self.batch,
            "candidate_version": self.candidateVersion,
            "sha": self.sha,
            "sample_id": self.sampleId,
            "mode": self.mode,
            "attempt": self.attempt,
            "principal_alias": self.principalAlias,
            "snapshot_hash": self.snapshotHash,
            "flags_effective": dict(self.flagsEffective),
            "execution_id": self.executionId,
            "session_id": self.sessionId,
            "sql_digest": self.sqlDigest,
            "evidence_ids": list(self.evidenceIds),
            "outcome": self.outcome,
            "latency_ms": self.latencyMs,
            "task_id": self.taskId,
            "case_id": self.caseId,
            "commit": self.commit,
            "environment": self.environment,
            "fixture_hash": self.fixtureHash,
            "expected": dict(self.expected),
            "observed": dict(self.observed),
            "status": self.status,
            "evidence": list(self.evidence),
            "owner": self.owner,
            "model_ref": self.modelRef,
            "model_config_id": self.modelConfigId,
            "model_allowed_for_controlled_data": self.modelAllowedForControlledData,
            "prompt_tokens": self.promptTokens,
            "completion_tokens": self.completionTokens,
            "cost": self.cost,
            "document_context_injected": self.documentContextInjected,
            "document_context_chars": self.documentContextChars,
            "citations": list(self.citations),
            "values": [dict(value) for value in self.values],
            "answer_text": self.answerText,
            "error": self.error,
            "created_at": self.createdAt,
            "prompt_version": self.promptVersion,
            "retrieval_refs": list(self.retrievalRefs),
            "retrieval_versions": list(self.retrievalVersions),
            "row_keys": list(self.rowKeys),
            "original_locator": list(self.originalLocator),
            "source_kind": self.sourceKind,
            "rule_trace": self.ruleTrace,
        }

    def tojsonl(self) -> str:
        """单行 jsonl。"""
        return json.dumps(self.toDict(), ensure_ascii=False, separators=(",", ":"))

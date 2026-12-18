"""A05.05 唯一主记录结构（V1.4 四模式融合问答运行器）。

## 唯一性口径（任务书 §3 A05.05）

以 **批次 + 题号 + 模式** 确定唯一主记录：

- 每版本（``batch``，含 sha/快照哈希）每题（``question_id``）每模式（``mode``）
  **仅一条主记录**（``attempt == 1``）；
- 重试另记 ``attempt >= 2``（单列，不覆盖失败——主记录失败即该题该模式失败）；
- 同一键出现第二条 ``attempt == 1`` ⇒ ``MULTIPLE_MAIN_RECORDS`` 结构冲突，
  调用方必须拒绝（与 A04 ``scoring.py`` 的主记录口径同源）；
- **重试不得挑最高分**：本模块只做结构约束，「挑分」在结构上不可表达
  （主记录恒取 attempt==1，重试行只作旁证）。

## 字段（任务书 §3 建议字段 + 总控 §4 最低字段集）

任务书建议：``batch`` ``sha`` ``question_id`` ``mode`` ``attempt``
``principal_alias`` ``snapshot_hash`` ``flags_effective`` ``execution_id``
``sql_digest`` ``evidence_ids`` ``outcome`` ``latency_ms``。

总控 §4 要求每条结果至少含：``task_id`` ``case_id`` ``commit``
``environment`` ``fixture_hash`` ``expected`` ``observed`` ``status``
``evidence`` ``owner``。

两集合取并集；``attempt`` 单列；``status`` ∈ ``PASS/FAIL/BLOCKED/NA``
（任务书 §4「逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A」）。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, replace
from typing import Any

from scripts.eval.fusion.schema import MODES

__all__ = [
    "MAIN_RECORD_ATTEMPT",
    "RECORD_STATUSES",
    "MAIN_RECORD_FIELDS",
    "MainRecord",
    "RecordConflictError",
    "MainRecordLedger",
    "newExecutionId",
]


#: 主记录的 attempt 值（恒为 1；重试 ≥2 另记）。
MAIN_RECORD_ATTEMPT = 1

#: 结果状态词表（任务书 §4）。
RECORD_STATUSES: tuple[str, ...] = ("PASS", "FAIL", "BLOCKED", "NA")

#: 主记录字段（jsonl 键序固定，便于 diff）。
MAIN_RECORD_FIELDS: tuple[str, ...] = (
    # ── 任务书 §3 建议字段 ──
    "batch",
    "sha",
    "question_id",
    "mode",
    "attempt",
    "principal_alias",
    "snapshot_hash",
    "flags_effective",
    "execution_id",
    "sql_digest",
    "evidence_ids",
    "outcome",
    "latency_ms",
    # ── 总控 §4 最低字段集 ──
    "task_id",
    "case_id",
    "commit",
    "environment",
    "fixture_hash",
    "expected",
    "observed",
    "status",
    "evidence",
    "owner",
    # ── 旁证 ──
    "unified_adapter_engaged",
    "error",
    "created_at",
)


class RecordConflictError(ValueError):
    """同一（批次, 题号, 模式）出现多条主记录 ⇒ 结构冲突。"""


def newExecutionId() -> str:
    """新生成执行号（UUID 字符串；每条记录独立，严禁跨模式复用）。"""
    return str(uuid.uuid4())


@dataclass(frozen=True)
class MainRecord:
    """一条四模式运行主记录（``attempt == 1``）。"""

    batch: str
    sha: str
    question_id: str
    mode: str
    principal_alias: str
    snapshot_hash: str
    flags_effective: dict[str, str]
    execution_id: str
    sql_digest: str
    evidence_ids: tuple[str, ...]
    outcome: str
    latency_ms: int
    task_id: str
    case_id: str
    commit: str
    environment: str
    fixture_hash: str
    expected: dict[str, Any]
    observed: dict[str, Any]
    status: str
    evidence: tuple[str, ...]
    owner: str
    attempt: int = MAIN_RECORD_ATTEMPT
    unified_adapter_engaged: bool = False
    error: str = ""
    created_at: str = ""

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"模式编号非法：{self.mode!r}（允许 {MODES}）")
        if self.attempt < 1:
            raise ValueError(f"attempt 非法：{self.attempt}（≥1）")
        if self.status not in RECORD_STATUSES:
            raise ValueError(f"status 取值非法：{self.status!r}（允许 {RECORD_STATUSES}）")
        if not self.batch.strip():
            raise ValueError("batch 不得为空（唯一主记录键的一部分）")
        if not self.question_id.strip():
            raise ValueError("question_id 不得为空（唯一主记录键的一部分）")
        if not self.execution_id:
            raise ValueError("execution_id 不得为空（每条记录独立取号）")

    @property
    def recordKey(self) -> tuple[str, str, str]:
        """唯一主记录键（批次, 题号, 模式）。"""
        return (self.batch, self.question_id, self.mode)

    def isMainRecord(self) -> bool:
        """是否主记录（``attempt == 1``）。"""
        return self.attempt == MAIN_RECORD_ATTEMPT

    def withRetry(self, *, error: str, latencyMs: int, executionId: str) -> MainRecord:
        """派生一条重试旁证行（``attempt + 1``；**不改主记录**）。"""
        return replace(
            self,
            attempt=self.attempt + 1,
            execution_id=executionId,
            error=error,
            latency_ms=latencyMs,
            status="FAIL",
        )

    def toDict(self) -> dict[str, Any]:
        """序列化（jsonl 一行；键序 = ``MAIN_RECORD_FIELDS``）。"""
        return {
            "batch": self.batch,
            "sha": self.sha,
            "question_id": self.question_id,
            "mode": self.mode,
            "attempt": self.attempt,
            "principal_alias": self.principal_alias,
            "snapshot_hash": self.snapshot_hash,
            "flags_effective": dict(self.flags_effective),
            "execution_id": self.execution_id,
            "sql_digest": self.sql_digest,
            "evidence_ids": list(self.evidence_ids),
            "outcome": self.outcome,
            "latency_ms": self.latency_ms,
            "task_id": self.task_id,
            "case_id": self.case_id,
            "commit": self.commit,
            "environment": self.environment,
            "fixture_hash": self.fixture_hash,
            "expected": dict(self.expected),
            "observed": dict(self.observed),
            "status": self.status,
            "evidence": list(self.evidence),
            "owner": self.owner,
            "unified_adapter_engaged": self.unified_adapter_engaged,
            "error": self.error,
            "created_at": self.created_at,
        }

    def tojsonl(self) -> str:
        """单行 jsonl（键序固定）。"""
        ordered = {key: self.toDict()[key] for key in MAIN_RECORD_FIELDS}
        return json.dumps(ordered, ensure_ascii=False, separators=(",", ":"))


class MainRecordLedger:
    """主记录台账：登记时即执行唯一性校验（重复主记录 ⇒ 异常）。"""

    def __init__(self) -> None:
        self._records: list[MainRecord] = []
        self._mainKeys: dict[tuple[str, str, str], MainRecord] = {}

    def __len__(self) -> int:
        return len(self._records)

    @property
    def records(self) -> tuple[MainRecord, ...]:
        """全部记录（含重试旁证行，写入顺序保留）。"""
        return tuple(self._records)

    @property
    def mainRecords(self) -> tuple[MainRecord, ...]:
        """仅主记录（``attempt == 1``）。"""
        return tuple(record for record in self._records if record.isMainRecord())

    def register(self, record: MainRecord) -> MainRecord:
        """登记一条记录；主记录键冲突 ⇒ ``RecordConflictError``（不覆盖失败）。"""
        if record.isMainRecord():
            existing = self._mainKeys.get(record.recordKey)
            if existing is not None:
                raise RecordConflictError(
                    f"同一主记录键已存在（不得挑选最高分/覆盖失败）："
                    f"batch={record.batch} question_id={record.question_id} "
                    f"mode={record.mode}"
                )
            self._mainKeys[record.recordKey] = record
        self._records.append(record)
        return record

    def hasMainRecord(self, batch: str, questionId: str, mode: str) -> bool:
        """该键是否已有主记录（断点续跑判断用）。"""
        return (batch, questionId, mode) in self._mainKeys

    def missingMainKeys(
        self, batch: str, questionIds: list[str], modes: tuple[str, ...] = MODES
    ) -> list[tuple[str, str, str]]:
        """该批次下缺主记录的（batch, 题号, 模式）键（少题检查）。"""
        missing: list[tuple[str, str, str]] = []
        for questionId in questionIds:
            for mode in modes:
                if not self.hasMainRecord(batch, questionId, mode):
                    missing.append((batch, questionId, mode))
        return missing


def loadLedgerFromjsonl(path: str) -> MainRecordLedger:
    """从 jsonl 恢复台账（断点续跑：已有主记录的键跳过，重试行只作旁证）。"""
    ledger = MainRecordLedger()
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            row = json.loads(text)
            known = {key: row[key] for key in MAIN_RECORD_FIELDS if key in row}
            known["evidence_ids"] = tuple(known.get("evidence_ids") or ())
            known["evidence"] = tuple(known.get("evidence") or ())
            ledger.register(MainRecord(**known))
    return ledger

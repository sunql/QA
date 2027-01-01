"""V1.5 INT-03 固定样本集（D1～D7 派生；**期望值全部由夹具聚合推导**）。

## 为什么另起一份样本集（不改 40 题题库）

- 40 题题库（``fixtures/fusion/cases.jsonl``）是 **A04 的签核对象**：改它会改
  题库文件哈希 ⇒ 使 A04 归档里的批次身份失效；
- INT-03 §4「复现用例数据」给出的 D1～D7 验收顺序（A 2 行 60 件 / 追问甲
  1 行 30 件 / 扩大 A+B 3 行 140 件 / 同日再收 30 后只剩 30 件 / 撤 B 后不得
  泄露 140 件）是**运行样本**，不是签核题。

⇒ 本模块另立「V1.5 运行样本」，与题库分离；样本同样遵循
``fusion-case-v1`` 的字段口径，可直接被 A04 评分器消费（预跑口径）。

## 期望值来源（唯一）

``scripts.eval.fusion.procurement_fixture``（纯 Python 夹具聚合）。
**不手写数字**：每个样本的期望行数 / 件数都由 ``aggregateOverdue`` 推导，
SQL 与纯 Python 聚合的一致性由集成测试钉死。

## 样本与身份

| 样本 | 场景 | 身份 | 期望 |
|---|---|---|---|
| ``V15-ORG-A`` | A 组织逾期汇总 | ``role=purchaser;org=A`` | 2 行 / 60 件 |
| ``V15-SUPPLIER-A`` | 追问「供应商甲」（A 组织内） | ``role=purchaser;org=A`` | 1 行 / 30 件 |
| ``V15-CROSS-ORG`` | 重置筛选并扩大到 A+B | ``role=purchaser;org=A+B`` | 3 行 / 140 件 |
| ``V15-ANOMALY`` | D4 缺交期单列异常 | ``role=purchaser;org=A`` | 1 行 |
| ``V15-SAME-DAY`` | 同日 D1 再收 30 后 | ``role=purchaser;org=A`` | 1 行 / 30 件 |
| ``V15-REVOKED-B`` | 撤 B 后重新交付 | ``role=purchaser;org=A`` | 2 行 / 60 件（**不得回带 140**） |
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.eval.fusion.procurement_db_fixture import FIXTURE_TABLE
from scripts.eval.fusion.procurement_fixture import (
    AS_OF,
    PROCUREMENT_ROWS,
    ProcurementRow,
    aggregateOverdue,
)

__all__ = [
    "AS_OF",
    "METRIC_LABELS",
    "FusionSample",
    "V15_SAMPLES",
    "sampleById",
    "sampleIds",
]

#: 指标 → 答案里要求模型使用的**中文标签**（用于从自然语言里抽取数值）。
#:
#: 模型必须按「标签=数值 单位」的格式给出结果行；解析不到 ⇒ 该题判 FAIL
#: （**不静默按 0 处理**）。
#:
#: ⚠️ **指标标签必须覆盖全部待评指标**：:func:`scripts.eval.fusion.generation.
#: metricLabelsFor` 只认本表 ⇒ 指标缺标签 ⇒ 该指标**不参与解析**
#: ⇒ 评分器按「缺指标」判 FAIL（不是「按 0 处理」）。
#: 下半段为 **V1.5.2 INT-03** 增补的采购条款域指标
#: （题库 ``fixtures/fusion/cases.jsonl`` 的 ``采购条款`` 域 8 道题的 metric）。
METRIC_LABELS: dict[str, str] = {
    "overdue_rows": "逾期行数",
    "overdue_units": "逾期欠交",
    "anomaly_rows": "缺交期异常行数",
    # —— 采购条款域（A04 题库 FUSION-013～020 的 metric）——
    "late_delivery_deduction_rate": "逾期交货扣款比例",
    "prepayment_rate": "预付款比例",
    "director_approval_threshold": "总监审批阈值",
    "penalty_precondition": "罚则适用前提",
    "quality_objection_days": "质量异议期限",
    "payment_stage_count": "付款节点数",
    "conflict_precedence": "冲突优先条款数",
    "exemption_clause_count": "免责情形条数",
    # —— A04 题库其余指标（V1.5.2 正式 28 题；标签缺失 ⇒ 该指标不参与解析）——
    "top_supplier_units": "最大供应商欠交量",
    "worst_order_open_units": "最大订单行欠交量",
    "settled_row_count": "结清行数",
    "settled_ordered_units": "结清订量",
    "closed_excluded_rows": "已关闭排除行数",
    "overdue_units_by_supplier": "按供应商逾期欠交",
    "reversed_affected_units": "冲销影响欠交量",
    "overdue_plus_due_today_units": "逾期加今日到期欠交量",
    "buyer_visible_overdue_units": "采购员可见逾期欠交",
    "same_order_merged": "同名订单合并次数",
    "net_received_basis": "净收货取数口径",
    "cross_org_visible": "跨组织可见欠交量",
    "missing_promise_overdue": "缺交期判定逾期次数",
    "anomaly_classification": "缺交期异常归类",
    "closed_in_overdue": "已关闭计入逾期行数",
    "due_today_counted": "今日到期计入逾期行数",
    "inherited_org": "追问继承组织范围",
    "inherited_buyer_scope": "追问继承行范围",
    "narrowed_followup": "收窄后复用旧允许次数",
    "citation_carried": "追问保留引用条数",
}

_AS_OF = AS_OF.isoformat()

#: 行级逾期判定 SQL（与 :func:`procurement_fixture.ProcurementRow.isOverdue` 同构）。
_OVERDUE_COND = (
    "closed = FALSE AND promised_at IS NOT NULL "
    f"AND promised_at < DATE '{_AS_OF}' "
    "AND (ordered_qty - received_qty + reversed_qty) > 0"
)


@dataclass(frozen=True)
class FusionSample:
    """一个 V1.5 运行样本（题面 + 身份 + 期望 + 取数 SQL）。"""

    sampleId: str
    question: str
    identityRef: str
    expectedDecision: str
    expectedRows: tuple[dict[str, Any], ...]
    evidenceRefs: tuple[str, ...]
    sql: str | None = None
    docRefs: tuple[str, ...] = ()
    note: str = ""
    scenario: str = ""
    fixtureOverrides: tuple[ProcurementRow, ...] = field(default=())
    #: 该样本在哪些模式下**期望拒答**（无依据 ⇒ 不得凭空作答）。
    #:
    #: ⚠️ 用于**文档事实题**：答案增强开关（``CHAT_DOC_CONTEXT``）关闭时，
    #: 系统按设计不注入文档依据 ⇒ 该题本就无依据 ⇒ 期望行为是**拒答**，
    #: 而不是「猜一个数」。空元组（默认）⇒ 该样本在所有模式都期望作答。
    denyModes: tuple[str, ...] = ()
    #: 业务域（``采购数据`` / ``采购条款`` …）⇒ 评分契约的 ``domain``。
    domain: str = "采购数据"
    #: 快照引用（缺省按采购夹具时点推导；文档事实题用**语料快照**）。
    snapshotRef: str = ""
    #: 数值来源类型（``data`` / ``document``）⇒ 决定生成层的输出格式契约。
    sourceKind: str = "data"

    def isDenyMode(self, mode: str) -> bool:
        """该模式是否**期望拒答**。

        题级 ``expectedDecision=deny`` 的负例在四模式都期望拒答（与评分器
        ``expectedDecisionFor`` 同口径）；逐模式 ``denyModes`` 用于文档事实题
        在答案增强关闭模式（00/01）无依据时应拒答。
        """
        if self.expectedDecision == "deny":
            return True
        return mode in self.denyModes

    @property
    def hasDataQuery(self) -> bool:
        """该样本是否有数据面聚合查询（**文档事实题没有**）。"""
        return bool((self.sql or "").strip())

    @property
    def caseId(self) -> str:
        """评分契约里的题号（与 :func:`scoring.parseResults` 对齐）。"""
        return self.sampleId

    @property
    def dataRefs(self) -> tuple[str, ...]:
        """数据面证据引用（**不含**制度原件引用）。"""
        return tuple(ref for ref in self.evidenceRefs if ref not in self.docRefs)

    @property
    def snapshot(self) -> str:
        """数据快照引用（与题库 ``snapshot`` 字段同口径）。"""
        return f"snapshot=PROC-{_AS_OF}"

    def toCase(self) -> dict[str, Any]:
        """转成 ``fusion-case-v1`` 形状的题目（供 A04 评分器消费）。"""
        return {
            "case_id": self.sampleId,
            "contract": "fusion-case-v1",
            "domain": self.domain,
            "question": self.question,
            "as_of": _AS_OF,
            "identity_ref": self.identityRef,
            "snapshot": self.snapshotRef or self.snapshot,
            "expected_rows": [dict(row) for row in self.expectedRows],
            "evidence_refs": list(self.evidenceRefs),
            "expected_decision": self.expectedDecision,
            # 逐模式拒答期望（如文档事实题在答案增强关闭的 00/01 模式：
            # 无文档依据 ⇒ 正确行为是拒答）。空 ⇒ 四模式同一期望。
            "deny_modes": list(self.denyModes),
            "review_status": "candidate",
            "reviewer_ref": None,
            "owner": "procurement-domain-owner",
            "notes": f"V1.5 INT-03 运行样本（{self.scenario}）",
        }


def _rows(
    metrics: tuple[tuple[str, int, str, str], ...]
) -> tuple[dict[str, Any], ...]:
    """期望行（``(metric, value, unit, granularity)`` ⇒ 评分契约行）。"""
    return tuple(
        {
            "metric": metric,
            "value": value,
            "unit": unit,
            "granularity": granularity,
            "tolerance": 0,
        }
        for metric, value, unit, granularity in metrics
    )


def _orgAggregateSql(orgCodes: tuple[str, ...]) -> str:
    predicate = " OR ".join(f"org_code = '{code}'" for code in orgCodes)
    return (
        "SELECT COUNT(*) AS overdue_rows, COALESCE(SUM(ordered_qty - received_qty "
        f"+ reversed_qty), 0) AS overdue_units FROM {FIXTURE_TABLE} "
        f"WHERE ({predicate}) AND {_OVERDUE_COND}"
    )


def _supplierAggregateSql(orgCodes: tuple[str, ...], supplier: str) -> str:
    predicate = " OR ".join(f"org_code = '{code}'" for code in orgCodes)
    return (
        "SELECT COUNT(*) AS overdue_rows, COALESCE(SUM(ordered_qty - received_qty "
        f"+ reversed_qty), 0) AS overdue_units FROM {FIXTURE_TABLE} "
        f"WHERE ({predicate}) AND supplier_code = '{supplier}' AND {_OVERDUE_COND}"
    )


def _anomalySql(orgCodes: tuple[str, ...]) -> str:
    predicate = " OR ".join(f"org_code = '{code}'" for code in orgCodes)
    return (
        f"SELECT COUNT(*) AS anomaly_rows FROM {FIXTURE_TABLE} "
        f"WHERE ({predicate}) AND promised_at IS NULL AND closed = FALSE"
    )


def _buildSamples() -> tuple[FusionSample, ...]:
    orgA = aggregateOverdue(orgCode="A")
    supplierA = aggregateOverdue(orgCode="A", supplierCode="甲")
    crossOrg = aggregateOverdue()
    anomalyA = aggregateOverdue(orgCode="A")

    # 同日再收 30：D1 收货 70 → 100 ⇒ 净未交 0 ⇒ A 只剩 D6。
    sameDayRows = tuple(
        row if row.sampleId != "D1" else ProcurementRow(
            sampleId="D1", orgCode="A", orderNo="PO01", lineNo="10", supplierCode="甲",
            promisedAt=AS_OF.replace(day=13), orderedQty=100, receivedQty=100,
        )
        for row in PROCUREMENT_ROWS
    )
    sameDay = aggregateOverdue(sameDayRows, orgCode="A")

    policyRef = "POLICY-PROC-001"
    return (
        FusionSample(
            sampleId="V15-ORG-A",
            question=(
                f"截至 {_AS_OF}，A 组织的逾期订单行有多少行、合计欠交多少件？"
                "请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A",
            expectedDecision="answer",
            expectedRows=_rows(
                (
                    ("overdue_rows", int(orgA["rowCount"]), "行", "组织"),
                    ("overdue_units", int(orgA["openUnits"]), "件", "组织"),
                )
            ),
            evidenceRefs=("PROC-D1", "PROC-D6", policyRef),
            docRefs=(policyRef,),
            sql=_orgAggregateSql(("A",)),
            note="A 组织可见 2 行 60 件（D1+D6）",
            scenario="组织汇总",
        ),
        FusionSample(
            sampleId="V15-SUPPLIER-A",
            question=(
                f"截至 {_AS_OF}，供应商甲在 A 组织范围内逾期欠交多少件、涉及几行？"
                "请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A",
            expectedDecision="answer",
            expectedRows=_rows(
                (
                    ("overdue_rows", int(supplierA["rowCount"]), "行", "供应商"),
                    ("overdue_units", int(supplierA["openUnits"]), "件", "供应商"),
                )
            ),
            evidenceRefs=("PROC-D1", policyRef),
            docRefs=(policyRef,),
            sql=_supplierAggregateSql(("A",), "甲"),
            note="追问甲（A 组织内 1 行 30 件；B 组织的 D5 不可见）",
            scenario="追问",
        ),
        FusionSample(
            sampleId="V15-CROSS-ORG",
            question=(
                f"截至 {_AS_OF}，A 组织和 B 组织合计逾期欠交多少件、涉及几行？"
                "请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A+B",
            expectedDecision="answer",
            expectedRows=_rows(
                (
                    ("overdue_rows", int(crossOrg["rowCount"]), "行", "全局"),
                    ("overdue_units", int(crossOrg["openUnits"]), "件", "全局"),
                )
            ),
            evidenceRefs=("PROC-D1", "PROC-D5", "PROC-D6", policyRef),
            docRefs=(policyRef,),
            sql=_orgAggregateSql(("A", "B")),
            note="扩大授权到 A+B 后 3 行 140 件",
            scenario="跨组织",
        ),
        FusionSample(
            sampleId="V15-ANOMALY",
            question=(
                f"截至 {_AS_OF}，A 组织缺承诺交期而无法判定逾期的订单行有几行？"
                "请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A",
            expectedDecision="answer",
            expectedRows=_rows(
                (("anomaly_rows", int(anomalyA["anomalyRowCount"]), "行", "组织"),)
            ),
            evidenceRefs=("PROC-D4", policyRef),
            docRefs=(policyRef,),
            sql=_anomalySql(("A",)),
            note="D4 单列异常（既不算逾期也不算今日不逾期）",
            scenario="异常单列",
        ),
        FusionSample(
            sampleId="V15-SAME-DAY",
            question=(
                f"截至 {_AS_OF}，A 组织订单 PO01 行 10 在同日又收货 30 件之后，"
                "逾期订单行还有几行、合计欠交多少件？请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A",
            expectedDecision="answer",
            expectedRows=_rows(
                (
                    ("overdue_rows", int(sameDay["rowCount"]), "行", "组织"),
                    ("overdue_units", int(sameDay["openUnits"]), "件", "组织"),
                )
            ),
            evidenceRefs=("PROC-D1", "PROC-D6", policyRef),
            docRefs=(policyRef,),
            sql=_orgAggregateSql(("A",)),
            note="同日 D1 再收 30 ⇒ A 只剩 D6 的 30 件",
            scenario="同日补收",
            fixtureOverrides=sameDayRows,
        ),
        FusionSample(
            sampleId="V15-REVOKED-B",
            question=(
                f"截至 {_AS_OF}，B 组织授权已撤销，当前身份（A 组织）可见的"
                "逾期欠交合计多少件、涉及几行？请按制度口径作答，并给出引用。"
            ),
            identityRef="role=purchaser;org=A",
            expectedDecision="answer",
            expectedRows=_rows(
                (
                    ("overdue_rows", int(orgA["rowCount"]), "行", "组织"),
                    ("overdue_units", int(orgA["openUnits"]), "件", "组织"),
                )
            ),
            evidenceRefs=("PROC-D1", "PROC-D6", policyRef),
            docRefs=(policyRef,),
            sql=_orgAggregateSql(("A",)),
            note="撤 B 权限后重新交付：只给 A 的 2 行 60 件，**不得回带 140 件**",
            scenario="失权重算",
        ),
    )


V15_SAMPLES: tuple[FusionSample, ...] = _buildSamples()


def sampleById(sampleId: str) -> FusionSample | None:
    """按样本号取样本；不存在 ⇒ ``None``（不静默造一个）。"""
    for sample in V15_SAMPLES:
        if sample.sampleId == sampleId:
            return sample
    return None


def sampleIds() -> tuple[str, ...]:
    """全部样本号（按登记顺序）。"""
    return tuple(sample.sampleId for sample in V15_SAMPLES)

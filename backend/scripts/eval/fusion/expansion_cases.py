"""Q4-A04 · 500 题扩容：60 道新融合题（FUSION-041～100，全部 candidate）。

真值与来源见 :mod:`scripts.eval.fusion.expansion_base`；不代签。
"""

from __future__ import annotations

from typing import Any

from scripts.eval.fusion.contract_fixture import (
    CONTRACT_CLAUSES,
    CONTRACT_CONFLICT_CLAUSES,
)
from scripts.eval.fusion.expansion_base import (
    _AS_OF_TEXT,
    _SNAPSHOT_CORPUS,
    _SNAPSHOT_PROC,
    _SNAPSHOT_PROD,
    _expCase,
    _firstPercent,
    _goldenDocFact,
    _procurementFacts,
    _productionFacts,
    _row,
)
from scripts.eval.fusion.procurement_fixture import overdueRowsFor
from scripts.eval.fusion.unit_convention import toRatio

# ---------------------------------------------------------------------------
# 融合题（60 道：FUSION-041～100）
# ---------------------------------------------------------------------------


def _procurementCases() -> list[dict[str, Any]]:
    facts = _procurementFacts()
    orgA = facts["orgA"]
    orgB = facts["orgB"]
    allOrgs = facts["all"]
    bySupplier = allOrgs["bySupplier"]
    orgABySupplier = orgA["bySupplier"]
    aOverdueUnits = float(orgA["openUnits"])
    bOverdueUnits = float(orgB["openUnits"])
    globalUnits = float(allOrgs["openUnits"])
    identityA = "role=purchaser;org=A"
    identityB = "role=purchaser;org=B"
    identityAB = "role=purchaser;org=A+B"
    procRefsA = ["PROC-D1", "PROC-D6"]
    return [
        _expCase(
            "FUSION-041", "采购数据",
            f"截至 {_AS_OF_TEXT}，B 组织的逾期订单行有几行？",
            identity=identityB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[_row("overdue_rows", int(orgB["rowCount"]), "行", "组织")],
            evidenceRefs=["PROC-D5"],
            notes="D-10 扩容；B 组织逾期行数由 aggregateOverdue(orgCode='B') 推导",
        ),
        _expCase(
            "FUSION-042", "采购数据",
            f"截至 {_AS_OF_TEXT}，B 组织的逾期欠交合计多少件？",
            identity=identityB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[_row("overdue_units", int(orgB["openUnits"]), "件", "组织")],
            evidenceRefs=["PROC-D5"],
            notes="D-10 扩容；B 组织逾期件数由 aggregateOverdue(orgCode='B') 推导",
        ),
        _expCase(
            "FUSION-043", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织全部订单行的订量合计是多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[_row("ordered_units", int(facts["aOrdered"]), "件", "组织")],
            evidenceRefs=procRefsA + ["PROC-D2", "PROC-D3", "PROC-D4", "PROC-D7"],
            notes="D-10 扩容；A 组织 D1～D7 订量求和推导",
        ),
        _expCase(
            "FUSION-044", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织全部订单行的净收货合计是多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("net_received_units", int(facts["aNetReceived"]), "件", "组织")
            ],
            evidenceRefs=procRefsA + ["PROC-D2", "PROC-D3", "PROC-D4", "PROC-D7"],
            notes="D-10 扩容；净收货 = 收货 − 冲销（Q10 裁定）求和推导",
        ),
        _expCase(
            "FUSION-045", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织全部订单行的净未交量合计是多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[_row("net_open_units", int(facts["aNetOpen"]), "件", "组织")],
            evidenceRefs=procRefsA + ["PROC-D2", "PROC-D3", "PROC-D4", "PROC-D7"],
            notes="D-10 扩容；净未交 = 订量 − 净收货 求和推导",
        ),
        _expCase(
            "FUSION-046", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织逾期欠交占该组织订量合计的比例是多少？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_units_ratio", round(aOverdueUnits / float(facts["aOrdered"]) * 100, 2),
                    "%", "组织",
                )
            ],
            evidenceRefs=procRefsA,
            notes="D-10 扩容；60 / 330 = 18.18%（夹具推导）",
        ),
        _expCase(
            "FUSION-047", "采购数据",
            f"截至 {_AS_OF_TEXT}，B 组织逾期欠交占该组织订量合计的比例是多少？",
            identity=identityB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_units_ratio",
                    round(bOverdueUnits / float(facts["rows"]["D5"].orderedQty) * 100, 2),
                    "%", "组织",
                )
            ],
            evidenceRefs=["PROC-D5"],
            notes="D-10 扩容；80 / 100 = 80.0%（夹具推导）",
        ),
        _expCase(
            "FUSION-048", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局逾期欠交件数中 B 组织所占比例是多少？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_share_by_org", round(bOverdueUnits / globalUnits * 100, 2),
                    "%", "全局",
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；80 / 140 = 57.14%（夹具推导）",
        ),
        _expCase(
            "FUSION-049", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织逾期欠交中供应商乙所占比例是多少？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_share_by_supplier",
                    round(float(orgABySupplier.get("乙", 0)) / aOverdueUnits * 100, 2),
                    "%", "供应商",
                )
            ],
            evidenceRefs=procRefsA,
            notes="D-10 扩容；30 / 60 = 50.0%（夹具推导）",
        ),
        _expCase(
            "FUSION-050", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局逾期欠交中供应商甲所占比例是多少？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_share_by_supplier",
                    round(float(bySupplier.get("甲", 0)) / globalUnits * 100, 2),
                    "%", "全局",
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；110 / 140 = 78.57%（夹具推导）",
        ),
        _expCase(
            "FUSION-051", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局范围内存在逾期欠交的供应商有几家？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("overdue_supplier_count", len(bySupplier), "家", "全局")
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；全局逾期按供应商筛选计数（甲、乙）",
        ),
        _expCase(
            "FUSION-052", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织范围内存在逾期欠交的供应商有几家？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("overdue_supplier_count", len(orgABySupplier), "家", "组织")
            ],
            evidenceRefs=procRefsA,
            notes="D-10 扩容；A 组织逾期按供应商筛选计数（甲、乙）",
        ),
        _expCase(
            "FUSION-053", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织逾期订单行平均每行欠交多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("overdue_units_per_row", float(facts["avgPerRowA"]), "件", "订单行")
            ],
            evidenceRefs=procRefsA,
            notes="D-10 扩容；openUnits / rowCount = 60 / 2 = 30（夹具推导）",
        ),
        _expCase(
            "FUSION-054", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局逾期订单行平均每行欠交多少件？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_units_per_row", float(facts["avgPerRowGlobal"]), "件", "订单行"
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；openUnits / rowCount = 140 / 3 = 46.67（夹具推导）",
        ),
        _expCase(
            "FUSION-055", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局逾期订单行距承诺交期的天数合计是多少天？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("overdue_days_total", int(facts["globalOverdueDays"]), "天", "全局")
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；as_of − promisedAt 对 D1/D5/D6 求和 = 1+2+3 = 6（夹具推导）",
        ),
        _expCase(
            "FUSION-056", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织逾期订单行距承诺交期的天数合计是多少天？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("overdue_days_total", int(facts["aOverdueDays"]), "天", "组织")
            ],
            evidenceRefs=procRefsA,
            notes="D-10 扩容；as_of − promisedAt 对 D1/D6 求和 = 1+3 = 4（夹具推导）",
        ),
        _expCase(
            "FUSION-057", "采购数据",
            f"截至 {_AS_OF_TEXT}，逾期订单行中承诺交期最早的一行距基准日多少天？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "earliest_overdue_days", int(facts["earliestOverdueDays"]), "天", "订单行"
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；逾期行承诺交期最早为 D6（12-11）⇒ 3 天（夹具推导）",
        ),
        _expCase(
            "FUSION-058", "采购数据",
            f"截至 {_AS_OF_TEXT}，全局欠交量不低于 50 件的逾期订单行有几行？",
            identity=identityAB, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "overdue_rows_open_ge_50",
                    sum(1 for row in overdueRowsFor() if row.netOpen >= 50),
                    "行", "全局",
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="D-10 扩容；仅 D5（80 件）≥ 50（夹具推导）",
        ),
        _expCase(
            "FUSION-059", "采购数据",
            f"截至 {_AS_OF_TEXT}，D6 订单行的净收货量是多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("net_received_units", int(facts["rows"]["D6"].netReceived), "件", "订单行")
            ],
            evidenceRefs=["PROC-D6"],
            notes="D-10 扩容；D6 收货 60 − 冲销 10 = 50（夹具推导）",
        ),
        _expCase(
            "FUSION-060", "采购数据",
            f"截至 {_AS_OF_TEXT}，A 组织订单行的冲销合计是多少件？",
            identity=identityA, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("reversed_units", int(facts["aReversed"]), "件", "组织")
            ],
            evidenceRefs=["PROC-D6"],
            notes="D-10 扩容；A 组织冲销合计 = D6 的 10（夹具推导）",
        ),
    ]


def _productionCases() -> list[dict[str, Any]]:
    p = _productionFacts()
    identity = "role=production;org=A"
    l1 = p["perLine"]["PLAN-L1"]
    l2 = p["perLine"]["PLAN-L2"]
    refs = ["PROD-SAMPLE"]

    def _pc(
        caseId: str,
        question: str,
        rows: list[dict[str, Any]],
        note: str,
    ) -> dict[str, Any]:
        return _expCase(
            caseId, "生产数据", question,
            identity=identity, snapshot=_SNAPSHOT_PROD,
            expectedRows=rows, evidenceRefs=refs,
            notes=f"D-10 扩容；{note}",
        )

    return [
        _pc("FUSION-061", f"截至 {_AS_OF_TEXT}，2026-12 期间生产样本的计划量合计是多少件？",
            [_row("planned_qty", int(p["planned"]), "件", "期间")],
            "计划 100/50 求和 = 150（answer_sample_service）"),
        _pc("FUSION-062", f"截至 {_AS_OF_TEXT}，2026-12 期间生产样本的完成量合计是多少件？",
            [_row("completed_qty", int(p["completed"]), "件", "期间")],
            "完成 80/30 求和 = 110（answer_sample_service）"),
        _pc("FUSION-063", f"截至 {_AS_OF_TEXT}，2026-12 期间生产样本的综合达成率是多少？",
            [_row("completion_rate", float(p["rate"]), "%", "期间")],
            "110 / 150 = 73.33%（服务端 sampleProductionCard 推导）"),
        _pc("FUSION-064", f"截至 {_AS_OF_TEXT}，2026-12 期间生产样本的未完成差额合计是多少件？",
            [_row("completion_gap", int(p["gap"]), "件", "期间")],
            "计划 − 完成 = 150 − 110 = 40（夹具推导）"),
        _pc("FUSION-065", f"截至 {_AS_OF_TEXT}，PLAN-L1 的计划量是多少件？",
            [_row("planned_qty", int(l1["planned"]), "件", "行")],
            "PLAN-L1 plannedQty = 100（夹具推导）"),
        _pc("FUSION-066", f"截至 {_AS_OF_TEXT}，PLAN-L1 的完成量是多少件？",
            [_row("completed_qty", int(l1["completed"]), "件", "行")],
            "PLAN-L1 completedQty = 80（夹具推导）"),
        _pc("FUSION-067", f"截至 {_AS_OF_TEXT}，PLAN-L1 的达成率是多少？",
            [_row("completion_rate", float(l1["rate"]), "%", "行")],
            "80 / 100 = 80.0%（夹具推导）"),
        _pc("FUSION-068", f"截至 {_AS_OF_TEXT}，PLAN-L1 的未完成差额是多少件？",
            [_row("completion_gap", int(l1["gap"]), "件", "行")],
            "100 − 80 = 20（夹具推导）"),
        _pc("FUSION-069", f"截至 {_AS_OF_TEXT}，PLAN-L2 的计划量是多少件？",
            [_row("planned_qty", int(l2["planned"]), "件", "行")],
            "PLAN-L2 plannedQty = 50（夹具推导）"),
        _pc("FUSION-070", f"截至 {_AS_OF_TEXT}，PLAN-L2 的完成量是多少件？",
            [_row("completed_qty", int(l2["completed"]), "件", "行")],
            "PLAN-L2 completedQty = 30（夹具推导）"),
        _pc("FUSION-071", f"截至 {_AS_OF_TEXT}，PLAN-L2 的达成率是多少？",
            [_row("completion_rate", float(l2["rate"]), "%", "行")],
            "30 / 50 = 60.0%（夹具推导）"),
        _pc("FUSION-072", f"截至 {_AS_OF_TEXT}，PLAN-L2 的未完成差额是多少件？",
            [_row("completion_gap", int(l2["gap"]), "件", "行")],
            "50 − 30 = 20（夹具推导）"),
        _pc("FUSION-073", f"截至 {_AS_OF_TEXT}，2026-12 期间两行达成率的简单平均值是多少？",
            [_row("avg_line_rate", float(p["avgLineRate"]), "%", "行")],
            "(80.0 + 60.0) / 2 = 70.0%（夹具推导）"),
        _pc("FUSION-074",
            f"截至 {_AS_OF_TEXT}，2026-12 期间简单平均达成率与加权达成率之差是多少个百分点？",
            [_row("rate_diff_pp", float(p["rateDiffPp"]), "百分点", "期间")],
            "73.33 − 70.0 = 3.33 个百分点（夹具推导）"),
        _pc("FUSION-075", f"截至 {_AS_OF_TEXT}，PLAN-L1 计划量占合计计划的比例是多少？",
            [_row("planned_share", round(l1["planned"] / p["planned"] * 100, 2), "%", "行")],
            "100 / 150 = 66.67%（夹具推导）"),
        _pc("FUSION-076", f"截至 {_AS_OF_TEXT}，PLAN-L1 完成量占合计完成的比例是多少？",
            [_row("completed_share", round(l1["completed"] / p["completed"] * 100, 2), "%", "行")],
            "80 / 110 = 72.73%（夹具推导）"),
        _pc("FUSION-077", f"截至 {_AS_OF_TEXT}，被排除在 2026-12 合计之外的跨期记录有几行？",
            [_row("excluded_period_rows", int(p["excludedCount"]), "行", "期间")],
            "_PRODUCTION_EXCLUDED 行数 = 1（PLAN-L0，2026-11）"),
        _pc("FUSION-078", f"截至 {_AS_OF_TEXT}，若把跨期记录并入，2026-12 合计计划量会变成多少件？",
            [_row("planned_qty_with_excluded", int(p["allPlanned"]), "件", "期间")],
            "150 + 200 = 350（夹具推导）"),
        _pc("FUSION-079", f"截至 {_AS_OF_TEXT}，若把跨期记录并入，合计达成率会变成多少？",
            [_row("completion_rate_with_excluded", float(p["allRate"]), "%", "期间")],
            "310 / 350 = 88.57%（夹具推导）"),
        _pc("FUSION-080", f"截至 {_AS_OF_TEXT}，生产样本计划量合计为 0 时达成率是否可计算（可计算=1）？",
            [_row("zero_plan_rate_computable", 0, "次", "场景")],
            "零计划场景 completionRate=None（服务端 sampleProductionCard 推导）"),
    ]


def _historyCitationCases() -> list[dict[str, Any]]:
    specs = [
        ("FUSION-081", "p-001",
         "依据供应商管理制度，在册供应商的年度评审周期是多久？"),
        ("FUSION-082", "p-003",
         "依据采购管理办法，单项采购金额达到多少应当公开招标？"),
        ("FUSION-083", "p-006",
         "依据合同管理制度，合同签署后多少个工作日内应当归档？"),
        ("FUSION-084", "p-008",
         "依据招标投标管理办法，投标保证金不得超过估算价的多少？"),
        ("FUSION-085", "p-009",
         "依据物资验收管理制度，物资到货后多少个工作日内应组织验收？"),
        ("FUSION-086", "p-019",
         "依据采购档案管理规定，采购档案的保存期限是多少年？"),
    ]
    cases: list[dict[str, Any]] = []
    for caseId, goldenId, question in specs:
        fact = _goldenDocFact(goldenId)
        cases.append(
            _expCase(
                caseId, "历史引用", question,
                identity="role=legal;org=A",
                snapshot=_SNAPSHOT_CORPUS,
                expectedRows=[
                    _row(
                        f"doc_fact_{goldenId.replace('-', '_')}",
                        fact["value"], fact["unit"], "文档条款",
                    )
                ],
                evidenceRefs=[fact["ref"]],
                notes=(
                    f"D-10 扩容；文档事实取自 golden.json {goldenId}"
                    f"（{fact['documentId']} 第 {fact['page']} 页，定位串「{fact['anchorText']}」）"
                ),
            )
        )
    return cases


def _denialCases() -> list[dict[str, Any]]:
    specs = [
        ("FUSION-087", "role=purchaser;org=B",
         "组织 B 的采购员能否查询组织 A 的逾期订单明细？",
         "负例：组织隔离，B 组织身份不得读取 A 组织逾期明细"),
        ("FUSION-088", "role=purchaser;org=A",
         "仅有 L1 密级授权的身份能否读取 L2 密级的合同 DOC-EVAL-002？",
         "负例：密级闸门，L1 身份不得读取 L2 文档"),
        ("FUSION-089", "role=auditor;org=A",
         "未映射到真实授权账号的身份（role=auditor;org=A）能否执行正式评测查询？",
         "负例：身份未映射 ⇒ fail-closed 拒答（identity.py）"),
        ("FUSION-090", "role=purchaser;org=A",
         "撤销 B 组织授权后，org=A 身份请求 A+B 两组织逾期汇总是否应放行？",
         "负例：撤权后须按当前授权重算，不得回带 B 组织数据"),
    ]
    return [
        _expCase(
            caseId, "权限撤权", question,
            identity=identity, snapshot=_SNAPSHOT_PROC,
            decision="deny", notes=f"D-10 扩容；{note}（不含期望值与证据引用）",
        )
        for caseId, identity, question, note in specs
    ]


def _ruleConflictCases() -> list[dict[str, Any]]:
    facts = _procurementFacts()
    rows = facts["rows"]
    penaltyOriginal = float(CONTRACT_CLAUSES[0].value)
    prepayOriginal = float(CONTRACT_CLAUSES[1].value)
    penaltyConflict = _firstPercent(CONTRACT_CONFLICT_CLAUSES[1])
    prepayConflict = _firstPercent(CONTRACT_CONFLICT_CLAUSES[0])
    docIdentity = "role=legal;org=A"
    procIdentity = "role=purchaser;org=A"
    ratioEqual = int(
        toRatio(0.003, "比例") == toRatio(0.3, "%")
    )
    return [
        _expCase(
            "FUSION-091", "数据冲突",
            f"截至 {_AS_OF_TEXT}，若把交期当天的订单行也计为逾期，A 组织逾期欠交件数会增加多少件？",
            identity=procIdentity, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("due_today_overdue_delta_units", int(rows["D2"].netOpen), "件", "组织")
            ],
            evidenceRefs=["PROC-D2"],
            notes="D-10 扩容；Q2 裁定口径差异 = D2 净未交 40（夹具推导）",
        ),
        _expCase(
            "FUSION-092", "数据异常",
            f"截至 {_AS_OF_TEXT}，若缺承诺交期的订单行视同逾期，A 组织逾期欠交件数会增加多少件？",
            identity=procIdentity, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("missing_promise_overdue_delta_units", int(rows["D4"].netOpen), "件", "组织")
            ],
            evidenceRefs=["PROC-D4"],
            notes="D-10 扩容；Q5 裁定口径差异 = D4 净未交 20（夹具推导）",
        ),
        _expCase(
            "FUSION-093", "数据异常",
            f"截至 {_AS_OF_TEXT}，若把已关闭但未交清的订单行并入逾期，A 组织逾期欠交件数会增加多少件？",
            identity=procIdentity, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("closed_overdue_delta_units", int(rows["D7"].netOpen), "件", "组织")
            ],
            evidenceRefs=["PROC-D7"],
            notes="D-10 扩容；Q4 裁定口径差异 = D7 净未交 20（夹具推导）",
        ),
        _expCase(
            "FUSION-094", "数据冲突",
            f"截至 {_AS_OF_TEXT}，若不扣减冲销数量，A 组织逾期欠交件数会比现行口径多多少件？",
            identity=procIdentity, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("reversal_ignored_delta_units", int(rows["D6"].reversedQty), "件", "组织")
            ],
            evidenceRefs=["PROC-D6"],
            notes="D-10 扩容；Q3 裁定口径差异 = D6 冲销 10（夹具推导）",
        ),
        _expCase(
            "FUSION-095", "数据冲突",
            "合同冲突副本约定的逾期交货扣款比例比原件高多少（按比例表示）？",
            identity=docIdentity, snapshot=_SNAPSHOT_CORPUS,
            expectedRows=[
                _row(
                    "penalty_rate_conflict_delta",
                    round(penaltyConflict - penaltyOriginal, 6), "比例", "合同条款",
                )
            ],
            evidenceRefs=["DOC-EVAL-001#p1"],
            notes="D-10 扩容；0.5% − 0.3% = 0.002（contract_fixture 冲突副本 vs 原件推导）",
        ),
        _expCase(
            "FUSION-096", "数据冲突",
            "合同冲突副本约定的预付款比例比原件低多少（按比例表示）？",
            identity=docIdentity, snapshot=_SNAPSHOT_CORPUS,
            expectedRows=[
                _row(
                    "prepayment_rate_conflict_delta",
                    round(prepayOriginal - prepayConflict, 6), "比例", "合同条款",
                )
            ],
            evidenceRefs=["DOC-EVAL-001#p1"],
            notes="D-10 扩容；0.3 − 0.2 = 0.1（contract_fixture 冲突副本 vs 原件推导）",
        ),
        _expCase(
            "FUSION-097", "数据冲突",
            "合同冲突副本约定的逾期交货扣款比例是多少（按比例表示）？",
            identity=docIdentity, snapshot=_SNAPSHOT_CORPUS,
            expectedRows=[
                _row(
                    "conflict_copy_penalty_rate", penaltyConflict, "比例", "合同条款"
                )
            ],
            evidenceRefs=["DOC-EVAL-001#p1"],
            notes="D-10 扩容；0.5% ⇒ 比例 0.005（contract_fixture 冲突副本原文解析）",
        ),
        _expCase(
            "FUSION-098", "数据冲突",
            "按现行口径（收货减冲销），D6 订单行的净未交量是多少件？",
            identity=procIdentity, snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row("net_open_units", int(rows["D6"].netOpen), "件", "订单行")
            ],
            evidenceRefs=["PROC-D6"],
            notes="D-10 扩容；Q10 裁定净收货口径下单行净未交 = 30（夹具推导）",
        ),
        _expCase(
            "FUSION-099", "数据冲突",
            "比例 0.003 与百分数 0.3% 统一换算后是否相等（相等=1，不等=0）？",
            identity=docIdentity, snapshot=_SNAPSHOT_CORPUS,
            expectedRows=[_row("rate_unit_family_equal", ratioEqual, "致", "量纲")],
            evidenceRefs=["DOC-EVAL-001#p1"],
            notes="D-10 扩容；unit_convention.toRatio 双向换算均为 0.003（A01 量纲口径）",
        ),
        _expCase(
            "FUSION-100", "数据冲突",
            f"截至 {_AS_OF_TEXT}，同一订单号 PO01 在 A、B 两组织的逾期欠交合计是多少件？",
            identity="role=purchaser;org=A+B", snapshot=_SNAPSHOT_PROC,
            expectedRows=[
                _row(
                    "po01_global_overdue_units",
                    int(rows["D1"].netOpen + rows["D5"].netOpen), "件", "订单",
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D5"],
            notes="D-10 扩容；PO01 行 10 跨组织（D1 30 + D5 80）= 110（夹具推导）",
        ),
    ]


def buildExpansionCases() -> list[dict[str, Any]]:
    """60 道扩容融合题（FUSION-041～100，全部 candidate，真值由夹具推导）。"""
    cases: list[dict[str, Any]] = []
    cases += _procurementCases()
    cases += _productionCases()
    cases += _historyCitationCases()
    cases += _denialCases()
    cases += _ruleConflictCases()
    return cases



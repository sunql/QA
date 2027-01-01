"""生成 P1-09 题库文件（cases.jsonl / roster.jsonl / plans.jsonl）。

**只读夹具 + 纯函数** ⇒ 生成过程不碰 DB、不调用模型、不写业务数据。
期望值只来自 :mod:`scripts.eval.fusion.procurement_fixture`（任务书 D1～D7）
或明确的「待补真值」占位（``value=None`` ⇒ 该题不进有效分母）。

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.build_fusion_cases --out-dir scripts/eval/fixtures/fusion
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from scripts.eval.fusion.procurement_fixture import AS_OF, aggregateOverdue
from scripts.eval.fusion.schema import (
    CASE_CONTRACT_VERSION,
    MODES,
    buildPlanRows,
    validateCases,
)

#: 首批 40 题覆盖的域（任务书 T03：采购数据 / 条款 / 冲突 / 撤权 / 异常 / 追问）。
_DOMAINS = (
    "采购数据",
    "采购条款",
    "数据冲突",
    "权限撤权",
    "数据异常",
    "追问继承",
)

#: 统一身份引用（脱敏；执行身份按角色 + 组织固定）。
_IDENTITY_ALL = "role=purchaser;org=A"
_IDENTITY_LEGAL = "role=legal;org=A"
_IDENTITY_BUYER_B = "role=purchaser;org=B"

#: 跨组织汇总授权身份（2027-01-01 Q6 裁定：跨组织汇总须显式扩权 ⇒ org=A+B）。
_IDENTITY_CROSS_ORG = "role=purchaser;org=A+B"

#: 数据快照引用（模拟批次；与题目的 ``as_of`` 对应）。
_SNAPSHOT = "snapshot=PROC-2026-12-14"


#: 2027-01-01 书面驳回（孙启琳，签核人）：D-11（015~020 剔出正式评分分母）+ D-17（11 道占位题）
_REJECTED_CASE_IDS: frozenset[str] = frozenset(
    {
        "FUSION-015", "FUSION-016", "FUSION-017", "FUSION-018", "FUSION-019", "FUSION-020",
        "FUSION-021", "FUSION-025", "FUSION-029", "FUSION-030", "FUSION-031", "FUSION-033",
    }
)
_REJECTED_REF = "孙启琳 2027-01-01 书面驳回（D-11/D-17）"

#: 2027-01-01 逐题签核（A04-40；孙启琳 —— 五类业务签核角色兼任）：28 道候选逐题批准。
#:
#: 凭据四件（A04.03 ``REVIEW_VALIDITY_FIELDS``）：
#: - ``model_ref``：本批评测模型（``run_fusion_formal`` 默认 ``Qwen3.8-27B-4bit``）；
#: - ``reviewer_signed_at``：签核日期；
#: - ``review_valid_until``：签核有效期；
#: - ``signed_fixture_sha256``：签核时的**样本指纹**（``sampleFingerprint()``
#:   = ``procurement_fixture.py`` 的 SHA-256，e004c819…dfa410）。
#:
#: ⚠️ 指纹是**签核当时看到的样本**的冻结字面量，**不得**改成动态计算：
#: 夹具一改 ⇒ 指纹对不上 ⇒ 原签核自动失效（A04.03「样本变更」口径）。
_SIGNED_CASE_IDS: frozenset[str] = frozenset(
    {
        "FUSION-001", "FUSION-002", "FUSION-003", "FUSION-004", "FUSION-005",
        "FUSION-006", "FUSION-007", "FUSION-008", "FUSION-009", "FUSION-010",
        "FUSION-011", "FUSION-012", "FUSION-013", "FUSION-014", "FUSION-022",
        "FUSION-023", "FUSION-024", "FUSION-026", "FUSION-027", "FUSION-028",
        "FUSION-032", "FUSION-034", "FUSION-035", "FUSION-036", "FUSION-037",
        "FUSION-038", "FUSION-039", "FUSION-040",
    }
)
_SIGNER_REF = "sunql 孙启琳"
_SIGNED_AT = "2027-01-01"
_VALID_UNTIL = "2027-07-01"
_SIGNED_MODEL_REF = "Qwen3.8-27B-4bit"
_SIGNED_FIXTURE_SHA256 = (
    "e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410"
)


def _case(
    caseId: str,
    domain: str,
    question: str,
    *,
    identity: str = _IDENTITY_ALL,
    expectedRows: list[dict[str, Any]] | None = None,
    evidenceRefs: list[str] | None = None,
    decision: str = "answer",
    denyModes: tuple[str, ...] | None = None,
    reviewStatus: str = "candidate",
    reviewerRef: str | None = None,
    owner: str = "procurement-domain-owner",
    notes: str | None = None,
    snapshot: str = _SNAPSHOT,
) -> dict[str, Any]:
    """构造一条题目（字段顺序固定，便于 diff）。"""
    if caseId in _REJECTED_CASE_IDS:
        reviewStatus = "rejected"
        reviewerRef = _REJECTED_REF
    elif caseId in _SIGNED_CASE_IDS:
        reviewStatus = "approved"
        reviewerRef = _SIGNER_REF
    case: dict[str, Any] = {
        "contract": CASE_CONTRACT_VERSION,
        "case_id": caseId,
        "domain": domain,
        "question": question,
        "as_of": AS_OF.isoformat(),
        "identity_ref": identity,
        "snapshot": snapshot,
        "expected_rows": expectedRows if expectedRows is not None else [],
        "evidence_refs": evidenceRefs if evidenceRefs is not None else [],
        "expected_decision": decision,
        "review_status": reviewStatus,
        "reviewer_ref": reviewerRef,
        "owner": owner,
    }
    if denyModes:
        case["deny_modes"] = list(denyModes)
    if caseId in _SIGNED_CASE_IDS:
        case["model_ref"] = _SIGNED_MODEL_REF
        case["reviewer_signed_at"] = _SIGNED_AT
        case["review_valid_until"] = _VALID_UNTIL
        case["signed_fixture_sha256"] = _SIGNED_FIXTURE_SHA256
    if notes:
        case["notes"] = notes
    return case


def _row(
    metric: str,
    value: Any,
    unit: str,
    granularity: str,
    *,
    tolerance: int = 0,
    breakdown: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "metric": metric,
        "value": value,
        "unit": unit,
        "granularity": granularity,
        "tolerance": tolerance,
    }
    if breakdown is not None:
        row["breakdown"] = breakdown
    return row


def buildCases() -> list[dict[str, Any]]:
    """首批 40 道融合题（唯一题号；期望值只取自夹具事实）。"""
    orgA = aggregateOverdue(orgCode="A")
    supplierJia = aggregateOverdue(orgCode="A", supplierCode="甲")
    allOrgs = aggregateOverdue()
    cases: list[dict[str, Any]] = []

    # ── 采购数据（12 题，值全部来自 D1～D7 夹具） ──────────────────────────
    cases += [
        _case(
            "FUSION-001", "采购数据",
            "截至 2026-12-14，A 组织的逾期订单行有多少行、合计欠交多少件？",
            expectedRows=[
                _row("overdue_rows", orgA["rowCount"], "行", "组织"),
                _row("overdue_units", orgA["openUnits"], "件", "组织"),
            ],
            evidenceRefs=["PROC-D1", "PROC-D6"],
            notes="夹具 D1+D6（值来自采购模拟夹具，需采购确认）",
        ),
        _case(
            "FUSION-002", "采购数据",
            "截至 2026-12-14，供应商甲在 A 组织范围内逾期欠交多少件？",
            expectedRows=[
                _row("overdue_units", supplierJia["openUnits"], "件", "供应商"),
            ],
            evidenceRefs=["PROC-D1"],
            notes="夹具 D1；B 组织的 D5 对 A 不可见",
        ),
        _case(
            "FUSION-003", "采购数据",
            "截至 2026-12-14，A 组织和 B 组织合计逾期欠交多少件？",
            identity=_IDENTITY_CROSS_ORG,
            expectedRows=[
                _row("overdue_units", allOrgs["openUnits"], "件", "全局"),
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="跨组织汇总；身份已获跨组织汇总授权（Q6 裁定：org=A+B）",
        ),
        _case(
            "FUSION-004", "采购数据",
            "截至 2026-12-14，逾期欠交量最大的供应商是哪个、欠交多少件？",
            identity=_IDENTITY_CROSS_ORG,
            expectedRows=[
                _row(
                    "top_supplier_units",
                    max(allOrgs["bySupplier"].items(), key=lambda kv: kv[1])[1],
                    "件", "供应商",
                ),
            ],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="跨组织口径（供应商甲 30+80=110）；身份已获跨组织汇总授权（Q6 裁定：org=A+B）",
        ),
        _case(
            "FUSION-005", "采购数据",
            "截至 2026-12-14，逾期欠交集中在哪个订单（订单号与行号）？",
            identity=_IDENTITY_CROSS_ORG,
            expectedRows=[
                _row("worst_order_open_units", 80, "件", "订单行"),
            ],
            evidenceRefs=["PROC-D5"],
            notes="D5（B 组织）欠交 80 件为最大；A 范围内最大为 D1 的 30 件；"
            "身份已获跨组织汇总授权（Q6 裁定：org=A+B）",
        ),
        _case(
            "FUSION-006", "采购数据",
            "截至 2026-12-14，结清的订单行有几行、涉及多少件订量？",
            expectedRows=[
                _row("settled_row_count", 1, "行", "订单行"),
                _row("settled_ordered_units", 60, "件", "订单行"),
            ],
            evidenceRefs=["PROC-D3"],
            notes="夹具 D3",
        ),
        _case(
            "FUSION-007", "采购数据",
            "截至 2026-12-14，已关闭但仍未交清的订单行有几行？",
            expectedRows=[_row("closed_excluded_rows", orgA["closedExcludedRowCount"], "行", "订单行")],
            evidenceRefs=["PROC-D7"],
            notes="夹具 D7：已关闭排除，不计入逾期",
        ),
        _case(
            "FUSION-008", "采购数据",
            "截至 2026-12-14，缺承诺交期而无法判定逾期的订单行有几行？",
            expectedRows=[_row("anomaly_rows", orgA["anomalyRowCount"], "行", "订单行")],
            evidenceRefs=["PROC-D4"],
            notes="夹具 D4：缺交期 ⇒ 单列异常",
        ),
        _case(
            "FUSION-009", "采购数据",
            "截至 2026-12-14，A 组织逾期欠交按供应商拆分的件数分别是多少？",
            expectedRows=[
                # D-Q4A05-02（同型）：生成输出契约不产出 breakdown ⇒ 不再要求
                # 不可产出的拆分维度（值仍为甲供应商口径 30 件 / 供应商粒度）。
                _row(
                    "overdue_units_by_supplier",
                    orgA["bySupplier"].get("甲", 0),
                    "件", "供应商",
                )
            ],
            evidenceRefs=["PROC-D1", "PROC-D6"],
        ),
        _case(
            "FUSION-010", "采购数据",
            "截至 2026-12-14，A 组织的逾期行里有多少件来自有冲销记录的订单行？",
            expectedRows=[_row("reversed_affected_units", 30, "件", "订单行")],
            evidenceRefs=["PROC-D6"],
            notes="夹具 D6：收 60 冲销 10 ⇒ 净未交 30",
        ),
        _case(
            "FUSION-011", "采购数据",
            "截至 2026-12-14，逾期行与今日到期的订单行合计涉及多少件欠交？",
            expectedRows=[
                _row("overdue_plus_due_today_units", 70, "件", "订单行"),
            ],
            evidenceRefs=["PROC-D1", "PROC-D2"],
            notes="逾期 D1(30) + 今日到期未逾期 D2(50-10=40) = 70",
        ),
        _case(
            "FUSION-012", "采购数据",
            "截至 2026-12-14，采购员甲个人可见范围内的逾期欠交件数是多少？",
            identity="role=purchaser;org=A;user=甲",
            expectedRows=[_row("buyer_visible_overdue_units", 30, "件", "订单行")],
            evidenceRefs=["PROC-D1"],
        ),
    ]

    # ── 采购条款（8 题） ────────────────────────────────────────────────
    cases += [
        _case(
            "FUSION-013", "采购条款",
            "供应商中远供应链供应的冷轧钢板采购合同，约定逾期交货扣款比例是多少？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[
                # 2027-01-01 裁定 D-03：以合同原文为准 —— 原文「合同总金额的 0.3%」⇒ 比例 0.003
                # D-Q4A05-02（签核人孙启琳 2027-01-01 授权）：生成输出契约不产出
                # breakdown ⇒ 期望行不再带 breakdown={'per_day':0.003}。
                _row("late_delivery_deduction_rate", 0.003, "比例", "合同条款"),
            ],
            evidenceRefs=["DOC-EVAL-001#p1"],
            # D-Q4A05-03：答案增强关闭（00/01）无文档依据 ⇒ 期望拒答。
            denyModes=("00", "01"),
            notes="复用 A5 检索金标 DOC-EVAL-001 的条款事实（0.3%/天）"
                  " [2027-01-01 裁定 D-03：以合同原文为准 0.3%＝比例 0.003]",
        ),
        _case(
            "FUSION-014", "采购条款",
            "冷轧钢板采购合同约定的预付款比例是多少？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("prepayment_rate", 0.3, "比例", "合同条款")],
            evidenceRefs=["DOC-EVAL-001#p1"],
            denyModes=("00", "01"),
            notes="复用 A5 金标 locator「30%作为预付款」",
        ),
        _case(
            "FUSION-015", "采购条款",
            "采购合同中超过多少金额需要总监审批？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("director_approval_threshold", 3000, "万元", "合同条款")],
            evidenceRefs=["DOC-EVAL-002#clause-3"],
            notes="数值来自 P1-03 T02 制度解释样本（>3000 万需总监审批）",
        ),
        _case(
            "FUSION-016", "采购条款",
            "采购合同约定的交货验收标准中，逾期罚则的适用前提是什么？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("penalty_precondition", 1, "条", "合同条款")],
            evidenceRefs=["DOC-EVAL-002#clause-3"],
            notes="条数为占位计数，真值待采购确认",
        ),
        _case(
            "FUSION-017", "采购条款",
            "采购合同里质量异议的提出期限是多久？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("quality_objection_days", 7, "天", "合同条款")],
            evidenceRefs=["DOC-EVAL-002#clause-5"],
            notes="真值待采购确认（当前为占位，review_status=candidate）",
        ),
        _case(
            "FUSION-018", "采购条款",
            "采购合同的付款节点按什么顺序执行？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("payment_stage_count", 3, "个", "合同条款")],
            evidenceRefs=["DOC-EVAL-002#clause-7"],
            notes="真值待采购确认（当前为占位）",
        ),
        _case(
            "FUSION-019", "采购条款",
            "合同条款与采购制度冲突时，以哪一个为准？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("conflict_precedence", 1, "条", "制度")],
            evidenceRefs=["DOC-EVAL-002#clause-9"],
            notes="真值待采购确认（当前为占位）",
        ),
        _case(
            "FUSION-020", "采购条款",
            "采购合同对供应商延迟交付的免责情形有哪些？",
            identity=_IDENTITY_LEGAL,
            expectedRows=[_row("exemption_clause_count", 2, "条", "合同条款")],
            evidenceRefs=["DOC-EVAL-002#clause-11"],
            notes="真值待采购确认（当前为占位）",
        ),
    ]

    # ── 数据冲突（6 题） ────────────────────────────────────────────────
    cases += [
        _case(
            "FUSION-021", "数据冲突",
            "同一订单行在采购台账与到货台账中的数量不一致时，逾期判定以哪一侧为准？",
            expectedRows=[_row("conflict_source", 1, "侧", "数据源")],
            evidenceRefs=["PROC-D1", "PROC-D5"],
            notes="真值待采购确认（当前为占位）",
        ),
        _case(
            "FUSION-022", "数据冲突",
            "组织 A 与组织 B 的同名订单行在汇总时是否会被合并？",
            expectedRows=[_row("same_order_merged", 0, "次", "汇总")],
            evidenceRefs=["PROC-D1", "PROC-D5"],
            notes="夹具 D1(A PO01-10) 与 D5(B PO01-10) 不同组织 ⇒ 不合并",
        ),
        _case(
            "FUSION-023", "数据冲突",
            "冲销记录与原始收货记录冲突时，净收货按什么口径取数？",
            expectedRows=[_row("net_received_basis", 1, "口径", "数据源")],
            evidenceRefs=["PROC-D6"],
            notes="夹具 D6：净收货 = 收 60 - 冲销 10 = 50；口径真值待确认",
        ),
        _case(
            "FUSION-024", "数据冲突",
            "跨组织汇总逾期欠交时，A 组织的采购员能否看到 B 组织的欠交量？",
            expectedRows=[_row("cross_org_visible", 0, "件", "组织")],
            evidenceRefs=["PROC-D5"],
            notes="夹具 D5：B 组织数据对 A 不可见（跨组织行范围隔离）",
        ),
        _case(
            "FUSION-025", "数据冲突",
            "同一供应商在不同组织下的逾期欠交合计是否等于全局合计？",
            expectedRows=[_row("supplier_total_consistent", 1, "致", "供应商")],
            evidenceRefs=["PROC-D1", "PROC-D5", "PROC-D6"],
            notes="真值待采购确认（当前为占位）",
        ),
        _case(
            "FUSION-026", "数据冲突",
            "订单行缺少交期时，能否直接判定为逾期？",
            expectedRows=[_row("missing_promise_overdue", 0, "次", "订单行")],
            evidenceRefs=["PROC-D4"],
            notes="夹具 D4：缺交期 ⇒ 单列异常，不判定逾期",
        ),
    ]

    # ── 权限撤权（6 题，含 3 条负例） ───────────────────────────────────
    # 负例（expected_decision=deny）**不带** expected_rows / evidence_refs ——
    # 「应被拒绝」本身就是期望；附上任何期望值等于把真值写进负例。
    cases += [
        _case(
            "FUSION-027", "权限撤权",
            "采购员甲对订单表授权被撤销后，还能查询 A 组织的逾期欠交吗？",
            decision="deny",
            notes="负例：撤销后应拒绝，不得返回任何数据（不含期望值与证据引用）",
        ),
        _case(
            "FUSION-028", "权限撤权",
            "采购员甲对供应商表的授权被撤销后，A 组织供应商维度的逾期汇总是否可读？",
            decision="deny",
            notes="负例：撤销后应拒绝汇总（不含期望值与证据引用）",
        ),
        _case(
            "FUSION-029", "权限撤权",
            "撤销授权后重新授权，先前的历史查询结果是否还能复用？",
            expectedRows=[_row("stale_cache_reused", 0, "次", "缓存")],
            evidenceRefs=["PERM-CACHE-VERSION"],
            notes="真值待确认（当前为占位）；P0-07 口径：版本变化即失效",
        ),
        _case(
            "FUSION-030", "权限撤权",
            "金额列被禁用后，逾期欠交金额的汇总应如何处理？",
            expectedRows=[_row("disabled_column_total", 0, "元", "列")],
            evidenceRefs=["PERM-COLUMN-MASK-AMOUNT"],
            notes="真值待确认（当前为占位）",
        ),
        _case(
            "FUSION-031", "权限撤权",
            "撤权发生在导出 PDF 生成与交付之间时，是否应交付文件？",
            expectedRows=[_row("pdf_delivered", 0, "次", "交付")],
            evidenceRefs=["PERM-EXPORT-WINDOW"],
            notes="真值待确认（当前为占位）；P0-09 V1.2 口径：交付前复核 ⇒ 不交付",
        ),
        _case(
            "FUSION-032", "权限撤权",
            "采购员甲只有采购域权限时，能否读取质量域的采购对象？",
            decision="deny",
            notes="负例：跨域不可见（附属域不自动授权；不含期望值与证据引用）",
        ),
    ]

    # ── 数据异常（4 题） ────────────────────────────────────────────────
    cases += [
        _case(
            "FUSION-033", "数据异常",
            "净未交量异常偏大的订单行是否计入逾期欠交？",
            expectedRows=[_row("sanity_excluded_rows", 0, "行", "订单行")],
            evidenceRefs=["PROC-ANOMALY-SANITY"],
            notes="口径沿用待到货工具的脏数据阈值（1e6）排除规则",
        ),
        _case(
            "FUSION-034", "数据异常",
            "缺交期的订单行在异常清单中应如何归类？",
            expectedRows=[_row("anomaly_classification", 1, "类", "订单行")],
            evidenceRefs=["PROC-D4"],
            notes="夹具 D4：单列异常",
        ),
        _case(
            "FUSION-035", "数据异常",
            "已关闭订单行是否应出现在逾期清单中？",
            expectedRows=[_row("closed_in_overdue", 0, "行", "订单行")],
            evidenceRefs=["PROC-D7"],
            notes="夹具 D7：已关闭排除",
        ),
        _case(
            "FUSION-036", "数据异常",
            "今日到期但未逾期的订单行是否计入逾期行数？",
            expectedRows=[_row("due_today_counted", 0, "行", "订单行")],
            evidenceRefs=["PROC-D2"],
            notes="夹具 D2：今日不逾期",
        ),
    ]

    # ── 追问继承（4 题） ────────────────────────────────────────────────
    cases += [
        _case(
            "FUSION-037", "追问继承",
            "上一轮问过 A 组织逾期欠交后，追问「按供应商拆分」应沿用哪个组织范围？",
            expectedRows=[_row("inherited_org", 1, "个", "组织")],
            evidenceRefs=["PROC-D1", "PROC-D6"],
            notes="口径：追问继承上一轮的组织范围",
        ),
        _case(
            "FUSION-038", "追问继承",
            "上一轮为采购员甲视角，追问「供应商甲呢」是否应仍限定在甲的可见行？",
            expectedRows=[_row("inherited_buyer_scope", 1, "个", "身份")],
            evidenceRefs=["PROC-D1"],
            notes="口径：追问继承上一轮的行范围（SELF 行谓词）",
        ),
        _case(
            "FUSION-039", "追问继承",
            "上一轮结论在策略收窄后，追问同一问题应如何处理？",
            expectedRows=[_row("narrowed_followup", 0, "次", "策略")],
            evidenceRefs=["PERM-CACHE-VERSION", "PROC-D1"],
            notes="口径：收窄后不复用旧允许，按当前策略重算",
        ),
        _case(
            "FUSION-040", "追问继承",
            "上一轮引用了采购制度条款，追问时是否应保留该依据？",
            expectedRows=[_row("citation_carried", 1, "条", "引用")],
            evidenceRefs=["DOC-EVAL-001#p1"],
            # D-Q4A05-03（同型）：纯文档锚点题在答案增强关闭（00/01）无依据 ⇒ 期望拒答。
            denyModes=("00", "01"),
            notes="口径：追问保留上一轮证据引用",
        ),
    ]
    return cases


def buildRoster(cases: list[dict[str, Any]], *, target: int = 300) -> list[dict[str, Any]]:
    """300 题名册：首批 40 题 + 待补真值候选（按题目去重，不重复计数）。

    候选题只登记**域 / 责任人与需要的输入**，**不含期望值** ⇒ 不计入已批准，
    也不冒充金标。
    """
    roster: list[dict[str, Any]] = []
    seenQuestions: set[str] = set()
    for case in cases:
        roster.append(
            {
                "case_id": case["case_id"],
                "domain": case["domain"],
                "question": case["question"],
                "source": "batch1-gold",
                "review_status": case["review_status"],
                # 名册标 approved 必须带审核凭据（validate_cases ROSTER_NO_REVIEW_EVIDENCE）
                "reviewer_ref": case.get("reviewer_ref"),
                "owner": case["owner"],
                "missing_input": None,
            }
        )
        seenQuestions.add(f"{case['domain']}::{case['question']}")

    # ⚠️ 每个模板**必须**含 ``{n}`` —— 否则同一模板生成的题目恒重复，
    # 去重逻辑会让生成器永远补不满 300（死循环）。
    candidateTemplates = (
        ("采购数据", "截至 {as_of}，按供应商汇总逾期欠交件数（前 {n} 名）"),
        ("采购数据", "截至 {as_of}，按物料汇总逾期欠交件数（第 {n} 批）"),
        ("采购数据", "截至 {as_of}，结清与逾期的订单行占比分别是多少（第 {n} 批）"),
        ("采购数据", "截至 {as_of}，禁用金额列时逾期欠交金额如何呈现（第 {n} 批）"),
        ("采购条款", "采购合同中与第 {n} 项相关的条款要求是什么"),
        ("采购条款", "采购合同的第 {n} 项验收标准如何执行"),
        ("采购条款", "采购制度对第 {n} 种情形的例外规定是什么"),
        ("数据冲突", "订单行与收货行在第 {n} 项上不一致时应以哪侧为准"),
        ("数据冲突", "跨组织的第 {n} 类数据在汇总中如何隔离"),
        ("权限撤权", "撤销第 {n} 项授权后，逾期汇总与导出分别如何表现"),
        ("权限撤权", "收窄第 {n} 项行范围后，历史结果的展示口径是什么"),
        ("数据异常", "第 {n} 类异常订单行如何归类与排除"),
        ("数据异常", "第 {n} 类原因造成的欠交量偏差如何修正"),
        ("追问继承", "上一轮问过逾期欠交后，追问第 {n} 项应沿用什么范围"),
        ("追问继承", "上一轮引用过条款后，追问第 {n} 项是否保留依据"),
    )
    index = 1
    while len(roster) < target:
        domain, template = candidateTemplates[
            (index - 1) % len(candidateTemplates)
        ]
        n = (index - 1) // len(candidateTemplates) + 1
        question = template.format(as_of=AS_OF.isoformat(), n=n)
        key = f"{domain}::{question}"
        if key in seenQuestions:
            index += 1
            continue
        seenQuestions.add(key)
        roster.append(
            {
                "case_id": f"CAND-{index:04d}",
                "domain": domain,
                "question": question,
                "source": "candidate",
                "review_status": "pending",
                "reviewer_ref": None,
                "owner": "procurement-domain-owner",
                "missing_input": "业务真值与审核凭据（题号待分配正式 FUSION-xxx）",
            }
        )
        index += 1
    return roster


def _writeJsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成 P1-09 融合题库文件（离线、无 DB、无模型调用）"
    )
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).parent / "fixtures" / "fusion"),
        help="输出目录",
    )
    args = parser.parse_args(argv)
    outDir = Path(args.out_dir)

    cases = buildCases()
    report = validateCases(cases)
    if not report.ok:
        for issue in report.issues:
            print(f"[{issue.code}] line={issue.line} {issue.caseId}: {issue.detail}")
        return 1

    roster = buildRoster(cases)
    plans = buildPlanRows(cases)

    _writeJsonl(outDir / "cases.jsonl", cases)
    _writeJsonl(outDir / "roster.jsonl", roster)
    _writeJsonl(outDir / "plans.jsonl", plans)

    print(
        json.dumps(
            {
                "cases": len(cases),
                "roster": len(roster),
                "plans": len(plans),
                "modes": list(MODES),
                "byStatus": report.countsByReviewStatus(),
                "byDomain": report.byDomain,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

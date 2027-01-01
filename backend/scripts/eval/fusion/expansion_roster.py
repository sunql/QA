"""Q4-A04 · 500 题扩容：候选题干 + 500 题名册 / 400 键计划构造。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from scripts.eval.build_fusion_cases import buildCases, buildRoster
from scripts.eval.fusion.expansion_base import (
    _AS_OF_TEXT,
    _OWNER_BY_STRATUM,
    _SNAPSHOT_CORPUS,
    _SNAPSHOT_PROC,
    _SNAPSHOT_PROD,
    EXPANSION_BATCH,
    ROSTER_500_TARGET,
    STRATUM_BY_DOMAIN,
)
from scripts.eval.fusion.expansion_cases import buildExpansionCases
from scripts.eval.fusion.schema import buildPlanRows

# ---------------------------------------------------------------------------
# 140 道候选题干（pending，无真值；不得冒充已批准）
# ---------------------------------------------------------------------------


def _stemEntry(
    caseId: str,
    domain: str,
    question: str,
    *,
    role: str,
    org: str,
    snapshot: str,
) -> dict[str, Any]:
    stratum = STRATUM_BY_DOMAIN[domain]
    return {
        "case_id": caseId,
        "domain": domain,
        "question": question,
        "source": EXPANSION_BATCH,
        "review_status": "pending",
        "reviewer_ref": None,
        "owner": _OWNER_BY_STRATUM[stratum],
        "missing_input": "业务真值与审核凭据（题号待分配正式 FUSION-xxx）",
        "stratum": stratum,
        "role": role,
        "org": org,
        "as_of": _AS_OF_TEXT,
        "caliber_version": f"{EXPANSION_BATCH}@stems:1",
        "snapshot": snapshot,
        "is_fusion": False,
    }


def _productionStemQuestions() -> list[str]:
    """80 道生产候选题干（覆盖计划/完成/达成率/跨期/零计划/排序分页缓存）。"""
    questions: list[str] = []
    for lineKey in ("PLAN-L1", "PLAN-L2"):
        questions += [
            f"{lineKey} 的计划量是多少件？",
            f"{lineKey} 的完成量是多少件？",
            f"{lineKey} 的达成率是多少？",
            f"{lineKey} 的未完成差额是多少件？",
            f"{lineKey} 的计划量在合计计划中的占比是多少？",
            f"{lineKey} 的完成量在合计完成中的占比是多少？",
            f"{lineKey} 的差额在合计差额中的占比是多少？",
            f"{lineKey} 是否达到 100% 达成率？",
            f"{lineKey} 的达成率在 2026-12 两行中排第几（降序）？",
        ]
    questions += [
        "2026-12 期间两行的计划量合计是多少件？",
        "2026-12 期间两行的完成量合计是多少件？",
        "2026-12 期间两行的综合达成率是多少？",
        "2026-12 期间两行的未完成差额合计是多少件？",
        "2026-12 期间未完成差额占合计计划的比例是多少？",
        "2026-12 期间完成量合计与计划量合计的比值是多少？",
        "2026-12 期间参与达成率计算的行数是多少？",
        "2026-12 期间达成率超过 70% 的行数是多少？",
        "2026-12 期间两行达成率的简单平均值是多少？",
        "2026-12 期间简单平均达成率与加权达成率之差是多少个百分点？",
    ]
    questions += [
        "跨期记录 PLAN-L0 的计划量是多少件？",
        "跨期记录 PLAN-L0 的完成量是多少件？",
        "跨期记录 PLAN-L0 归属哪个统计期间？",
        "纳入跨期记录后合计计划量会变成多少件？",
        "纳入跨期记录后合计完成量会变成多少件？",
        "纳入跨期记录后综合达成率会变成多少？",
        "跨期记录是否计入 2026-12 期间合计？",
        "被排除在 2026-12 合计之外的跨期记录有几行？",
    ]
    questions += [
        "计划量合计为 0 时是否计算达成率？",
        "计划量合计为 0 时生产样本卡片状态是什么？",
        "计划量合计为 0 时降级原因码是什么？",
        "零计划场景下达成率字段的取值是否为 0？",
        "零计划场景下结论文本如何表述？",
    ]
    questions += [
        "生产样本按 lineKey 升序排列时第一行是哪一行？",
        "生产样本按完成量降序排列时第一行是哪一行？",
        "生产样本按达成率升序排列时第一行是哪一行？",
        "生产样本分页 offset=0 limit=1 时返回几行？",
        "生产样本分页 offset=1 limit=1 时返回哪一行？",
        "生产样本分页 offset=2 limit=1 时返回几行？",
        "切换统计期间后上一期间的合计是否仍可复用？",
        "切换工厂范围后旧缓存是否应清除？",
        "导出生产达成率 CSV 时合计行是否应包含在内？",
        "生产样本按工厂维度分组时共有几个分组？",
        "生产样本按期间维度分组时共有几个分组？",
        "生产样本按行维度分组时共有几个分组？",
        "生产样本正常场景下的图表类型是什么？",
        "生产样本零计划场景下回退为何种展示形态？",
        "生产样本的计量单位是什么？",
        "生产样本的统计工厂代码是什么？",
        "生产样本的回答卡片数据集标识是什么？",
        "生产样本是否支持按供应商维度筛选？",
        "生产样本的回答卡片协议版本字段当前取值是什么？",
        "生产样本超过行上限时的分页上限是多少？",
    ]
    questions += [
        "2026-12 期间计划量最大的行是哪一行？",
        "2026-12 期间完成量最大的行是哪一行？",
        "2026-12 期间达成率最低的行是哪一行？",
        "2026-12 期间未完成差额最大的行是哪一行？",
        "2026-12 期间两行是否均未完成计划？",
        "2026-12 期间是否存在超额完成的行？",
        "2026-12 期间 PLAN-L1 与 PLAN-L2 的计划量之比是多少？",
        "2026-12 期间 PLAN-L1 与 PLAN-L2 的完成量之比是多少？",
        "2026-12 期间 PLAN-L1 的计划量是 PLAN-L2 的几倍？",
        "2026-12 期间 PLAN-L1 的完成量是 PLAN-L2 的几倍？",
        "2026-12 期间 PLAN-L2 距离 80% 达成率还差多少个百分点？",
        "2026-12 期间达成率不低于 70% 的行数是多少？",
        "2026-12 期间 PLAN-L1 与 PLAN-L2 的差额是否相等？",
        "2026-12 期间计划量合计与完成量合计之比是多少？",
        "2026-12 期间两行计划量合计是否等于 150 件？",
        "2026-12 期间两行完成量合计是否等于 110 件？",
        "2026-12 期间 PLAN-L1 的完成量是否高于 PLAN-L2？",
        "2026-12 期间 PLAN-L2 的达成率是否低于 70%？",
        "2026-12 期间两行的差额合计是否等于 40 件？",
    ]
    return questions


def _procurementStemQuestions() -> list[str]:
    questions: list[str] = []
    for sampleId in ("D1", "D2", "D3", "D4", "D5", "D6", "D7"):
        questions.append(
            f"截至 {_AS_OF_TEXT}，{sampleId} 的订量、收货量、冲销量与净未交量分别是多少？"
        )
    for sampleId, org in (
        ("D1", "A"), ("D2", "A"), ("D3", "A"), ("D4", "A"),
        ("D5", "B"), ("D6", "A"), ("D7", "A"),
    ):
        questions.append(
            f"截至 {_AS_OF_TEXT}，{sampleId} 对应的订单行是否计入 {org} 组织逾期？"
        )
    questions += [
        f"截至 {_AS_OF_TEXT}，A 组织逾期行涉及的订单号与行号分别是哪些？",
        f"截至 {_AS_OF_TEXT}，全局逾期行涉及的样本号分别是哪些？",
    ]
    return questions


def _historyStemQuestions() -> list[str]:
    return [
        "制度原件 POLICY-PROC-001 是否可被运营关闭 AI 引用？",
        "合同原件 DOC-EVAL-001 的密级是什么？",
        "历史回答引用 DOC-EVAL-001#p1 时，引用锚点是否锁定到页级？",
        "历史回答引用被撤销的制度副本时，正文是否不得复述其唯一标识？",
        "上一轮回答引用的文档版本变更后，原引用是否仍可直接复用？",
        "历史引用中 DOC-EVAL-002 的 #clause-N 锚点是否可在 golden.json 中核验？",
        "历史会话引用 POLICY-PROC-001 时，是否应携带快照引用？",
        "历史引用 DOC-EVAL-001 的页级锚点与定位串是否一致？",
        "引用 DOC-EVAL-015 时，依据的是哪份制度文档标题？",
        "引用 DOC-EVAL-016 公开招标条款时，对应第几页？",
        "历史回答里的引用指向已驳回题 FUSION-015 时，是否应继续引用 DOC-EVAL-002？",
        "引用登记册中来源真值待确认的引用是否应显示待确认标记？",
        "撤回制度原件后，历史回答整条消息是否被隐藏？",
        "历史引用中的文档密级高于当前身份时，是否应拒绝展示原文？",
        "历史会话中引用 DOC-EVAL-021 的来料检验标准编号是什么？",
        "历史引用 DOC-EVAL-022 的询价供应商数量下限是多少家？",
        "历史引用 DOC-EVAL-023 的付款申请提前报送要求是多少个工作日？",
        "历史引用 DOC-EVAL-024 的供应商绩效质量维度权重是多少？",
        "历史引用 DOC-EVAL-025 的应急采购补办手续时限是多少个工作日？",
        "历史引用 DOC-EVAL-026 中随合同签署的廉洁承诺文件是哪一份？",
        "历史引用 DOC-EVAL-028 的节能产品采购金额占比要求是多少？",
    ]


def _denialStemQuestions() -> list[str]:
    return [
        "采购员甲能否查询供应商乙在组织 B 的逾期欠交？",
        "仅有 L2 密级授权的身份能否读取 L3 密级的合同 DOC-EVAL-003？",
        "用户被停用后能否继续发起正式评测查询？",
        "角色被撤销后原身份能否继续读取采购逾期数据？",
        "组织归属不匹配的身份能否读取该组织数据？",
        "权限版本变更后，旧版本缓存的查询结果能否复用？",
        "金额列被禁用后，能否继续返回逾期金额汇总？",
        "PDF 交付前复核发现已撤权，是否可以继续交付？",
        "仅有会话产品角色权限的身份能否读取制度原件全文？",
        "空组织范围的请求是否应返回空卡而不是默认组织数据？",
        "普通用户能否读取仅 admin 可见的候选表数据？",
        "跨组织汇总未显式授权时，是否应按组织隔离拒答？",
        "请求导出含金额列的数据时，未获金额列授权是否应拒绝？",
        "仅持有会话产品角色的身份能否导出采购逾期明细？",
        "未获数据口径角色授权的身份能否修改口径争议裁定？",
        "停用账号发起的历史会话追问能否继续返回数据？",
        "仅具备 L1 密级授权的身份能否读取 L2 密级文档的原文片段？",
        "失效授权后的旧会话结果是否应清空而不能复用？",
        "仅 admin 可见的数据表被普通用户引用时，是否应返回拒绝？",
        "跨组织汇总请求未携带显式 org 授权串时，是否应拒答？",
        "业务角色码不存在时，身份映射失败是否应 fail-closed 拒答？",
    ]


def _ruleConflictStemQuestions() -> list[str]:
    return [
        "金额口径含税与不含税的差异会影响哪些题目的期望值？",
        "跨期记录归属 2026-11 而非 2026-12 时，期间口径冲突应如何处理？",
    ]


def buildExpansionStems() -> list[dict[str, Any]]:
    """140 道扩容候选题干（CAND-0261～0400；pending，无真值）。"""
    specs: list[tuple[str, str, str, str, str]] = []
    # (domain, question, role, org, snapshot)
    for question in _procurementStemQuestions():
        specs.append(("采购数据", question, "purchaser", "A", _SNAPSHOT_PROC))
    for question in _productionStemQuestions():
        specs.append(("生产数据", question, "production", "A", _SNAPSHOT_PROD))
    for question in _historyStemQuestions():
        specs.append(("历史引用", question, "legal", "A", _SNAPSHOT_CORPUS))
    for question in _denialStemQuestions():
        specs.append(("权限撤权", question, "purchaser", "A", _SNAPSHOT_PROC))
    for question in _ruleConflictStemQuestions():
        specs.append(("数据冲突", question, "purchaser", "A", _SNAPSHOT_PROC))
    return [
        _stemEntry(
            f"CAND-{260 + index + 1:04d}",
            domain,
            question,
            role=role,
            org=org,
            snapshot=snapshot,
        )
        for index, (domain, question, role, org, snapshot) in enumerate(specs)
    ]


# ---------------------------------------------------------------------------
# 500 题名册 / 400 键计划
# ---------------------------------------------------------------------------


def _expansionCasesSha(expansionCases: list[dict[str, Any]]) -> str:
    """扩容题集的规范化 JSONL 指纹（作为口径版本的一部分）。"""
    payload = "\n".join(
        json.dumps(case, ensure_ascii=False, sort_keys=True) for case in expansionCases
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _fusionRosterRow(case: dict[str, Any], *, sha12: str) -> dict[str, Any]:
    stratum = STRATUM_BY_DOMAIN[str(case["domain"])]
    identity = str(case["identity_ref"])
    role = ""
    org = ""
    for part in identity.split(";"):
        if part.startswith("role="):
            role = part.split("=", 1)[1]
        elif part.startswith("org="):
            org = part.split("=", 1)[1]
    return {
        "case_id": case["case_id"],
        "domain": case["domain"],
        "question": case["question"],
        "source": EXPANSION_BATCH,
        "review_status": "candidate",
        "reviewer_ref": None,
        "owner": case["owner"],
        "missing_input": "业务签核与模型绑定（真值/证据已由夹具推导，待业务确认签核）",
        "stratum": stratum,
        "role": role,
        "org": org,
        "as_of": case["as_of"],
        "caliber_version": f"fusion-case-v1@cases-expansion:{sha12}",
        "snapshot": case["snapshot"],
        "is_fusion": True,
        "expected_decision": case["expected_decision"],
        "evidence_refs": list(case["evidence_refs"]),
    }


def buildRoster500() -> list[dict[str, Any]]:
    """500 题新版本名册 = 旧 300（只读照录）+ 60 新融合题 + 140 新候选题干。"""
    baseCases = buildCases()
    baseRoster = buildRoster(baseCases)
    expansionCases = buildExpansionCases()
    sha12 = _expansionCasesSha(expansionCases)[:12]
    rows: list[dict[str, Any]] = list(baseRoster)
    rows += [_fusionRosterRow(case, sha12=sha12) for case in expansionCases]
    rows += buildExpansionStems()
    if len(rows) != ROSTER_500_TARGET:
        raise ValueError(f"500 题名册行数不符：{len(rows)} != {ROSTER_500_TARGET}")
    return rows


def buildPlans500() -> list[dict[str, Any]]:
    """100 道融合题 × 4 模式 = 400 条计划行（未执行）。"""
    return buildPlanRows(buildCases() + buildExpansionCases())



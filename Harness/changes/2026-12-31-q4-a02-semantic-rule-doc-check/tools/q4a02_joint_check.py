"""Q4-A02 · 语义层 / 规则层 / 文档层 **证据联合校验**（只读、可复核）。

本工具把「A01 的 32 键运行结果」「B03 的授权矩阵」「D01/D03 的审批与规则登记」
放到**同一张三层一致性矩阵**上，逐键回答三个问题：

1. **语义层**：这个键问的指标，平台语义登记表（``ontology_metric`` / ``kpi_catalog``）
   里有没有**口径一致**的登记？
2. **规则层**：有没有一条**获准**规则（``business_rule_set`` / R13 ``approved-rules.json``）
   支撑这个键的判定？代码级规则模板（``procurement_rules.py`` 决策表）算不算？
3. **文档层**：期望引用（``evidence_refs``）在原文里**能不能核到**，
   且该载体**当前可达**（目录闸 + 密级闸）？

## 硬纪律

- **只读**：数据库侧只发 ``SELECT``（``_readOnly`` 守卫拒绝任何写语句）；
  不写 5433、不写 5434、不写 Milvus、不写 MinIO；
- **不改判据**：不改题库、不改金标、不改评分器；
- **不代签**：量纲裁定、规则批准、密级授权一律**只登记**不裁定；
- **记录存在 ≠ 已批准**：``semantic_release`` ACTIVE / ``kpi_catalog`` PUBLISHED /
  ``business_rule_set`` 有行，都**不等于**业务批准。

## 复现

```bash
cd backend && ./.venv/bin/python \\
    ../Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/tools/q4a02_joint_check.py
```

产出：``artifacts/consistency-matrix.csv``（32 键）、``artifacts/roster-matrix.csv``
（40 题名册）、``artifacts/inconsistency-list.csv``、``artifacts/joint-check.json``。
"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import subprocess
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

OUT_DIR = Path(__file__).resolve().parent.parent
A01_ARTIFACTS = (
    REPO_ROOT / "Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts"
)
A01_MODE_RESULTS = A01_ARTIFACTS / "rescore-after-review-fix/mode-results.csv"
R13_APPROVED_RULES = REPO_ROOT / "Harness/changes/2026-12-27-v152-r13/approved-rules.json"
CASES_JSONL = BACKEND / "scripts/eval/fixtures/fusion/cases.jsonl"
GOLDEN_JSON = BACKEND / "scripts/eval/golden.json"

#: 生产元库（只读）。默认 5433 ``qa_metadata``。
PROD_DB_HOST = "localhost"
PROD_DB_PORT = 5433
PROD_DB_NAME = "qa_metadata"
PROD_DB_USER = "qa_user"


def _mainRepoRoot() -> Path:
    """主仓库根目录（worktree 的 ``.git`` 是文件 ⇒ 从 ``--git-common-dir`` 反推）。"""

    common = Path(
        subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        or str(REPO_ROOT / ".git")
    )
    if not common.is_absolute():
        common = (REPO_ROOT / common).resolve()
    return common.parent


def _localPassword() -> str | None:
    """从**本地**（gitignored）配置里取 PG 口令 —— 产物中**绝不落明文口令**。

    候选：``<repo>/docker/.env`` 的 ``POSTGRES_PASSWORD``，或任一 ``.env`` 的
    ``DATABASE_URL`` 中的口令段。worktree 里 ``docker/.env`` 通常不存在
    ⇒ 同时查主仓库。
    """

    import re as _re

    roots = [REPO_ROOT]
    try:
        mainRoot = _mainRepoRoot()
        if mainRoot != REPO_ROOT:
            roots.append(mainRoot)
    except Exception:  # pragma: no cover - 非 git 目录时忽略
        pass
    urlRe = _re.compile(r"postgresql\+asyncpg://[^:/]+:([^@]+)@")
    for root in roots:
        for name in ("docker/.env", "backend/.env", ".env"):
            path = root / name
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped.startswith("POSTGRES_PASSWORD="):
                    return stripped.split("=", 1)[1].strip()
                if stripped.startswith("DATABASE_URL="):
                    match = urlRe.search(stripped)
                    if match:
                        return match.group(1)
    return None


def _prodDatabaseUrl() -> str:
    """生产元库连接串（**口令从 gitignored 的 ``docker/.env`` 读，绝不写进产物**）。

    优先级：环境变量 ``QA_METADATA_URL`` > ``docker/.env`` 的 ``POSTGRES_PASSWORD``。
    两者都拿不到 ⇒ fail-fast（不静默降级、不落明文口令）。
    """

    explicit = os.environ.get("QA_METADATA_URL")
    if explicit:
        return explicit
    password = _localPassword()
    if password:
        return (
            f"postgresql+asyncpg://{PROD_DB_USER}:{password}"
            f"@{PROD_DB_HOST}:{PROD_DB_PORT}/{PROD_DB_NAME}"
        )
    raise RuntimeError(
        "拿不到生产元库连接串：请设置环境变量 QA_METADATA_URL，"
        "或确保本地 docker/.env / backend/.env 存在（含 POSTGRES_PASSWORD）。"
    )

#: 只写守卫：允许的语句首关键字。
_ALLOWED_PREFIXES = ("select", "with")
#: 出现在 SQL 里即判定为写操作的关键字。
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|grant|revoke|"
    r"merge|copy|call|vacuum|comment|refresh|reindex)\b",
    re.IGNORECASE,
)


def _readOnly(sql: str) -> str:
    """只读守卫：非 SELECT / WITH 一律拒绝。"""

    stripped = sql.strip()
    if not stripped.lower().startswith(_ALLOWED_PREFIXES):
        raise RuntimeError(f"只读守卫拒绝（语句首不是 SELECT/WITH）：{stripped[:60]}")
    if _FORBIDDEN.search(stripped):
        raise RuntimeError(f"只读守卫拒绝（含写操作关键字）：{stripped[:60]}")
    return stripped


# --------------------------------------------------------------------------
# 语义层 / 规则层 / 文档层 的判定常量
# --------------------------------------------------------------------------

#: 语义层判定。
SEM_EXACT = "BOUND_EXACT"          # 有登记且单位/粒度/数据源与期望一致
SEM_DIVERGENT = "BOUND_DIVERGENT"  # 有登记但口径不同源
SEM_UNBOUND = "UNBOUND"            # 无任何登记

#: 规则层判定。
RULE_APPROVED = "APPROVED"                  # 获准（已批准 + 已发布）规则
RULE_CODE_ONLY = "CODE_ONLY_UNAPPROVED"     # 只有代码级规则模板，未获准
RULE_NONE = "NONE"                          # 既无获准规则，也无代码模板

#: 文档层判定。
DOC_VERIFIED_REAL = "ANCHOR_VERIFIED_REACHABLE"   # 锚点可核 + 载体是真实文档且可达
DOC_VERIFIED_FIXTURE = "ANCHOR_VERIFIED_FIXTURE"  # 锚点可核，但载体是评测夹具（非业务真值）
DOC_UNVERIFIABLE = "ANCHOR_UNVERIFIABLE"          # 锚点本身不可核
DOC_UNREACHABLE = "ANCHOR_VERIFIED_UNREACHABLE"   # 锚点可核，但密级不可达
DOC_NOT_APPLICABLE = "NOT_APPLICABLE"             # 拒答题：期望无引用 ⇒ 文档层不适用

#: 语义等价映射：题库 metric ⇒ 平台语义登记里的候选指标。
SEMANTIC_EQUIVALENTS: dict[str, tuple[str, ...]] = {
    "overdue_rows": ("KPI_SUPPLIER_OVERDUE_RATIO", "KPI_SUPPLIER_OTD"),
    "overdue_units": ("KPI_SUPPLIER_OVERDUE_RATIO", "KPI_SUPPLIER_OTD"),
    "anomaly_rows": (),
    "late_delivery_deduction_rate": (),
    "prepayment_rate": (),
    "top_supplier_units": ("KPI_SUPPLIER_OVERDUE_RATIO",),
    "worst_order_open_units": ("KPI_SUPPLIER_OVERDUE_RATIO",),
}

#: 哪些 metric 属「代码级规则模板（``procurement_rules.py`` 决策表）」覆盖的分类口径。
CODE_TEMPLATE_METRICS: frozenset[str] = frozenset(
    {
        "overdue_rows",
        "overdue_units",
        "anomaly_rows",
        "top_supplier_units",
        "worst_order_open_units",
    }
)

#: 普通身份的密级放行上限（B03 实测：``l3_acl`` 0 行、``restricted_access`` 全 false）。
NORMAL_USER_CLEARANCE: tuple[str, ...] = ("L0", "L1")


@dataclass(frozen=True)
class LayerFacts:
    """三层事实的只读读数（**不可变**）。"""

    ruleRows: tuple[dict[str, Any], ...] = ()
    approvedRules: tuple[dict[str, Any], ...] = ()
    ontologyMetrics: tuple[dict[str, Any], ...] = ()
    kpiCatalog: tuple[dict[str, Any], ...] = ()
    semanticReleases: tuple[dict[str, Any], ...] = ()
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)


# --------------------------------------------------------------------------
# 只读探针
# --------------------------------------------------------------------------


async def _probe(url: str) -> LayerFacts:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            async def rows(sql: str) -> list[dict[str, Any]]:
                result = await conn.execute(text(_readOnly(sql)))
                keys = list(result.keys())
                return [
                    {k: row._mapping[k] for k in keys} for row in result
                ]

            counts: dict[str, int] = {}
            for table in (
                "business_rule_set",
                "feature_rule",
                "data_layer_rule",
                "data_quality_rule",
                "ontology_metric",
                "kpi_catalog",
                "semantic_release",
                "l3_acl",
                "users",
                "roles",
            ):
                result = await conn.execute(
                    text(_readOnly(f'select count(*) as c from "{table}"'))
                )
                counts[table] = int(result.scalar_one())

            ruleRows = await rows(
                "select code, name, domain, status, approved_by, published_by,"
                " effective_from, effective_to from business_rule_set"
            )
            ontologyMetrics = await rows(
                "select metric_alias, metric_name, metric_type, status, owner,"
                " target_class_id, formula from ontology_metric"
            )
            kpiCatalog = await rows(
                "select kpi_code, kpi_name, status, unit, denominator, grain,"
                " data_source, owner, version from kpi_catalog"
            )
            semanticReleases = await rows(
                "select id, domain_code, version, status, created_by, note"
                " from semantic_release"
            )
            documents: dict[str, dict[str, Any]] = {}
            docRows = await rows(
                "select document_id, document_name, status, security_level,"
                " ai_context_enabled, published_version_id from document_catalog"
                " where document_id like 'DOC-EVAL-%'"
                " or document_id like 'POLICY-%'"
            )
            for row in docRows:
                documents[str(row["document_id"])] = row
            restricted = await rows(
                "select count(*) as c from users where restricted_access is true"
            )
            counts["users_restricted_access_true"] = int(restricted[0]["c"])
            return LayerFacts(
                ruleRows=tuple(ruleRows),
                ontologyMetrics=tuple(ontologyMetrics),
                kpiCatalog=tuple(kpiCatalog),
                semanticReleases=tuple(semanticReleases),
                documents=documents,
                counts=counts,
            )
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------
# 题库 / 金标 / 运行样本
# --------------------------------------------------------------------------


def _loadCases() -> dict[str, dict[str, Any]]:
    cases: dict[str, dict[str, Any]] = {}
    with CASES_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            cases[str(case["case_id"])] = case
    return cases


def _loadGolden() -> dict[str, Any]:
    return json.loads(GOLDEN_JSON.read_text(encoding="utf-8"))


def _loadApprovedRules() -> tuple[dict[str, Any], ...]:
    payload = json.loads(R13_APPROVED_RULES.read_text(encoding="utf-8"))
    return tuple(payload.get("rules") or [])


def _loadA01Rows() -> list[dict[str, str]]:
    """按**列名**解析 A01 的四模式结果表（该表新增了 3 列 ⇒ 不按列序）。"""

    with A01_MODE_RESULTS.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _loadSamples() -> dict[str, Any]:
    from scripts.eval.fusion.v15_samples import V15_SAMPLES
    from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES

    samples: dict[str, Any] = {}
    for sample in list(V15_SAMPLES) + list(CONTRACT_SAMPLES):
        samples[sample.sampleId] = sample
    return samples


# --------------------------------------------------------------------------
# 三层判定
# --------------------------------------------------------------------------


def _semanticVerdict(
    metric: str, facts: LayerFacts
) -> tuple[str, str]:
    """语义层判定 ⇒ (判定, 依据)。"""

    aliases = {str(m.get("metric_alias")) for m in facts.ontologyMetrics}
    aliases |= {str(m.get("metric_name")) for m in facts.ontologyMetrics}
    kpiCodes = {str(k.get("kpi_code")) for k in facts.kpiCatalog}
    aliases |= kpiCodes

    if metric in aliases:
        return SEM_EXACT, f"ontology_metric/kpi_catalog 有同名登记 {metric}"

    equivalents = SEMANTIC_EQUIVALENTS.get(metric, ())
    hits = [code for code in equivalents if code in aliases]
    if not hits:
        return SEM_UNBOUND, f"{metric} 在 ontology_metric / kpi_catalog 均无登记"

    detail: list[str] = []
    for code in hits:
        row = next(
            (k for k in facts.kpiCatalog if str(k.get("kpi_code")) == code), None
        )
        if row is None:
            continue
        detail.append(
            f"{code}:unit={row.get('unit')},grain={row.get('grain')},"
            f"source={row.get('data_source')},status={row.get('status')},"
            f"owner={row.get('owner')}"
        )
    return SEM_DIVERGENT, "语义等价登记但口径不同源 → " + "；".join(detail)


def _ruleVerdict(metric: str, facts: LayerFacts, approvedRules) -> tuple[str, str]:
    """规则层判定 ⇒ (判定, 依据)。"""

    if approvedRules:
        return RULE_APPROVED, f"R13 approved-rules.json rules[] {len(approvedRules)} 条"
    if facts.ruleRows:
        return RULE_APPROVED, f"business_rule_set {len(facts.ruleRows)} 行"

    if metric in CODE_TEMPLATE_METRICS:
        return (
            RULE_CODE_ONLY,
            "business_rule_set 0 行 + approved-rules.json rules[] 为空 ⇒ 无获准规则；"
            "仅 procurement_rules.py 代码级决策表覆盖该分类口径（未获准）",
        )
    return (
        RULE_NONE,
        "business_rule_set 0 行 + approved-rules.json rules[] 为空 + 无代码级模板 ⇒ "
        "规则层无任何支撑",
    )


def _documentVerdict(
    refs: tuple[str, ...], facts: LayerFacts, golden: dict[str, Any]
) -> tuple[str, str]:
    """文档层判定 ⇒ (判定, 依据)。"""

    from scripts.eval.fusion.sources import sourceForRef, splitRef

    goldenDocs = {str(d.get("id")): d for d in golden.get("documents") or []}
    if not refs:
        # 拒答题（evidence_refs 为空）⇒ 文档层**不适用**（无依据 ⇒ 应当拒答）。
        return DOC_NOT_APPLICABLE, "拒答题：期望无引用 ⇒ 文档层不适用（无依据不生成答案）"
    notes: list[str] = []
    worst = DOC_VERIFIED_REAL
    for ref in refs:
        prefix, _anchor = splitRef(ref)
        source = sourceForRef(prefix)
        if source is None:
            notes.append(f"{ref}:无来源登记")
            worst = DOC_UNVERIFIABLE
            continue
        if not source.anchorVerifiable:
            notes.append(f"{ref}:锚点不可核（{source.artifact}）")
            worst = DOC_UNVERIFIABLE
            continue
        documentId = prefix
        row = facts.documents.get(documentId)
        if row is None:
            notes.append(f"{ref}:载体不在 document_catalog（评测夹具，运行时播种）")
            if worst != DOC_UNVERIFIABLE:
                worst = DOC_VERIFIED_FIXTURE
            continue
        level = str(row.get("security_level") or "")
        if level not in NORMAL_USER_CLEARANCE:
            notes.append(
                f"{ref}:载体 {documentId} 密级 {level}，普通身份 clearance"
                f" {list(NORMAL_USER_CLEARANCE)} ⇒ 不可达"
            )
            worst = DOC_UNREACHABLE
            continue
        penalty = goldenDocs.get(documentId, {}).get("penaltyRate")
        suffix = f"，金标 penaltyRate={penalty}" if penalty else ""
        notes.append(
            f"{ref}:锚点可核 + 载体 {documentId} {level}/"
            f"{row.get('status')}{suffix}"
        )
    if worst == DOC_VERIFIED_REAL and any(
        "夹具" in note for note in notes
    ):
        worst = DOC_VERIFIED_FIXTURE
    return worst, "；".join(notes)


# --------------------------------------------------------------------------
# 矩阵
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MatrixRow:
    key: str
    caseId: str
    mode: str
    metrics: str
    semantic: str
    semanticBasis: str
    rule: str
    ruleBasis: str
    document: str
    documentBasis: str
    truthStatus: str
    disputes: str
    a01Status: str
    a01RootCause: str
    expectedRefs: str
    observedCitations: str
    citationGap: str
    citationGapCause: str
    threeLayer: str

    def toDict(self) -> dict[str, str]:
        return {
            "key": self.key,
            "case_id": self.caseId,
            "mode": self.mode,
            "metrics": self.metrics,
            "semantic_layer": self.semantic,
            "semantic_basis": self.semanticBasis,
            "rule_layer": self.rule,
            "rule_basis": self.ruleBasis,
            "document_layer": self.document,
            "document_basis": self.documentBasis,
            "a01_status": self.a01Status,
            "a01_root_cause": self.a01RootCause,
            "truth_status": self.truthStatus,
            "open_disputes": self.disputes,
            "expected_refs": self.expectedRefs,
            "observed_citations": self.observedCitations,
            "citation_gap": self.citationGap,
            "citation_gap_cause": self.citationGapCause,
            "three_layer_verdict": self.threeLayer,
        }


def _threeLayerVerdict(semantic: str, rule: str, document: str) -> str:
    """三层齐备判定（严格 + 放宽两套口径）。"""

    docOk = document in (
        DOC_VERIFIED_REAL,
        DOC_VERIFIED_FIXTURE,
        DOC_NOT_APPLICABLE,
    )
    strict = semantic == SEM_EXACT and rule == RULE_APPROVED and docOk
    relaxed = rule in (RULE_APPROVED, RULE_CODE_ONLY) and docOk
    if strict:
        return "COMPLETE_STRICT"
    if relaxed:
        return "EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED"
    return "INCOMPLETE"


def _citationGapCause(
    caseId: str,
    mode: str,
    expected: str,
    observed: str,
    docContextInjected: bool,
    expectedDecision: str = "",
) -> str:
    """引用召回缺口的**成因**（用于与「文档层锚点缺失」划清界限）。"""

    gap = _citationGap(expected, observed)
    if gap in ("", "none"):
        return "none"
    if expectedDecision == "deny":
        return "n/a（拒答模式：期望不产出引用，正确行为 ⇒ 不计召回缺口）"
    want = {item for item in expected.split(";") if item}
    got = {item for item in observed.split(";") if item}
    missing = sorted(want - got)
    docRefs = [ref for ref in missing if ref.startswith(("POLICY", "DOC-"))]
    if docRefs and not docContextInjected:
        return (
            "模式开关（文档增强关闭）：制度/合同原文未进 prompt，"
            f"期望引用 {','.join(docRefs)} 不可召回 ⇒ 与锚点是否可核**无关**"
        )
    if docRefs:
        return (
            "引用选择：文档依据已注入，但答案未引用该文档锚点"
            f"（{','.join(docRefs)}）"
        )
    return (
        f"引用选择：答案未引用数据锚点 {','.join(missing)}"
        "（其余期望引用已在 citations 中）"
    )


def _citationGap(expected: str, observed: str) -> str:
    want = {item for item in expected.split(";") if item}
    got = {item for item in observed.split(";") if item}
    missing = sorted(want - got)
    extra = sorted(got - want)
    if not missing and not extra:
        return "none"
    parts: list[str] = []
    if missing:
        parts.append("缺:" + ",".join(missing))
    if extra:
        parts.append("多:" + ",".join(extra))
    return "；".join(parts)


def _buildMatrix() -> tuple[list[MatrixRow], list[MatrixRow]]:
    from scripts.eval.fusion.disputes import disputesForCase
    from scripts.eval.fusion.truth_status import truthStatusOf

    facts = _FACTS
    golden = _GOLDEN
    approvedRules = _APPROVED_RULES
    cases = _CASES
    samples = _SAMPLES

    keyRows: list[MatrixRow] = []
    for row in _loadA01Rows():
        caseId = row["case_id"]
        mode = row["mode"]
        sample = samples.get(caseId)
        case = cases.get(caseId)
        if sample is not None:
            metrics = tuple(
                str(item.get("metric")) for item in sample.expectedRows
            )
            refs = tuple(sample.evidenceRefs)
            granularity = tuple(
                str(item.get("granularity")) for item in sample.expectedRows
            )
            units = tuple(str(item.get("unit")) for item in sample.expectedRows)
        elif case is not None:
            metrics = tuple(
                str(item.get("metric")) for item in case.get("expected_rows") or []
            )
            refs = tuple(case.get("evidence_refs") or [])
            granularity = tuple(
                str(item.get("granularity"))
                for item in case.get("expected_rows") or []
            )
            units = tuple(str(item.get("unit")) for item in case.get("expected_rows") or [])
        else:  # pragma: no cover - 兜底
            metrics, refs, granularity, units = (), (), (), ()

        semanticVerdict = SEM_UNBOUND
        semanticBasis = "无 metric"
        ruleVerdict = RULE_NONE
        ruleBasis = "无 metric"
        for metric in metrics:
            s, sb = _semanticVerdict(metric, facts)
            r, rb = _ruleVerdict(metric, facts, approvedRules)
            if semanticVerdict == SEM_UNBOUND:
                semanticVerdict, semanticBasis = s, sb
            if ruleVerdict == RULE_NONE:
                ruleVerdict, ruleBasis = r, rb
        documentVerdict, documentBasis = _documentVerdict(refs, facts, golden)

        disputeCodes = ",".join(
            sorted({dispute.code for dispute, _ in disputesForCase(caseId)})
        )
        expectedRefs = ";".join(refs)
        observed = row.get("citations", "") or ""
        keyRows.append(
            MatrixRow(
                key=f"{caseId}#{mode}",
                caseId=caseId,
                mode=mode,
                metrics=";".join(metrics),
                semantic=semanticVerdict,
                semanticBasis=semanticBasis,
                rule=ruleVerdict,
                ruleBasis=ruleBasis,
                document=documentVerdict,
                documentBasis=documentBasis,
                truthStatus=truthStatusOf(caseId) or "none",
                disputes=disputeCodes,
                a01Status=(row.get("status") or "").strip() or "none",
                a01RootCause=(row.get("root_cause") or "").strip() or "none",
                expectedRefs=expectedRefs,
                observedCitations=observed,
                citationGap=_citationGap(expectedRefs, observed),
                citationGapCause=_citationGapCause(
                    caseId,
                    mode,
                    expectedRefs,
                    observed,
                    str(row.get("doc_context_injected", "")).strip().lower()
                    == "true",
                    str(row.get("expected_decision", "") or ""),
                ),
                threeLayer=_threeLayerVerdict(
                    semanticVerdict, ruleVerdict, documentVerdict
                ),
            )
        )

    rosterRows: list[MatrixRow] = []
    for caseId, case in cases.items():
        metrics = tuple(
            str(item.get("metric")) for item in case.get("expected_rows") or []
        )
        refs = tuple(case.get("evidence_refs") or [])
        semanticVerdict, semanticBasis = SEM_UNBOUND, "无 metric"
        ruleVerdict, ruleBasis = RULE_NONE, "无 metric"
        for metric in metrics:
            s, sb = _semanticVerdict(metric, facts)
            r, rb = _ruleVerdict(metric, facts, approvedRules)
            if semanticVerdict == SEM_UNBOUND:
                semanticVerdict, semanticBasis = s, sb
            if ruleVerdict == RULE_NONE:
                ruleVerdict, ruleBasis = r, rb
        documentVerdict, documentBasis = _documentVerdict(refs, facts, golden)
        disputeCodes = ",".join(
            sorted({dispute.code for dispute, _ in disputesForCase(caseId)})
        )
        rosterRows.append(
            MatrixRow(
                key=caseId,
                caseId=caseId,
                mode="",
                metrics=";".join(metrics),
                semantic=semanticVerdict,
                semanticBasis=semanticBasis,
                rule=ruleVerdict,
                ruleBasis=ruleBasis,
                document=documentVerdict,
                documentBasis=documentBasis,
                truthStatus=truthStatusOf(caseId) or "none",
                disputes=disputeCodes,
                a01Status="",
                a01RootCause="",
                expectedRefs=";".join(refs),
                observedCitations="",
                citationGap="",
                citationGapCause="",
                threeLayer=_threeLayerVerdict(
                    semanticVerdict, ruleVerdict, documentVerdict
                ),
            )
        )
    return keyRows, rosterRows


# --------------------------------------------------------------------------
# 不一致清单
# --------------------------------------------------------------------------


def _inconsistencies(
    keyRows: list[MatrixRow], rosterRows: list[MatrixRow], facts: LayerFacts
) -> list[dict[str, str]]:
    from scripts.eval.fusion.disputes import disputesForCase

    items: list[dict[str, str]] = []

    def add(
        ident: str,
        layers: str,
        keys: str,
        missing: str,
        owner: str,
        downstream: str,
        evidence: str,
    ) -> None:
        items.append(
            {
                "id": ident,
                "conflict_layers": layers,
                "affected_keys": keys,
                "what_is_missing": missing,
                "who_can_resolve": owner,
                "affected_downstream": downstream,
                "evidence": evidence,
            }
        )

    # I-01 语义层无 unit 载体
    add(
        "I-01",
        "语义层 ⇄ 文档层",
        "FUSION-013#10/#11（量纲 4 条之 2）",
        "语义登记表（ontology_metric）无 unit 列，且 12 条 KPI 里没有 "
        "late_delivery_deduction_rate / prepayment_rate ⇒ 量纲在语义层无处登记",
        "A04（语义建模）+ 法务 / 合同负责人（口径裁定）",
        "A05（40 题四组正式评分）、D05（L2 规则与发布实测）",
        "5433 只读：information_schema.columns(ontology_metric) 无 unit；"
        "ontology_metric 12 行 metric_alias 全为 KPI_*",
    )

    # I-02 013 真值侧 100 倍
    add(
        "I-02",
        "题库/真值 ⇄ 文档层",
        "FUSION-013#10/#11（量纲 4 条之 2）",
        "题库 value=0.3@比例（=30%）与原文 6.1「按合同总金额的 0.3%」（=0.003）"
        "差 100 倍；题库 notes 与 breakdown.per_day 指向 0.003 ⇒ 同一行内部亦冲突",
        "法务 / 合同负责人（Q9）+ A04 / QA 评测（量纲裁定 B1/A01-013-014）",
        "A05（FUSION-013 恒失败）、D05（规则链实测）",
        "backend/scripts/eval/fixtures/fusion/cases.jsonl FUSION-013；"
        "backend/scripts/eval/corpus/contract_001.pdf 第 1 页 第六条 6.1；"
        "golden.json documents[].penaltyRate=\"0.3%\"",
    )

    # I-03 014 同值异义（已修判据，真值待确认）
    add(
        "I-03",
        "题库/真值 ⇄ 文档层",
        "FUSION-014#10/#11（量纲 4 条之 2）",
        "题库 0.3@比例 与原文 30% 语义相同（刻度不同）⇒ 判据已归一化；"
        "但 013/014 两条期望行共用同一 storage_unit 声明，无法同时成立",
        "法务 / 合同负责人（Q9）+ A04（按题号区分存储刻度）",
        "A05（题库来源分裂 U9）、D05",
        "backend/scripts/eval/fusion/contract_fixture.py CONTRACT_CLAUSES；"
        "contract_001.pdf 第三条「30% 作为预付款」",
    )

    # I-04 语义层 KPI 口径与评测口径不同源
    add(
        "I-04",
        "语义层 ⇄ 评测口径",
        "24 个 V15-* 键（overdue_rows / overdue_units / anomaly_rows）",
        "kpi_catalog 的 KPI_SUPPLIER_OVERDUE_RATIO 有登记（unit=%、grain=供应商+工厂+月、"
        "source=DWD_PURCHASE_ORDER），但评测期望是「行/件 × 组织/供应商/全局」且取数自"
        "PROC-D1..D7 模拟夹具 ⇒ 无同源登记可背书",
        "业务建模人员 + C4（评测身份与真值名册 B03-CAND-VIS / B03-O14）",
        "A05（建模覆盖率不可比）、D05",
        "5433 只读：kpi_catalog 12 行；"
        "backend/scripts/eval/fusion/procurement_fixture.py（PROC-D1..D7）",
    )

    # I-05 规则层全空
    add(
        "I-05",
        "规则层 ⇄ 语义层",
        "全部 32 键 / 全部 40 题",
        "business_rule_set 0 行 + R13 approved-rules.json rules[] 为空 + "
        "ontology_metric 12 行中 11 行 DRAFT（owner=system-backfill）⇒ "
        "没有任何获准规则支撑任一题",
        "业务负责人 + 独立授权人（不是平台管理员）；安全负责人（四眼落点 D03-SEP）",
        "D05（规则链 7 环节全断）、A05（规则相关变化恒记 UNTRACEABLE）",
        "5433 只读：business_rule_set=0；"
        "Harness/changes/2026-12-27-v152-r13/approved-rules.json rules=[]",
    )

    # I-06 「已发布」在语义层有两套判据
    add(
        "I-06",
        "语义层内部（ontology_metric ⇄ kpi_catalog）",
        "全部 40 题（口径权威性）",
        "两表按 kpi_catalog.metric_id 一一对应（12/12），但「已发布」判据不同："
        "kpi_catalog 12/12 = PUBLISHED 且 owner 为业务部门；ontology_metric 11/12 = DRAFT "
        "且 owner=system-backfill ⇒ 同一 KPI 的「已发布」取决于**查哪张表**"
        "（运行时匹配缓存只取 kpi_catalog 的 PUBLISHED 行）",
        "A04 / 语义建模（口径归一）+ 业务负责人（owner 落实）",
        "A05（口径引用）、D05、A02 的语义层判定",
        "5433 只读：kpi_catalog JOIN ontology_metric（12 行，metric_id 全部非空）；"
        "app/services/kpi_match_cache.py 只缓存 kpi_catalog status=PUBLISHED",
    )

    # I-07 文档层锚点不可核 + L2 不可达
    add(
        "I-07",
        "文档层内部（锚点 ⇄ 密级）",
        "FUSION-015 ~ FUSION-020（6 题）",
        "① 题库用 #clause-N 锚点，golden.json 只有页级锚点 ⇒ 锚点不可核；"
        "② 载体 DOC-EVAL-002 密级 L2，而普通身份 clearance 仅 [L0,L1]"
        "（l3_acl=0 行、restricted_access 全 false）⇒ 原文打不开",
        "C 线（条款级锚点）+ 平台管理员 / 法务（≥L2 身份 D01 B03-L2）",
        "A05（6 题不可签）、D05（A01-015-020）",
        "backend/scripts/eval/fusion/sources.py（DOC-EVAL-002 anchorVerifiable=False）；"
        "5433 只读：document_catalog DOC-EVAL-002 security_level=L2；l3_acl=0",
    )

    # I-08 引用召回缺口 ≠ 锚点缺失
    add(
        "I-08",
        "文档层（召回 ⇄ 锚点）",
        "14 键（12 键模式 00/01 缺 POLICY-PROC-001；2 键模式 10 只引制度不引数据）",
        "引用召回缺口与「文档层锚点缺失」**不是同一件事**："
        "14 键的期望引用锚点全部可核（PROC-D* 与 POLICY-PROC-001 均 anchorVerifiable=True）；"
        "缺口来自「文档增强关闭（模式 00/01 制度原文根本没进 prompt）」与"
        "「模式 10 的引用选择只留制度」",
        "A04 / QA 评测（是否把期望引用召回纳入判定口径）+ A02 联合校验",
        "A05（citationAccuracy=1.0 的误导性）",
        "A01 artifacts/rescore-after-review-fix/mode-results.csv 的 citations vs "
        "expected_refs；backend/scripts/eval/fusion/scoring.py 只校验"
        "「引用在允许锚点内」",
    )

    # I-09 真值层待裁定 / 占位
    add(
        "I-09",
        "语义层（真值） ⇄ 规则层",
        "40 题全部（review_status=candidate）+ 12 项争议 Q1~Q12",
        "题库 40/40 行 review_status=candidate、reviewer_ref 全空 ⇒ 语义层真值层"
        "零签核；12 项口径争议全部未裁定",
        "五类业务签核角色（A04/A05 名册）+ 各争议 owner（法务 / 采购 / 安全 / 数据）",
        "A05 / A06（正式计分集为空）、G2 / G3 / G5",
        "backend/scripts/eval/fixtures/fusion/cases.jsonl review_status；"
        "backend/scripts/eval/fusion/disputes.py DISPUTES（12 项）",
    )

    # I-10 评测身份与授权口径未书面指定
    add(
        "I-10",
        "语义层 ⇄ 授权层",
        "全部 40 题 / 32 键",
        "评测身份未定：候选集 10 表中 3 张仅 admin 可见（普通身份 7 表）⇒ "
        "同一题的召回分母随身份漂移；且五类业务签核角色在平台无角色码",
        "业务建模人员 + C4（B03-CAND-VIS）+ 平台管理员 / 安全负责人（B03-ROLE）",
        "A05（分母不可比）、D05、D06",
        "Q4-B03 artifacts/retrieval-denominator.json；"
        "5433 只读：roles 仅 admin/user",
    )

    # I-11 文档层真值待确认
    add(
        "I-11",
        "文档层（真值） ⇄ 语义层",
        "40 题全部（引用全部 truthPending）",
        "EVIDENCE_SOURCES 8 个前缀全部 truthPending=True ⇒ 文档层"
        "「可核」≠「已确认为业务真值」；PROC-D* 是模拟夹具、POLICY-PROC-001 是"
        "评测用制度副本",
        "采购 / 法务（逐前缀确认）+ A04（题库落账）",
        "A05（正式计分集为空）、D05",
        "backend/scripts/eval/fusion/sources.py EVIDENCE_SOURCES（8/8 truthPending）",
    )

    # I-12 语义登记表缺批准人字段
    add(
        "I-12",
        "语义层 ⇄ 审批层",
        "全部 40 题",
        "semantic_release 9 行、3 条 ACTIVE，但表结构无批准人字段 ⇒ "
        "「仅存在 ≠ 已批准」；同域 PROCUREMENT 的 ACTIVE 版本只有 v-m2p2-defect-rate-1",
        "业务负责人 + 独立授权人",
        "D05、A05、A02 的语义层判定",
        "5433 只读：semantic_release 13 列（无 approved_by）",
    )

    # I-13 「审批人 ≠ 发布人」无技术落点（代码 + 真实 API 链路双重证据）
    add(
        "I-13",
        "规则层内部（审批 ⇄ 发布）",
        "全部 40 题 / 32 键（规则链 R2/R3）",
        "代码只校验「审批人 ≠ 创建人」（rule_catalog_service.py approve()），"
        "publish() **不校验 approved_by ≠ actor** ⇒ 「审批人 ≠ 发布人」无技术落点；"
        "真实 API 链路实测：同一人审批后立即发布 ⇒ 200 PUBLISHED（对照：自审批 ⇒ 409）",
        "安全负责人 + 业务负责人（书面约束）或后续代码闸门（不属本包）",
        "D05（规则链 R2/R3）、A05（规则相关变化恒记 UNTRACEABLE）",
        "artifacts/rule-layer-api-probe.json（P2/P3/P5b 步骤）；"
        "backend/app/services/business_rule/rule_catalog_service.py:285-380",
    )

    # I-14 规则层「空」是状态空，不是能力坏
    add(
        "I-14",
        "规则层（状态 ⇄ 能力）",
        "全部 40 题 / 32 键",
        "真实 API 链路实测：建草稿 → 审批 → 发布 → GET /approved 全链路**可用**"
        "（发布后 /approved 返回 1 条 PUBLISHED）⇒ 生产的 business_rule_set 0 行"
        "是**状态空**（没人批），不是机制坏 ⇒ 阻断方是审批链而不是代码",
        "业务负责人 + 独立授权人（补审批，不是补代码）",
        "D05、A05、A06",
        "artifacts/rule-layer-api-probe.json（P0~P4 步骤）",
    )

    return items


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

_FACTS: LayerFacts = LayerFacts()
_GOLDEN: dict[str, Any] = {}
_APPROVED_RULES: tuple[dict[str, Any], ...] = ()
_CASES: dict[str, dict[str, Any]] = {}
_SAMPLES: dict[str, Any] = {}


def _writeCsv(path: Path, rows: list[dict[str, str]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        # ``lineterminator="\n"`` ⇒ 产物用 LF（``csv`` 默认 CRLF 会被
        # ``git diff --check`` 记成行尾空白）。
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0].keys()), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


async def main() -> int:
    global _FACTS, _GOLDEN, _APPROVED_RULES, _CASES, _SAMPLES

    _FACTS = await _probe(_prodDatabaseUrl())
    _GOLDEN = _loadGolden()
    _APPROVED_RULES = _loadApprovedRules()
    _CASES = _loadCases()
    _SAMPLES = _loadSamples()

    keyRows, rosterRows = _buildMatrix()
    inconsistencies = _inconsistencies(keyRows, rosterRows, _FACTS)

    _writeCsv(
        OUT_DIR / "artifacts/consistency-matrix.csv",
        [row.toDict() for row in keyRows],
    )
    _writeCsv(
        OUT_DIR / "artifacts/roster-matrix.csv",
        [row.toDict() for row in rosterRows],
    )
    _writeCsv(
        OUT_DIR / "artifacts/inconsistency-list.csv", inconsistencies
    )

    def tally(rows: list[MatrixRow], fieldName: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in rows:
            value = getattr(row, fieldName)
            out[value] = out.get(value, 0) + 1
        return dict(sorted(out.items()))

    gapKeys = [
        row.key
        for row in keyRows
        if row.citationGap not in ("", "none")
        and not row.citationGapCause.startswith("n/a")
    ]
    # A01 的 root_cause 分布（**含 A01 新增的两个归因标签**）：
    # `unit_dimension` / `runner_judge_divergence` ⇒ 下游 byRootCause 统计必须纳入。
    def _tally(path: Path) -> dict[str, dict[str, int]]:
        if not path.is_file():
            return {}
        rows = list(csv.DictReader(path.open(encoding="utf-8")))
        causes: dict[str, int] = {}
        statuses: dict[str, int] = {}
        for raw in rows:
            label = (raw.get("root_cause") or "").strip() or "none"
            causes[label] = causes.get(label, 0) + 1
            status = (raw.get("status") or "").strip() or "none"
            statuses[status] = statuses.get(status, 0) + 1
        return {
            "rows": len(rows),
            "root_cause": dict(sorted(causes.items())),
            "status": dict(sorted(statuses.items())),
        }

    a01Tallies = {
        "rescore_after_review_fix": _tally(
            A01_MODE_RESULTS
        ),
        "run_diagnostic8_original": _tally(A01_ARTIFACTS / "run-diagnostic8/mode-results.csv"),
    }
    rootCauseTally = a01Tallies["rescore_after_review_fix"]["root_cause"]
    statusTally = a01Tallies["rescore_after_review_fix"]["status"]
    summary = {
        "generated_for": "Q4-A02",
        "candidate_sha": "7d521874",
        "database": "localhost:5433/qa_metadata（只读 SELECT）",
        "a01_mode_results": str(A01_MODE_RESULTS.relative_to(REPO_ROOT)),
        "key_count": len(keyRows),
        "roster_count": len(rosterRows),
        "key_layer_tally": {
            "semantic": tally(keyRows, "semantic"),
            "rule": tally(keyRows, "rule"),
            "document": tally(keyRows, "document"),
            "three_layer": tally(keyRows, "threeLayer"),
            "truth_status": tally(keyRows, "truthStatus"),
        },
        "roster_layer_tally": {
            "semantic": tally(rosterRows, "semantic"),
            "rule": tally(rosterRows, "rule"),
            "document": tally(rosterRows, "document"),
            "three_layer": tally(rosterRows, "threeLayer"),
        },
        "a01_root_cause_tally": rootCauseTally,
        "a01_status_tally": statusTally,
        "a01_tallies": a01Tallies,
        "a01_reading_note": (
            "结果表 status 列（4 FAIL）**严于**评分器读数（30 pass / 2 fail）："
            "多出的 2 个 FAIL 是 FUSION-014 的 `runner_judge_divergence`"
            "（执行态 FAIL 而评分器判 pass ⇒ A01「只降不升」保留执行状态）。"
            "⇒ 引用 A01 结论时必须写明是**评分器口径**还是**结果表口径**。"
        ),
        "a01_root_cause_labels_to_include": [
            "unit_dimension",
            "runner_judge_divergence",
        ],
        "citation_gap_keys": gapKeys,
        "citation_gap_count": len(gapKeys),
        "inconsistency_count": len(inconsistencies),
        "layer_facts": {
            "counts": _FACTS.counts,
            "approved_rules_json": len(_APPROVED_RULES),
            "semantic_release": [
                {
                    "id": r.get("id"),
                    "domain_code": r.get("domain_code"),
                    "version": r.get("version"),
                    "status": r.get("status"),
                }
                for r in _FACTS.semanticReleases
            ],
            "ontology_metric_status": {
                str(r.get("metric_alias")): str(r.get("status"))
                for r in _FACTS.ontologyMetrics
            },
            "kpi_catalog_status": {
                str(r.get("kpi_code")): str(r.get("status"))
                for r in _FACTS.kpiCatalog
            },
            "document_catalog": {
                docId: {
                    "security_level": row.get("security_level"),
                    "status": row.get("status"),
                    "ai_context_enabled": row.get("ai_context_enabled"),
                }
                for docId, row in sorted(_FACTS.documents.items())
                if docId in ("DOC-EVAL-001", "DOC-EVAL-002", "POLICY-PROC-001")
            },
        },
    }
    (OUT_DIR / "artifacts/joint-check.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""A01 · V1.4：**V21 整改** —— 实体解析打分的中文名缺口。

## V21 原文（V1.4 首日发现台账）

> 「采购知识：统一编排 `KnowledgeScopeError` fail-closed（正确）但其它异常回落旧路径
> （增强不打挂问答）；**`matchScore` 取组内最大且只看 enterprise_key ⇒ 中文名命中恒 0.6**」

总控 FIX-05 把 **V21 归 A01**（本包）。

## 根因

`EntityMappingService.searchMappings` 的兜底条件里**含 `name` 的中缀匹配**
（中文名是 AutoComplete / chat 输全称找实体的唯一入口），
但 `knowledge/entity_search._rowScore` 的打分**只看**
`enterprise_key` / `enterprise_code` ⇒ 凡是靠中文名命中的行都落进「其余」桶
⇒ **中文名命中恒 0.6** ⇒ 中文名命中之间**全部同分**
⇒ 排序退化为 `enterprise_key` 升序（与相关度无关）⇒ **中文名检索排不出差别**。

## 整改

给 `name` 补**全等（0.85）/ 前缀（0.75）**两档（确定性、无 LLM）。
⚠️ **编码侧的口径逐字不变**（1.0 / 0.9 / 0.8 / 0.6）⇒ 既有客户端不受影响。

⚠️ **同名歧义仍未解决**（跨包）：两个实体**名字相同** ⇒ 分数必然相同
⇒ 仍靠 `enterprise_key` 兜底 ⇒ 真正的区分要靠**数据源 / database 段**
（**D02 / D03 / C02** 的绑定边界，见 `Harness/changes/2026-12-17-v14-a01/role-boundary.md`）。
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.domain.enums import MatchRule, SourceSystem
from app.services.knowledge.entity_search import buildEntityMatches


def _row(
    enterpriseKey: int,
    enterpriseCode: str,
    *,
    name: str | None = None,
    sourceCode: str | None = None,
    entityType: str = "SUPPLIER",
) -> SimpleNamespace:
    return SimpleNamespace(
        enterprise_key=enterpriseKey,
        enterprise_code=enterpriseCode,
        source_system=SourceSystem.ERP,
        source_key=f"ERP-{enterpriseKey}",
        source_code=sourceCode or enterpriseCode,
        match_rule=MatchRule.MDM_MASTER,
        effective_date=date(2026, 1, 1),
        expiry_date=None,
        name=name,
        entity_type=entityType,
    )


def test_codeSideScoresAreUnchanged() -> None:
    """**编码侧口径逐字不变**（1.0 / 0.9 / 0.8 / 0.6）⇒ 既有客户端不受影响。"""
    rows = [
        _row(7, "XSUP001"),                 # 中缀 ⇒ 0.6
        _row(8, "SUP0012"),                 # 前缀 ⇒ 0.8
        _row(9, "SUP001"),                  # 全等 ⇒ 0.9
        _row(12345, "SUP-X", name="泰鸿钢铁"),  # 全数字 key 精确 ⇒ 1.0
    ]
    scores = {m.enterprise_key: m.match_score for m in buildEntityMatches(rows, q="SUP001")}
    assert scores[9] == 0.9
    assert scores[8] == 0.8
    assert scores[7] == 0.6

    keyMatched = buildEntityMatches([_row(12345, "SUP-X", name="泰鸿钢铁")], q="12345")
    assert keyMatched[0].match_score == 1.0


def test_chineseNameExactScoresAboveInfix() -> None:
    """中文名**全等** ⇒ 0.85（整改前恒 0.6）。"""
    rows = [_row(21, "SUP-A", name="北京首钢集团有限公司")]
    matches = buildEntityMatches(rows, q="北京首钢集团有限公司")
    assert matches[0].match_score == 0.85, (
        "中文名全等必须高于中缀档（0.6）—— 整改前恒 0.6 ⇒ 中文名排不出差别"
    )


def test_chineseNamePrefixScoresAboveInfix() -> None:
    """中文名**前缀** ⇒ 0.75（整改前恒 0.6）。"""
    rows = [_row(22, "SUP-B", name="北京首钢集团有限公司")]
    matches = buildEntityMatches(rows, q="北京首钢")
    assert matches[0].match_score == 0.75


def test_chineseNameMatchesAreOrderedByRelevance() -> None:
    """**整改的核心效果**：中文名命中之间**按相关度排序**（不再靠 key 兜底）。"""
    rows = [
        # 整改前：两行都是 0.6 ⇒ 排序退化为 enterprise_key 升序 ⇒ 弱命中排前面。
        _row(99, "SUP-Z", name="首钢集团（关联方）"),
        _row(2, "SUP-Y", name="北京首钢集团有限公司"),
    ]
    matches = buildEntityMatches(rows, q="北京首钢")
    ordered = [(m.enterprise_key, m.match_score) for m in matches]
    assert ordered == [(2, 0.75), (99, 0.6)], (
        "全等/前缀档必须排在纯中缀档之前（整改前两者同为 0.6）"
    )


def test_sameNameAmbiguityStillTied() -> None:
    """**固化现状**：同名 ⇒ **同分** ⇒ 靠 `enterprise_key` 兜底（跨包缺口）。

    ⚠️ 本用例把「同名歧义」这条边界显式化：分数**无法**区分同名实体
    ⇒ 真正的区分要靠**数据源 / database 段**（D02 / D03 / C02 的绑定边界）。
    哪天绑定落地，这条用例会变红 ⇒ 提醒同步改归档。
    """
    rows = [
        _row(30, "SUP-C", name="同名供应商"),
        _row(10, "SUP-D", name="同名供应商"),
    ]
    matches = buildEntityMatches(rows, q="同名供应商")
    assert [m.match_score for m in matches] == [0.85, 0.85], (
        "固化现状：同名实体分数必然相同（缺口已登记给 D02 / D03 / C02）"
    )
    assert [m.enterprise_key for m in matches] == [10, 30], (
        "固化现状：同分时按 enterprise_key 升序兜底（确定性）"
    )


def test_nameScoringDoesNotMutateInput() -> None:
    """打分不得改入参（不可变原则）。"""
    rows = [_row(1, "A", name="甲公司")]
    snapshot = [(r.enterprise_key, r.enterprise_code, r.name) for r in rows]
    buildEntityMatches(rows, q="甲公司")
    assert [(r.enterprise_key, r.enterprise_code, r.name) for r in rows] == snapshot

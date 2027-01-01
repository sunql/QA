"""类召回 / 过滤 / 排序（ChatService 的 RecallMixin）。

从本体全量类中筛出与当前问题相关的子集：向量检索 topK → ODS 过滤 → ADS 加权 →
层优先排序 → JOIN 扩边 → 上限截断；检索不可用时走 `_fallbackRecall` 降级。
只读 `self._ontology` / `self._embedding` 两个注入依赖，其余均为本模块纯函数。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import IntentType
from app.domain.schemas import ChatRequest, ClassRecallInfo
from app.services.chat_helpers import _clipText
from app.services.intent_service import IntentResult
from app.services.recall_datasource_filter import (
    applyDatasourceRecallFilter,
    applyTableAclRecallFilter,
    isRecallDatasourceScoped,
)
from app.services.recall_keyword_anchor import (
    AnchoredMatch,
    selectAnchoredMatches,
)
from app.services.semantic_recall_gate import RecallOntology, loadRecallOntology

if TYPE_CHECKING:
    from app.domain.models import SessionQueryState

logger = logging.getLogger(__name__)

_FEW_SHOT_TOP_K_DEFAULT = 3  # 1-2：历史相似 SQL few-shot 的检索条数；运行期从 system_config.FEW_SHOT_TOP_K 读
_FEW_SHOT_SIMILARITY_MIN_DEFAULT = 0.6  # 1-2：相似度低于该值的命中视为噪音；运行期从 system_config.FEW_SHOT_SIMILARITY_MIN 读
_FEW_SHOT_EXAMPLE_LIMIT_DEFAULT = 400  # 1-2：单条示例的 question/sql 字符上限；运行期从 system_config.FEW_SHOT_EXAMPLE_LIMIT 读
_CLASS_FILTER_TOP_K_DEFAULT = 15  # 1-1：类裁剪的向量检索 topK；运行期从 system_config.CLASS_FILTER_TOP_K 读，缺席用此值
_CLASS_FILTER_HIT_MATCH_MIN_DEFAULT = 0.5  # 1-1：命中中可解析为真实类的比例低于该值时告警；运行期从 system_config.CLASS_FILTER_HIT_MATCH_MIN 读
_CLASS_FILTER_MAX_CLASSES_DEFAULT = 30  # 召回扩边后的 schema 类总量上限；运行期从 system_config.CLASS_FILTER_MAX_CLASSES 读，缺席用此值
_ANCHOR_MAX_CLASSES_DEFAULT = 5  # 关键词锚定强纳入类的上限；运行期从 system_config.ANCHOR_MAX_CLASSES 读，缺席用此值
_ADS_RECALL_WEIGHT_DEFAULT = 1.5  # feat-ontology-recall-pruning step D：ADS 层类 score 加权系数
# Gap A：本体类 id 作用域（Milvus expr）的规模上限。作用域 id 集 = 本数据源的
# 候选类 id（生产实证 94 个 ⇒ expr 约 0.4KB）。上限远超生产量级，只防「某数据源
# 拥有绝大多数类」时 expr 长到 Milvus 解析失败 ⇒ 异常被吞成 search_error ⇒
# 静默退回本批要修的行为。超限 ⇒ 显式降级为「不限」+ 告警（宽窗更稳）。
_CLASS_SCOPE_MAX_IDS = 2000
# 运行期从 system_config.ADS_RECALL_WEIGHT 读；缺席/格式错返此值。提高此值让
# ADS 黄金路径在向量召回 top15 中更靠前；降低/设为 1.0 关闭加权。


# 只有这四个意图进 NL2SQL 流水线、消费召回产物；其余意图（CHITCHAT/CLARIFY/
# DEFINE/MAP/METRIC/AGENT_RUN/SUPPLIER_360/SUPPLIER_RISK/GRAPH_REASONING）走拦截或
# 领域命令路径，classifyAndRecall 对它们跳过召回（省一次向量检索，与现状行为对齐：
# 现状这些意图的处理器从不调用 _buildPipelineContext/_selectRelevantClasses）。
_RECALL_INTENTS: frozenset[IntentType] = frozenset(
    {
        IntentType.QUERY,
        IntentType.NEW_QUERY,
        IntentType.REFINE,
        IntentType.FOLLOW_UP,
    }
)


@dataclass(frozen=True)
class ClassifyAndRecallResult:
    """classifyAndRecall 单入口产物（v3.1 A7 通道 1 收口）。

    intentResult：分类结果（含 semanticState 契约字段）。
    classes / recallInfo：_selectRelevantClasses 的原样产物；needRecall=False
    或意图不属于 _RECALL_INTENTS 时跳过召回（classes=空列表、recallInfo=None）。
    state：加载到的会话查询状态（无状态/未加载为 None）——调用方下游流水线
    需要它，随结果一并返回避免二次 DB 读取。
    """

    intentResult: IntentResult
    classes: list[Any]
    recallInfo: ClassRecallInfo | None
    state: SessionQueryState | None


def _isOdsBusinessTable(cls: Any) -> bool:
    """是否 ODS 层业务表（feat-ontology-recall-pruning step C 用的层判定）。

    命名约定 100% 一致：ODS_* 前缀的表都是贴源原始表。DIM_* / DWD_* /
    DWS_* / ADS_* 都保留。维度表即使以 ODS_DIM 开头也保留（历史命名
    兜底）。ERPin/mdmtoerp/ETL_WATERMARK 等系统表以 isOds 返 False。

    返回 True 表示「应跳过扩边邻居」，False 表示「保留」。
    """
    src = getattr(cls, "source_table", None) or ""
    if not src.startswith("ODS_"):
        return False
    # 兜底：历史命名 ODS_DIM_* 也保留（视为维度表，非业务表）
    if src.startswith("ODS_DIM"):
        return False
    return True


def _anchoredMatches(
    question: str, allClasses: list[Any], *, maxAnchored: int
) -> list[AnchoredMatch]:
    """关键词锚定候选 + 命中明细（ODS 闸门后），返回新列表，不改动入参。

    ODS 闸门与向量命中路径同口径：锚定是「向量之外的另一条入候选路径」，
    若不拦 ODS 业务表就绕过了 2026-09-19 ODS_BPARTNER 事故闸门——把没有
    SUPPLIER_CODE 等业务列的贴源备份表捞回 schema 让 LLM 幻觉属性名。
    显式点名 ODS 表时（explicit_ods_recall）保留，与向量路径一致。

    2026-11-19 Gap B：降级路径（向量命中解析不出类）也复用本函数做救援
    —— 锚定是「向量措辞敏感」的底，不能只在向量路径成功时才生效。
    """
    explicit_ods_recall = _isExplicitOdsRequest(question)
    anchorCandidates = [
        cls for cls in allClasses
        if not _isOdsBusinessTable(cls) or explicit_ods_recall
    ]
    return selectAnchoredMatches(
        question, anchorCandidates, maxAnchored=maxAnchored
    )


def _anchoredClasses(
    question: str, allClasses: list[Any], *, maxAnchored: int
) -> list[Any]:
    """关键词锚定候选（问句片段字面包含匹配），返回新列表，不改动入参。"""
    return [
        match.cls
        for match in _anchoredMatches(question, allClasses, maxAnchored=maxAnchored)
    ]


# 锚定证据强度闸门：唯一命中 + 非精确等值 + 命中片段 < 3 字 ⇒ 证据不足。
# 「公司」「数量」这类 2 字常用词极易误命中；一旦这类弱命中独占整个窗口
# （救援路径不再有向量命中兜底），窗口可能只剩一张无关表 ⇒ 必然答不出，
# 比宽窗更糟。用户口径「宁可宽不可答不出」⇒ 证据不足时保留宽窗。
_ANCHOR_STRONG_MIN_CHARS = 3


def _isWeakAnchorEvidence(matches: list[AnchoredMatch]) -> bool:
    """锚定证据是否不足（弱）⇒ 不许用锚定收窄窗口。

    判定：唯一命中 且 非精确等值 且 命中片段 < ``_ANCHOR_STRONG_MIN_CHARS``。
    多个命中（哪怕其中一个弱）⇒ 证据不弱（窗口里至少有多张表，且每张都是
    字面命中）；精确等值命中 ⇒ 证据强（别名就是问句里的那个词）。
    """
    if len(matches) != 1:
        return False
    match = matches[0]
    return (not match.isExact) and match.fragmentLength < _ANCHOR_STRONG_MIN_CHARS


# feat-layer-priority: 按 source_table 前缀识别层 + 显式 ODS 请求判定 + 维度词触发。
# 层排序规则：ADS > DWS > DWD > DIM > ODS_DICT > ODS_BUSINESS > UNKNOWN。
_LAYER_RANK = {
    "ADS": 0,
    "DWS": 1,
    "DWD": 2,
    "DIM": 3,
    "ODS_DICT": 4,
    "ODS_BUSINESS": 5,
    "UNKNOWN": 6,
}


def _getClassLayer(cls: Any) -> str:
    """按 source_table 前缀识别层（feat-data-domain-layer 起与 data_layer_rule 同源）。

    规则 SSOT = data_layer_rule 表（layerRuleRegistry 同步快路径，未 warmUp
    fallback DEFAULT_LAYER_RULES——seed 与默认常量逐字对齐，行为不变）。
    返回值（按优先级升序）：
    - ADS: 应用视图层
    - DWS: 数据汇总层
    - DWD: 明细层
    - DIM: 维度层
    - ODS_DICT: ODS 字典表（如 ODS_DIM_*）
    - ODS_BUSINESS: ODS 业务原始表
    - UNKNOWN: 未识别
    """
    from app.services.data_layer_defaults import DEFAULT_LAYER_RULES, matchTableNameLayer
    from app.services.layer_rule_registry import layerRuleRegistry

    src = (getattr(cls, "source_table", "") or "").upper()
    rules = (
        layerRuleRegistry.rules()
        if layerRuleRegistry.isWarmedUp()
        else DEFAULT_LAYER_RULES
    )
    return matchTableNameLayer(src, rules) or "UNKNOWN"


_ODS_TABLE_PATTERN = re.compile(r"\bODS_[A-Z][A-Z0-9_]*\b")


def _isExplicitOdsRequest(question: str) -> bool:
    """显式 ODS 请求判定：问题文本含 ODS_<UPPER_NAME> 表名。

    适用于「ODS_BPARTNER 里有什么」类直接指定原始表名的问法。
    """
    return bool(_ODS_TABLE_PATTERN.search((question or "").upper()))


_DIMENSION_HINTS = (
    "维度",
    "属性",
    "分类",
    "描述",
    "名称",
    "编号",
    "供应商编号",
    "物料描述",
    "物料编码",
    "供应商名称",
    "物料名称",
    "物料分类",
    "供应商分类",
)


def _isDimensionHint(question: str) -> bool:
    """维度词触发：问题含维度/属性/分类/编号/描述等关键词。

    触发后 DIM 类全部纳入候选，即使 score 低。
    """
    return any(kw in (question or "") for kw in _DIMENSION_HINTS)


def _restrictToAllowedIds(
    classes: list, allowedClasses: list | None
) -> list:
    """把 `classes` 收窄到 `allowedClasses` 的 id 集合内（返回新 list）。

    用途：维度词触发的 DIM 全量拉取（`_fetchAllDimClasses` 直查治理表 /
    快照分支读原始快照）**不过数据源**，必须与**已按数据源过滤**的候选集取
    id 交集，否则跨源 DIM 类会绕过过滤进 schema ⇒ planner 可选中 ⇒ ORA-00942
    （2026-11-19 生产事故同形）。

    `allowedClasses=None` ⇒ 不加约束（调用方未接线时的兼容口径）。
    id 为 None 的类一律剔除（无法判定归属，不进窗口）。
    """
    if allowedClasses is None:
        return list(classes)
    allowedIds = {
        cls.id for cls in allowedClasses
        if getattr(cls, "id", None) is not None
    }
    return [
        cls for cls in classes
        if getattr(cls, "id", None) is not None and cls.id in allowedIds
    ]


class RecallMixin:
    """类召回 / 过滤 / 排序（由 ChatService 组合）。"""

    async def classifyAndRecall(
        self,
        session: AsyncSession | None,
        question: str,
        *,
        sessionId: str | None = None,
        hasPriorState: bool = False,
        needRecall: bool = True,
        userId: int | None = None,  # P0-3
        datasourceId: int | None = None,  # P0-3
    ) -> ClassifyAndRecallResult:
        """通道 1 单入口：规则意图分类 + （可选）语义召回（v3.1 A7 收口）。

        P0-3：加载状态时按 (userId, datasourceId, sessionId) 三元过滤，
        避免跨用户/跨数据源窜 state。userId/datasourceId 任一 None 时退化为
        按 sessionId 唯一过滤（兼容既有调用）。datasourceId 自 2026-11-19 起
        同时用于候选集跨源过滤，三态见 recall_datasource_filter 模块注释。

        两种调用模式：
        - 生产（sessionId 提供）：完整两阶段语义；hasPriorState 形参被忽略
          （是否有前置状态以 _loadQueryState 实际加载结果为准）。
        - 对拍/纯分类（sessionId=None）：不触 DB，hasPriorState 显式控制
          单发分类（路由冻结对拍用此模式两态各跑一遍）。

        needRecall=True 且意图属于 _RECALL_INTENTS 时执行召回（内部经
        self._ontology.listClasses 取全量类，再走 _selectRelevantClasses）；
        否则 classes=[] / recallInfo=None。recall 需要真实 session，
        session=None 且需要召回时显式抛 ValueError（边界校验）。
        """
        if sessionId is None:
            result = self._intent.classifyResult(question, hasPriorState=hasPriorState)
            state: SessionQueryState | None = None
        else:
            result = self._intent.classifyResult(question)
            state = None
            if result.intent != IntentType.CHITCHAT:
                state = await self._loadQueryState(
                    session, sessionId, userId=userId, datasourceId=datasourceId,
                )
                if state is not None:
                    result = self._intent.classifyResult(question, hasPriorState=True)

        if not needRecall or result.intent not in _RECALL_INTENTS:
            return ClassifyAndRecallResult(
                intentResult=result, classes=[], recallInfo=None, state=state
            )
        if session is None:
            raise ValueError("classifyAndRecall 召回路径需要真实 session")
        # P3d D30：会话钉住了语义发布（P2 D16 写进 session_query_state）⇒
        # **整条召回链**（全量类 / DIM 补拉 / join 扩边）都读那一版快照；
        # 没钉住/钉不住 ⇒ 视图为 None ⇒ 照旧直读治理表（与现状一致）。
        pinnedReleaseId = getattr(state, "semantic_release_id", None)
        view: RecallOntology | None = await loadRecallOntology(
            session, pinnedReleaseId=pinnedReleaseId
        )
        allClasses, dsDisclosure = await applyDatasourceRecallFilter(
            session,
            list(view.classes) if view is not None
            else await self._ontology.listClasses(session),
            datasourceId=datasourceId,
        )
        # 纵深第二层（P4）：按用户有效授权表集收敛候选类（不是安全边界，
        # 越权执行仍由执行层守卫兜底）；三态披露合并进 recallInfo。
        allClasses, aclDisclosure = await applyTableAclRecallFilter(
            session, allClasses, datasourceId=datasourceId, userId=userId,
        )
        classes, recallInfo = await self._selectRelevantClasses(
            session, question, allClasses, view=view,
            isDatasourceScoped=isRecallDatasourceScoped(dsDisclosure),
        )
        recallInfo = recallInfo.model_copy(
            update={**dsDisclosure, **aclDisclosure}
        )
        return ClassifyAndRecallResult(
            intentResult=result, classes=classes, recallInfo=recallInfo, state=state
        )

    async def _getClassFilterMaxClasses(self, session: AsyncSession) -> int:
        """读 system_config.CLASS_FILTER_MAX_CLASSES；缺席/格式错/非正返 _DEFAULT。

        与 ``_isL4AgentLoopEnabled`` 同口径：读失败不阻断主链路，返硬编码默认。
        admin 改值后立即对新问句生效（每次扩边都现读，无缓存）。

        非正值同样按非法处理：0/负数不是「截得更狠」而是闸门静默失效
        （``ranked[:0]`` 返空、``ranked[:-5]`` 返「除末位以外全部」，truncated
        判定同时失真）。上限是正常裁剪与 H5 降级路径共用的唯一闸门。
        """
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'CLASS_FILTER_MAX_CLASSES'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _CLASS_FILTER_MAX_CLASSES_DEFAULT
            value = int(raw)
            if value <= 0:
                logger.warning(
                    "CLASS_FILTER_MAX_CLASSES 非正值 %r，返默认值 %d",
                    raw, _CLASS_FILTER_MAX_CLASSES_DEFAULT,
                )
                return _CLASS_FILTER_MAX_CLASSES_DEFAULT
            return value
        except (TypeError, ValueError):
            logger.warning(
                "CLASS_FILTER_MAX_CLASSES 值非法 %r，返默认值 %d",
                raw, _CLASS_FILTER_MAX_CLASSES_DEFAULT,
            )
            return _CLASS_FILTER_MAX_CLASSES_DEFAULT
        except Exception:
            logger.warning(
                "读取 CLASS_FILTER_MAX_CLASSES 失败，返默认值 %d",
                _CLASS_FILTER_MAX_CLASSES_DEFAULT, exc_info=True,
            )
            return _CLASS_FILTER_MAX_CLASSES_DEFAULT

    async def _getAnchorMaxClasses(self, session: AsyncSession) -> int:
        """读 system_config.ANCHOR_MAX_CLASSES；缺席/格式错/非正返 _DEFAULT。

        与 ``_getClassFilterMaxClasses`` 同口径：读失败不阻断主链路，返硬编码默认。
        admin 改值后立即对新问句生效（每次召回都现读，无缓存）。

        非正值视同非法而非「不锚定」：上限是锚定强纳入的唯一闸门，0/负数
        若按字面生效等于锚定静默失效（问法敏感漏选缺陷原样回来），故返默认。
        """
        raw: str | None = None  # 预置：except 分支引用 raw 时不得抛 NameError
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'ANCHOR_MAX_CLASSES'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _ANCHOR_MAX_CLASSES_DEFAULT
            value = int(raw)
            if value <= 0:
                logger.warning(
                    "ANCHOR_MAX_CLASSES 非正值 %r，返默认值 %d",
                    raw, _ANCHOR_MAX_CLASSES_DEFAULT,
                )
                return _ANCHOR_MAX_CLASSES_DEFAULT
            return value
        except (TypeError, ValueError):
            logger.warning(
                "ANCHOR_MAX_CLASSES 值非法 %r，返默认值 %d",
                raw, _ANCHOR_MAX_CLASSES_DEFAULT,
            )
            return _ANCHOR_MAX_CLASSES_DEFAULT
        except Exception:
            logger.warning(
                "读取 ANCHOR_MAX_CLASSES 失败，返默认值 %d",
                _ANCHOR_MAX_CLASSES_DEFAULT, exc_info=True,
            )
            return _ANCHOR_MAX_CLASSES_DEFAULT

    async def _getAdsRecallWeight(self, session: AsyncSession) -> float:
        """读 system_config.ADS_RECALL_WEIGHT；缺席/格式错返 _DEFAULT（feat-D）。

        与 ``_getClassFilterMaxClasses`` 同口径：读失败不阻断主链路，返硬编码默认。
        admin 改值后立即对新问句生效（每次召回都现读，无缓存）。
        """
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'ADS_RECALL_WEIGHT'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _ADS_RECALL_WEIGHT_DEFAULT
            return float(raw)
        except (TypeError, ValueError):
            logger.warning(
                "ADS_RECALL_WEIGHT 值非法 %r，返默认值 %.2f",
                raw, _ADS_RECALL_WEIGHT_DEFAULT,
            )
            return _ADS_RECALL_WEIGHT_DEFAULT
        except Exception:
            logger.warning(
                "读取 ADS_RECALL_WEIGHT 失败，返默认值 %.2f",
                _ADS_RECALL_WEIGHT_DEFAULT, exc_info=True,
            )
            return _ADS_RECALL_WEIGHT_DEFAULT

    async def _getClassFilterTopK(self, session: AsyncSession) -> int:
        """读 system_config.CLASS_FILTER_TOP_K；缺席/格式错/非正返 _DEFAULT。

        与 ``_getClassFilterMaxClasses`` 同口径：读失败不阻断主链路。非正值视同
        非法——topK=0 会让检索恒空 → 永远走全量回退（裁剪静默失效）。
        """
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'CLASS_FILTER_TOP_K'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _CLASS_FILTER_TOP_K_DEFAULT
            value = int(raw)
            if value <= 0:
                logger.warning(
                    "CLASS_FILTER_TOP_K 非正值 %r，返默认值 %d",
                    raw, _CLASS_FILTER_TOP_K_DEFAULT,
                )
                return _CLASS_FILTER_TOP_K_DEFAULT
            return value
        except (TypeError, ValueError):
            logger.warning(
                "CLASS_FILTER_TOP_K 值非法 %r，返默认值 %d",
                raw, _CLASS_FILTER_TOP_K_DEFAULT,
            )
            return _CLASS_FILTER_TOP_K_DEFAULT
        except Exception:
            logger.warning(
                "读取 CLASS_FILTER_TOP_K 失败，返默认值 %d",
                _CLASS_FILTER_TOP_K_DEFAULT, exc_info=True,
            )
            return _CLASS_FILTER_TOP_K_DEFAULT

    async def _getClassFilterHitMatchMin(self, session: AsyncSession) -> float:
        """读 system_config.CLASS_FILTER_HIT_MATCH_MIN；缺席/格式错返 _DEFAULT。

        与 ``_getAdsRecallWeight`` 同口径（float）：0.0 是合法配置（恒不告警），
        故不做非正拒绝。
        """
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'CLASS_FILTER_HIT_MATCH_MIN'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _CLASS_FILTER_HIT_MATCH_MIN_DEFAULT
            return float(raw)
        except (TypeError, ValueError):
            logger.warning(
                "CLASS_FILTER_HIT_MATCH_MIN 值非法 %r，返默认值 %.2f",
                raw, _CLASS_FILTER_HIT_MATCH_MIN_DEFAULT,
            )
            return _CLASS_FILTER_HIT_MATCH_MIN_DEFAULT
        except Exception:
            logger.warning(
                "读取 CLASS_FILTER_HIT_MATCH_MIN 失败，返默认值 %.2f",
                _CLASS_FILTER_HIT_MATCH_MIN_DEFAULT, exc_info=True,
            )
            return _CLASS_FILTER_HIT_MATCH_MIN_DEFAULT

    async def _getFewShotTopK(self, session: AsyncSession) -> int:
        """读 system_config.FEW_SHOT_TOP_K；缺席/格式错/非正返 _DEFAULT。"""
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'FEW_SHOT_TOP_K'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _FEW_SHOT_TOP_K_DEFAULT
            value = int(raw)
            if value <= 0:
                logger.warning(
                    "FEW_SHOT_TOP_K 非正值 %r，返默认值 %d", raw, _FEW_SHOT_TOP_K_DEFAULT,
                )
                return _FEW_SHOT_TOP_K_DEFAULT
            return value
        except (TypeError, ValueError):
            logger.warning(
                "FEW_SHOT_TOP_K 值非法 %r，返默认值 %d", raw, _FEW_SHOT_TOP_K_DEFAULT,
            )
            return _FEW_SHOT_TOP_K_DEFAULT
        except Exception:
            logger.warning(
                "读取 FEW_SHOT_TOP_K 失败，返默认值 %d", _FEW_SHOT_TOP_K_DEFAULT, exc_info=True,
            )
            return _FEW_SHOT_TOP_K_DEFAULT

    async def _getFewShotSimilarityMin(self, session: AsyncSession) -> float:
        """读 system_config.FEW_SHOT_SIMILARITY_MIN；缺席/格式错返 _DEFAULT（float）。"""
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'FEW_SHOT_SIMILARITY_MIN'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _FEW_SHOT_SIMILARITY_MIN_DEFAULT
            return float(raw)
        except (TypeError, ValueError):
            logger.warning(
                "FEW_SHOT_SIMILARITY_MIN 值非法 %r，返默认值 %.2f",
                raw, _FEW_SHOT_SIMILARITY_MIN_DEFAULT,
            )
            return _FEW_SHOT_SIMILARITY_MIN_DEFAULT
        except Exception:
            logger.warning(
                "读取 FEW_SHOT_SIMILARITY_MIN 失败，返默认值 %.2f",
                _FEW_SHOT_SIMILARITY_MIN_DEFAULT, exc_info=True,
            )
            return _FEW_SHOT_SIMILARITY_MIN_DEFAULT

    async def _getFewShotExampleLimit(self, session: AsyncSession) -> int:
        """读 system_config.FEW_SHOT_EXAMPLE_LIMIT；缺席/格式错/非正返 _DEFAULT。"""
        try:
            row = await session.execute(
                text("SELECT value FROM system_config WHERE key = 'FEW_SHOT_EXAMPLE_LIMIT'")
            )
            raw = row.scalar_one_or_none()
            if raw is None or raw == "":
                return _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT
            value = int(raw)
            if value <= 0:
                logger.warning(
                    "FEW_SHOT_EXAMPLE_LIMIT 非正值 %r，返默认值 %d",
                    raw, _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT,
                )
                return _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT
            return value
        except (TypeError, ValueError):
            logger.warning(
                "FEW_SHOT_EXAMPLE_LIMIT 值非法 %r，返默认值 %d", raw, _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT,
            )
            return _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT
        except Exception:
            logger.warning(
                "读取 FEW_SHOT_EXAMPLE_LIMIT 失败，返默认值 %d",
                _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT, exc_info=True,
            )
            return _FEW_SHOT_EXAMPLE_LIMIT_DEFAULT

    async def _rankByLayer(
        self,
        classes: list,
        *,
        dimension_hint: bool,
        session: AsyncSession,
        view: RecallOntology | None = None,
        allowedClasses: list | None = None,
    ) -> list:
        """按层优先排序：DIM 拉满（DIM 层按 dimension_hint 决定是否全拉）。

        `allowedClasses` = **已按数据源过滤**的候选集（`allClasses`）。维度词触发的
        DIM 全量拉取（快照分支读原始快照 / 直读分支查 `source_table LIKE 'DIM_%'`）
        本身**不过数据源**，必须与该集合取 id 交集才不越权 —— 否则跨源 DIM 类
        进 schema ⇒ planner 可选中 ⇒ ORA-00942（2026-11-19 生产事故同形）。
        传 None = 不加约束（仅供未接线调用方；主链路一律传已过滤集合）。

        Returns: 排序后的新 list（不修改输入）。
        """
        merged = list(classes)
        if dimension_hint:
            if view is not None:
                # 钉住 ⇒ DIM 类也取自那一版快照（混合口径会破坏「按发布读」合同）
                dim_classes = [c for c in view.classes if (c.source_table or "").upper().startswith("DIM_")]
            else:
                dim_classes = await self._fetchAllDimClasses(session)
            dim_classes = _restrictToAllowedIds(dim_classes, allowedClasses)
            # 去重（按 id）
            seen = {c.id for c in merged if c.id is not None}
            for c in dim_classes:
                if c.id not in seen:
                    merged.append(c)
                    seen.add(c.id)

        def _key(cls):
            return _LAYER_RANK.get(_getClassLayer(cls), _LAYER_RANK["UNKNOWN"])

        return sorted(merged, key=_key)

    async def _fetchAllDimClasses(self, session: AsyncSession) -> list:
        """拉全量 DIM_<NAME> 类（DIM 维度词触发时使用）。"""
        from sqlalchemy import select

        from app.domain.models import OntologyClass

        rows = (
            await session.execute(
                select(OntologyClass).where(
                    OntologyClass.source_table.like("DIM_%"),
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).scalars().all()
        return list(rows)

    async def _selectRelevantClasses(
        self,
        session: AsyncSession,
        question: str,
        allClasses: list[Any],
        *,
        view: RecallOntology | None = None,
        isDatasourceScoped: bool = False,
    ) -> list[Any]:
        """从全部本体类中筛出与当前问题相关的子集（1-1，根因修复）。

        诊断发现旧实现把全量 schema 一次性喂给 LLM（检索基础设施未接入），
        表越多越容易选错表/列。此处用向量检索（searchByKeyword）召回 topK 相关类，
        仅把相关子集送入 plan/SQL 阶段。

        检索是增强而非硬依赖：Milvus/embedding 未就绪、或测试桩未实现
        searchByKeyword 时，回退到 ``_fallbackRecall``（同样过滤 ODS + 截断上限，
        见 H5）——降级保的是「不报错」，不是「放弃裁剪」。
        返回新列表，不改动入参 allClasses。

        可观测性（1-1）：每次回退都记 warning，reason= 区分场景（search_error /
        no_hits / no_match / no_match_ods_filtered / ods_only_hits），供回退率聚合；
        降级实际做的过滤/截断由 ``_fallbackRecall`` 另记一行；命中中可解析为真实类的
        比例低于阈值时同样告警，避免检索漂移让裁剪在生产上悄悄失效。

        返回 (类列表, ClassRecallInfo 诊断)：诊断随 ChatResponse.classRecall 透出，
        前端在 truncated/fallback/rescue 时向用户提示（避免"看起来正常但 schema 缺表"）。

        ``isDatasourceScoped``：入参 ``allClasses`` 是否**已按当前数据源收窄**
        （跨源过滤生效）。默认 False = 假定没收窄。收窄窗口的降级路径（锚定救援）
        必须靠它把关：候选集没按数据源收窄时，锚定命中可能全是别源的类，
        窄窗一旦只含别源表就是必然的 ORA-00942（比宽窗更糟）⇒ 不接管。
        调用方用 ``recall_datasource_filter.isRecallDatasourceScoped(披露)`` 判定。
        """
        total = len(allClasses)
        if total == 0:
            return list(allClasses), ClassRecallInfo(
                mode="recall", hitCount=0, classCount=0,
            )
        topK = await self._getClassFilterTopK(session)
        # Gap A（2026-11-20 根因修复）：把「本地类 id 集」推进 Milvus 的 expr
        # ⇒ 向量检索窗口与候选集口径一致。
        #
        # 为什么必须：数据源过滤只在**应用侧**（Python）生效，向量检索打的是
        # Milvus **全局**集合 ⇒ topK 名额被跨源类/墓碑类吃光。生产实证
        # （2026-11-19）：候选集已收窄到 94 个本地类，但向量命中 20 个里能解析到
        # 本地类的为 **0** ⇒ reason=no_match 早退 ⇒ 召回裁剪被架空。
        #
        # 作用域只在**候选集已按数据源收窄**时施加（isDatasourceScoped）：
        # 未收窄（no_datasource / no_cache）时候选集本来就是全局的 ⇒ 作用域=None
        # ⇒ 与今天逐字节一致。
        #
        # ⚠️ 还要求**候选 id 是真实主键**（view is None）：会话钉住语义发布时
        # 候选类来自发布快照，其 id 是**按类名排序合成的 1..N**
        # （semantic_schema_adapter._synthesizeIds），与 Milvus 的
        # ``ontology_id``（= ``ontology_class.id`` 自增主键）**不是同一 id 空间**。
        # 拿合成 id 去过滤真实主键会同时踩三个坑：
        # (a) 真本地类的向量被挡在窗口外 ⇒ 作用域检索恒空；
        # (b) 合成 id 恰好撞上别的真实主键 ⇒ 跨源/墓碑类的向量又进窗口
        #     （正是本批要消灭的症状）；
        # (c) 命中 id（真实主键）与快照类 id（合成）错映射 ⇒ 错类归因，
        #     无关类的属性被喂给 planner。
        # ⇒ 钉住路径**不施加作用域**（与今天逐字节一致）。该路径的 id 空间
        # 错配是**既有缺陷**（直读路径之外的另一条线），另批根治（见 summary
        # 遗留挂账）。
        scopeIds: list[int] | None = None
        if isDatasourceScoped:
            if view is not None:
                logger.warning(
                    "钉住语义发布路径不施加本体类 id 作用域（快照 id 为合成 id，"
                    "与 Milvus 主键不同空间） scene=pinned_scope_skipped"
                )
            else:
                # 2027-01-02（A）：作用域**排除 ODS 业务表**（问句显式点名 ODS 表时保留，
                # 与 ODS 闸门同口径）。生产实测：214 个活跃类里 157 个是 ODS_* 贴源表
                # （73%）⇒ 作用域含 ODS 时向量 topK 名额被 ODS 表吃光 ⇒ 命中被 ODS 闸门
                # 全部滤掉 ⇒ 落到「按数仓分层顺序选表」回退（前端「数据表智能召回暂不可
                # 用」）。排除后 topK 落在非 ODS 候选上。
                explicit_ods_recall = _isExplicitOdsRequest(question)
                scopeIds = sorted(
                    {
                        cls.id
                        for cls in allClasses
                        if cls.id is not None
                        and (explicit_ods_recall or not _isOdsBusinessTable(cls))
                    }
                )
        if scopeIds is not None and len(scopeIds) > _CLASS_SCOPE_MAX_IDS:
            # 作用域过大 ⇒ expr 会长到 Milvus 解析吃力（抛异常 ⇒ 被下面的
            # except 吞成 search_error ⇒ 宽窗回退 ⇒ 恰好退回本批要修的行为，
            # 且只有一行 warning）。宁可显式降级为「不限」+ 告警（宽窗更稳，
            # 与全仓「宁可宽不可答不出」一致），也不要静默失效。
            logger.warning(
                "本体类作用域过大，降级为不限 scope=%d limit=%d scene=class_scope_too_large",
                len(scopeIds), _CLASS_SCOPE_MAX_IDS,
            )
            scopeIds = None
        try:
            if scopeIds is None:
                # 无作用域 ⇒ 调用形态逐字不变（不多传 kwarg）：既有替身只认
                # ``(query, *, topK, typeFilter)``，多传 kwarg 会让它们整体抛
                # TypeError ⇒ 被下面的 except 吞成 search_error ⇒ 测试静默
                # 失去向量路径的覆盖。
                hits = await self._ontology.searchByKeyword(
                    question, topK=topK, typeFilter="class"
                )
            else:
                hits = await self._ontology.searchByKeyword(
                    question, topK=topK, typeFilter="class",
                    classOntologyIds=scopeIds,
                )
                if not hits:
                    # 作用域窗口为空 ⇒ 两种可能：(a) 本地类在 Milvus 里**没有向量**
                    # （embedding 缺口）；(b) expr 过滤过严（自愈）。两者都**不能**
                    # 直接回落宽窗：宽窗把 43 个本地类全塞进 schema（召回裁剪被
                    # 架空，正是本批要消灭的症状）。
                    # ⇒ 用**同一问题**做一次**无作用域**检索（调用形态与今天逐字
                    #    一致，不多传 kwarg）：
                    #    - 无作用域命中能解析出本地类 ⇒ 走正常裁剪（自愈）；
                    #    - 命中解析不出本地类 ⇒ no_match ⇒ 锚定救援窄窗
                    #      （与今天同一状态下的表现一致）；
                    #    - 连无作用域都 0 命中 ⇒ no_hits ⇒ 宽窗回退（行为不变）。
                    #
                    # 这是一次**有意的作用域绕过** ⇒ 记 WARNING（不用 reason=：
                    # 回退率按「含 reason= 的行」聚合，这里不是召回回退），
                    # 否则运维看不到「作用域被绕过」。
                    logger.warning(
                        "本体类作用域窗口为空，改用无作用域检索 scene=class_scope_bypass"
                    )
                    hits = await self._ontology.searchByKeyword(
                        question, topK=topK, typeFilter="class"
                    )
        except Exception:
            # 只留堆栈：reason=/计数由 _fallbackRecall 单点透出，避免回退率翻倍
            logger.warning("本体类裁剪检索失败，进入降级路径", exc_info=True)
            return await self._fallbackRecall(
                session, question, allClasses, reason="search_error", view=view
            )
        if not hits:
            return await self._fallbackRecall(
                session, question, allClasses, reason="no_hits", view=view
            )
        hitIds = {hit.id for hit in hits}
        # feat-ontology-recall-pruning step D：按 ADS 层加权召回。
        # 构建 classById 用于 source_table 前缀判定；ADS_* 类 score × weight 后
        # 重排，让 ADS 黄金路径挤进 top。weight=1.0 时加权为空操作（保持原序）。
        adsWeight = await self._getAdsRecallWeight(session)
        classByIdForWeight = {cls.id: cls for cls in allClasses if cls.id is not None}
        weightedHits: list[tuple[Any, float]] = []
        for hit in hits:
            baseScore = float(getattr(hit, "score", 0.0) or 0.0)
            cls = classByIdForWeight.get(hit.id)
            if cls and (cls.source_table or "").startswith("ADS_"):
                baseScore *= adsWeight
            weightedHits.append((hit, baseScore))
        if adsWeight != 1.0:
            # weight != 1 时按加权 score 降序排，让 ADS 挤前
            weightedHits.sort(key=lambda x: x[1], reverse=True)
        # 2026-09-19 ODS_BPARTNER 事故：召回入口 hits 同样过滤 ODS 业务表。
        # 此前扩边阶段已用 _isOdsBusinessTable 跳过 ODS 邻居（TestClassFilterExpansionSkipOds），
        # 但召回入口直接命中的 ODS_BPARTNER 没被过滤，LLM 在没有 SUPPLIER_CODE
        # 等业务列的备份表上幻觉属性名。ODS_DIM_* 字典表保留（_isOdsBusinessTable 兜底）。
        #
        # 三态区分（不能合并）：
        #   (1) hits 解析到 classById 但全是 ODS 业务表 → ods_only_hits 回退
        #   (2) hits 解析不到任何 classById → 原 no_match 全量回退（保留旧测试）
        #   (3) 部分命中部分 ODS 过滤 → 走正常裁剪，ODS 类的部分丢弃
        classByIdResolved = [
            (h, classByIdForWeight.get(h.id))
            for h in hits
        ]
        validHitsCount = sum(
            1 for _, cls in classByIdResolved if cls is not None
        )
        allResolvedOdsOnly = (
            validHitsCount > 0
            and all(
                _isOdsBusinessTable(cls)
                for _, cls in classByIdResolved if cls is not None
            )
        )
        explicit_ods_recall = _isExplicitOdsRequest(question)
        weightedHits = [
            (h, s) for h, s in weightedHits
            if (cls := classByIdForWeight.get(h.id)) is not None
            and (not _isOdsBusinessTable(cls) or explicit_ods_recall)
        ]
        relevant = [
            classByIdForWeight[h.id] for h, _ in weightedHits
            if h.id in classByIdForWeight
        ]
        # 构建 class_id → recall_score 索引（供 wiki-ontology-link Task 6 使用）。
        recallScoreIndex: dict[int, float] = {
            classByIdForWeight[h.id].id: score
            for h, score in weightedHits
            if h.id in classByIdForWeight
        }
        # 全解析为 ODS 业务表的场景：退而使用「非 ODS 业务表的全量类」，避免
        # ODS_BPARTNER 等备份表再次通过全量回退进 LLM schema。
        if not relevant and allResolvedOdsOnly:
            odsFiltered = [
                cls for cls in allClasses
                if cls.id is not None and not _isOdsBusinessTable(cls)
            ]
            if not odsFiltered:
                return await self._fallbackRecall(
                    session, question, allClasses, reason="no_match_ods_filtered", view=view
                )
            # 2026-11-19 Gap B：命中全是 ODS 业务表 ⇒ 向量路径给不出可用类
            # ⇒ 锚定救援优先（锚定没命中才回退全量）。
            return await self._anchorRescueRecall(
                session, question, allClasses, reason="ods_only_hits", view=view,
                isDatasourceScoped=isDatasourceScoped,
            )
        if not relevant:
            # 2026-11-19 Gap B：命中解析不出本地类（生产实证：向量 top20 全落在
            # 跨源/墓碑类上）⇒ 走锚定救援，别把全量本地类塞进 schema。
            return await self._anchorRescueRecall(
                session, question, allClasses, reason="no_match",
                hitCount=len(hits), view=view,
                isDatasourceScoped=isDatasourceScoped,
            )
        matchedRatio = len(relevant) / len(hits)
        hitMatchMin = await self._getClassFilterHitMatchMin(session)
        if matchedRatio < hitMatchMin:
            logger.warning(
                "本体类裁剪命中率过低 hits=%d matched=%d ratio=%.2f",
                len(hits), len(relevant), matchedRatio,
            )
        else:
            logger.info(
                "本体类裁剪完成 pruned=%d total=%d hits=%d",
                len(relevant), total, len(hits),
            )
        # 层优先排序（feat-layer-priority）
        explicit_ods = _isExplicitOdsRequest(question)
        dimension_hint = _isDimensionHint(question)

        # 按层排序
        relevant = await self._rankByLayer(
            relevant, dimension_hint=dimension_hint, session=session, view=view,
            allowedClasses=allClasses,
        )

        # 窗口上限先读：锚定上限必须夹到窗口内（见下），两者同源现读。
        max_classes = await self._getClassFilterMaxClasses(session)

        # 关键词锚定（2026-11-19）：字面包含匹配兜向量措辞敏感性底。
        # 锚定类排在向量命中之前 ⇒ MAX_CLASSES 截断保锚；与命中去重，
        # anchoredCount 只计「向量没捞到、靠锚定新增」的类。
        #
        # ODS 闸门（与向量命中路径同口径）：锚定是「向量之外的另一条入候选路径」，
        # 若不拦 ODS 业务表就绕过了 2026-09-19 ODS_BPARTNER 事故闸门——把没有
        # SUPPLIER_CODE 等业务列的贴源备份表捞回 schema 让 LLM 幻觉属性名。
        # 显式点名 ODS 表时（explicit_ods_recall）保留，与向量路径一致。
        #
        # 上限夹到窗口内：锚定数若超过 MAX_CLASSES，超出部分会被截断丢掉，
        # 披露的 anchoredCount 会大于实际留在窗口里的锚定类数（说多）；
        # 夹住后锚定数 ≤ 窗口 ⇒ 锚定类全部留在窗口内，披露即真实。
        anchorMax = min(await self._getAnchorMaxClasses(session), max_classes)
        anchored = _anchoredClasses(
            question, allClasses, maxAnchored=anchorMax
        )
        rankedIds = {cls.id for cls in relevant}
        newAnchored = [cls for cls in anchored if cls.id not in rankedIds]
        anchoredCount = len(newAnchored)
        relevant = newAnchored + relevant

        # 截取 top K
        selected = relevant[:max_classes]
        pre_expand_truncated = len(relevant) > max_classes
        expanded, truncated_from_expand = await self._expandByJoinNeighbors(
            session, selected, allClasses, view=view
        )
        truncated = pre_expand_truncated or truncated_from_expand

        # 附加 _recall_score 到每个返回的 class 对象（Task 6 wiki 注入用）。
        # fallback 路径的 score=0.0。
        for cls in expanded:
            cls._recall_score = recallScoreIndex.get(cls.id, 0.0)  # type: ignore[attr-defined]

        recall = ClassRecallInfo(
            mode="expanded" if len(expanded) > len(relevant) else "recall",
            # hitCount = 候选类数（向量命中 + 锚定新增，截断前口径）。锚定类并入
            # relevant 后此处一并计入 ⇒ 纯向量命中数 = hitCount - anchoredCount。
            hitCount=len(relevant),
            classCount=len(expanded),
            truncated=truncated,
            anchoredCount=anchoredCount,
        )
        return expanded, recall

    async def _fallbackRecall(
        self,
        session: AsyncSession,
        question: str,
        allClasses: list[Any],
        *,
        reason: str,
        hitCount: int | None = None,
        view: RecallOntology | None = None,
    ) -> tuple[list[Any], ClassRecallInfo]:
        """召回不可用时的统一降级：ODS 过滤 + 层优先排序 + max 截断（H5）。

        降级不是免检：此前各回退分支直接 ``return list(allClasses)``，等于在
        Milvus/embedding 挂掉时把 2026-09-19 ODS_BPARTNER 事故（LLM 在贴源备份表上
        幻觉属性名）连同「表越多越选错」原样放回来。此处与正常裁剪同口径：
        ODS 过滤（显式点名 ODS 表的问题除外）→ 层优先排序 → 截到
        ``system_config.CLASS_FILTER_MAX_CLASSES``。排序不可省：入参是库表顺序，
        直接截前缀等于随机丢表。

        退化场景（全库只有 ODS 业务表）保留原样而非返回空列表：空 schema 会让所有
        问题都变成「无法回答」，而 ODS 表至少还能试 —— 该分支单独打 warning。

        日志是**唯一**的 reason= 出口（回退率按行聚合，多打一行就翻倍）：调用方不得
        再另打 reason= 行；本函数内退化分支那行也用 scene= 而非 reason=，同一事件
        只可能有一行带 reason=。hitCount 只在「取到 hits 但解析不出类」的场景有值。
        返回新列表，不改动入参。
        """
        total = len(allClasses)
        explicit_ods = _isExplicitOdsRequest(question)
        candidates = [
            cls for cls in allClasses
            if cls.id is not None
            and (not _isOdsBusinessTable(cls) or explicit_ods)
        ]
        odsFiltered = total - len(candidates)
        if not candidates:
            # 本行刻意用 scene= 而非 reason=：回退率按「含 reason= 的行」聚合，
            # 同一事件打两行就翻倍；场景名由紧随其后的主行给出（同 total 可对齐）。
            logger.warning(
                "本体类回退降级无可用非 ODS 类，保留原列表 scene=%s total=%d",
                reason, total,
            )
            candidates = list(allClasses)
            odsFiltered = 0
        # dimension_hint=False：入参本就是全量类，DIM 已在其中（_rankByLayer 的 DIM
        # 补拉是给召回子集用的），降级路径也不再引入一次 DB 读取。
        ranked = await self._rankByLayer(
            candidates, dimension_hint=False, session=session, view=view,
            allowedClasses=allClasses,
        )
        max_classes = await self._getClassFilterMaxClasses(session)
        selected = ranked[:max_classes]
        truncated = len(ranked) > max_classes
        # 附加 _recall_score=0.0（fallback 路径无向量召回分数）。
        for cls in selected:
            cls._recall_score = 0.0  # type: ignore[attr-defined]
        # hits= 只在本场景有值（NO_MATCH 才看得到命中数）；其余场景省略该段，
        # 以保持「reason=<场景> total=<全量>」这段 token 相邻（既有聚合/断言口径）。
        hitDetail = "" if hitCount is None else f" hits={hitCount}"
        logger.warning(
            "本体类回退降级 reason=%s%s total=%d kept=%d odsFiltered=%d truncated=%s",
            reason, hitDetail, total, len(selected), odsFiltered, truncated,
        )
        return selected, ClassRecallInfo(
            mode="fallback",
            hitCount=0,
            classCount=len(selected),
            truncated=truncated,
        )

    async def _anchorRescueRecall(
        self,
        session: AsyncSession,
        question: str,
        allClasses: list[Any],
        *,
        reason: str,
        hitCount: int | None = None,
        view: RecallOntology | None = None,
        isDatasourceScoped: bool = False,
    ) -> tuple[list[Any], ClassRecallInfo]:
        """向量路径失效时的关键词锚定救援（2026-11-19 Gap B）。

        背景：锚定块原先位于 ``no_match`` 早退**之后** ⇒ 向量命中给不出可用类时
        锚定一次都没跑过。2026-11-19 生产实证：跨源过滤后 94 个本地类，向量
        top20 全落在跨源/墓碑类上 ⇒ 0 命中解析 ⇒ 兜底把 43 个本地类全塞进
        schema（召回裁剪被架空，为「问法敏感漏选」设计的锚定机制形同虚设）。

        语义：**锚定命中 ⇒ 锚定窄窗口（准）；锚定也没命中 ⇒ 原全量回退**
        （宁可宽不可答不出）。检索基础设施故障（search_error / no_hits）
        不走本路径——那不是「措辞敏感」，向量侧不可信时宽窗更稳。

        两道闸门（任一不过 ⇒ 回落原全量回退，行为逐字不变）：
        1. **数据源口径**（``isDatasourceScoped``）：候选集没按数据源收窄时，
           锚定命中可能全是别源的类，窄窗一旦只含别源表就是必然的
           ORA-00942（比宽窗更糟）⇒ 不接管。
        2. **证据强度**（``_isWeakAnchorEvidence``）：唯一命中且是 2 字弱匹配
           （如「公司」「数量」）⇒ 误锚定会独占窗口 ⇒ 不接管。

        窗口构成：锚定类（置顶）+ 层优先排序的维度词 DIM 补拉（与正常路径
        同口径；``allowedClasses`` = 已按数据源过滤的候选集 ⇒ DIM 补拉不越
        数据源）+ 锚定类的 1-hop JOIN 邻居（扩边失败 ⇒ 退化为锚定窗口）。

        披露：mode="rescue"（独立取值——"recall" 在 schema 里定义为「纯向量
        召回」、"fallback" 的前端文案是「已按数仓分层顺序选取数据表」，两者都
        与锚定窄窗不符 ⇒ 谎报）。前端据此出 warning 级提示。

        日志：沿用「每个降级事件恰好一行含 reason=」铁律（回退率按行聚合，
        多打一行就翻倍）⇒ 本函数**不**再调用 ``_fallbackRecall``，自己打那一行，
        末尾追加 ``anchored=N`` 字段区分「锚定救援」与「普通全量回退」。
        闸门跳过时走 ``_fallbackRecall``（那一行 reason= 由它打），本函数只补
        一行 scene= 的 warning 痕迹（scene= 不是 reason=，不污染回退率聚合；
        2026-11-20 由 info 升 warning：生产 LOG_LEVEL=WARNING ⇒ info 级观测
        盲区，验收挂账 ⑧）。
        """
        max_classes = await self._getClassFilterMaxClasses(session)
        anchorMax = min(await self._getAnchorMaxClasses(session), max_classes)
        matches = _anchoredMatches(question, allClasses, maxAnchored=anchorMax)
        if not isDatasourceScoped:
            logger.warning(
                "本体类锚定救援跳过：候选集未按数据源收窄 scene=anchor_rescue_unscoped"
            )
            return await self._fallbackRecall(
                session, question, allClasses, reason=reason,
                hitCount=hitCount, view=view,
            )
        if not matches:
            # 锚定没命中 ⇒ 保持原全量回退（行为逐字不变，既有断言不破）。
            # 2027-01-02（B）：补 `scene=` 痕迹（不用 reason= —— 回退率按含 reason= 的
            # 行聚合）。此前该分支静默 ⇒ 事后只看日志分不清「锚定没命中」与
            # 「被闸门挡下」（anchor_rescue_unscoped / anchor_rescue_weak）。
            logger.warning(
                "本体类锚定救援未命中：问句片段无类名/别名命中 scene=anchor_rescue_nomatch"
            )
            return await self._fallbackRecall(
                session, question, allClasses, reason=reason,
                hitCount=hitCount, view=view,
            )
        if _isWeakAnchorEvidence(matches):
            logger.warning(
                "本体类锚定救援跳过：锚定证据不足 scene=anchor_rescue_weak"
            )
            return await self._fallbackRecall(
                session, question, allClasses, reason=reason,
                hitCount=hitCount, view=view,
            )
        anchored = [match.cls for match in matches]
        # 层优先 + 维度词 DIM 全量拉取（与正常路径同口径）：救援路径不再有向量
        # 命中兜底，维度词（如「分类」「编号」）触发的 DIM 补拉若整条丢掉，
        # 含维度词的问句会漏掉维度表。allowedClasses = 已过滤候选集 ⇒ 不越数据源。
        ranked = await self._rankByLayer(
            anchored, dimension_hint=_isDimensionHint(question), session=session,
            view=view, allowedClasses=allClasses,
        )
        anchoredIds = {cls.id for cls in anchored}
        candidates = anchored + [cls for cls in ranked if cls.id not in anchoredIds]
        selected = candidates[:max_classes]
        try:
            expanded, truncated_from_expand = await self._expandByJoinNeighbors(
                session, selected, allClasses, view=view
            )
        except Exception:
            # 扩边是增强而非硬依赖（与 JOIN 目录加载失败同口径）：失败时退化为
            # 未扩边的锚定窗口，不让整问失败。
            logger.warning("类召回扩边失败，救援窗口退化为锚定窗口", exc_info=True)
            expanded, truncated_from_expand = list(selected), False
        truncated = len(candidates) > max_classes or truncated_from_expand
        # 锚定类没有向量召回分数（与 fallback 路径同口径：score=0.0）。
        for cls in expanded:
            cls._recall_score = 0.0  # type: ignore[attr-defined]
        # odsFiltered 与回退路径同口径（total - 非 ODS 候选数）：两条降级行的
        # kept=/odsFiltered= 可直接对比（口径微差会让运维对不上账）。
        explicit_ods = _isExplicitOdsRequest(question)
        nonOdsCandidates = [
            cls for cls in allClasses
            if cls.id is not None
            and (not _isOdsBusinessTable(cls) or explicit_ods)
        ]
        odsFiltered = len(allClasses) - len(nonOdsCandidates)
        hitDetail = "" if hitCount is None else f" hits={hitCount}"
        logger.warning(
            "本体类回退降级 reason=%s%s total=%d kept=%d odsFiltered=%d truncated=%s anchored=%d",
            reason, hitDetail, len(allClasses), len(expanded), odsFiltered,
            truncated, len(anchored),
        )
        return expanded, ClassRecallInfo(
            mode="rescue",
            hitCount=len(candidates),
            classCount=len(expanded),
            truncated=truncated,
            anchoredCount=len(anchored),
        )

    async def _expandByJoinNeighbors(
        self,
        session: AsyncSession,
        relevant: list[Any],
        allClasses: list[Any],
        *,
        view: RecallOntology | None = None,
    ) -> tuple[list[Any], bool]:
        """召回结果沿本体 JOIN 目录 1-hop 扩边，返回 (新列表, 是否截断)（不改动入参）。

        背景：向量召回会把「成对使用」的类拆散——「供货量」问题命中 Receipt（收货单）
        但明细表 ReceiptDetail 落榜，schema 里没有明细类时 LLM 会编造类名/属性名，
        计划校验必拒（且数量/物料等列恰恰都在明细表）。头表↔明细表↔名称主表经
        JOIN 目录相连，命中的类自动带上 1-hop 邻居即可成对进 schema。

        顺序：命中类在前（保持召回相关性排序），邻居按命中顺序追加；总量超
        ``system_config.CLASS_FILTER_MAX_CLASSES`` 截断（截断标志随诊断透出）。
        上限 admin 可调，运行期每次扩边现读——改值后立即对新问句生效。JOIN 目录
        加载失败时退化为纯召回结果（扩边是增强而非硬依赖，与检索降级同口径）。
        """
        # admin 可调上限：缺席/格式错走默认（与 _isL4AgentLoopEnabled 同口径）
        maxClasses = await self._getClassFilterMaxClasses(session)
        try:
            if view is not None:
                # 钉住 ⇒ join 目录也取自那一版快照（合成 id 与视图类一致）
                joins = list(view.joins)
            else:
                joins = await self._ontology.listJoins(session)
        except Exception:
            logger.warning("JOIN 目录加载失败，跳过类召回扩边", exc_info=True)
            return relevant, False
        neighbors: dict[int, set[int]] = {}
        for join in joins:
            src, tgt = join.source_class_id, join.target_class_id
            if src is None or tgt is None:
                continue
            neighbors.setdefault(src, set()).add(tgt)
            neighbors.setdefault(tgt, set()).add(src)
        classById = {cls.id: cls for cls in allClasses if cls.id is not None}
        expandedIds: list[int] = [cls.id for cls in relevant if cls.id is not None]
        seen = set(expandedIds)
        truncated = False
        # feat-ontology-recall-pruning step C：按 source_table 前缀过滤
        # ODS 业务表邻居。命名约定 100% 一致（ODS_/DWD_/DWS_/DIM_/ADS_），
        # ODS_* 是贴源原始表，与 DWD/ADS 同主题但 schema 重复，扩边带上
        # 会挤占 30 上限且让 LLM 选错 JOIN 路径。维度表 / DWS / ADS / DWD
        # / ETL 系统表 / 接口表 都保留。
        for cid in expandedIds:
            for nb in sorted(neighbors.get(cid, ())):
                if nb in seen or nb not in classById:
                    continue
                nb_cls = classById[nb]
                if _isOdsBusinessTable(nb_cls):
                    continue
                seen.add(nb)
                expandedIds.append(nb)
                if len(expandedIds) >= maxClasses:
                    truncated = True
                    logger.info(
                        "类召回扩边截断 total=%d cap=%d",
                        len(expandedIds), maxClasses,
                    )
                    break
            if len(expandedIds) >= maxClasses:
                break
        if len(expandedIds) == len(relevant):
            return relevant, False
        expanded = [classById[i] for i in expandedIds]
        logger.info(
            "类召回扩边 hits=%d expanded=%d total=%d",
            len(relevant), len(expanded) - len(relevant), len(expanded),
        )
        return expanded, truncated

    async def _buildFewShot(self, dto: ChatRequest, session: AsyncSession) -> str | None:
        """检索语义相似的历史成功查询，构造 few-shot 示例注入 NL2SQL prompt（1-2）。

        复用 embedding_service.searchSimilarQueries（原仅 /suggest 联想端点使用），
        让新问题直接参考相似问题的正确表/列/聚合写法，复用成功经验。

        检索是增强而非硬依赖：embedding/Milvus 未就绪、无 SQL 或无足够相似命中时
        返回 None（不注入），保证降级可用。sql 为空或相似度低于阈值的命中视为噪音
        丢弃；单条示例文本设长度上限，避免历史长 SQL 无界放大每次 NL2SQL 调用的
        输入 token（few-shot 会在计划/SQL/重试各阶段重复注入）。返回新字符串，
        不改动入参。返回内容仅为示例拼接，"数据而非指令"的框定由渲染方承担。

        检索条数/相似度阈值/单条上限均从 system_config 现读（魔数治理 Phase 2），
        admin 改值后立即生效。
        """
        topK = await self._getFewShotTopK(session)
        similarityMin = await self._getFewShotSimilarityMin(session)
        exampleLimit = await self._getFewShotExampleLimit(session)
        try:
            hits = await self._embedding.searchSimilarQueries(
                dto.question, topK=topK, datasourceId=dto.datasourceId,
            )
        except Exception:
            logger.warning("历史相似查询检索不可用，跳过 few-shot", exc_info=True)
            return None
        examples: list[str] = []
        for hit in hits:
            if not hit.sql or hit.similarity < similarityMin:
                continue
            question = _clipText(hit.question, exampleLimit)
            sql = _clipText(hit.sql, exampleLimit)
            examples.append(f"示例 {len(examples) + 1}：\n问题：{question}\nSQL：\n{sql}")
        if not examples:
            return None
        return "\n\n".join(examples)

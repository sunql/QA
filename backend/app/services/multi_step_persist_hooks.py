"""多步持久化的编排钩子（spec §3-§6）。

单独成模块的原因：chat_multistep.py 已达 827 行且被豁免到 1000 行，新逻辑不得再挤进去。
本 mixin 只做「调用仓储 + 决定要不要压缩/落库」，不含 NL2SQL 业务逻辑。
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.exceptions import ValidationError

# 别名常量被 ruff 的默认 isort 规则拆成独立语句块（combine-as-imports=false）——
# 与本仓 nl2sql_service.py 的既有形态一致，接受工具的规范形态。
from app.domain.multi_step_models import (
    RUN_STATUS_FAILED,
    RUN_STATUS_SUCCEEDED,
    MultiStepRun,
    MultiStepStep,
)
from app.domain.multi_step_models import (
    STEP_STATUS_COMPRESSED as _STEP_STATUS_COMPRESSED,
)
from app.domain.multi_step_models import (
    STEP_STATUS_FAILED as _STEP_STATUS_FAILED,
)
from app.domain.multi_step_models import (
    STEP_STATUS_SUCCEEDED as _STEP_STATUS_SUCCEEDED,
)
from app.domain.schemas import ChatRequest
from app.services import multi_step_persistence as persistence
from app.services.execution_recorder import ExecutionSnapshot, recordExecution
from app.services.multi_step_compressor import (
    COMPRESS_THRESHOLD,
    compressStepData,
    estimatePromptTokens,
    shouldCompress,
)
from app.services.multi_step_retry import ERROR_KIND_PERMANENT, classifyStepError
from app.utils.json_safe import jsonSafe

logger = logging.getLogger(__name__)


def stepDependencyId(
    runId: str | None, stepRow: Any, stepIndex: int
) -> str:
    """稳定的 step_id（P1-03 V1.2 T01）：优先持久化 ``multi_step_step.id``，
    无 DB 行（kill switch 关）时用 ``<runId>:step:<index>``。
    """
    rowId = getattr(stepRow, "id", None)
    if rowId is not None and str(rowId):
        return str(rowId)
    return f"{runId or 'runless'}:step:{stepIndex}"


async def readPolicyVersionForSteps(session: AsyncSession) -> int | None:
    """步骤依赖快照的单调策略版本（落库时读取；读失败降级为 None，不阻断）。"""
    try:
        from app.services.policy_version_service import readVersion

        return int(await readVersion(session))
    except Exception:  # noqa: BLE001 - 版本仅诊断用
        return None


class MultiStepPersistMixin:
    """给 ChatService 提供 run/step 落库、压缩判定、失败分类的钩子。"""

    async def _isPersistEnabled(self, session: AsyncSession) -> bool:
        return bool(getSettings().multiStepPersistEnabled)

    async def _openRun(
        self,
        session: AsyncSession,
        *,
        sessionId: Any,
        question: str,
        modelId: int | None,
        subQuestions: list[str],
        totalSteps: int,
        datasourceId: int | None = None,
    ) -> MultiStepRun | None:
        """`totalSteps` 口径 = **完整计划的步数**（含末尾汇总步），见 `_beginRunForRequest`。"""
        if not await self._isPersistEnabled(session):
            return None
        run = await persistence.createRun(
            session,
            sessionId=sessionId,
            question=question,
            modelId=modelId,
            datasourceId=datasourceId,
            totalSteps=totalSteps,
        )
        await persistence.createSteps(session, runId=run.id, subQuestions=subQuestions)
        # P1-03.T04：多步的**执行号 = run id**（T01 契约夹具「多步 run id 预留」）。
        # 编排层先落 ⇒ 各步骤的证据与最终消息共享同一个号。
        recordExecution(
            ExecutionSnapshot(executionId=run.id, datasourceId=datasourceId)
        )
        return run

    async def _beginRunForRequest(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        *,
        subQuestions: list[str],
        totalSteps: int,
    ) -> tuple[MultiStepRun | None, int]:
        """取本轮的 run 与其起始步号：续跑分支 + 新建分支的**唯一**实现。

        非流式 `_executeMultiStep` 与流式 `_streamMultiStep` 共用（此前两处各写
        一份，只改一条就是本项目反复踩的「流式/非流式漂移」缺陷类型）。

        续跑（`dto.resumeRunId` 非空）**绝不**调 `_openRun` —— 新建会让
        `prepareResume` 重置过的那个 run 永远停在 running（僵尸），且落库落在一个
        与用户所见无关的新 run 上。

        `adoptRunForResume` 返回 None 只在并发删除时发生（路由已 404 过）。此时
        退回普通新建路径，宁可多一条 run，也不能因为续跑而整轮失败。

        **`totalSteps` 口径 = `len(plan.steps)`（含末尾汇总步）**，不是
        `len(subQuestions)`（只数数据步）。IMP-7：完成计数把汇总步也算进
        `completed_steps`，若分母只数数据步，正常计划就落库成 `3/2` ——
        同一行自相矛盾。三个计数列（`total_steps` / `completed_steps` /
        收尾的 `current_step_idx` 哨兵）必须共用这一把尺子。
        """
        resumeRunId = dto.resumeRunId
        if resumeRunId is not None:
            # 字段类型已是 `uuid.UUID | None`（边界校验过一次）；这里再兜一层是
            # 纵深防御：手工构造的 DTO、或将来别的调用方传进非 UUID 形态时，必须是
            # 领域 ValidationError(422)，**不能**是未捕获的 ValueError(500) ——
            # `/api/v1/chat` 是公开入参。
            try:
                resumeRunUuid = (
                    resumeRunId if isinstance(resumeRunId, uuid.UUID)
                    else uuid.UUID(str(resumeRunId))
                )
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValidationError(
                    f"resumeRunId 不是合法 UUID：{resumeRunId!r}"
                ) from exc
            adopted, startIndex = await persistence.adoptRunForResume(
                session, runId=resumeRunUuid, subQuestions=subQuestions,
                totalSteps=totalSteps,
            )
            if adopted is not None:
                # P1-03 V1.2：续跑恢复执行号（清掉本请求陈旧快照，步骤依赖重新采集）。
                recordExecution(
                    ExecutionSnapshot(
                        executionId=adopted.id,
                        datasourceId=dto.datasourceId,
                    )
                )
                return adopted, startIndex

        run = await self._openRun(
            session,
            sessionId=dto.sessionId,
            question=dto.question,
            modelId=dto.modelId,
            subQuestions=subQuestions,
            totalSteps=totalSteps,
            datasourceId=dto.datasourceId,
        )
        return run, 0

    async def _shouldSkipStep(self, index: int, startIndex: int) -> bool:
        """`index < startIndex` ⇒ 跳过执行（续跑：更早的步已 succeeded）。

        调用方**必须**照样 `completedCount += 1` —— 否则 `_closeRun` 的
        `runStatusFor` 会把「跳过的成功步」当未完成 ⇒ run 被误判 failed，用户看到
        续跑「又失败了」。前序步结果**不**回灌进 prompt（2026-09-28 诊断已证伪
        拆步产生步间数据依赖，见 memory qa-system-multistep-no-data-dependency）。
        """
        return index < startIndex

    async def _persistStepSuccess(
        self,
        session: AsyncSession,
        step: MultiStepStep,
        *,
        status: str = _STEP_STATUS_SUCCEEDED,
        sql: str | None = None,
        data: list | None = None,
        chartOption: dict | None = None,
        modelUsed: str | None = None,
        tokens: int = 0,
        cost: float = 0,
    ) -> None:
        if step is None:
            return
        await persistence.finishStep(
            session, step, status=status, sql=sql, data=data,
            chartOption=chartOption, modelUsed=modelUsed, tokens=tokens, cost=cost,
        )

    async def _persistStepFailure(
        self,
        session: AsyncSession,
        step: MultiStepStep,
        exc: Exception,
        *,
        run: MultiStepRun | None = None,
        tokens: int = 0,
        cost: float = 0,
    ) -> str:
        # spec §6.1：分类与落库解耦。kill switch 关掉时 `_openRun` 返回 None，
        # 调用方没有 step 行可传（只能传 None），但**仍然需要 kind** 去决定要不要
        # 重试 —— 故先分类，只在落库处短路。
        #
        # 缺这个守卫（`_persistStepSuccess` 早有同名守卫）会让 recordStepError 在
        # `step.attempt_count`（multi_step_persistence.recordStepError）抛 AttributeError，
        # 把原始的步错误顶掉：kill switch 一关，失败路径反而崩在守卫自身。
        # 单测里 recordStepError 被 mock，真会炸的是 `_recordStepFailure` 里
        # `updateRun(currentStepIdx=step.step_index)` 的 `step.step_index`
        # （本文件，函数名即锚点）—— 两处守卫缺一不可，别只钉一处。
        # 用函数名而非行号：行号会随本文件改动漂移（本条曾指 `:238`，实际早已移位）。
        kind = classifyStepError(exc)
        if step is None:
            return kind
        await self._recordStepFailure(
            session, step,
            message=f"{type(exc).__name__}: {exc}", kind=kind,
            run=run, tokens=tokens, cost=cost,
        )
        return kind

    async def _persistStepSoftFailure(
        self,
        session: AsyncSession,
        step: MultiStepStep,
        *,
        message: str,
        kind: str = ERROR_KIND_PERMANENT,
        run: MultiStepRun | None = None,
        tokens: int = 0,
        cost: float = 0,
    ) -> None:
        """软失败的记档入口：`_executeDataStep` **不抛异常**，失败被收敛成
        `sql=None` 的错误结果行 —— 但 spec §6.1 仍要求落 `last_error` /
        `last_error_kind` / `attempt_count`，故由调用方把错误文案交回。

        与 `_persistStepFailure`（异常入口）共用 `_recordStepFailure` 的记档体。

        分类默认 `permanent`：`_executeDataStep` 交给调用方的只有错误文案，异常
        本体在它内部就被折叠成字符串了，分类线索已丢。这也正是诚实的结论 ——
        真正值得自动重试的瞬态故障，`_executeDataStep` 内部的回灌重试已经重试过
        （`_runQueryWithRetry`）；能走到「软失败」说明重试没救回来，转人工是对的。
        """
        if step is None:
            return
        await self._recordStepFailure(
            session, step,
            message=message, kind=kind,
            run=run, tokens=tokens, cost=cost,
        )

    async def _recordStepFailure(
        self,
        session: AsyncSession,
        step: MultiStepStep,
        *,
        message: str,
        kind: str,
        run: MultiStepRun | None,
        tokens: int,
        cost: float,
    ) -> None:
        """硬失败与软失败共用的记档体（per-attempt 记录 + run 指针前置）。

        **run 状态保持 `running`** —— 与 `recordStepError` 的 per-attempt 语义一致：
        这一步的这次尝试失败了，但计划未必终止（后面的步照跑）。run 的终态只在
        真的收尾时由计划级收尾路径落（`_closeRun`），且 `status` 与 `finished_at`
        在**同一条 UPDATE** 里落下，不留给中间态任何落库窗口。

        这里只前置「进度指针」`current_step_idx`（spec §3：执行期「当前步索引」，
        失败时 = 该步 index），**不写** run 终态。曾经的实现反手
        `updateRun(status=RUN_STATUS_FAILED)`（不传 `finished`），把它落成
        `failed + finished_at IS NULL`；而循环中途 `_recordUsage` →
        `token_usage_service.recordUsage` 的 `commit()`（token_usage_service.py:58）
        会把该中间态持久化 ⇒ 仍在执行的 run 在库里已是 `failed`：并发续跑据此劫持
        活着的 run（`RESUMABLE_STATUSES` 只认 failed/partially_failed），清理任务
        两个分支都要求 `finished_at < cutoff` ⇒ 该行永不回收。
        """
        await persistence.recordStepError(
            session, step, message=message, kind=kind, tokens=tokens, cost=cost,
        )
        if run is not None:
            await persistence.updateRun(session, run, currentStepIdx=step.step_index)

    async def _recordHardFailure(
        self,
        session: AsyncSession,
        run: MultiStepRun | None,
        step: MultiStepStep,
        exc: Exception,
    ) -> None:
        """硬失败（`_executeDataStep` 抛出）的落库：分类 + per-attempt 错误 + failed 终态。

        非流式与流式共用。异常上携带的 `tokens_used` / `cost_used` 是该次失败尝试
        已花的用量（spec §6.2「每次重试 tokens_used / cost 累加」）；拿不到就记 0
        —— 拿不到说明确实没有可计费响应，**禁止**为了凑数传假值。
        """
        await self._persistStepFailure(
            session, step, exc, run=run,
            tokens=getattr(exc, "tokens_used", 0),
            cost=getattr(exc, "cost_used", 0.0),
        )
        # 落步的终态（spec §6.3 永久错误 → failed）。`_persistStepFailure` 只把步
        # 置为 running（per-attempt 语义），终态在此落一次。
        #
        # L1 线性计划没有「跳过步骤」语义（原来的 skipped 分支从未有过生产者），
        # 一律按普通 failed 处理。
        await persistence.finishStep(session, step, status=_STEP_STATUS_FAILED)

    async def _recordSoftFailure(
        self,
        session: AsyncSession,
        step: MultiStepStep,
        *,
        message: str,
        kind: str,
        run: MultiStepRun | None = None,
        tokens: int = 0,
        cost: float = 0,
    ) -> None:
        """软失败（`_executeDataStep` 返回 `sql=None`）的落库：记错误 + failed 终态。

        非流式与流式共用。与硬失败的差别只在入口：这里只有错误**文案**（异常本体
        在 `_executeDataStep` 内部已被折叠成字符串），故 `kind` 由调用方给出。
        用量只记一次 —— `finishStep` 也**累加** tokens/cost，两处都传就双记。
        """
        await self._persistStepSoftFailure(
            session, step, message=message, kind=kind, run=run,
            tokens=tokens, cost=cost,
        )
        await persistence.finishStep(session, step, status=_STEP_STATUS_FAILED)

    async def _closeRun(
        self,
        session: AsyncSession,
        run: MultiStepRun | None,
        *,
        status: str,
        completedSteps: int,
        currentStepIdx: int,
        errorSummary: str | None = None,
    ) -> None:
        if run is None:
            return
        await persistence.updateRun(
            session, run,
            status=status,
            completedSteps=completedSteps,
            currentStepIdx=currentStepIdx,
            errorSummary=errorSummary,
            finished=True,
        )

    async def _maybeCompressPriorSteps(
        self,
        session: AsyncSession,
        run: MultiStepRun | None,
        steps: list[MultiStepStep],
        *,
        nextStepIdx: int,
        maxInputTokens: int,
        injectionText: str,
    ) -> bool:
        """构造第 nextStepIdx 步 prompt 前调用。超阈值则压缩已成功步的 data。"""
        if run is None:
            return False
        estimated = estimatePromptTokens(injectionText)
        if not shouldCompress(estimated, maxInputTokens):
            return False

        compressedCount = 0
        for step in steps:
            if step.step_index >= nextStepIdx:
                break
            if step.status not in (_STEP_STATUS_SUCCEEDED, _STEP_STATUS_COMPRESSED):
                continue
            if step.data_compressed is not None:
                continue
            if not step.data:
                continue
            compressed = compressStepData(list(step.data))
            await persistence.finishStep(
                session, step, status=_STEP_STATUS_COMPRESSED
            )
            # `data_compressed` 同样是裸 JSONB 列。压缩器内部已归一过一次，这里在
            # 落库边界再兜一层：不依赖压缩器的内部纪律（否则它哪天漏归一一个值，
            # 炸的是落库语句，而不是压缩器自己）。
            step.data_compressed = jsonSafe(compressed)
            compressedCount += 1

        if compressedCount:
            await persistence.updateRun(
                session, run,
                compressedCount=(run.compressed_count or 0) + compressedCount,
            )
            logger.info("多步压缩：run=%s 压缩 %d 步（估算 %d > %.0f%% of %d）",
                        run.id, compressedCount, estimated, COMPRESS_THRESHOLD * 100, maxInputTokens)
        return compressedCount > 0


def runStatusFor(completed: int, total: int, anyFailed: bool) -> str:
    """run 终态判定（spec §4.2）。

    L1 线性计划没有「跳过步骤」语义：步骤要么执行并成功/失败，要么因前序失败
    提前终止；提前终止时 `completed < total` 也归为 failed。
    """
    if anyFailed:
        return RUN_STATUS_FAILED
    if completed >= total:
        return RUN_STATUS_SUCCEEDED
    return RUN_STATUS_FAILED


def _maxInputTokens(pipelineContext: Any) -> int:
    """当前选中模型配置的输入上限（token）。

    取不到时返回 0 —— `shouldCompress` 对 `maxInputTokens <= 0` 直接返回 False，
    即「读不到上限就不压缩」，不会把 0 当成「预算耗尽」而误触发压缩。

    **只认 `selected` 那一份配置**：`_PipelineContext.selected` 是路由器选中的
    `LlmConfig`（`max_input_tokens` 是它的列）。早先按
    `getattr(cfg, "selected", False)` 遍历 `configs` 的写法取不到任何值
    （`LlmConfig` 没有 `selected` 列）⇒ 恒返回 0 ⇒ 压缩永不触发（静默死码）。
    """
    selected = getattr(pipelineContext, "selected", None)
    return int(getattr(selected, "max_input_tokens", 0) or 0)

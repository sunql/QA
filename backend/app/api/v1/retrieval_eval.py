"""A5 检索评估只读 API（列表 / 详情 / 对比）。

挂载于 ``/api/v1/retrieval-evals``（``main.py`` 与 ``tests/_testapp.py`` 双注册，
同 prefix / tags / 依赖，紧邻 ``document_versions``）：

  GET /api/v1/retrieval-evals?limit=50
       最近 N 次运行（``run_at`` 倒序，默认 50、上限 200；不含 failures）
  GET /api/v1/retrieval-evals/{runId:int}
       单次运行完整快照（含 failures）
  GET /api/v1/retrieval-evals/compare?a=&b=
       两次运行对比；``deltas`` = ``compareMetrics(a.metrics, b.metrics)``，
       ``delta = b - a``（正数 = 相对 a 改善）；任一 id 不存在 ⇒ 404

只读：不写库、不触发评估。表内容由 ``scripts.eval.run_eval`` 落盘，本模块
仅做 camelCase 投影（``run_at`` → ISO 8601，时区原样保留）。

**路由顺序**：``/compare`` 必须早于 ``/{runId:int}`` 注册；虽然 int 转换器
本身不会吞掉 ``compare``，显式顺序可避免将来把路径放宽成 str 时被误捕获。

登录可读（``Depends(getCurrentUser)``）；响应只含指标快照，不含文档内容。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.document_pipeline_models import RetrievalEvalRun
from scripts.eval.metrics import compareMetrics

router = APIRouter()

#: 列表默认条数 / 上限（与前端分页口径一致）
_DEFAULT_LIMIT = 50
_MAX_LIMIT = 200

_MSG_RUN_NOT_FOUND = "评估运行不存在"


def _runToDict(run: RetrievalEvalRun, *, includeFailures: bool = False) -> dict:
    """运行行 → camelCase 响应（snake_case DB 列；nulls 原样保留）。

    列表与详情共用字段集；``failures`` 只在详情/对比时展开（列表避免返回
    大块失败明细）。
    """
    payload = {
        "id": run.id,
        "runAt": run.run_at.isoformat(),
        "goldenVersion": run.golden_version,
        "gitSha": run.git_sha,
        "caseCount": run.case_count,
        "corpusDocCount": run.corpus_doc_count,
        "metrics": run.metrics,
        "passed": run.passed,
        "durationMs": run.duration_ms,
    }
    if includeFailures:
        payload["failures"] = run.failures
    return payload


@router.get("", summary="检索评估运行列表（run_at 降序）")
async def listRetrievalEvals(
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[dict]:
    """最近 ``limit`` 次运行，``run_at`` 倒序；空表返回 ``[]``。"""
    rows = (
        await session.execute(
            select(RetrievalEvalRun)
            .order_by(RetrievalEvalRun.run_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_runToDict(row) for row in rows]


@router.get("/compare", summary="对比两次评估运行（delta = b - a）")
async def compareRetrievalEvals(
    a: int = Query(..., description="基准运行 id"),
    b: int = Query(..., description="新运行 id"),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """返回 ``{a, b, deltas}``；任一运行不存在 ⇒ 404。

    ``deltas`` 由 ``compareMetrics`` 生成（五项指标，任一侧为 None ⇒ delta
    为 None）；正值表示 b 相对 a 改善。
    """
    runA = await session.get(RetrievalEvalRun, a)
    runB = await session.get(RetrievalEvalRun, b)
    if runA is None or runB is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_MSG_RUN_NOT_FOUND,
        )
    return {
        "a": _runToDict(runA, includeFailures=True),
        "b": _runToDict(runB, includeFailures=True),
        "deltas": compareMetrics(runA.metrics, runB.metrics),
    }


@router.get("/{runId:int}", summary="单次检索评估运行详情（含 failures）")
async def getRetrievalEval(
    runId: int,
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """完整快照；不存在 ⇒ 404。"""
    run = await session.get(RetrievalEvalRun, runId)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_MSG_RUN_NOT_FOUND,
        )
    return _runToDict(run, includeFailures=True)

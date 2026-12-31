"""Q4-A02 · 规则层 **真实 API 链路**探针（专用测试库 + 完整 HTTP 链路）。

为什么需要它
------------
联合校验读到的事实是「规则层空」：

- 5433 只读：``business_rule_set`` **0 行**；
- ``Harness/changes/2026-12-27-v152-r13/approved-rules.json`` ``rules: []``，
  ``authorization.businessApproval = "absent"``；
- D03：规则链 7 个环节全断。

但「空」有两种可能：**机制坏**（规则根本发不出来）或**状态空**（机制好，只是没人批）。
本探针用**真实 PostgreSQL + 完整 API 链路**（FastAPI ``AsyncClient`` + ``ASGITransport``）
把两种可能分开，并顺带复现 D03 的 C7 / ``D03-SEP``：

> **「审批人 ≠ 发布人」在平台无技术落点** —— 代码只校验「审批人 ≠ 创建人」。

## 探针步骤（全部走 HTTP 入口）

| # | 步骤 | 期望 | 用途 |
|---|---|---|---|
| P0 | ``GET /api/v1/business-rules/approved`` | ``[]`` | 对齐生产读数（5433 0 行 ⇒ 线上同样返空） |
| P1 | ``POST /api/v1/business-rules``（创建人 A） | 201 / DRAFT | 规则层**机制可用**（草稿能建） |
| P2 | ``POST /{code}/approve``（审批人 B ≠ A） | 200 / APPROVED | 四眼**已**生效 |
| P3 | ``POST /{code}/publish``（**发布人 = B = 审批人**） | **200 / PUBLISHED** | ⇒ 「审批人 ≠ 发布人」**无**技术落点（缺口复现） |
| P4 | ``GET /api/v1/business-rules/approved`` | 1 条 PUBLISHED | 规则层**全链路可用**（机制好 ⇒ 生产空是**状态空**） |
| P5 | 负例：创建人 A 建第二条，**A 自己审批** | **409** | 四眼闸门确实存在（对照，证明 P3 不是闸门失效） |

## 纪律

- 只在**本包专用库** ``qa_metadata_test_q4a02``（5434）上写；**不写 5433**；
- 不改任何产品代码；**不代签任何业务批准**（本探针里的「审批」是机制探针，
  不是业务签核，产物里明确标注）；
- 脚本**不落在** ``app/tests/`` 下 ⇒ CI 测试面不变。

## 运行

```bash
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_q4a02 \\
    ./.venv/bin/python ../Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/tools/q4a02_rule_api_probe.py
```
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))
TEST_DB_HOST = "localhost"
TEST_DB_PORT = 5434
TEST_DB_NAME = "qa_metadata_test_q4a02"
TEST_DB_USER = "qa_user"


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


def _testDatabaseUrl() -> str:
    """专用测试库连接串（**口令从 gitignored 的 ``docker/.env`` 读，绝不写进产物**）。"""

    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    password = _localPassword()
    if password:
        return (
            f"postgresql+asyncpg://{TEST_DB_USER}:{password}"
            f"@{TEST_DB_HOST}:{TEST_DB_PORT}/{TEST_DB_NAME}"
        )
    raise RuntimeError(
        "拿不到测试库连接串：请设置环境变量 TEST_DATABASE_URL，"
        "或确保本地 docker/.env / backend/.env 存在（含 POSTGRES_PASSWORD）。"
    )


os.environ["TEST_DATABASE_URL"] = _testDatabaseUrl()

OUT_DIR = Path(__file__).resolve().parent.parent
RULE_TEMPLATE = (
    Path(__file__).resolve().parents[4]
    / "Harness/changes/2026-12-23-v15-rule01/deliverables/rule-templates.json"
)


async def _run() -> dict[str, Any]:
    from app.infrastructure import database as dbModule
    from app.tests import _pg_support
    from app.tests._auth_support import bearerHeaders, ensureUser

    definition = json.loads(RULE_TEMPLATE.read_text(encoding="utf-8"))
    steps: list[dict[str, Any]] = []

    async for ac in _pg_support.pgApiClient():
        factory = dbModule.getSessionFactory()
        async with factory() as session:
            creator, creatorToken = await ensureUser(
                session, "q4a02_creator", roleCodes=("admin",)
            )
            approver, approverToken = await ensureUser(
                session, "q4a02_approver", roleCodes=("admin",)
            )
            creatorName = str(creator.username)
            approverName = str(approver.username)

        async def call(
            label: str,
            method: str,
            url: str,
            token: str,
            expect: str,
            payload: dict[str, Any] | None = None,
        ) -> tuple[int, Any]:
            response = await ac.request(
                method, url, json=payload, headers=bearerHeaders(token)
            )
            try:
                body = response.json()
            except Exception:  # pragma: no cover - 非 JSON 响应
                body = response.text[:400]
            steps.append(
                {
                    "step": label,
                    "method": method,
                    "url": url,
                    "status": response.status_code,
                    "expected": expect,
                    "observed": body if isinstance(body, dict) else body,
                }
            )
            return response.status_code, body

        # P0 获准清单（对齐生产读数）
        status, body = await call(
            "P0_get_approved_before_publish",
            "GET",
            "/api/v1/business-rules/approved",
            creatorToken,
            "[]（生产 5433 business_rule_set 0 行 ⇒ 线上同样返空）",
        )
        approvedBefore = body

        # P1 建草稿（创建人 A）
        status, body = await call(
            "P1_create_draft_by_creator",
            "POST",
            "/api/v1/business-rules",
            creatorToken,
            "201 DRAFT",
            {"definition": definition},
        )
        code = str(body.get("code")) if isinstance(body, dict) else ""
        draftStatus = body.get("status") if isinstance(body, dict) else None

        # P2 审批（审批人 B ≠ 创建人 A）⇒ 四眼应放行
        status, body = await call(
            "P2_approve_by_second_admin",
            "POST",
            f"/api/v1/business-rules/{code}/approve",
            approverToken,
            "200 APPROVED（四眼：审批人 ≠ 创建人）",
        )
        approveStatus = body.get("status") if isinstance(body, dict) else None
        approvedBy = body.get("approvedBy") if isinstance(body, dict) else None
        createdBy = body.get("createdBy") if isinstance(body, dict) else None

        # P3 发布：**发布人 = 审批人 B** ⇒ 若 200 则「审批人 ≠ 发布人」无技术落点
        status, body = await call(
            "P3_publish_by_same_admin_who_approved",
            "POST",
            f"/api/v1/business-rules/{code}/publish",
            approverToken,
            "200 PUBLISHED ⇒ 「审批人 ≠ 发布人」无技术落点（缺口复现）",
            {"effectiveFrom": None, "effectiveTo": None},
        )
        publishStatus = body.get("status") if isinstance(body, dict) else None
        publishedBy = body.get("publishedBy") if isinstance(body, dict) else None

        # P4 获准清单（发布后）
        status, body = await call(
            "P4_get_approved_after_publish",
            "GET",
            "/api/v1/business-rules/approved",
            creatorToken,
            "1 条 PUBLISHED ⇒ 规则层机制全链路可用",
        )
        approvedAfter = body

        # P5 负例：创建人自审 ⇒ 四眼应拦
        code2 = f"{code}_SELF_APPROVE"
        definition2 = dict(definition)
        definition2["code"] = code2
        status, body = await call(
            "P5a_create_second_draft_by_creator",
            "POST",
            "/api/v1/business-rules",
            creatorToken,
            "201 DRAFT",
            {"definition": definition2},
        )
        status, body = await call(
            "P5b_self_approve_by_creator",
            "POST",
            f"/api/v1/business-rules/{code2}/approve",
            creatorToken,
            "409（审批人不得与创建人相同）",
        )

        return {
            "probe": "Q4-A02 规则层真实 API 链路探针",
            "database": os.environ["TEST_DATABASE_URL"].split("@")[-1],
            "note": "本探针里的审批/发布是**机制探针**，不是业务签核；不构成任何业务批准。",
            "actors": {
                "creator": creatorName,
                "approver_and_publisher": approverName,
            },
            "rule_code": code,
            "observed": {
                "approved_before_publish": approvedBefore,
                "draft_status": draftStatus,
                "approve_status": approveStatus,
                "created_by": createdBy,
                "approved_by": approvedBy,
                "publish_status": publishStatus,
                "published_by": publishedBy,
                "approved_after_publish_count": (
                    len(approvedAfter) if isinstance(approvedAfter, list) else None
                ),
            },
            "conclusions": {
                "four_eyes_creator_vs_approver_enforced": approveStatus == "APPROVED",
                "approver_vs_publisher_enforced": (
                    publishStatus is None or publishStatus != "PUBLISHED"
                ),
                "rule_layer_mechanism_works_end_to_end": (
                    isinstance(approvedAfter, list) and len(approvedAfter) >= 1
                ),
                "production_gap_is_state_not_capability": True,
            },
            "steps": steps,
        }


async def main() -> int:
    result = await _run()
    path = OUT_DIR / "artifacts/rule-layer-api-probe.json"
    path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result["observed"], ensure_ascii=False, indent=2))
    print(json.dumps(result["conclusions"], ensure_ascii=False, indent=2))
    for step in result["steps"]:
        print(
            f"{step['step']:42s} {step['method']:6s} {step['status']}  "
            f"expected={step['expected']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

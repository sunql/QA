#!/usr/bin/env python3
"""Q4-C05 · 隔离库合成数据（专用库 5434/qa_metadata_test_q4c05；只写本包专用库）。

本包核验（V01/V71/V75）所需的**脱敏合成会话**（真实落库，非 mock / 非前端伪造）：

1. `q4c05-chat-001`（channel=chat，owner=q4c05_admin）
   - 用户提问 + 助手回答（带 citations 引用 → /chat 答案卡「授权引用」区）。
   - 引用文档：DOC-784B23A7F7A5（采购与供应商控制程序.pdf，L1，合规制度文档）。
2. `q4c05-docqa-001`（channel=doc_qa，owner=q4c05_admin）
   - 文档问答回答 + citations（可高亮 OFFICE 文档 + blockIds/versionId）
   - 引用文档：SAMPLE-EVAL-001（1f479672…xlsx，L1，OFFICE，测试文档）
   - 供 V75「已授权文档预览 /preview 从测试文档进入并记录实际路由」。

幂等：按 session_id 先删后插。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import asyncpg

DSN = os.environ.get(
    "Q4C05_DSN",
    f"postgresql://qa_user:{os.environ.get('Q4C05_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c05",
)
OWNER = "q4c05_admin"


def _assert_test_dsn() -> None:
    if "qa_metadata_test_" not in DSN:
        raise SystemExit("拒绝执行：DSN 未指向测试库（必须含 qa_metadata_test_）。")


CHAT_SESSION = "q4c05-chat-001"
CHAT_Q = "采购与供应商控制程序里，供应商准入的审批环节有哪些要求？"
CHAT_A = (
    "根据《采购与供应商控制程序》[1]，供应商准入审批要求在准入前完成资质核验与现场评审，"
    "由采购部门提交准入申请，经质量、技术等相关部门会签后由授权审批人批准；"
    "未通过准入审批的供应商不得进入合格供方名录。相关控制活动见第 1 页。"
)

DOCQA_SESSION = "q4c05-docqa-001"
DOCQA_Q = "SAMPLE-EVAL-001：作业指导书 OP20 的适用车型与零件名称是什么？"
DOCQA_A = (
    "依据 SAMPLE-EVAL-001 的 OP20 工序页 [1]：适用车型与零件名称见表格首两行；"
    "该工序的列标题包含「适用车型」「零件名称」「材料/规格」。"
)


def chat_citations() -> list[dict]:
    return [
        {
            "id": 1,
            "document_id": "DOC-784B23A7F7A5",
            "document_name": "采购与供应商控制程序.pdf",
            "chunk_text": "供应商准入：采购部门提交准入申请，质量、技术等部门会签，授权审批人批准。",
            "score": 0.912,
            "versionId": 17,
            "pageNumber": 1,
            "sectionName": "供应商准入",
            "paragraphNo": 1,
            "blockIds": ["b_1_0001"],
        },
        {
            "id": 2,
            "document_id": "DOC-784B23A7F7A5",
            "document_name": "采购与供应商控制程序.pdf",
            "chunk_text": "未通过准入审批的供应商不得进入合格供方名录。",
            "score": 0.874,
            "versionId": 17,
            "pageNumber": 2,
            "sectionName": "合格供方管理",
            "paragraphNo": 3,
            "blockIds": [],
        },
    ]


def docqa_citations() -> list[dict]:
    return [
        {
            "id": 1,
            "document_id": "SAMPLE-EVAL-001",
            "document_name": "1f479672-4022-46b4-b75c-134cfe937609.xlsx",
            "chunk_text": (
                "## OP20\n| 适用车型 | 零件名称 | 材料/规格 |\n|---|---|---|\n| SX11 | 机罩铰链活动臂 | "
                "DC01 |\n"
            ),
            "score": 0.933,
            "versionId": 20,
            "parseRunId": None,
            "pageNumber": None,
            "sectionName": "OP20",
            "paragraphNo": 2,
            "blockIds": ["b_1_0001", "b_1_0002"],
        }
    ]


async def main() -> int:
    _assert_test_dsn()
    conn = await asyncpg.connect(DSN)
    try:
        for sid in (CHAT_SESSION, DOCQA_SESSION):
            await conn.execute("delete from session_message where session_id=$1", sid)

        # ---- 1) chat 渠道（V01 / V71）----
        await conn.execute(
            """
            insert into session_message
              (session_id, role, content, question, created_time, updated_time, channel, user_id, interrupted)
            values ($1, 'user', $2, $2, now() - interval '2 minutes', now() - interval '2 minutes', 'chat', $3, false)
            """,
            CHAT_SESSION,
            CHAT_Q,
            OWNER,
        )
        await conn.execute(
            """
            insert into session_message
              (session_id, role, content, question, created_time, updated_time, channel,
               citations, user_id, interrupted)
            values ($1, 'assistant', $2, $3, now() - interval '1 minute', now() - interval '1 minute',
                    'chat', $4::jsonb, $5, false)
            """,
            CHAT_SESSION,
            CHAT_A,
            CHAT_Q,
            json.dumps(chat_citations(), ensure_ascii=False),
            OWNER,
        )

        # ---- 2) doc_qa 渠道（V75 预览入口）----
        await conn.execute(
            """
            insert into session_message
              (session_id, role, content, question, created_time, updated_time, channel, user_id, interrupted)
            values ($1, 'user', $2, $2, now() - interval '2 minutes', now() - interval '2 minutes', 'doc_qa', $3, false)
            """,
            DOCQA_SESSION,
            DOCQA_Q,
            OWNER,
        )
        await conn.execute(
            """
            insert into session_message
              (session_id, role, content, question, created_time, updated_time, channel,
               citations, user_id, interrupted)
            values ($1, 'assistant', $2, $3, now() - interval '1 minute', now() - interval '1 minute',
                    'doc_qa', $4::jsonb, $5, false)
            """,
            DOCQA_SESSION,
            DOCQA_A,
            DOCQA_Q,
            json.dumps(docqa_citations(), ensure_ascii=False),
            OWNER,
        )

        rows = await conn.fetch(
            "select session_id, role, channel, user_id, (citations is not null) has_cit "
            "from session_message where session_id = any($1::text[]) order by id",
            [CHAT_SESSION, DOCQA_SESSION],
        )
        for r in rows:
            print(dict(r))
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

#!/usr/bin/env python3
"""V1.5.2 C4 · 由真实模型基线输出生成 ``modeling-trace.json``。

用法：
    python3 build_modeling_trace.py \
      --raw /tmp/v152_c4_baseline_run.out \
      --code-commit <40位提交号> \
      --out modeling-trace.json

⚠️ 真实运行数据来自 **隔离基线库的真实模型运行**（`baseline_run.py` 输出）；
其余字段是**契约与测试节点映射**（不写死任何伪造的运行号 / 指标）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

BASELINE_COMMIT = "a625768c4a7218edf1218608d3e6e5e6c5c1f316"


def extractPayload(text: str) -> dict[str, Any]:
    idx = text.rfind('\n{\n  "run"')
    if idx < 0:
        idx = text.find('{\n  "run"')
        if idx < 0:
            raise ValueError("输出里找不到 baseline JSON")
        start = idx
    else:
        start = idx + 1
    return json.loads(text[start:])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", required=True)
    parser.add_argument("--code-commit", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    payload = extractPayload(Path(args.raw).read_text(encoding="utf-8"))
    run = payload["run"]
    metrics = payload["metrics"]
    candidates = [
        {
            "id": item["id"],
            "candidateType": item["candidateType"],
            "targetKey": item["targetKey"],
            "status": item["status"],
            "invalidReason": item.get("invalidReason"),
        }
        for item in payload.get("candidates", [])
    ]
    trace = {
        "protocolVersion": "v152-ont08-modeling-trace/1.0",
        "package": "C4 · ONT-08 AI 建模发起、审阅与采纳（V1.5.2 第 2 批）",
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
        "baselineCommit": BASELINE_COMMIT,
        "codeCommit": args.code_commit,
        "environment": {
            "appEnv": "test",
            "database": "isolated test DB (qa_metadata_test_v152_c4 / baseline: qa_metadata_test_v152_c4_baseline)",
            "transport": "ASGI 完整 API 链路 + 真实 PostgreSQL（5434，qa-pg-a1）",
            "model": "本地 oMLX http://127.0.0.1:8888/v1 / Qwen4-35B-A3B-4bit",
            "migrationHead": "0233",
        },
        "flags": {
            "ENABLE_ONTOLOGY_MODELING": "true（测试内 monkeypatch；默认 false）",
            "ENABLE_KNOWLEDGE_DRAFT": "true（测试内 monkeypatch；默认 false）",
        },
        "roles": {
            "admin": "X-User-Id: ont08-admin（种子用户 ⇒ admin 角色 + dbUserId）",
            "reader": "X-User-Id: ont08-reader / X-User-Roles: user（建模读/写均 403）",
            "grantReader": "ont08-grant-reader（user；表授权服务层用例）",
        },
        "pr308": {
            "state": "merged-in-baseline",
            "commit": "f6556af3",
            "verified": [
                "管理员可发起（POST /runs → 201，运行列表可追踪）",
                "非管理员显式提示「AI 建模需要管理员权限」且按钮禁用（前端）",
                "接口拒绝非管理员：GET /candidates POST /runs POST /void 均 403",
            ],
        },
        "upstreamContracts": {
            "c1": {
                "protocolVersion": "v152-int02/1.0",
                "document": "Harness/changes/2026-12-27-v152-int-02/draft-contract.json",
                "consumed": "SEMANTIC_RELATION / REVOKED",
            },
            "b2": {
                "status": "pending-not-in-baseline-main",
                "document": "（B2 规则审阅协议未合入 a625768c；APP-02 增补版总控：规则候选等 B2 协议）",
                "ruleCandidateBehavior": "409 ONT08_EDIT_NOT_DRAFTABLE（details.candidateType=RULE, pendingPackage=RULE-01）",
            },
        },
        "dependencies": {
            "b2RuleReviewProtocol": "pending（规则候选等 B2 协议；当前 409 明确拒绝）",
            "c3R4SameBatchEndpoints": "pending（已发布类关系已测；同批新建类未生效不能作端点 ⇒ 422 UNKNOWN_CLASS；等 C3 R4 同批端点解析样本）",
            "c2R3ValidityTime": "pending（建模范围沿用既有 status/ai_context_enabled/密级；业务时点 validityAt 等 C2 R3）",
            "modelEndpoint": "本地 oMLX 127.0.0.1:8888 可用 ⇒ 已跑真实基线；不可用时按总控只签契约结果",
            "sharedServiceBoundary": "C4 只写候选适配；未改 draft_change_service.py / draft_manifest.py / draft_semantic_relation.py（按 C2→C3→C4 复核合入）",
            "app02AddendumControl": "docs/1220/QA_Harness_V1.5.2_Batch2_APP02/00_总控与派单顺序.md（2026-12-27）",
        },
        "candidateMapping": {
            "OBJECT": {"target": "C1 draft", "kind": "CLASS", "operation": "CREATE"},
            "PROPERTY": {"target": "C1 draft", "kind": "PROPERTY", "operation": "CREATE"},
            "DESCRIPTION": {
                "target": "C1 draft",
                "kind": "CLASS|PROPERTY",
                "operation": "UPDATE",
                "note": "目标须已生效；同批新建类不可（已知限制）",
            },
            "METRIC_LINK": {
                "target": "C1 draft",
                "kind": "DOCUMENT_RELATION",
                "operation": "CREATE",
            },
            "RELATION": {
                "target": "C1 draft",
                "kind": "SEMANTIC_RELATION",
                "operation": "CREATE",
                "payload": {
                    "sourceClassName": "sourceClass",
                    "targetClassName": "targetClass",
                    "relationType": "relationType",
                    "description": "description（可选）",
                },
                "contractRef": "consumerMapping.C4_ONT-08_modeling.RELATION_candidate",
            },
            "TERM": {
                "target": "term_dictionary pending review",
                "note": "映射到未生效类时延后绑定并把取舍写进事件备注",
            },
            "RULE": {
                "target": "B2 RULE-01 review (pending)",
                "httpStatus": 409,
                "code": "ONT08_EDIT_NOT_DRAFTABLE",
            },
        },
        "draftKeyConvention": "ont08-{candidateId}（一候选一草稿；接受只调 openDraft，不发布）",
        "realRun": {
            "runId": run.get("runId"),
            "scopeKey": run.get("scopeKey"),
            "status": run.get("status"),
            "modelVersion": "Qwen4-35B-A3B-4bit",
            "promptVersion": "ont08-modeling-v3",
            "candidateCount": run.get("candidateCount"),
            "invalidCount": run.get("invalidCount"),
            "promptTokens": run.get("promptTokens"),
            "completionTokens": run.get("completionTokens"),
            "cost": run.get("cost"),
            "elapsedMs": run.get("elapsedMs"),
            "truthVersion": metrics.get("truthVersion"),
            "adoptionRate": metrics.get("adoptionRate"),
            "decided": metrics.get("decided"),
            "adopted": metrics.get("adopted"),
            "byType": metrics.get("byType"),
            "candidates": candidates,
            "note": "首轮真实模型基线（非正式准确率）；未人工处置 ⇒ adoptionRate=null",
        },
        "failureSamples": {
            "relationUnknownEndpoint": {
                "request": "POST /api/v1/ontology-modeling/candidates/{id}/accept",
                "response": {"httpStatus": 422, "code": "UNKNOWN_CLASS"},
                "evidence": "test_v152_ont08_modeling.py::test_relation_candidate_without_live_endpoint_is_rejected",
            },
            "rulePendingB2": {
                "request": "POST /api/v1/ontology-modeling/candidates/{id}/accept",
                "response": {
                    "httpStatus": 409,
                    "code": "ONT08_EDIT_NOT_DRAFTABLE",
                    "candidateType": "RULE",
                    "pendingPackage": "RULE-01",
                },
                "evidence": "test_v152_ont08_modeling.py::test_rule_candidate_remains_blocked_pending_b2_review_contract",
            },
            "revokedDocumentCandidate": {
                "request": "GET /api/v1/ontology-modeling/candidates/{id}（文档过期后）",
                "response": {"httpStatus": 404},
                "evidence": "test_v152_ont08_modeling.py::test_revoked_document_candidate_becomes_invisible_through_api",
            },
            "nonAdmin": {
                "request": "POST /api/v1/ontology-modeling/runs | GET /runs | POST /candidates/void（user 角色）",
                "response": {"httpStatus": 403},
                "evidence": "test_v152_ont08_modeling.py::test_non_admin_cannot_start_list_or_void",
            },
            "missingModelConfig": {
                "request": "POST /api/v1/ontology-modeling/runs（无 active LlmConfig）",
                "response": {"httpStatus": 400, "message": "没有可用的模型配置，无法生成建模候选"},
                "evidence": "test_v152_ont08_modeling.py::test_missing_model_config_is_rejected_and_creates_no_run",
            },
            "modelTimeout": {
                "request": "POST /api/v1/ontology-modeling/runs（模型超时）",
                "response": {"httpStatus": 201, "runStatus": "FAILED", "errorDetail": "建模抽取调用模型失败：fake-model"},
                "retry": "第二次运行 SUCCEEDED，候选仅一条（不重复入库）",
                "evidence": "test_v152_ont08_modeling.py::test_model_timeout_records_failed_run_and_retry_does_not_duplicate",
            },
            "unparseableReplyMetering": {
                "request": "POST /api/v1/ontology-modeling/runs（非 JSON 回复）",
                "response": {
                    "runStatus": "FAILED",
                    "promptTokens": 120,
                    "completionTokens": 45,
                    "cost": "> 0（计量保留）",
                },
                "evidence": "test_v152_ont08_modeling.py::test_unparseable_reply_records_metering_and_retry_recovers",
            },
        },
        "crossSystemTrace": {
            "businessSample": {
                "corpus": "T_PO / T_PO_ITEM / T_SUPPLIER + PROC-POLICY-2026 / PROC-SUPPLIER-EVAL-2026（仅标识）",
                "truthVersion": metrics.get("truthVersion"),
                "scopeKey": run.get("scopeKey"),
                "runId": run.get("runId"),
            },
            "c1": {
                "success": {
                    "flow": "RELATION 候选 → POST accept → draftRef=ont08-{candidateId}",
                    "draftReadback": "GET /api/v1/knowledge-drafts/{draftRef} → items[0].kind=SEMANTIC_RELATION operation=CREATE",
                    "effectiveUnchanged": "ontology_relation / semantic_release / ontology_class 计数不变",
                    "evidence": [
                        "test_v15_ont08_modeling.py::test_relation_candidate_creates_semantic_relation_draft",
                        "test_v152_ont08_modeling.py::test_relation_candidate_accepts_with_c1_contract_and_draft_readback",
                    ],
                },
                "reject": "端点类未生效 → 422 UNKNOWN_CLASS；候选保持 PROPOSED、不建草稿行",
                "revoke": "POST /api/v1/knowledge-drafts/{draftRef}/revoke → 200 status=REVOKED（审计行保留）",
            },
            "b2": {
                "status": "pending",
                "request": "RULE 候选 accept",
                "response": "409 ONT08_EDIT_NOT_DRAFTABLE",
                "rerunCondition": "B2 审阅契约合入 main 后复跑 test_rule_candidate_* 并更新映射为审阅单号",
            },
            "a5": {
                "deliverables": ["candidate-score.csv", "modeling-trace.json"],
                "status": "delivered; receipt pending",
                "note": "首轮基线不是正式准确率；adoptionRate=null（未人工处置）",
            },
        },
    }
    Path(args.out).write_text(
        json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已写出 {args.out}（候选 {len(candidates)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

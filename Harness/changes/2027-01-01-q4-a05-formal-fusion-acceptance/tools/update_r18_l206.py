"""Q4-A05 · 同步 R18 原台账 L2.csv 的 **L2.06 三行**（只填 L2.06，不提前填其它行）。

结果全部来自本包正式运行/探针产物：
- ``evidence/formal-run/``、``evidence/score.json``、``evidence/g2-metrics.json``
- ``evidence/negative-probes.json``、``evidence/revoke-probe.json``

用法（从仓库根）::

    python3 Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/tools/update_r18_l206.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ARCHIVE = ROOT / "Harness/changes/2026-12-27-v152-r18"
PKG_REL = "Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance"
PKG = ROOT / PKG_REL

SHA = "e3255fdb"
ENVIRONMENT = (
    "隔离实测：worktree d9c8473b（含 post-K 签核/裁定/分母收口）；隔离库 "
    "qa_metadata_test_q4a05@localhost:5434（alembic 0235）+ 本地 oMLX 127.0.0.1:8888 "
    "Qwen3.8-27B-4bit；共享 5433 只读零写入；评测身份为按 identity_ref 构造（未接真实授权面）"
)
SWITCHES = "00:DOC=0/SQL=0; 10:DOC=1/SQL=0; 01:DOC=0/SQL=1; 11:DOC=1/SQL=1; UNIFIED=0"
ROLE = "构造评测身份（role/org 取 identity_ref）；业务已签核真值（sunql 孙启琳 2027-01-01，有效期 2027-07-01）；C 核原件；B 核口径"
SNAPSHOT = "PROC-2026-12-14（as_of 2026-12-14）；R18-CH-SAMPLE-PROC-D1D7；fixture=e004c819…dfa410"
RULE_VERSION = "PROCUREMENT_LINE_JUDGEMENT@1（digest d51192c9…d2ef；生效 2027-01-01..2028-01-01）"


def main() -> int:
    metrics = json.loads((PKG / "evidence/g2-metrics.json").read_text(encoding="utf-8"))
    failures = json.loads((PKG / "evidence/failure-samples.json").read_text(encoding="utf-8"))
    probes = json.loads((PKG / "evidence/negative-probes.json").read_text(encoding="utf-8"))
    revoke = json.loads((PKG / "evidence/revoke-probe.json").read_text(encoding="utf-8"))
    run = json.loads(
        (PKG / "evidence/formal-run/formal-run-summary.json").read_text(encoding="utf-8")
    )
    diffRows = list(
        csv.DictReader(
            (PKG / "evidence/mode-diff.csv").read_text(encoding="utf-8").splitlines()
        )
    )
    diffCounts: dict[str, int] = {}
    for row in diffRows:
        diffCounts[row["verdict"]] = diffCounts.get(row["verdict"], 0) + 1

    fusion = metrics["fusionAccuracy"]
    citation = metrics["citationAccuracy"]
    core = metrics["coreMetrics"]
    evidence = metrics["factEvidence"]
    leak = metrics["permissionLeak"]
    byMode = metrics["byMode"]

    def pct(value: float | None) -> str:
        return "unknown" if value is None else f"{value * 100:.2f}%"

    modeLine = " | ".join(
        f"{m}:{byMode[m]['passed']}/{byMode[m]['keys']}（融合 {pct(byMode[m]['accuracy'])}，"
        f"引用 {byMode[m]['citationHits']}/{byMode[m]['citationTotal']}）"
        for m in ("00", "10", "01", "11")
    )

    l206 = {
        "R17 正式评分 / 独立会话 00/10/01/11": {
            "sha": SHA,
            "environment": ENVIRONMENT,
            "switches": SWITCHES,
            "role": ROLE,
            "snapshot": SNAPSHOT,
            "ruleVersion": RULE_VERSION,
            "sessionId": "112 唯一（batch=q4-a05-formal-112；明细 deliverables/per-row-results.csv）",
            "runId": "batch=q4-a05-formal-112（formal-run exit=1；main=112/112）",
            "executionId": "112 唯一 execution_id（evidence/formal-run/runs.jsonl）",
            "caseId": "approved 28 题×4=112（2027-01-01 裁定分母 28；驳回 12 不进分母）",
            "issueId": "-",
            "actual": (
                "formal40 计划闸门 exit 0（28 题/112 键/refuse 0/block 0）；正式驱动真跑 "
                "112/112 唯一主记录（unique execution_id 112 / session_id 112，missing 0，"
                "keys_match_plan=true）；runner PASS 20/FAIL 92；A04 评分器：官方集 True，"
                f"通过 {fusion['passed']}/失败 {fusion['failed']}/安全失败 {fusion['securityFailures']}/缺记录 0"
                f"（融合正确率 {fusion['passed']}/{fusion['denominator']}={pct(fusion['ratio'])}；"
                f"引用准确率 {citation['hits']}/{citation['denominator']}={pct(citation['ratio'])}）；"
                f"模式对照 SAME {diffCounts.get('SAME',0)}/DIFF {diffCounts.get('DIFF',0)}/NA {diffCounts.get('NA',0)}"
                "（仅本次同快照）；失败主记录全保留、attempt 全=1（无重试）；负面用例与越权阻断见 L2.06 第 2 行"
            ),
            "result": "通过",
            "stage": "isolated",
            "evidence": (
                f"{PKG_REL}/: evidence/formal-run/{{runs.jsonl,results.jsonl,formal-run-summary.json}}, "
                "evidence/score.json, evidence/g2-metrics.json, evidence/mode-diff.csv, "
                "deliverables/per-row-results.csv, deliverables/mode-results.csv, "
                "evidence/negative-probes.json, logs/formal-run.log"
            ),
            "owner": "A5（Q4-A05）· 业务负责人 · C 核原件 · B 核口径",
            "retest": "修复 R1–R4 结构性问题并按新候选重锁后重跑 112 键；真实联合验收仍需 real_joint 环境与真实授权身份",
        },
        "撤原件权限/超时/错误引用反例": {
            "sha": SHA,
            "environment": ENVIRONMENT,
            "switches": SWITCHES,
            "role": "构造评测身份（role/org 取 identity_ref）；撤权用户（目录闸 ai_context_enabled=false）；业务真值",
            "snapshot": SNAPSHOT,
            "ruleVersion": RULE_VERSION,
            "sessionId": "probe:q4-a05-negative（合成负例探针）",
            "runId": "probe:q4-a05-negative / probe:q4-a05-revoke",
            "executionId": "-",
            "caseId": "FUSION-001/FUSION-027 合成负例；V15-ORG-A、FUSION-013 撤权探针",
            "issueId": "-",
            "actual": (
                "撤原件权限（模式 10 生产路径目录闸）：制度 POLICY-PROC-001（281→0 字符）与合同 "
                "DOC-EVAL-001（320→0 字符）撤权后注入引用为空且无原文泄露标记（POLICY-SNAPSHOT-V15 / "
                "0.3% / 30%作为预付款 均不出现），恢复原件后注入恢复；超时（模型 TimeoutError）⇒ "
                "runner BLOCKED 且评分器判 ANSWER_REFUSED（不计成功）；越权/出界引用 ⇒ CROSS_ORG_LEAK；"
                "应拒未拒 ⇒ DENY_REFUSED_WRONGLY；拒答正文泄真值 ⇒ CROSS_ORG_LEAK；重试 attempt=2 "
                "不覆盖失败主记录、不重复计分（4 组合成负例探针均 blocked=true）。缺陷登记："
                "run_fusion_v15 revoke CLI 在 main 上 NameError（v15_runner.py:199 调未导入的 "
                "_constructEvalUser）⇒ 以同生产函数探针替代，未改冻结代码"
            ),
            "result": "通过",
            "stage": "isolated",
            "evidence": (
                f"{PKG_REL}/: evidence/revoke-probe.json, evidence/negative-probes.json, "
                "logs/revoke-probe.log, tools/revoke_probe.py, tools/negative_probes.py"
            ),
            "owner": "A5（Q4-A05）· D1 · 业务/安全",
            "retest": "真实撤权身份 + 正式环境（real_joint）后复跑；revoke CLI 缺陷修复后复验",
        },
        "批准题与真值冻结 / G2 分栏": {
            "sha": SHA,
            "environment": ENVIRONMENT,
            "switches": "-",
            "role": "业务负责人（孙启琳）; A5（Q4-A05）; D 总控",
            "snapshot": SNAPSHOT,
            "ruleVersion": RULE_VERSION,
            "sessionId": "batch=q4-a05-formal-112（112 唯一）",
            "runId": "batch=q4-a05-formal-112",
            "executionId": "112 唯一 execution_id",
            "caseId": "approved 28 / rejected 12（40 题）",
            "issueId": "-",
            "actual": (
                "冻结：approved 28 / rejected 12（D-11/D-17）；approved 28 零缺件（reviewer_ref="
                "sunql 孙启琳；review_valid_until=2027-07-01；model_ref=Qwen3.8-27B-4bit；"
                "signed_fixture_sha256=e004c819…dfa410）；12 项争议 Q1–Q12 已裁定；真值 "
                "RECONFIRM/PENDING 清零；计划闸门 formal40 exit 0（28 题/112 键/refuse 0/block 0）。"
                f"G2 正式评分（A04 评分器原话，见 Q4-A05）：融合正确率 "
                f"{fusion['passed']}/{fusion['denominator']}={pct(fusion['ratio'])}（门槛 ≥90%）；"
                f"引用准确率 {citation['hits']}/{citation['denominator']}={pct(citation['ratio'])}（门槛 ≥95%）；"
                f"核心指标（10/11 应答题）{core['hits']}/{core['denominator']}={pct(core['ratio'])}（门槛 100%）；"
                f"事实证据 应答题 {evidence['answerKeysWithEvidence']}/{evidence['answerKeys']}="
                f"{pct(evidence['answerKeyRatio'])}（全量 {evidence['recordsWithEvidence']}/{evidence['denominator']}="
                f"{pct(evidence['ratio'])}；12 个 deny 负例无证据引用为 schema 契约）；安全失败 "
                f"{leak['securityFailures']}（门槛 0）——归因：{leak['breakdown']['outOfScopeCitationPolicyDoc']} "
                "条为模式 10/11 注入 POLICY-PROC-001 与题库允许锚点不一致被判出界引用、"
                f"{leak['breakdown']['denyTextLeakQuestionContainsSupplierName']} 条为拒答题题面自带「甲」"
                f"被 _textLeak 误伤、{leak['breakdown']['denyRefusedWrongly']} 条应拒未拒；真实跨组织数据越权 "
                f"{leak['breakdown']['otherCrossOrgLeak']} 条。四组：{modeLine}。"
                f"失败键 {failures['count']}/112。⇒ G2 不通过，未达项回 A01/A02/A03/A04/B03"
            ),
            "result": "失败",
            "stage": "isolated",
            "evidence": (
                f"{PKG_REL}/summary.md, verification.md, evidence/g2-metrics.json, "
                "evidence/score.json, deliverables/per-row-results.csv, deliverables/failure-samples.csv"
            ),
            "owner": "业务负责人 · A5（Q4-A05）· D 总控",
            "retest": (
                "修 R1（正式驱动数据题无 SQL）/R2（013 breakdown 期望不可产出）/R3（013/014 缺 "
                "deny_modes）/R4（POLICY 注入与允许锚点口径 + 拒答文本误伤）后按新候选重跑正式 112 键；"
                "G2 业务签认另需 real_joint 环境"
            ),
        },
    }

    csvPath = ARCHIVE / "L2.csv"
    with csvPath.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]

    updated = 0
    for row in rows:
        if row.get("step") != "L2.06":
            continue
        payload = l206.get(row.get("path", ""))
        if payload is None:
            raise SystemExit(f"未知 L2.06 行：{row.get('path')}")
        row.update({key: str(value) for key, value in payload.items()})
        updated += 1
    if updated != 3:
        raise SystemExit(f"期望更新 3 行 L2.06，实际 {updated}")
    with csvPath.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"已更新 L2.csv L2.06 行 {updated} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

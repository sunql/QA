"""Q4-D03 · 生成 deliverables/rule-chain-gap.csv（规则链现状与缺口）。

用 csv.writer 生成，避免手工 CSV 的列数漂移。
运行：python3 tools/gen_rule_chain_gap.py
"""

from __future__ import annotations

import csv
import pathlib

HEADER = [
    "环节",
    "现状（5433 实测 2026-12-31）",
    "现有承载（API / 载体）",
    "审批人是谁",
    "谁能批（角色）",
    "批准后落在哪",
    "怎么读回",
    "证据位置",
    "缺口",
    "阻断等级",
    "状态",
]

ROWS = [
    [
        "R1 规则从哪来（来源）",
        "**无**：`business_rule_set` 0 行；R13 `approved-rules.json` `rules: []`；`semantic_release` 9 行"
        "（3 ACTIVE / 2 DRAFT / 1 VALIDATED / 3 ARCHIVED）**无 approved_by / published_by / approved_at 字段**；"
        "`approval_task` 24 行 `subject_type` 全为 `workflow_instance`（工作流审批，**不是**业务规则审批）；"
        "`feature_rule` 4 行 / `data_layer_rule` 7 行（配置类，无批准字段）",
        "POST /api/v1/business-rules/from-candidate/{candidateId}（转 DRAFT，不审批不发布）；"
        "POST /api/v1/business-rules（建草稿）",
        "**无指定人**。已知唯一业务签署（孙启琳 2026-12-30，2/2）**范围被明确限定**为 "
        "`business_object.publishStatus` 多作用域派生口径，**不含**业务规则 A-12",
        "业务负责人（批准）+ **独立授权人**（≠创建人）+ 发布人（两人不得相同）",
        "`business_rule_set`（表已具备 `status` / `approved_by` / `published_by` / `approved_at` / "
        "`approved_digest` / `effective_from` / `effective_to` / `digest` 共 19 列）",
        "GET /api/v1/business-rules（列全部版本）＋ GET /api/v1/business-rules/{code}/review"
        "（审批发布结果 + 候选溯源 + 行级命中原因）＋ GET /api/v1/business-rules/approved（**只含 PUBLISHED**）",
        "artifacts/db-facts-probe.json#business_rule_set_rows / #semantic_release / #approval_task_subject_types；"
        "backend/app/api/v1/business_rules.py:80-108",
        "**没有一条可执行的「获准已发布业务规则」**；空表 + 无批准人字段的发布记录 + 工作流审批，"
        "三者都不能顶替规则批准",
        "硬阻断",
        "未批准（rules=[] / business_rule_set=0 行）",
    ],
    [
        "R2 谁来批（四眼）",
        "**平台无「独立授权人」角色码**：`roles` 仅 2 行（`admin` id=1 / `user` id=36）；"
        "`business_rule_set` 0 行 ⇒ 无「审批人」「发布人」实例",
        "POST /api/v1/business-rules/{code}/approve",
        "同上（**未书面指定**）",
        "**技术约束已存在**：`rule_catalog_service.py:296` 强制「审批人不得与创建人相同」（四眼）⇒ 需 "
        "**≥2 个可登录 admin 账号**；5433 admin 角色绑定 6 个账号（admin / adminuser / smoke4a_admin / "
        "smoke4a_reviewer / smoke_v12 / sunql）⇒ **技术上可满足**",
        "`business_rule_set.approved_by` + `approved_at`（审批时写）＋ `published_by` + `published_at`（发布时写）",
        "GET /api/v1/business-rules/{code}（读 approved_by / published_by / effective_from / effective_to）"
        "＋ GET /api/v1/business-rules/{code}/review",
        "backend/app/services/business_rule/rule_catalog_service.py:282-320（approve）＋ :325-390（publish）",
        "① 四眼**技术上**可满足（两个 admin 账号即可），但**业务侧「批准人 / 发布人」身份从未书面指定**；"
        "② 账号口令未交付；③ 审批与发布**未做身份分离**（同一人可先批后发，代码不禁止）—— "
        "任务书要求的「审批人 ≠ 发布人」是**新增约束**，当前**无落点**",
        "硬阻断",
        "未落地",
    ],
    [
        "R3 批完落在哪",
        "`business_rule_set` **0 行** ⇒ 无 DRAFT / APPROVED / PUBLISHED 任一状态的实际行；5434 本包隔离库同样 0 行",
        "POST /api/v1/business-rules/{code}/approve → POST /api/v1/business-rules/{code}/publish",
        "同上（**未书面指定**）",
        "同上（业务负责人 + 独立授权人 + 发布人）",
        "`business_rule_set`（`status`: DRAFT → APPROVED → PUBLISHED → ARCHIVED）＋ outbox 事件 "
        "`business_rule_set_updated`（payload 带 before/after + transition）＋ `notifyRuleChanged` 跨进程广播",
        "GET /api/v1/business-rules/{code}；GET /api/v1/business-rules/approved",
        "backend/app/services/business_rule/rule_catalog_service.py:282-390",
        "**没有一条规则行 ⇒ 「批完落在哪」目前只是契约，没有实物**",
        "硬阻断",
        "无实物",
    ],
    [
        "R4 怎么读回（已发布生效集）",
        "`GET /api/v1/business-rules/approved` 只返回 **PUBLISHED** 版本 ⇒ 现在返回 **空数组**",
        "R13 `approved-rules.json` 是评测侧消费口径（consumer: R17 run_fusion_v15 --approved-rules）；"
        "六字段：ruleCode / formalVersion / effectiveFromUtc / effectiveToUtc / approvedBy / source",
        "同上（**未书面指定**）",
        "同上（业务负责人 + 独立授权人 + 发布人）",
        "`approved-rules.json` 的 `rules[]`（R13 pending 明写：正式发布后从 "
        "`GET /api/v1/business-rules/approved` 取得并回填）",
        "GET /api/v1/business-rules/approved → 回填 approved-rules.json `rules[]` → R17 `run_fusion_v15 --approved-rules`",
        "Harness/changes/2026-12-27-v152-r13/approved-rules.json",
        "① 回填链路存在但**输入端为空**；② **空规则集不得放行**（负例见 design.md §4）；"
        "③ 空表期间 R17 规则相关变化**恒记 UNTRACEABLE（不判通过）** —— 既有口径，不因空表放宽",
        "硬阻断",
        "空集（rules=[]）",
    ],
    [
        "R5 规则六字段与有效期",
        "`business_rule_set` 有 `effective_from` / `effective_to`（**date 类型，不是 timestamp**）；"
        "`approved_digest` / `digest` 双摘要；`publish` 强制 `approved_digest == digest` 否则 409"
        "「审批后定义已变更，旧批准失效」；`_assertNoValidityOverlap` 强制同 code 已发布版本区间不得相交（左闭右开）",
        "POST /api/v1/business-rules/{code}/publish（body: effective_from / effective_to）",
        "同上（**未书面指定**）",
        "同上（业务负责人 + 独立授权人 + 发布人）",
        "`business_rule_set.effective_from` / `effective_to`（**UTC 日期，左闭右开**）＋ `approved_digest`＝发布时的 `digest`",
        "GET /api/v1/business-rules/{code}（effective_from / effective_to / digest）",
        "backend/app/services/business_rule/rule_catalog_service.py:368-370 ＋ :391-434（区间重叠闸门）",
        "① 六字段**载体齐全**（表列 + API）；② 缺**值** —— 没有一条规则填过有效期；"
        "③ 有效期是 **date**（无时分秒）⇒ 若合同要求时间戳精度需**书面确认口径**（**不得**由本包自行裁定）",
        "待补",
        "字段齐 / 值空",
    ],
    [
        "R6 规则可执行性（只有 PUBLISHED 可执行）",
        "`business_rule_set` 0 行 ⇒ 无可执行规则；`business_rule_registry` 无可加载版本；`approved-rules.json` rules=[]",
        "GET /api/v1/business-rules/{code}/evaluate（对一批事实求值，只判定不执行）；"
        "POST /api/v1/business-rules/{code}/trial（试算/回放，无业务副作用）；"
        "POST /api/v1/business-rules/{code}/rollback（撤销新版本激活、恢复前版）",
        "同上（**未书面指定**）",
        "同上（业务负责人 + 独立授权人 + 发布人）",
        "`business_rule_set.status = PUBLISHED` ＋ 有效期区间命中 + `approved_digest == digest`",
        "GET /api/v1/business-rules/{code}/evaluate；GET /api/v1/business-rules/approved",
        "backend/app/services/business_rule/rule_catalog_service.py:513-620",
        "① 「DRAFT/APPROVED 不可执行（404 或不可选）」这条负例**必须有一条真实草稿 + 已审批未发布的规则**才能测；"
        "② rollback 需**已发布**版本 ⇒ 同样无实物",
        "硬阻断",
        "无实物",
    ],
    [
        "R7 应用绑定（规则 → 隔离应用）",
        "`ai_application` 7 行（app_key **001~007**，active_version_id **全 NULL**）；`ai_application_grant` **0 行** ⇒ "
        "**无** procurement-readonly / production-plan-attainment 可绑定",
        "R18 L2 第 12 行要求「把已批准规则绑定到隔离应用」",
        "同上（**未书面指定**）",
        "业务负责人（应用授权）+ 平台管理员",
        "`ai_application_grant`（0 行）+ `ai_application.active_version_id`",
        "GET /api/v1/ai-applications（读授权与 active_version_id）",
        "artifacts/db-facts-probe.json#ai_application / #ai_application_grant_rows",
        "① 无可绑定应用（7 条测试应用全无激活版本、无授权行）；② 需**隔离应用**授权口径（发布负责人）",
        "硬阻断",
        "无可绑定应用",
    ],
]


def main() -> None:
    here = pathlib.Path(__file__).resolve().parent.parent
    out = here / "deliverables" / "rule-chain-gap.csv"
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(ROWS)
    print(f"written {out} rows={len(ROWS)} cols={len(HEADER)}")


if __name__ == "__main__":
    main()

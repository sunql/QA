"""D05 · 生成逐行实测表 CSV（14 行 D05 + 3 行 A05 待验）与 R18 风格台账副本。"""

from __future__ import annotations

import csv
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
DELIV = PKG / "deliverables"
DELIV.mkdir(parents=True, exist_ok=True)

COLS = ["序号", "责任包", "chainId", "step", "路径", "角色", "预期", "实测", "真实ID",
        "证据", "结果", "阶段", "缺口/说明", "责任/复核"]

ROWS = [
    [1, "Q4-D05", "R18-CH-L2-DISCOVERY", "L2.01", "/discovery-review -> AI 建模", "admin（建模管理员）",
     "管理员选已批准发现源及表真实发起建模；留模型/提示版本(ont08-modeling-v4)/runId/候选与来源；管理员可跟踪；失败可重试；普通用户重试同一请求无候选/403",
     "失败可重试成立：run#2（Qwen3.8-27B-4bit，endpoint 从宿主机不可达，FAILED，0 token）→ run#3（MiniMax-M3，120s 超时失败，FAILED）→ 同 scope 重试 run#4 SUCCEEDED：modelVersion=deepseek-chat，promptVersion=ont08-modeling-v4，tokens 12157/2928，cost 0.025218，13 条候选全部带 sourceRefs；补充 scope 选采购 6 表 run#5 SUCCEEDED：8276/7223，cost 0.031811，26 条候选（含 RULE #55）。管理员 GET /runs/4、/candidates?scopeKey 均 200 可跟踪。",
     "discovery_source#1（ACTIVE, owner=probe）；llm_config#1(deepseek-chat, active)；runs 2,3,4,5；scope f4771a1be9a0… / d401f4418e1a…；candidates #17-#29（13）、#30-#55（26）",
     "evidence/l2_01_modeling.json; evidence/l2_01_modeling_retry.json; evidence/l2_01_modeling_run2.json; logs/run_l2_01_modeling.log; logs/requests.jsonl",
     "通过", "isolated",
     "已批准发现源以用户 2027-01-01「授权都通过 admin 授权」前提 + 克隆库 discovery_source#1 ACTIVE 执行（无 A-06 单独纸面登记）；真实调用外部 https://api.deepseek.com/v1（凭据来自克隆 llm_config#1，非隔离模型）；两次成功 run 合计 cost 0.057029 USD；克隆 run#1 为 prompt v2，未用于顶替 v4",
     "D05 执行 / 复核 D08"],
    [2, "Q4-D05", "R18-CH-L2-DISCOVERY", "L2.01", "/discovery-review -> AI 建模（普通用户重试）", "ordinary-user（demo_procurement，role=user）",
     "普通用户重试同一请求：页面提示需管理员权限、无操作；接口 403 且不返回候选/来源",
     "普通用户 POST /ontology-modeling/runs(同 body) → 403 PERMISSION_DENIED（需 admin 角色），响应体无 candidate/sourceRefs/sourceIds/tableName；GET /runs、/candidates、/candidates/1、/runs/1 均 403；runs 计数 4→4 不变。界面：前端 ModelingPanel accessDenied 渲染 Alert（ontologyModeling.adminRequired=\"AI 建模需要管理员权限\" / adminRequiredDesc，zh-CN.ts:6121-6122）且「发起建模」按钮 disabled；vitest ontologyModelingRule 13 passed。",
     "demo_procurement(id=36, role=user)；POST /api/v1/ontology-modeling/runs；runs 4→4；前端 src/pages/discovery/ModelingPanel.tsx:395-403/457；zh-CN.ts:6121-6122",
     "evidence/l2_01_modeling.json; logs/run_l2_01_modeling.log; logs/vitest_ontologyModelingRule.log",
     "通过", "isolated",
     "接口实测通过；页面提示为前端源码核对 + 组件单测（13 passed），真实浏览器截图待 C5", "D05 执行 / C5 真实浏览器"],
    [3, "Q4-D05", "R18-CH-L2-ONTO", "L2.02", "/discovery-review 候选详情 -> /ontology?tab=drafts", "admin（建模/本体管理员）",
     "按类、属性、关系分组分别修改、驳回、重复采纳；候选与草稿双向可查；重复采纳不增单；草稿仍 DRAFT 不写生效表；生效类/关系/发布版本不变",
     "类：accept #34→200 draftRef=ont08-34；reject #17→200 REJECTED；merge #19→200 MERGED(mergedInto=class:GoodsReceipt)。属性：modify #42（改挂 live 类 DWD_BOM）→200 MODIFIED draftRef=ont08-42；reject #46→200 REJECTED。关系：accept #23→200 draftRef=ont08-23；reject #24→200 REJECTED。术语 accept #28→200 draftRef=term:20。重复采纳 #23→409 ONT08_CANDIDATE_NOT_PENDING，draftRows 3→3 不增单。读回：候选 status/draftRef ↔ 草稿 list/get 显示 sourceType=AI_MODELING sourceRef=candidate:<id>，草稿 status=DRAFT、candidateDigest=null、baseReleaseId=1；生效表不变：classes 249/live 234、relations 10、releases 9、active [1,2,21] 前后一致。真实候选 #25/#22/#26 初次 accept 因目标类已 tombstone(valid_to 非空) 被预检 UNKNOWN_CLASS 拒绝（已记录）。",
     "drafts ont08-34/ont08-23/ont08-42；candidates #34,#23,#42,#17,#19,#24,#46,#28；term:20；duplicate #23→409",
     "evidence/l2_02_candidates.json; evidence/l2_02_candidates_b.json; logs/run_l2_02_candidates*.log",
     "通过", "isolated",
     "属性候选无「目标类在生」样本：对真实候选 #42 走 modify 改挂 live 类 DWD_BOM（真实修改后接受）；克隆库 234 个 live 类、15 个 tombstone 类（含 DWD_ARRIVAL_NOTICE 等）为该库存量事实", "D05 执行"],
    [4, "Q4-D05", "R18-CH-L2-RULE", "L2.02", "/discovery-review RULE 候选 -> 转业务规则草稿", "admin（建模管理员）",
     "一条真实 RULE 候选转人工审阅：POST /api/v1/business-rules/from-candidate/{candidateId} 201 返回 draftRef=rule:CODE@N、status=DRAFT；候选 ACCEPTED+draftRef 与规则草稿双向可查；不自动审批/发布",
     "真实 v4 建模候选 #55（rule:PO_TOTAL_QTY_CHECK，definition 为合法决策表对象）→ POST /api/v1/business-rules/from-candidate/55 → 201 {candidateId:55,status:\"ACCEPTED\",draftRef:\"rule:PO_TOTAL_QTY_CHECK@1\"}；GET /business-rules/PO_TOTAL_QTY_CHECK → [v1 DRAFT, approvedBy/publishedBy/effective 皆 null]；GET /{code}/review → reviewLink 溯源 candidate#55/run#5；GET /candidates/55 → status ACCEPTED, draftRef=rule:PO_TOTAL_QTY_CHECK@1；/approved 不含该规则；重复提交 → 409 RULE_REVIEW_CANDIDATE_NOT_PENDING（events 保持2、rules 不增）；普通用户同端点 → 403。",
     "candidate #55(run#5)；rule PO_TOTAL_QTY_CHECK v1 DRAFT；draftRef=rule:PO_TOTAL_QTY_CHECK@1；cand55Events=2",
     "evidence/l2_02_and_12_rule.json; logs/run_l2_02_rule_chain.log",
     "通过", "isolated",
     "真实候选 #16 的 definition 为自然语言字符串 ⇒ 走 422 INVALID（非 201），见 #5；#55 为 v4 真实建模产出的合法定义", "D05 执行"],
    [5, "Q4-D05", "R18-CH-L2-RULE", "L2.02", "POST /api/v1/business-rules/from-candidate/{candidateId}（缺定义反例）", "admin",
     "缺定义 RULE 候选明确拒绝：界面禁用并写明原因+可重新发起建模；强制请求 422 RULE_REVIEW_DEFINITION_MISSING 且不生成草稿、候选保持 PROPOSED",
     "真实候选 #16（RULE）definition 为自然语言字符串 → from-candidate/16 → 422 {details.code:\"RULE_REVIEW_DEFINITION_INVALID\",candidateId:16}，无草稿生成，候选保持 PROPOSED draft_ref null；UNIT_MISMATCH_CHECK 规则列表 []。缺 definition（MISSING）的真实 RULE 候选未产出：v4 run#4/#5 唯一 RULE #55 的 definition 为合法对象 ⇒ MISSING 422 路径未实测（不得合成候选）。界面：ruleCandidate.ts inspectRuleDefinition=missing 时禁用按钮并提示 ruleConvertBlock.definitionMissing「规则定义缺失（模型没有给出 payload.definition）⇒ 请重新发起建模」+ regenerate 按钮（vitest 13 passed）。",
     "candidate #16（克隆真实候选，prompt v2）；from-candidate/16 → 422 INVALID；MISSING 素材=无",
     "evidence/l2_02_and_12_rule.json; logs/run_l2_02_rule_chain.log; logs/vitest_ontologyModelingRule.log; deliverables/l2-02-missing-definition-gap.md",
     "待验", "isolated",
     "缺口：无真实「缺 definition」RULE 候选（真实模型 v4 产出的是合法对象）；已实测 422 拒绝语义（INVALID 分支）与候选保持 PROPOSED/零草稿；MISSING 分支需真实建模产出缺定义候选后复测；责任：业务建模人员（来源批准）+ C 线（真实建模范围/提示）+ 环境方；补验条件见缺口单；禁止合成候选",
     "D05 登记 / 业务建模人员 + C 线"],
    [6, "Q4-D05", "R18-CH-L2-RULE", "L2.02", "/discovery-review RULE 候选普通接受", "admin; ordinary-user",
     "普通接受/修改对 RULE 仍 409 不能绕过规则审批且零写入；提示引导转业务规则草稿；普通用户 403 无候选",
     "admin accept #55/#16 → 409 details.code=ONT08_EDIT_NOT_DRAFTABLE，提示改用 from-candidate 专用动作（dedicatedAction）；admin modify #55/#16 → 409 同码；普通用户 accept/modify → 403 PERMISSION_DENIED，GET candidate → 403（响应无候选）。零写入读回：rules 1、drafts 0、cand16/55 status=PROPOSED、draft_ref=null、revision=1、events 1/1 前后逐项一致。",
     "candidates #55,#16；POST /ontology-modeling/candidates/{id}/accept|modify；零写入 before==after",
     "evidence/l2_02_and_12_rule.json; logs/run_l2_02_rule_chain.log",
     "通过", "isolated",
     "界面提示引导「转业务规则草稿」= ModelingRuleSection（源码 + vitest 13 passed）", "D05 执行"],
    [7, "Q4-D05", "R18-CH-L2-DISCOVERY", "L2.02", "/discovery-review 无真实可消费候选（契约结果登记）", "admin",
     "无真实可消费候选时只能签契约结果：记录缺口与责任人；不得以合成候选冒充真实候选；不假定已满足",
     "本次实测未使用任何合成候选：消费对象全部为真实数据——克隆自 5433 的真实候选 #1-#16 + 本包真实 v4 建模 run#4/#5 产出的 #17-#55（含 RULE #55 已转 DRAFT）；缺口如实登记：#5 缺 definition 素材（真实 v4 未产出）→ 待验 + 责任 + 补验条件；#1 的发现源书面批准以用户 2027-01-01 admin 授权前提执行（无单独 A-06 表单）。",
     "缺口台账 deliverables/l2-02-missing-definition-gap.md；真实候选来源 run#4/#5 + 克隆 #1-#16",
     "deliverables/l2-02-missing-definition-gap.md; deliverables/l2-d05-actual-table.csv",
     "通过", "isolated",
     "契约结果：不假定已满足；缺口与责任人已登记（业务建模人员 / C 线 / 环境方）", "D05 登记"],
    [8, "Q4-D05", "R18-CH-L2-ONTO", "L2.03", "/ontology 画布 -> /ontology?tab=drafts", "admin; reader（无权）",
     "从画布跳转 C5 草稿：合法入口落到正确 draftKey；来源未记录时 null 不按键前缀推断；草稿可回读；现行问答仍用旧版；无权 403 零写入",
     "画布四视图(graph/list/cards/tree)+节点详情 200；validate(CREATE_RELATION DIM_FACILITY SUPPLIES DIM_SUPPLIER) 200 ok；非法入口（不存在类）→409 零写入；合法入口 POST /ontology/canvas/drafts draft_key=ont08-canvas-d05-1 → 201；GET /knowledge-drafts/ont08-canvas-d05-1 → 200 status=DRAFT、sourceType=null、sourceRef=null（键以 ont08- 开头仍不从键前缀推断）、baseReleaseId=1、item SEMANTIC_RELATION CREATE payload 含 sourceClassName/targetClassName/relationType；普通用户 POST canvas/drafts → 403 零写入；生效版本不变：active [1,2,21]、classes 249、relations 10 前后一致（现行问答读 ACTIVE 快照）。",
     "draftKey ont08-canvas-d05-1；baseReleaseId=1；active release 1/2/21 未变；ordinary 403",
     "evidence/l2_03_canvas_drafts.json; logs/run_l2_03_canvas_drafts.log",
     "通过", "isolated",
     "画布→C5 跳转的「页面路由」由 API 读模型 draft_key 与前端路由约定核对（真实浏览器待 C5）", "D05 执行 / C5 浏览器"],
    [9, "Q4-D05", "R18-CH-L2-ONTO", "L2.03", "/ontology 导入模板 -> /ontology?tab=drafts", "admin（导入管理员）",
     "合法模板可回读和往返（同批两类一边）；TEMPLATE_IMPORT+previewDigest+baseReleaseId 可反查；重复提交零重复；缺行不删；发布只改快照；不同入口独立样本不重复写同一键",
     "内置模板 3 个可回读；合法模板（同批 2 类 Q4D05_TPL_CLASS_A/B + 1 关系 DIM_FACILITY SUPPLIES DIM_SUPPLIER）preview 200 classes added=2 relations added=1 baseReleaseId=25；apply 201 draftKey=q4d05-tpl-9-a status=DRAFT itemCount=3 (CLASS 2/SEMANTIC_RELATION 1)；草稿读回 sourceType=TEMPLATE_IMPORT sourceRef=previewDigest(1ee262b3…) baseReleaseId=25 + audit_log#27132 反查；重复 apply 200 created=false idempotent=true 同 key draftRows 9→9；同内容换 draftKey → 409 ONT09_PREFLIGHT_FAILED CROSS_DOMAIN_REFERENCE(otherDraftKey=q4d05-tpl-9-a，不重复写)；独立样本 q4d05-tpl-9-b → 201 独立草稿（不覆盖前批）；缺行 partial preview deletion.policy=none/wouldDelete=0/existingNotInTemplate.classes=235 无 deleted；approve 200；publish 200 releaseId=26 version=v2027-d05-9 manifestHash=f63a7f02… previous=25 投影 DOC/SEM=OK GRAPH/VECTOR=PENDING；draft→PUBLISHED releaseId=26；GET /knowledge-drafts?releaseId=26 反查该批；发布后快照含两新类，旧类未删；原模板再预览 classes/relations unchanged=2/1，再 apply 200 NO_CHANGES。",
     "drafts q4d05-tpl-9-a / q4d05-tpl-9-b；previewDigest 1ee262b3f0d5e012…；audit#27132；release 26(v2027-d05-9)",
     "evidence/l2_03_templates.json; evidence/l2_03_templates_roundtrip_after_publish.json; logs/run_l2_03_templates.log",
     "通过", "isolated",
     "注：/ontology/export 再预览因克隆 5433 存量脏编码（资产台账/资产类别/金额字段等 8 处 INVALID_CODE）含 errors，属存量数据质量问题，非本模板样本；已改用原模板再预览+NO_CHANGES 证明往返无重复", "D05 执行"],
    [10, "Q4-D05", "R18-CH-L2-ONTO", "L2.03", "/ontology?tab=drafts 预检与冲突样本", "admin; reader（无权）; 并发另一管理员",
     "增加 PROPERTY/JOIN、重复行、跨域端点：预检后制造修订冲突（STALE_REVISION/CROSS_DOMAIN_REFERENCE）或无权零写入；草稿可撤销；现行问答仍用旧版；JOIN 若属设计边界需书面结论（ONT09_JOIN_NOT_DRAFTABLE）",
     "preflight 合法 PROPERTY(DWD_BOM.L2D05_PREFLIGHT_OK) ok=true；STALE_REVISION（CLASS UPDATE targetId=live 类 + baseDigest=0*64）；CROSS_DOMAIN_REFERENCE（Q4D05_CROSS_CLASS 被 q4d05-open-a 占用 details.otherDraftKey）；同批重复行 DUPLICATE_CODE；JOIN 模板 preview 200 apply 409 ONT09_DRAFT_NOT_SUPPORTED details.unsupported[0].code=ONT09_JOIN_NOT_DRAFTABLE writesPerformed=0；草稿 q4d05-open-a revoke 200→group/item REVOKED，重复 revoke 200 幂等（行保留）；普通用户 POST /knowledge-drafts 403；生效版本/类/关系前后不变。JOIN 边界书面结论=Harness/changes/2026-12-27-v152-r15/C1-review.md：属设计边界（INT-02 草稿类型不含 JOIN，显式拒绝不静默丢弃，既有 /ontology/joins 维护）。",
     "q4d05-open-a(REVOKED)；preflight STALE_REVISION/CROSS_DOMAIN_REFERENCE/DUPLICATE_CODE；JOIN apply 409",
     "evidence/l2_03_canvas_drafts.json; logs/run_l2_03_canvas_drafts.log; Harness/changes/2026-12-27-v152-r15/C1-review.md",
     "通过", "isolated",
     "并发管理员冲突以「另开草稿占用同码」的真实预检证明；未使用真实并发会话（锁竞争已有集成测试覆盖）", "D05 执行"],
    [11, "Q4-D05", "R18-CH-L2-ONTO", "L2.04", "/ontology?tab=drafts -> /semantic-release（本体批准发布）", "admin（本体审批/发布）",
     "C5 以真实草稿键批准并发布本体：卡片/列表/树/画布同一稳定键与有效期；批准绑定摘要且 ACTIVE 不变直到发布；四投影状态分列（发布≠投影全成功）；查询版本/引用一致",
     "未审批发布 → 409；草稿 ont08-35（真实候选 #35 修改后接受）：approve 200 group=APPROVED items candidateDigest=355328e4…（reviewedBy=admin），此刻 ACTIVE 仍 id=1 不变；publish {version:\"v2027-d05-11\"} → 200 {releaseId:25,previousReleaseId:1,manifestHash:528be5ce…}；四投影分列 DOCUMENT_RELATION=OK/SEMANTIC_RELATION=OK/GRAPH=PENDING/VECTOR=PENDING；GET /semantic/releases/25 status=ACTIVE manifestHash=528be5ce…；GET /semantic/releases/active→25；GET /knowledge-drafts?releaseId=25→[ont08-35 PUBLISHED 25]；四视图 cards/list/tree/graph 均含同一键 class:PurchaseOrderLine；节点详情 objectKey=class:PurchaseOrderLine baseDigest=661b8fe6…；类行 id=250 sourceTable=DWD_PURCHASE_ORDER_DTL validFrom=2027-01-01T03:47:21Z validTo=null。",
     "draft ont08-35；candidate #35(MODIFIED)；release 25(v2027-d05-11, hash 528be5ce…); class PurchaseOrderLine id=250；candidateDigest 355328e4…",
     "evidence/l2_04_publish_draft_b.json; logs/run_l2_04_publish_11b.log",
     "通过", "isolated",
     "首次尝试草稿 ont08-34（真实候选 #34）发布被 422 拒绝：manifest objectType=ENTITY 不在契约枚举 ⇒ 产品缺陷登记 deliverables/defect-ont08-objecttype-preflight-gap.md；#35 经审阅阶段修改 objectType=Transaction 后全链路通过；真实浏览器 C5 待验", "D05 执行 / C1+C4 缺陷"],
    [12, "Q4-D05", "R18-CH-L2-RULE", "L2.04", "B2 规则审阅 -> 发布 -> 绑定隔离应用", "admin(创建) -> sunql(审批≠创建人) -> platuser(发布) -> 普通用户查询",
     "另一人在 B2 审阅规则并按顺序发布；规则仅 PUBLISHED 可执行（DRAFT/APPROVED 404 或不可选）；把已批准规则绑定到隔离应用；核投影及查询版本；命中规则边界样本（D2 当天不逾期/D1 逾期）有可解释变化，对照样本不变",
     "规则链：未审批发布 409；创建人 admin 自批 409（四眼）；sunql 审批 200 APPROVED；platuser 发布 200 PUBLISHED effective 2027-01-01..2028-01-01 digest 0e18e02f…；DRAFT/APPROVED evaluate(默认执行路径) 404（PO_TOTAL_QTY_CHECK DRAFT/APPROVED；Q4D05_ORDER_CHECK APPROVED）；设计器目录只列 PUBLISHED（Q4D05_ORDER_CHECK APPROVED 不可选）；approved 列表=PO_TOTAL_QTY_CHECK v1 + PROCUREMENT_LINE_JUDGEMENT v1。应用绑定：q4d05-isolated-procurement / -norule 两应用 create 201+grant 201+version 201+validate valid=true+publish 200；rules.items=[{code:PROCUREMENT_LINE_JUDGEMENT,version:1}]；普通用户 demo_procurement 查询 org A：规则应用 overdueQty=60/overdueLines=2 rows D1,D6，ruleCode=PROCUREMENT_LINE_JUDGEMENT ruleVersion=1，ruleEvaluation(D1 OVERDUE/overdue、D2 DUE_TODAY/due-today 不逾期、D3 SETTLED、D4 MISSING_DATE、D6 OVERDUE、D7 CLOSED_EXCLUDED)、runContract ruleCode/version 一致；无规则对照应用同 60/2 且无规则字段（对照不变）。直调规则求值同结论（D2=DUE_TODAY，D1=OVERDUE）。",
     "rule PO_TOTAL_QTY_CHECK v1 digest 0e18e02fdd5b…；PROCUREMENT_LINE_JUDGEMENT v1 digest d51192c9…；apps q4d05-isolated-procurement(-norule)；manifest rules.items；D1=A:PO01:10 D2=A:PO01:20",
     "evidence/l2_02_and_12_rule.json; evidence/l2_04_app_binding.json; evidence/rule_rollback_and_lock.json; logs/run_l2_04_app_binding_12.log",
     "通过", "isolated",
     "规则回滚演练（隔离规则 PO_TOTAL_QTY_CHECK v1→v2→rollback）：回滚后默认执行取 v1（v2 ARCHIVED）；回滚把 v1 effectiveTo 置 null（观察到的实现行为，登记 concern）；正式规则 PROCUREMENT_LINE_JUDGEMENT v1 未动（effective 2027-01-01..2028-01-01, digest d51192c9…）；应用查询为隔离样本 D1-D7（SAMPLE 链固定 2026-12-14）", "D05 执行 / B2+C1"],
    [13, "Q4-D05", "R18-CH-L2-ONTO", "L2.05", "同身份起点/终点查询 -> PDF 页区/Excel 单元格", "同一真实身份 l2_reader（restricted_access=true）",
     "同一身份在起点与终点查询并回查 PDF 页区、Excel 单元格；核对旧版/发布版/恢复版的行键、引用、版本和缓存；无重复关系",
     "同一身份 l2_reader 起点（发布前）与终点（恢复后）均 200：DOC-EVAL-002(PDF, catalog 288, version 31, run 16) 1 block locator page=1/paragraphNo=1；DOC-EVAL-047(XLSX, catalog 375, version 126, run 110) 5 blocks sheet=报价明细 cellRange A1:E3/A2:E2/A3:E3/…；逐块 locators 与 versions(id/versionNo/status) 起点=终点（pdf/excel LocatorsSame=true, VersionsSame=true）；普通用户 demo_procurement 读 L2 文档 403（起终一致）；画布节点 DWD_BOM baseDigest beb230ed… 起终一致；版本行键：旧版 release#1(v-p2-d12, 4d468986…, 37 类) vs 发布版 #25(528be5ce…, 38 类 +PurchaseOrderLine)/#26(f63a7f02…, 40 类 +TPL A/B) vs 恢复版 #29(f769cfe0… == #27, 67 类, R14_CLASS_A live, R14_CLASS_B validTo 非空)；无重复关系：ontology_relation 11 行、重复三元组 0；doc_entity_relation 5、evidence 6519 未变；缓存：恢复后同进程立即读到 active=29。",
     "l2_reader(id=1001)；DOC-EVAL-002 catalog 288/ver 31/run 16 block b_1_0001；DOC-EVAL-047 catalog 375/ver 126/run 110 blocks b_1_0001-5；releases 1,25,26,27,28,29",
     "evidence/l2_05_restore_and_recheck.json; evidence/l2_05_13_final.json; logs/run_l2_05_13_recheck.log",
     "通过", "isolated",
     "跨面「真实浏览器」与投影到真实 Neo4j/Milvus 待 C5/隔离实例；canvas list total 234→238 由 +PurchaseOrderLine、+TPL A/B、+R14_CLASS_A 解释", "D05 执行 / C5"],
    [14, "Q4-D05", "R18-CH-L2-ONTO", "L2.05", "恢复前一版本并重放投影两次", "admin（发布负责人）",
     "恢复前一版本（副本式保留历史）；重放投影两次不重复、不覆盖后续批次；旧版/发布版/恢复版行键、引用、版本、缓存可核对；R3 未签时历史断言保持待验",
     "负例：回滚到 v1 快照 #25/#1 → 409（manifest schema v1≠v2 契约拒绝）；回滚到非直接前驱 #23（当前 active #28 base=#27）→ 409 ROLLBACK_BLOCKED_BY_NEWER_RELEASE（不覆盖后续批次）。正例：activate v2 基线 #23 → 草稿 q4d05-r14c-c(C类) publish→#27、q4d05-r14c-d(D类) publish→#28(base 27)；POST /semantic/releases/27/rollback {version:\"v2027-d05-rb-14\"} → 200 新副本 #29 ACTIVE manifestHash=f769cfe0… == #27；#28→ARCHIVED；历史 14 行全保留不删；治理恢复：#28 新增类 R14_CLASS_B 软删(validTo 2027-01-01T03:49:45.948Z)，R14_CLASS_A 保持 live。重放投影两次 [DOCUMENT_RELATION,SEMANTIC_RELATION]：attempts 1→2、status=OK、sourceDigest 一致；release_projection_state 每 (release,target) 唯一（#29: DOC/SEM attempts=2 OK、GRAPH/VECTOR PENDING attempts=0）；ontology_relation 重复三元组 0；缓存同进程读 active=#29。",
     "releases #23(基线),#27,#28,#29(v2027-d05-rb-14)；draft q4d05-r14c-c/-d；rollback 409 负例详情；projection rows #29",
     "evidence/l2_05_restore_and_recheck.json; evidence/l2_05_restore_14c.json; logs/run_l2_05_restore_14c.log; logs/run_l2_05_restore_14.log",
     "通过", "isolated",
     "R3 有效期统一裁决未签 ⇒ 历史有效期边界断言保持待验（不代签，见 Harness/changes/2026-12-27-v152-ont-07/r3-validity.md）；GRAPH/VECTOR 投影未重放（共享 Neo4j:7688/Milvus:19530 可达，遵守隔离红线未写入 ⇒ 真实图/向量重放待隔离实例）；真实浏览器跨面待 C5",
     "D05 执行 / C1+C5；R3 签署待法务/业务"],
    [15, "Q4-A05", "R18-CH-L2-EVAL", "L2.06", "R17 正式评分 / 独立会话 00/10/01/11", "A5 运行账号; 业务批准真值; C 核原件; B 核口径",
     "冻结批准题与真值版本 → 00/10/01/11 独立会话 40×4=160 条唯一结果；失败不删；重试不重复计分；交模式差异与分母",
     "未执行（归属 Q4-A05，本包不代签；无正式运行号预填）", "—", "—", "待验", "—",
     "留 A05 正式成绩；本包只交规则/语义/来源版本与证据（见 deliverables/handoff-a05-d06-d08.md）", "A05"],
    [16, "Q4-A05", "R18-CH-L2-EVAL", "L2.06", "撤原件权限/超时/错误引用反例", "A5 运行账号; 撤权用户; 业务真值",
     "失权 / 超时 / 错误引用能阻断且不泄露；失败保留；重试不重复计分；越权 0",
     "未执行（归属 Q4-A05，本包不代签；无正式运行号预填）", "—", "—", "待验", "—",
     "留 A05 正式成绩；依赖 ≥L2 身份与撤权窗口（l2_reader 已存在 restricted_access=true，可复用于 A05）", "A05"],
    [17, "Q4-A05", "R18-CH-L2-EVAL", "L2.06", "批准题与真值冻结 / G2 分栏", "业务负责人; A5; D 总控",
     "冻结批准题与真值版本；L2 技术通过与 G2 正式评分分别判定；未批准不得签通过；记录未达项与分母",
     "未执行（归属 Q4-A05，本包不代签；无正式运行号预填）", "—", "—", "待验", "—",
     "留 A05 正式成绩；正式分母 28 题（D-11/D-17 驳回 12 题）、approved-rules.json rules[] 1 条已回填（PROCUREMENT_LINE_JUDGEMENT v1）", "A05"],
]

with (DELIV / "l2-d05-actual-table.csv").open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(COLS)
    w.writerows(ROWS)

# ---- R18 风格台账副本（17 行；D05 为 actual/result；A05 保持待验不预填运行号）----
LEDGER_COLS = ["chainId", "path", "step", "sha", "environment", "switches", "role",
               "snapshot", "appKey", "versionNo", "semanticRelease", "ruleVersion",
               "sessionId", "runId", "executionId", "caseId", "issueId", "expected",
               "actual", "result", "stage", "evidence", "owner", "retest"]
SHA = "e09012c1"
ENV = ("隔离实测：5434/qa_metadata_test_q4d05（5433 只读克隆） + ASGI 完整 API 链路 + 真实 DB 身份；"
       "共享 5433 零写入（前后逐项一致）")
SW = "ENABLE_ONTOLOGY_MODELING=true; ENABLE_KNOWLEDGE_DRAFT=true; ENABLE_SEMANTIC_RELEASE=true; ENABLE_AI_APPLICATIONS=true"
ledger = []
for row in ROWS:
    idx, pkg, chain, step, path, role, expected, actual, ids, ev, result, stage, note, owner = row
    ledger.append([chain, path, step, SHA, ENV, SW, role, "R18-CH-SAMPLE-PROC-D1D7", "-", "-", "-",
                   "-", "-", "-", "-", f"Q4-D05-{idx:02d}", "-", expected, actual, result,
                   stage if stage != "-" else "待验", ev, owner, note])
with (DELIV / "l2-d05-r18-ledger-17rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(LEDGER_COLS)
    w.writerows(ledger)

print("wrote l2-d05-actual-table.csv rows=", len(ROWS),
      "; l2-d05-r18-ledger-17rows.csv rows=", len(ledger))
counts = {}
for r in ROWS:
    counts[r[10]] = counts.get(r[10], 0) + 1
print("result counts:", counts)

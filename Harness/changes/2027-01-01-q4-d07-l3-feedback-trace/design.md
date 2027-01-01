# Q4-D07 · design ｜ L3 反馈、复测与问题双向追踪

## 1　目标与原则

1. **真实机制、真实 ID**：所有链路起点（错答样本、反馈、案件、质量问题、重放、审批发布）均经真实 API 链路与真实 PostgreSQL 生成；**不预拼假 ID、不手工插入/修改质量问题台账**。
2. **隔离副本注入必须标注**：缺自然错答 → 在隔离库副本注入已知映射错误（`ai_application_dataset_row.A:PO02:10` receipts 60→10），标注副本与差异、不改业务源、**不计入正式评分**。
3. **只做证据为主、缺陷最小修复**：发现缺陷先复现；能最小修复且不破坏契约的（规则版本 diff 参数名）最小修复 + 回归测试；牵涉设计缺口的（`answer:<executionId>` 问题无生产链路）只复现登记、保留失败行。
4. **不代签**：J07/J08、外部告警、恢复窗口、业务签认、G1–G5 全部单列待验，不混入通过数。
5. **共享 5433 零写入**；证据脱敏（无 JWT / API key / 口令）。

## 2　14 行 → 真实机制映射

| 行 | 条款 | 机制 / 输入 | 预期 | 实测要点 | 结果 |
|---|---|---|---|---|---|
| 1 | L3.01 错答样本 | 隔离副本注入 + `POST /ai-applications/procurement-readonly/query`（真实应用 v1 + 规则 v1） | 可复现错答 + 原题/真值/runId/executionId/行键/版本 | 错答 3 行 110（多 `A:PO02:10`）vs 真值 2 行 60；注入差异留档 | 通过 |
| 2 | L3.01 反馈幂等 | `POST /answer-feedback` ×2（普通用户 Bearer）→ `POST /ops-feedback/ingest` ×2 | 2 反馈 → 1 案；case 关联执行号；无越权写 | case 1 / feedback 1；非 admin 写 403；自报 actor 422 | 通过 |
| 3 | L3.02 trace→台账 | `GET /cases/1/trace` → `GET /governance/quality/issues?objectKey=answer:<exec>&versionKey=exec:<exec>` | case→feedback→execution→run；台账可定位原对象/版本/规则 | trace 标识全通；台账 **空集**（无 `answer:<executionId>` 问题生产者） | **失败（D-Q4D07-01）** |
| 4 | L3.02 异版本 / 确认 | `classifyIssueLink`（POSSIBLE/versionMatch）+ `POST /issues/{id}/confirm-link` | 异版本仅 POSSIBLE；可核才写 CONFIRMED（否则 404/422） | 负例 403/404/422 + 零写入通过；正向无 answer 问题可测 | **失败（D-Q4D07-01）** |
| 5 | L3.02 缺失/越权 | 非 admin trace、缺失案件、跨部门过滤/详情/summary | 403/404/空集；无标题/版本/回链 | 全通过；同部门可见且回链精确 | 通过 |
| 6 | L3.03 /status + 扫描 | `GET /system/status`（真实 + 进程内超时注入）、`GET /ops-health/report`、`POST /governance/quality/scan` ×4（A 正常 / B 故障注入 / C 恢复 / D 重复） | 未知不记零/不关单；七类正反；同键去重 | ERROR 类不关单；10 条正反对照；443 键唯一；重复扫描 created=0 | 通过 |
| 7 | L3.03 指派维护者 | `POST /issues/{id}/acknowledge?responsibleUser=` ×4 域；`POST /cases/1/attribution` | 四类维护者落库显示；非 admin 403；不默认归错数据 | 4 类指派落库；attribution 默认 null、非法 422 | 通过 |
| 8 | L3.04 修订/审批/发布 | `POST/PUT/approve/publish /business-rules` + `GET /{code}/diff` | 版本/审批人/发布时间；403 零写入；差异可查 | 规则 `D07_FEEDBACK_FIX_RULE` v1→v2→v3；diff 端点修复前 500（D-Q4D07-02）→修复后 200 | 通过（含最小修复） |
| 9 | L3.04 复检 + 重放 | `resolve`/`recheck` + 恢复副本行 + 新会话 `query` + `POST /cases/1/replay` + `recheck` | 仍错保持开放；新 runId/executionId；原答案不覆盖；双通过才关 | STILL_HIT→IN_PROGRESS；重放 2 行 60；原结果哈希不变；NOT_HIT 关单；重放案件 2 | 通过 |
| 10 | L3.05 双向导航/审计 | `trace.navigation.backLink`、详情 `sourceRun/backLink`、事件流水；前端 vitest | 刷新/后退/深链参数不丢；审计可复核 | 回链参数/深链/组件测试 57 passed；问题→原运行不可达（`sourceRun=None`） | **失败（D-Q4D07-01）** |
| 11 | L3.05 复发/计量 | DQ 评分 40→100→40 + 扫描；重复反馈/读历史；ops-metrics 执行事实 | REOPENED 保留历史；运行次数不变；重放独立计量 | 同一 issueId REOPENED（事件保留）；runs 5→5；独立 executionId/runId | 通过 |
| 12 | L3.06 越权/撤权 | org B 跨部门；真实 Bearer 会话吊销；导出；重放 | 403/404/空集；撤权后拒绝；无泄露 | orgB 仅见 2；撤权后 7 端点全 401；导出不含他人执行 | 通过 |
| 13 | L3.06 未知/无主/J07-J08 | ops-health unknown；owner NULL 问题；非 admin 访问/认领 | 未知不误报正常/不记零；无主仅 admin、不自动认领；J07/J08 不认定已解决 | unknown 探针独立；ownerless 仅 admin；非 admin 404/空集；403 认领 | 通过（J07/J08 仍待签） |
| 14 | L3.06 差异/拒绝/未决 | 汇总交付 | 差异/拒绝样本/未决单列；不代签 | 已提交 `deliverables/*` | 通过 |

## 3　关键契约与判定（沿用现行白名单，不新造）

- **反馈闭环（OPS-01）**：`answer_feedback`（执行号必填、actor 服务端派生）→ `ops_feedback_case`（`(sample_key, execution_id)` 唯一 ⇒ 重复反馈只建 1 案；`sample_key` 首次执行号 ⇒ 重放不重复入题；状态机 OPEN→ATTRIBUTED→APPROVED→CLOSED）。
- **回链协议（`gov01-quality-link/v1`）**：`objectKey / versionKey / executionId / caseId / issueId`；前端 `buildSafeQualityLink` 白名单校验（外域/协议相对/编码绕过/重复与未知参数全部拒绝）。
- **关联强度（`linkage.py`）**：`CONFIRMED` 仅来自问题证据显式 `executionId`/`feedbackCaseId`；同对象键/异版本 ⇒ `POSSIBLE`，`versionMatch` 独立；**禁止按标题/数字匹配**。
- **质量台账（GOV-01）**：去重键 `(object_key, rule_key, version_key)`；七类规则清单；`categoryStates` 四态（OK/FINDINGS/NOT_RUN/ERROR）；owner-based ACL（无 owner 仅 admin，fail-closed）；写面全部 admin。
- **重放验证**：`POST /cases/{id}/replay` 校验执行号真实存在；原案保持 APPROVED 且形成新案件；重复登记同执行号 409。

## 4　缺陷与处理

| 缺陷 | 处理 | 理由 |
|---|---|---|
| **D-Q4D07-01**：`answer:<executionId>` 质量问题无生产产生链路（扫描只产 Wiki 结论 `answer:<pageId>#<claimId>`；`ANSWER_EVIDENCE_MISSING` 检查器只扫 `knowledge_claim`；无其它 producer） | **复现 + 登记（未改产品）** | 修复需要新增/扩展规则与检查器，并处理复检口径：若以现有 `ANSWER_EVIDENCE_MISSING` 规则产出 `answer:<executionId>` 问题，`recheckIssue` 会按类别重跑 `_checkAnswerEvidence`（看不到该执行）判 `NOT_HIT` 而自动关单——属于规则/复检设计变更，非最小修复；责任 B4（GOV-01）+ D3（OPS-01） |
| **D-Q4D07-02**：`GET /api/v1/business-rules/{code}/diff` 调用参数名 `to_version` 与 service `toVersion` 不匹配 ⇒ 500 | **最小修复 + 回归测试** | 单处调用点关键字错误；修复 `toVersion=to_version`（与同调用 `fromVersion=` 对齐）+ 文件级 B008 noqa；新增 `test_c11_version_diff_endpoint_returns_structure_diff`；`ruff` 与相关集成测试通过 |
| **O-Q4D07-01**：`POST /answer-feedback` 不校验执行号归属/存在性 | 观察登记（未改） | CHAT-01 / OPS-01 权限边界；actor 已服务端派生，不冒充他人；归 D3/A 线 |
| **O-Q4D07-02**：应用运行运营分类恒 `DEGRADED`（静态数据集/未绑定统一查询） | 观察记录 | 对比端点 `classificationChanged=false`；不影响业务真值；归 A1/OPS-01 |

## 5　隔离故障注入与正式评分隔离

| 注入 | 位置 | 标注 | 是否进入正式评分 |
|---|---|---|---|
| 数据集映射错误（`A:PO02:10` receipts 60→10） | 隔离 5434 副本行 | `evidence/row_01_L3_01.json#injection` | **否**（A05 正式 112 键矩阵未改；仅用于机制实测） |
| `/status` 依赖探针超时 | 进程内 monkeypatch `service_status_service._checkMilvus/_checkNeo4j` | `evidence/row_06_L3_03.json#systemStatus.faultInjection` | 否 |
| 扫描检查器超时 | 进程内 monkeypatch `checks.CATEGORY_CHECKS["ASSET_OWNER"]` | 同上 `scans.B` | 否 |
| 规则演练版本 `D07_FEEDBACK_FIX_RULE` v1/v2/v3 | 隔离 5434 `business_rule_set` | 仅 5434；不写入 5433 / approved-rules | 否 |

## 6　回退设计

- 产品最小修复：单文件单行可 `git revert`；无迁移、无配置变更；
- 隔离库：可弃库重建（5433 只读 dump 已留 `/tmp/q4d07/qa_metadata_5433_clone.dump`）；注入行已恢复为真值口径；
- 保留历史：反馈/案件/问题/事件/审批/运行行只增不改（除状态机迁移与外键快照），回退不删库数据；详见 `rollback.md`。

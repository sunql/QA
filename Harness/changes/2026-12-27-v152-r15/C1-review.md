# R15 · C1 复核记录（#332 / ad3746d2 增量与本次最小修正）

- 复核对象：`fe2fe77e` 上已合并的 #332 C5 ONT-10（提交 `ad3746d2`、`386b5629`、`94b4e212`、`e2f6afac`）及其消费的 C1 草稿后端（`draft_change_service.py` / `knowledge_drafts.py` / `draft_preflight.py`）。
- 复核基准：R15 任务书 T02–T08、C01–C09；INT-02 / ONT-09 / ONT-10 归档契约。
- 结论限于仓库复核与隔离环境真实 PG 测试；真实浏览器/业务签认见 `verification.md` 待验项。

## 1. 读模型复核（T02）

| 检查点 | 结论 | 依据 |
|---|---|---|
| 归属聚合 `_resolveReleaseId`：全空 ⇒ `(None, False)`（历史未记录）；同值非空 ⇒ `(id, False)`；多值或空值混存 ⇒ `(None, True)` + `logger.warning` | ✅ 复现并补边界用例 | `draft_change_service.py:1511-1533`；`test_v152_int02_projection.py::test_草稿读模型返回发布归属与可核实来源`（新增空值混存用例；既有全空/多值用例） |
| 不以 `baseReleaseId` 当结果版本 | ✅ | 同上断言 `releaseId != baseReleaseId` / 混存冲突时 `releaseId=None` 且 `baseReleaseId` 保留；schema 默认 `releaseId=None`、`releaseIdConflict=False` |
| 精确过滤后分页（先过滤再分页） | ✅ 复用 | `listDrafts` `GROUP BY … HAVING count(id)=count(release_id) AND count(distinct release_id)=1 AND min(release_id)=:releaseId` 在 `order_by/limit/offset` 前；`test_列表按releaseId精确过滤且先过滤再分页`；冲突组（多值与空值混存）均不被任一 releaseId 反查到 |
| 预检只排本批，不关闭其他批冲突 | ✅ 复用 | `preflightItems(excludeDraftKey=…)`；`test_预检自冲突不误报且另批真实冲突仍报`（带自身键不报自己；不带键仍报；另一草稿同名类仍报 `CROSS_DOMAIN_REFERENCE` + `otherDraftKey`；预检零写入） |
| 空值 / 多归属 / 同名异批 造数 | ✅ | 空值：`c5-read-import`（未记录但非冲突）与新增 `c5-read-conflict-null`（混存冲突）；多归属：`c5-read-conflict`；同名异批：`c5-preflight-self` vs `c5-preflight-other` |
| **`_toGroupView` 缺 `PUBLISHING` 分支** | ❌→✅ **缺陷已复现并修复** | 见下 |

### 1.1 缺陷：发布占用期间组状态回落 `DRAFT`

- 位置：`backend/app/services/knowledge/draft_change_service.py` `_toGroupView`（原 1467–1496 行）。
- 复现：发布占用同步点（独立事务已提交 `status=PUBLISHING` 占位）读 `GET /api/v1/knowledge-drafts/c5-busy` 与列表，响应顶层 `status="DRAFT"`、item `status="PUBLISHING"`。修复前新增断言失败（RED），修复后 GREEN。
- 服务层写面守卫本来就是对的：`rejectDraft`/`revokeDraft`/`publishDraft` 遇任一 `PUBLISHING` 均 409 `DRAFT_PUBLISH_BUSY`。缺陷只在读模型展示（页面会误给写入口/状态文案错误），不构成状态迁移越权。
- 修复：增加 `elif STATUS_PUBLISHING in statuses: status = STATUS_PUBLISHING`（位于 `{PUBLISHED}` 后、`REVOKED/REJECTED/APPROVED` 前）。
- 回归：详情与列表均断言 `PUBLISHING`；发布完成后仅 1 次正式发布（`semantic_release` 2 行：base + 本次）且有 `UPDATE` 审计。

其余读模型结论：**通过**。

## 2. 写面守卫登记（T03）

- 现状（复核确认）：`test_governance_write_route_auth.py::_WRITE_ROUTES` 无任何 `/api/v1/knowledge-drafts` 路由；且该守卫夹具未打开 `ENABLE_KNOWLEDGE_DRAFT`（默认关），即使登记也会因整组未注册而「缺少路由」失败。
- 修改：
  - `_routeIndex` 加 `_DRAFT_PREFIX="/api/v1/knowledge-drafts"` 前缀；
  - 夹具打开 `ENABLE_KNOWLEDGE_DRAFT`（与 `ENABLE_ONTOLOGY_MODELING` 同法，模块级、退出复原）；
  - `_WRITE_ROUTES` 登记 6 条写路由（建草稿、approve、reject、revoke、publish、projections/replay）；
  - `_READ_ROUTES` 登记 `POST /api/v1/knowledge-drafts/preflight`。
- **审计条目与既有契约的分歧（先核再改，已定结论）**：
  - 审计把 `preflight` 列在「POST 写路由」括号内；但代码与契约复核表明它是**零写入**预检：
    1. `knowledge_drafts.py::preflightKnowledgeDraftItems` 依赖 `getCurrentUser`，文档明示「只读检查…零写入」；
    2. INT-02 归档（`Harness/changes/2026-12-27-v152-int-02/summary.md` §1）「统一预检（零写入）」；
    3. ONT-10 任务书 T03（`C5_ONT-10_…md`）「现有读和预检按登录身份，写入、批准、驳回、撤销、发布及重放为 admin」；
    4. 既有测试 `test_v152_int02_semantic_draft.py::test_统一预检问题码一致且零写入` 以普通用户 `_PLAIN` 调预检断言 200；前端 `DraftManagementTab.test.tsx` 断言普通用户可预检；
    5. 同守卫文件已有先例：`POST /api/v1/ontology/batch/preview`、`POST /api/v1/ontology/batch/parse-csv` 属零写入 POST，登记在 `_READ_ROUTES`。
  - 结论：**不把 preflight 收紧为 admin**（否则改写既有功能/契约并需 C5 界面同步改动）；把它纳入同一份路由鉴权守卫的 `_READ_ROUTES`（断言「不得 requireAdmin + 必须有 getCurrentUser」）。若产品后续决定预检也要 admin，需 C1/C5 联合评审并改 ONT-10 契约与前端普通用户按钮，属独立变更，本单不擅改。
- 实际 403 验证：`test_v15_int02_draft.py::test_草稿写路由普通用户与未授权角色均403`（`user` 与 `guest` 两个角色 × 6 条写路由 = 12 次断言 403；预检 200；语义发布回滚 403；全部拒绝后原草稿仍 `DRAFT`、无新增草稿行、ACTIVE 未变）。
- 结论：**通过**（写路由进入守卫注册表；preflight 按契约归零写入读面，已书面记录分歧）。

## 3. 前端投影重放取消（T06，C5）

- 现状：`DraftProjectionsPanel.runReplay` 创建 `AbortController` 但从不 `abort()`；`busy` 为 state，同 tick 连点可重入；`releaseId` 切换/勾选目标变化时旧重放响应可迟到回写。
- 修改：新增 `replaySeqRef` / `replayControllerRef` / `busyRef` 与 `cancelPendingReplay`；在 `load` 开始、`useEffect` cleanup（换 releaseId/卸载）、`toggleTarget` 取消在途重放；响应与异常按序号+`signal.aborted` 双守卫；`finally` 仅当前序号释放；连点由 `busyRef` 同步拦。
- 测试（3 条先红后绿）：切 releaseId 取消且旧响应不覆盖；切目标取消且不覆盖、按钮恢复；连点只调用一次。既有「切换 releaseId 取消旧请求」用例仍通过。
- 未新增 `api/*.ts` 导出；未改分页/列表模板；i18n 复用既有键。
- 结论：**通过**（隔离组件测试；真实浏览器待验）。

## 4. ONT-09 JOIN 未接入草稿化 —— 书面结论

**结论：属设计边界（显式契约缺口），不是本单可擅自补的实现缺陷；不补入口。**

依据：
1. **数据模型/契约边界**：INT-02 草稿类型固定为 4 种——`PROPERTY / CLASS / DOCUMENT_RELATION / SEMANTIC_RELATION`（`schemas/knowledge_draft.py`、`domain/knowledge_draft_models.py` 的 `ck_knowledge_draft_change_target_kind`、`draft_manifest.py` 白名单、`draft_preflight.py`）。`JOIN` 无对应草稿 kind；扩展需新增 `target_kind='JOIN'`、迁移修改 CHECK 约束（当前 head `0233`）、schema/白名单/预检/投影/manifest 应用全链路，属 C1 共享契约变更，不能由 R15 单边在 ONT-09 侧硬塞。
2. **ONT-09 已做到「不静默丢弃」**：`ontology_template_import_plan.py` 将 JOIN 变更归入 `unsupported`，code `ONT09_JOIN_NOT_DRAFTABLE`（消息「INT-02 草稿类型不含 JOIN」，fixHint 指向现有 `/ontology/joins` 入口）；`apply` 返回 409 `ONT09_DRAFT_NOT_SUPPORTED` + `unsupported[0]`，零草稿写入（既有测试 `test_v152_ont_09_import_apply.py::test_join与不支持字段显式拒绝不静默丢弃`）。
3. **现有可用路径**：JOIN 通过既有 `GET/POST/PUT/DELETE /api/v1/ontology/joins` 维护，均已登记为 admin 写面（`test_governance_write_route_auth.py` `…/ontology/joins`）。ONT-09 预检/模板导出仍能识别 JOIN；只是不经草稿流程发布。
4. **归档定性**：`Harness/changes/2026-12-27-v152-ont-09/{summary.md,design.md,verification.md}` 把「JOIN 无草稿类型」列为 `C1-3` 契约裁决项（显式拒绝，不静默；PROPERTY 落治理表同列）；`00_补充_代码审计未闭环项.md` §2 也标注为「设计边界」。本单复核确认该定性成立。
5. **后续（P1 设计提案，供 C1 契约所有者评审，本单不实施）**：若产品要求模板含 JOIN 也走草稿审批，建议由 C1 统一扩展 `KIND_JOIN`（payload 与 manifest `joins` 同形：`sourceClassCode/sourceColumns/targetClassCode/targetColumns` 或现有 join 模型字段），新增迁移（改 `target_kind` CHECK）、预检/冲突/投影与发布回滚恢复，并交 ONT-09 改映射；审批流不变。

权限/版本影响：不涉及权限判定或版本语义改变，无需升级阻断。

## 5. 归档缺口：未展示 vs 未存储（T07）

| 缺口 | 存储现状（代码核实） | 展示现状（前端核实） | 判定 | 建议 |
|---|---|---|---|---|
| 审批时间（`reviewedAt`） | **未存储**：`knowledge_draft_change` 仅有 `reviewed_by` 与 `published_at`，无 `reviewed_at/approved_at` 列；`updated_time` 随任何更新变化，不能当审批时刻 | 已映射 `reviewedBy` 并显式提示「（审批时间未保存：后端无该字段）」 | **未存储**（非漏映射）；不伪造 | P1：加 `reviewed_at` 列（审批/驳回写），迁移由 C1 评审；前端已留文案位 |
| 变更前原文 | **未存储原文**：item 只有 `base_digest`（哈希）+ `base_release_id`；载荷 `payload` 是候选后内容 | 已映射基线摘要/基线版本；`DraftChangesPanel` 显示「基线摘要 …（原文需按基线版本核对）」/「不可比（缺基线摘要）」/「新增项（无变更前）」 | **未存储原文**；已展示可用摘要（非漏映射） | P1：若需原文，存 `before_payload` 快照或提供按 `base_release_id` 的只读对照接口；需评估存储/隐私 |
| 画布来源凭证 | **未存储**：`POST /api/v1/ontology/canvas/drafts` 不写 audit/候选来源记录；读模型 `resolveDraftSources` 只认建模候选 `draft_ref` 与 ONT-09 导入审计，其余返回 null | 列表/详情显示「来源未记录」，不按 `ont07-` 键前缀推断（本单测试断言 `sourceType/sourceRef is None`） | **未存储**（设计口径：只认可核实记录）；已展示为未知（非漏映射） | P1：若需来源可核实，画布保存写一条来源审计（含 draftKey）；不改键前缀推断 |
| 预检影响面 | **未存储/未计算**：`preflightItems` 只做载荷/引用/冲突/陈旧修订校验，返回 `{protocolVersion, ok, issues}` 无影响面字段；`assessReleaseImpact` 只在发布时执行并 fail-closed 阻断 | 详情与发布确认框显式「影响面（发布时核验）：未知／待核；预检成功不等于影响分析通过」；发布被拒时展示 409 `DRAFT_IMPACT_BLOCKED` 原因 | **未存储**（发布时核验口径）；已明示未知，未把预检成功当影响通过（非漏映射） | P1：若需发布前只读摘要，需新增只读影响面接口（不得触发发布）；不影响现有权限/版本判定（发布仍阻断） |
| `PUBLISHING` 组状态 | 项级状态已存储 | 读模型漏映射 ⇒ 修复前显示 DRAFT；本单已修 | **已有字段漏映射 ⇒ 已补**（`_toGroupView` + 测试） | 已修 |

结论：四项归档缺口均属**未存储**而非「已存储但前端漏展示」；唯一漏映射是 `PUBLISHING` 组状态，已在 T02 补齐。均不影响权限或版本判定（权限由 `requireAdmin`/路由守卫，版本由 ACTIVE 唯一约束与 `base_release_id` 漂移判定、影响面发布时 fail-closed 阻断）。缺列事项列 P1 设计交 C1 评审，本单不加迁移。

## 6. 其余复核

- T04 预检/审批：批准绑定候选摘要（既有）；批准后停留 `APPROVED` 且 ACTIVE 不切换（本单补断言）；驳回后发布 409 `DRAFT_NOT_APPROVED`（本单补）；过期基线（批准后基线漂移）409 `DRAFT_BASELINE_DRIFTED`、零部分写入、占位释放回 `APPROVED`（本单补）；撤销后不可发布（既有 `test_v152_int02_semantic_draft.py`）；预检后他人改版 `STALE_REVISION`（本单补）。
- T05 并发：占用中 reject/revoke/publish 均 409 `DRAFT_PUBLISH_BUSY`，读组状态 `PUBLISHING`；仅一次正式发布 + 审计；失败释放占位可重试；两并发发布仅一成功（既有）；无永久锁定。
- T06 发布/恢复：四目标投影状态分列、发布回执≠投影全成功（既有）；断开/注入失败不报成功、只重放指定目标两次不重复（既有）；releaseId 精确反查回原批次（既有）；回滚副本式保留历史、撤权事实不回退（既有）；前端迟到响应不覆盖（本单修）。
- T08 回退：沿用既有 `POST /api/v1/semantic/releases/{releaseId}/rollback`（整组路由 admin；本单补普通用户/未授权 403 断言）；副本式回滚，四投影 4 行、重放两次不重复（R4/INT-02 证据）；不删发布历史；交 A5/A4/B4 的未实测部分见 `verification.md`。

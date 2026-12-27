# V1.5.2 C5 · ONT-10 —— verification

> 本文件只记**实际执行**的证据；未执行项明确标「待验」并写责任人与复跑条件。接口/组件/浏览器（mock 后端）/真实环境（真实身份 + 真实后端）分列；不以模拟结果签 L2。

## 1. 环境与命令（实际执行）

```bash
# 隔离测试库（不碰 5433 qa_metadata）
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_c5;" \
  -c "CREATE DATABASE qa_metadata_test_v152_c5 OWNER qa_user;"'

cd .worktrees/v152-c5/backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_c5' \
WIKI_VECTOR_SYNC_ENABLED=0 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v15_int02_draft.py \
  app/tests/integration/test_v152_int02_projection.py \
  app/tests/integration/test_v152_int02_semantic_draft.py \
  app/tests/integration/test_v152_ont_07_canvas.py \
  app/tests/integration/test_v152_ont_09_import_apply.py \
  app/tests/integration/test_v152_ont08_modeling.py \
  app/tests/integration/test_v152_r4_batch_recovery.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_semantic_release_route_auth.py -q -p no:randomly
# → 192 passed, 1 warning in 170.45s（exit 0）

# 证据输出（真实 PG；V152_C5_EVIDENCE_DIR 指向本归档目录）
V152_C5_EVIDENCE_DIR=.../Harness/changes/2026-12-27-v152-ont-10 \
  pytest app/tests/integration/test_v152_int02_projection.py -q -p no:randomly
# → 9 passed（exit 0）

cd .worktrees/v152-c5/frontend
npx vitest run --coverage    # → exit 0；368 files / 3692 tests passed；All files Funcs 82.64%；无 Errors
npm run build                # → exit 0（tsc -b && vite build）
npx playwright test --config e2e/ont10.playwright.config.ts --reporter=list
# → exit 0；3 passed（6.5s；独立端口 5174，浏览器层 mock 后端）
```

- 日志产物：`evidence/frontend-coverage-summary.txt`、`evidence/e2e-log.txt`、`evidence/e2e-ont10-detail.png`、`evidence/e2e-ont10-narrow.png`（均为 mock 数据，无令牌/连接串/真实原文）。
- `git diff --check` → exit 0。
- 迁移：未新增/未修改；head 仍 `0233`。
- `ruff check --select F,E9,I001`（本包改动的后端文件）通过；`api/v1/knowledge_drafts.py` 的 `B008` 为既有文件原有 FastAPI `Depends` 代码风格（本包未新增模式）。
- 默认 Playwright 配置复用端口 5173（本机常驻 qa-frontend 容器 ⇒ 旧构建），故新增 `e2e/ont10.playwright.config.ts` 用 5174 强制起本 worktree dev server；已入档。

## 2. 验收矩阵 C01–C09

| 编号 | 类型 | 实测结果（隔离/组件/浏览器 mock） | 证据 | 状态 |
|---|---|---|---|---|
| **C01** | 改 | 三来源链接：AI 建模接受/修改后接受成功回执 `draftRef`（`isKnowledgeDraftKey` 校验）→ 链接 `/ontology?tab=drafts&draftKey=ont08-7`；画布保存成功 `dk-1` → 链接；模板确认完成 `ont09-abc` → 链接；失败/仅预检无链接；`rule:` 引用/纯数字/`term:` 被拒；深链 `?tab=drafts&draftKey=` 独立加载详情、刷新/默认页签保留；Playwright 实走深链→详情。**真实三来源后端环境联验未做**（见 §3） | `frontend/src/tests/ontologyModelingActions.test.tsx`、`ontologyCanvasTab.test.tsx`、`OntologyImportModal.test.tsx`、`OntologyPage.test.tsx`、`draftLinks.test.ts`、`e2e/ont10-drafts.spec.ts` | **部分通过**（前端/组件/浏览器 mock 通过；真实三来源浏览器走查**待验**） |
| **C02** | 改 | 分页按 offset=20 请求且到末页禁用/提示（不把页长当总数）；精确查键命中/404；状态/来源当前页筛选并显式标注；切换草稿/深链独立加载、Abort+序号防迟到；分组 CLASS/PROPERTY/DOCUMENT_RELATION/SEMANTIC_RELATION、新增/修改/删除、删除突出、缺基线「不可比」；影响面显式「未知／待核」；预检零写入（不调用写接口）且问题按项序/字段/码/建议定位 | `DraftManagementTab.test.tsx`（18 例）、`DraftProjectionsPanel.test.tsx`（切换 releaseId 取消旧请求）、`knowledgeDraftsApi.test.ts`（预检只映射五字段）、后端 `test_预检自冲突不误报且另批真实冲突仍报`（预检后草稿表行数只增另一批） | **通过**（隔离/组件/浏览器 mock）；真实后端浏览器走查**待验** |
| **C03** | 联 | 批准前重取详情且发现内容变化时拒绝并刷新要求重新审阅（`DRAFT_CONTENT_CHANGED`）；批准绑定摘要（既有 `test_审批后改载荷则旧批准失效`、`_v152_r4_batch_recovery` `DRAFT_APPROVAL_STALE`）；批准前后 ACTIVE 不变（既有 + 前端不调用发布）；普通用户写 403（`test_非管理员不能建草稿`；前端不渲染写按钮；Playwright 普通用户无写按钮）；未批准发布 409 `DRAFT_NOT_APPROVED`（既有 `test_未审批的草稿不能发布`） | 后端既有集成用例 + `DraftManagementTab.test.tsx`（批准前重取/已批准待发布）+ `e2e/ont10-drafts.spec.ts` | **通过**（隔离 + 前端 + 浏览器 mock）；真实跨角色浏览器走查**待验** |
| **C04** | 联 | 驳回/撤销二次确认（取消不写入、文案含整个 draftKey）；驳回后状态 REJECTED、撤销 REVOKED 保留历史；重复撤销幂等；其他批次不受影响；已发布撤销 409 `DRAFT_ALREADY_PUBLISHED`；已撤销再发布 409 `DRAFT_REVOKED`（既有 `test_v152_int02_semantic_draft.py`）；发布占用中驳回/撤销/重复发布均 409 `DRAFT_PUBLISH_BUSY`（新增） | 后端 `test_v152_int02_semantic_draft.py`、`test_发布占用时驳回撤销重复发布均被拒`、`rejection-samples.json`；前端 `DraftManagementTab.test.tsx` | **通过**（隔离）；真实身份浏览器**待验** |
| **C05** | 联 | 审批后改载荷 409 `DRAFT_APPROVAL_STALE`；打开后生效行被改 409 `DRAFT_BASE_STALE`（语义草稿测试）；基线漂移 409 `DRAFT_BASELINE_DRIFTED`（`test_v152_ont_09_import_apply.py`）；影响面阻断（ONT-03 `test_v14_ont03_impact.py` `blocksActivation` + 发布链调用 `assessReleaseImpact`；前端 409 展示原因不强行激活；`DRAFT_IMPACT_BLOCKED` 经 `extractDraftError` 展示 code/message）；原正式数据不变（既有各拒绝用例断言 ACTIVE 未变）；前端 409 保留现场 + 刷新详情、422 定位字段 | 后端既有 + `test_v152_int02_semantic_draft.py`、`test_v152_ont_09_import_apply.py`、`test_草稿读模型返回发布归属与可核实来源`；前端 `DraftManagementTab.test.tsx`（409/403/422 分支；发布 409 展示原码） | **通过**（隔离 + 组件；`DRAFT_IMPACT_BLOCKED` 的端到端真实 API 用例沿用 ONT-03 单元判据与发布链调用，未新增整套影响面阻断集成用例——**待补/引用 A 线**） |
| **C06** | 改 | 发布成功回执 `releaseId/version/manifestHash/previousReleaseId/projections`；草稿读模型 `releaseId` 为发布产物且 ≠ `baseReleaseId`；未发布/历史空 ⇒ null；多值冲突 ⇒ null+conflict（不选最大值、不被 releaseId 反查命中）；两次发布（先 `v2-c5-read` 与既有 base）归属各自准确；`GET /knowledge-drafts?releaseId=` 先过滤再分页；`/semantic-release?releaseId=` 深链打开详情；「来源草稿」反查命中草稿链接、空态准确、多条告警不自动挑选；不调用语义写接口 | 后端 `test_草稿读模型返回发布归属与可核实来源`、`test_列表按releaseId精确过滤且先过滤再分页`；前端 `SemanticReleasePage.test.tsx`（8 例）、`DraftManagementTab.test.tsx`（回执/基线分栏）；`e2e/ont10-drafts.spec.ts` 核对发布回执与 `?releaseId=` 链接 | **通过**（隔离 + 组件 + 浏览器 mock）；真实环境重登后双向往返**待验** |
| **C07** | 联 | 并发发布唯一成功（既有 `test_两个并发发布只有一个成功`）；发布占用中并发驳回/撤销/重复发布全 409（独立事务 + asyncio.Event 真实同步点，非固定等待）；前端发布超时/断网按 draftKey 回读：已成功显示真实回执、不再重发（publish 调用 1 次）；未确认显示剩余手动刷新 3 次，仅手动刷新，不自动重提；错误方明确提示；切换 releaseId 取消旧请求（Abort 断言 + 旧回执不覆盖） | 后端 `test_发布占用时驳回撤销重复发布均被拒`、`rejection-samples.json`；前端 `DraftManagementTab.test.tsx`（超时/未确认/409）、`DraftProjectionsPanel.test.tsx`（取消旧请求） | **通过**（隔离 + 组件）；真实断网/代理超时**待验** |
| **C08** | 联 | 注入下游投影失败（既有 `test_投影执行器接线断开恢复与对账`：断开 ⇒ PENDING 不报成功；下游失败 ⇒ FAILED 可见；修复后重放 ⇒ OK；每 (release,target) 唯一不重复）→ 真实回执 `draft-release.json` + `projection-check.csv`；前端四目标分列、缺项单列、错误脱敏、仅重放选中目标两次（请求体仅 ["GRAPH"]）、未选禁用+客户端拒空；发布事务被阻断时无 releaseId ⇒ 投影区域显示未记录提示、不发重放；版本恢复沿用既有副本式 `rollback`（`test_回退后当前版本回退但历史保留`）与 C1 撤权事实测试 | 后端 `test_投影执行器接线断开恢复与对账`、证据 `draft-release.json`/`projection-check.csv`；前端 `DraftProjectionsPanel.test.tsx`（5 例）；C1 `2026-12-27-v152-int-02/verification.md`（撤权不恢复引用） | **通过**（隔离；恢复前后类别/有效期/关系/授权在 C1 已测，真实 Neo4j/Milvus 与恢复演练**待验/引用 C1**） |
| **C09** | 验 | 开关关闭/无权页面提示（列表 403/404 明确说明；草稿层 404 显示停用）；后端开关默认关、路由不注册（既有 feature flag 测试与 `test_v152_ont_09_import_apply.py` 等）；Playwright 3 例走完「深链→预检→批准→显式发布→回执→单目标重放两次→定位语义版本」与普通用户只读、窄屏无横向溢出。**真实浏览器（不拦截后端）+ 三入口 + L2.03–L2.05 联合未执行** | 前端 `SemanticReleasePage.test.tsx`、`DraftManagementTab.test.tsx`、`e2e/ont10-drafts.spec.ts` + `evidence/e2e-*`；后端开关测试 | **待验（部分）**：开关关闭/只读/浏览器 mock 已覆盖；真实环境与 L2 联合待 A5/A4/B4 与 C2/C3/C4 环境 |

## 3. 遗留阻塞 / 待验（含责任人与复跑条件）

| 项 | 状态 | 责任人 | 复跑条件 |
|---|---|---|---|
| 三来源真实回执 → 浏览器跳转（C01/C09） | 待验 | C2/C3/C4 各出隔离样本；C5 复核 | 隔离环境同时打开 `ENABLE_KNOWLEDGE_DRAFT`（+ 建模/模板对应开关），用真实身份完成：建模接受/修改→画布保存→模板确认；核对 URL 键与条目一致、刷新可复现、RULE 不进草稿页 |
| 真实浏览器不拦截后端完整操作 + 桌面/窄屏（C09） | 待验 | C5 + D2（真实身份） | 隔离后端与前端容器/开发服务器就绪；用管理员与非 admin 跑 `ont10-drafts` 手工/真实脚本；留存脱敏截图与网络回执 |
| L2.03–L2.05 联合验收（C09） | 待验 | **A5** 主牵；A4/B4 签消费；C5 交字段与样本 | 使用本包 `L2-handoff.csv` + `draft-release.json` + `projection-check.csv`；A5 完成真实问答生效判定，A4 验应用实际取用版本，B4 以同受权运行核对版本关联；**未齐不签 G2/G4** |
| 影响面阻断真实 API 用例（C05） | 引用既有 + 待补 | C1/ONT-03 | 如需独立 API 负例：在隔离库造 `STATE_UNKNOWN` 场景发布 ⇒ 409 `DRAFT_IMPACT_BLOCKED` 且 ACTIVE 不变（现有 `test_v14_ont03_impact.py` 为单元判据，发布链调用可加 1 例集成） |
| 真实 Neo4j/Milvus 投影执行器与恢复演练（C08） | 引用 C1/待验 | C1 + D 线 | 隔离环境注入下游失败→重放→恢复；核实际边/索引无重复、恢复不逆转已撤权 |
| C1 复核本轮读字段/状态守卫（`ad3746d2`） | 待复核 | **C1** | 复核 `DraftRead` 新增字段/`releaseId` 过滤/预检 `?draftKey=`/`rejectDraft` PUBLISHING 守卫；有异议按 C1 意见最小修正 |
| CI 基线重算（+4 integration 用例节点；前端新增测试文件） | 待汇总 | **B5** | 合并前基于最新 main 重算分片/基线并核对照差异 |
| 缺口字段（审批时间、变更前原文、画布来源、预检影响面） | 登记 | C1/业务 | 如裁决补存储/读接口，另按 C1 评审评估迁移与契约；本包未造字段 |

**门禁**：本包**未代签 G1–G5**、未部署、未启用生产开关、未操作真实业务源。

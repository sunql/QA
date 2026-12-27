# V1.5.2 C5 · ONT-10 本体草稿管理与审批发布闭环 —— 结论

- **包**：C5 · ONT-10（V1.5.2 第三批 ONT-10 增补版 · C 知识与本体 · P0）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c5` / `feat/v152-c5`（基线 `origin/main = 950fb31e`；未 rebase/merge/checkout main）
- **状态**：**DONE_WITH_CONCERNS**（代码/测试/归档已完成并本地提交；**未 push / 未开 PR / 未合并 / 未部署**；真实后端浏览器与 L2.03–L2.05 跨包联验**待验**；**未代签 G1–G5**）
- **迁移**：无新增/无修改（head 仍 `0233`）
- **提交**：
  - `ad3746d2` — 后端读字段/列表过滤/预检排自身/发布中驳回守卫（**交由 C1 复核**）
  - `386b5629` — 前端草稿管理页签、三来源跳转、语义发布来源反查、发布/投影闭环、测试与 e2e
  - `94b4e212` — 后端集成补证与证据输出（不改路由/迁移）
  - `e2f6afac` — 批准前重取发现内容变化要求重新审阅 + 409 冲突文案插值
  - 本归档随 `docs(ont10)` 提交

## 1. 做了什么（一句话）

以现有 `/api/v1/knowledge-drafts` 与 C1 草稿事务为唯一底座，补齐浏览器可完成的「草稿管理 → 核对变更/预检 → 批准 → 显式发布 → 四项投影核对与单目标重放 → 双向版本定位」闭环：最小扩展只读模型（`releaseId/createdTime/sourceType/sourceRef` + 冲突告警、列表 `releaseId` 精确过滤、预检排除自身批次）与 `rejectDraft` 发布占用守卫；前端新增 `/ontology?tab=drafts` 页签、三来源统一跳转、`/semantic-release?releaseId=` 定位与「来源草稿」反查，并落实三个误判（批准≠生效、基线≠结果版本、发布≠投影全成功）与权限/冲突/脱敏/取消旧请求。

## 2. 交付物

| 类别 | 路径 |
|---|---|
| 后端（C1 复核） | `backend/app/schemas/knowledge_draft.py`、`backend/app/api/v1/knowledge_drafts.py`、`backend/app/services/knowledge/draft_change_service.py`、`backend/app/services/knowledge/draft_preflight.py` |
| 前端客户端/工具 | `frontend/src/api/knowledgeDrafts.ts`（新）、`frontend/src/api/ontologyModeling.ts`、`frontend/src/api/ontologyCanvas.ts`（旧导出收敛兼容）、`frontend/src/utils/draftLinks.ts`（新）、`frontend/src/components/AppNavLink.tsx`（新） |
| 前端页面/组件 | `frontend/src/pages/OntologyPage.tsx`、`frontend/src/pages/SemanticReleasePage.tsx`、`frontend/src/pages/discovery/ModelingPanel.tsx`、`frontend/src/pages/discovery/modelingCandidateDetail.tsx`、`frontend/src/components/ontology/CanvasEditPanel.tsx`、`frontend/src/components/ontology/OntologyImportPanels.tsx`、`frontend/src/components/ontology/drafts/*`（5 新文件） |
| i18n | `frontend/src/i18n/zh-CN.ts`、`frontend/src/i18n/en-US.ts`（`ontologyDrafts` 全量双语 + 各入口补充键） |
| 后端测试（既有文件扩展） | `backend/app/tests/integration/test_v152_int02_projection.py`（+4 用例，797 行）、`_v152_int02_support.py`（helper / 证据输出） |
| 前端测试 | 新增 `knowledgeDraftsApi.test.ts`、`draftLinks.test.ts`、`DraftManagementTab.test.tsx`、`DraftProjectionsPanel.test.tsx`、`ontologyDraftsI18n.test.ts`；扩展 `OntologyPage.test.tsx`、`SemanticReleasePage.test.tsx`、`ontologyModelingActions.test.tsx`、`ontologyCanvasTab.test.tsx`、`OntologyImportModal.test.tsx` |
| 浏览器 e2e | `frontend/e2e/ont10-drafts.spec.ts`、`frontend/e2e/ont10.playwright.config.ts`（独立 5174） |
| 交接与证据 | `draft-contract.md`、`draft-release.json`、`projection-check.csv`、`L2-handoff.csv`、`rejection-samples.json`、`evidence/e2e-ont10-detail.png`、`evidence/e2e-ont10-narrow.png`、`evidence/e2e-log.txt`、`evidence/frontend-coverage-summary.txt` |
| 归档 | `Harness/changes/2026-12-27-v152-ont-10/`（baseline/design/tasks/verification/rollback/summary/usage-guide + 上述交接件） |

## 3. 测试结论（最终一次运行）

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 后端（任务书 §5 六文件 + 投影/语义/路由守卫） | `TEST_DATABASE_URL=…/qa_metadata_test_v152_c5 TEST_NEO4J_URI=bolt://localhost:7688 … pytest -q -p no:randomly <9 文件>` | 0 | **192 passed**（170.45s） |
| 前端全量 + 覆盖率 | `npx vitest run --coverage` | **0** | **368 files / 3692 tests passed**；Funcs **82.64%**（≥80）；无 `Errors` 行 |
| 前端构建 | `npm run build` | 0 | 成功 |
| 浏览器（mock 后端） | `npx playwright test --config e2e/ont10.playwright.config.ts --reporter=list` | 0 | **3 passed** |
| 证据输出 | `V152_C5_EVIDENCE_DIR=… pytest test_v152_int02_projection.py` | 0 | **9 passed** |

覆盖率摘要：Stmts 89.14 / Branch 82.64 / **Funcs 82.64** / Lines 89.14。

## 4. C01–C09 逐条结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| C01 | ⚠️ 部分通过（真实三来源待验） | 三来源成功回执链接、失败/仅预检无链接、RULE/候选号/术语号拒绝、深链独立加载、默认页签保留 均有组件/浏览器 mock 测试；真实 C2/C3/C4 环境回执→浏览器跳转待验 |
| C02 | ✅ 通过（隔离+组件+mock 浏览器） | 分页/查键/当前页筛选/分组/删除标记/缺基线不可比/未知影响显式/预检零写入/迟到请求防护；真实后端浏览器细查待验 |
| C03 | ✅ 通过（隔离+组件+mock 浏览器） | 批准绑定摘要与前后 ACTIVE 不变（既有）；普通写 403；未批准发布 409；前端批准≠生效、普通用户无写按钮 |
| C04 | ✅ 通过（隔离） | 驳回/撤销确认与历史保留、重复撤销幂等、不误撤他批、旧键不可发布；发布占用中驳回/撤销/重复发布 409（真实同步点） |
| C05 | ✅ 通过（隔离，影响面端到端引用 ONT-03） | 审批摘要过期/基线陈旧/基线漂移/影响阻断逐一拒绝、正式数据不变、409 保留现场+刷新/422 定位字段；影响面 API 负例沿用 ONT-03 判据（可补 1 集成例） |
| C06 | ✅ 通过（隔离+组件+mock 浏览器） | 发布回执与草稿 `releaseId` 归属准确且≠`baseReleaseId`、冲突告警不选最大值、releaseId 过滤先过滤再分页、语义发布深链与来源反查（命中/空态/多条告警）；真实重登双向待验 |
| C07 | ✅ 通过（隔离+组件） | 并发发布唯一成功+发布占用三写全拒（真实同步点）；超时/断网回读不自动重发、真实回执/剩余刷新次数；切换 releaseId 取消旧请求；真实断网待验 |
| C08 | ✅ 通过（隔离；真实执行器/恢复演练引用 C1 待验） | 投影失败可见可恢复、单目标重放两次仅含目标且不重复、发布与投影分栏、阻断不提供不存在版本重放；恢复沿用副本式与 C1 撤权证据 |
| C09 | ⚠️ 待验（部分） | 开关关闭/无权提示、只读、浏览器 mock 全流程与窄屏已覆盖；**真实浏览器不拦截后端 + L2.03–L2.05（A5/A4/B4）+ 真实身份**未执行，不代签 G1–G5 |

## 5. 复用 / 实际修改 / 遗留阻塞 / 判定

**已复用**：C1 草稿隔离/审批摘要绑定/基线漂移/影响面/发布与投影状态机；ONT-03 差异与阻断码；C2/C3/C4 草稿回执与键；既有语义发布管理页（回滚保持副本式，未新增第二条发布/恢复事务）；既有路由鉴权与 `no-store`。
**实际修改**：见 §2（后端 4 文件 + 前端客户端/页面/组件/i18n/测试/e2e + 归档）。
**遗留阻塞/待验**：见 `verification.md` §3（真实环境三来源与跨角色浏览器、L2 联合签认、C1 复核 `ad3746d2`、B5 CI 基线重算、缺口字段裁决）。
**判定**：
- **可合并（本地）**：是（本地 3 个提交；待 C1 复核后端增量 + B5 基线差异）。
- **可联调**：是（接口契约与拒样本已交；隔离实例可联）。
- **可验收**：**否**（真实浏览器与 L2 联合未完成）。
- **可启用**：**否**（生产开关保持默认关闭；未部署、未代签 G1–G5）。

# R15 · 本体草稿三入口与发布一致性复核 —— 结论

- **包**：R15（V1.5.2 第三批增补 · C 线 · P0 · 2026-12-27）
- **worktree / 分支**：`.worktrees/v152-r15` / `feat/v152-r15`（基线 `fe2fe77e`；未 rebase / 未 merge / 未 checkout main）
- **状态**：**DONE_WITH_CONCERNS**（代码/测试/归档已完成并本地提交；**未 push / 未开 PR / 未合并 / 未部署**；真实浏览器三入口走查与 L2.03–L2.05 联合签认**待验**；**未代签 G1–G5**；`preflight` 权限口径按既有契约保留并记录分歧）
- **迁移**：无新增 / 无修改（alembic head 仍 `0233`）
- **本地提交**：
  - `c205e74c82fc40843af1988ce41bcbd10d8cfb24` — `fix(r15): 发布占用期组状态映射与投影重放取消`
  - `91b6b486db1b74df166eb7bcd31b56558260ae7a` — `test(r15): 补草稿三入口/权限/读模型/审批并发与投影取消回归`
  - 本归档随 `docs(r15)` 提交（提交号见 `git log -1`）

## 1. 做了什么（一句话）

复核 #332/ONT-10 草稿后端与前端增量，补齐三处已复现缺陷（`PUBLISHING` 组状态回落 `DRAFT`、knowledge-drafts 写路由未进写面守卫注册表、投影重放不取消旧请求），补充三入口来源/读模型边界/审批与过期基线/并发组视图/权限 403 测试，对 ONT-09 JOIN 与四项归档缺口给出书面边界结论与 P1 提案，并交付 R18 的 L2.03–05 交接件。

## 2. 最小差异（文件）

| 类别 | 路径 |
|---|---|
| 后端修复 | `backend/app/services/knowledge/draft_change_service.py`（`_toGroupView` +4 行：`STATUS_PUBLISHING` 分支） |
| 前端修复 | `frontend/src/components/ontology/drafts/DraftProjectionsPanel.tsx`（重放 `replaySeqRef`/`AbortController`/`busyRef`，换版本/切目标/刷新/卸载取消，迟到响应丢弃；不新增 API 导出、不改分页模板） |
| 后端测试（改既有文件，无新增文件） | `backend/app/tests/integration/test_governance_write_route_auth.py`（+6 写路由、+preflight 读路由、开 `ENABLE_KNOWLEDGE_DRAFT`）；`test_v152_int02_projection.py`（占用期组状态/列表、发布数+审计、空值混存冲突）；`test_v15_int02_draft.py`（+3 用例：写路由 403×2 角色+回滚 403、驳回/批准/过期基线无部分写入+重试、预检后他人改版）；`test_v152_ont_07_canvas.py`（画布来源 null/列表）；`test_v152_ont08_modeling.py`（AI 建模来源+candidate:<id>/列表）；`test_v152_ont_09_import_apply.py`（模板来源+previewDigest+列表） |
| 前端测试（改既有文件） | `frontend/src/tests/DraftProjectionsPanel.test.tsx`（+3：切 releaseId 取消/迟到不覆盖、切目标取消/不回写、连点一次）；`frontend/src/tests/DraftManagementTab.test.tsx`（+1：归档缺口文案） |
| 归档 | `Harness/changes/2026-12-27-v152-r15/`：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`、`draft-audit.csv`、`projection-replay.csv`、`C1-review.md`、`L2-handoff.csv`、`evidence/*` |

## 3. 测试结论（最终运行）

| 套件 | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 后端批 1 | lock + `TEST_DATABASE_URL=…/qa_metadata_test_v152_r15 TEST_NEO4J_URI=bolt://localhost:7688 pytest app/tests/unit/test_v15_int02_draft.py app/tests/integration/test_v152_int02_projection.py app/tests/integration/test_v15_int02_draft.py app/tests/integration/test_governance_write_route_auth.py app/tests/integration/test_v152_ont08_modeling.py -q -p no:randomly` | 0 | **190 passed**（512.05s） |
| 后端批 2 | lock + 同上 `pytest app/tests/integration/test_v152_ont_07_canvas.py app/tests/integration/test_v152_ont_09_import_apply.py app/tests/integration/test_v152_int02_semantic_draft.py app/tests/integration/test_v152_r4_batch_recovery.py -q -p no:randomly` | 0 | **32 passed**（43.32s） |
| 前端定向 | `npx vitest run src/tests/DraftManagementTab.test.tsx src/tests/DraftProjectionsPanel.test.tsx src/tests/draftLinks.test.ts src/tests/knowledgeDraftsApi.test.ts src/tests/ontologyModelingActions.test.tsx` | 0 | **44 passed**（5 files） |
| 前端全量+覆盖率 | `npx vitest run --coverage > <log> 2>&1; echo $?` | 0 | **368 files / 3696 tests passed**；Funcs **82.64%**（≥80%）；无 `Errors` 行 |
| 前端构建 | `npm run build` | 0 | 成功（12.70s） |
| ruff / diff | `ruff check <changed py>`、`git diff --check` | 0 | All checks passed；diff-check-ok |

## 4. C01–C09 逐条结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| C01 | ✅ 通过 | 基线 `fe2fe77e`、工作区干净、起始 guard 120 passed；第一处不符 `_toGroupView` 缺 PUBLISHING（RED 复现）；无迁移 |
| C02 | ✅ 通过 | 空值未记录 / 空值混存冲突 / 多值冲突告警 / 不以 baseReleaseId 当结果 / 预检排自身且另批冲突仍报；**占用期组状态 PUBLISHING（先红后绿）** |
| C03 | ⚠️ 部分通过（隔离+组件通过；真实浏览器待验） | 三入口真实 API 落到正确 draftKey 与来源（建模 AI_MODELING/candidate；模板 TEMPLATE_IMPORT/previewDigest；画布 null 不按键推断），列表可反查；6 写路由进 `_WRITE_ROUTES`，user/guest 403×12+回滚 403；**preflight 按 INT-02/ONT-10 零写入契约登记 `_READ_ROUTES`（与审计条目分类分歧，见 C1-review §2）** |
| C04 | ✅ 通过（隔离） | 批准停留 APPROVED/ACTIVE 不切换；驳回不可发布 409；过期基线 409 无部分写入+释放回 APPROVED+可重试；预检后他人改版 STALE_REVISION 零写入 |
| C05 | ✅ 通过（隔离，真实同步点） | 占用期 reject/revoke/publish 均 409 DRAFT_PUBLISH_BUSY，读组状态 PUBLISHING；只一次正式发布+UPDATE 审计；失败释放占位无永久锁定 |
| C06 | ✅ 通过（隔离+组件）；真实浏览器待验 | 四投影分列/失败不报全成功/指定目标重放两次不重复/反查原批次/回退无重复与旧缓存；前端迟到响应不覆盖新目标（3 条先红后绿） |
| C07 | ✅ 通过（结论+证据；P1 待评审） | 四组样本 `draft-audit.csv`；四项缺口均「未存储」非漏映射，已如实标注；**ONT-09 JOIN 属设计边界**（显式 409 不静默；既有 `/ontology/joins` 路径；P1 契约扩展提案） |
| C08 | ✅ 代码/证据完成；生产演练待验 | 副本式 rollback 保留历史/撤权事实/4 投影/重放两次不重复/不覆盖他批；admin 路由，user/guest 403；交 A5/A4/B4 待 L2/L1/L3 |
| C09 | ✅ 完成（未实测项单列） | 六件套+4 附件+evidence；待验责任人/复跑条件在 `verification.md` §3；新增节点交 B5 |

## 5. 复用 / 修改 / 遗留阻塞 / 判定

**已复用**：INT-02 草稿服务/预检/发布状态机/投影记账；ONT-03 差异与影响阻断；ONT-07/ONT-08/ONT-09 入口与 R4 同批端点/恢复；ONT-10 管理页、深链、来源反查、发布/投影面板；既有语义发布副本式回滚；既有写面守卫与测试夹具。
**实际修改**：见 §2（2 个源码文件 + 8 个既有测试文件，无新增测试文件）。
**遗留阻塞 / 待验**：
1. 真实登录浏览器三入口走查（T03/T07）与 L2.03–L2.05 联合签认 —— C5 + C2/C3/C4 + A5/A4/B4；复跑条件见 `verification.md` §3。
2. `preflight` 权限口径：审计将其列入“POST 写路由”，复核按 INT-02/ONT-10 契约保持“零写入/登录即可”，已登记 `_READ_ROUTES` 并有 200 + 零写入证据；若产品要求收紧为 admin 需 C1/C5 联合改契约/前端，本单未擅改。
3. 四项归档缺口（审批时间/变更前原文/画布来源/预检影响面）缺存储列/接口，已列 P1 设计供 C1/业务评审，本单不加迁移。
4. 新增测试节点（交 B5 重算基线/分片，无新增测试文件）：
   - `backend/app/tests/integration/test_v15_int02_draft.py` +3 用例；
   - `backend/app/tests/integration/test_governance_write_route_auth.py` +7 参数化节点（6 写路由 + 1 preflight 读路由）；
   - `frontend/src/tests/DraftProjectionsPanel.test.tsx` +3；`frontend/src/tests/DraftManagementTab.test.tsx` +1。
5. `test_v15_int02_draft.py` 增至 1100 行（按任务要求优先放既有测试文件避免新增 integration 文件改变分片；未拆分）。

**判定**：
- **可合并（本地）**：是（等待 C1 复核本单最小修正与 preflight 分歧；交 B5 节点差异）。
- **可联调**：是（契约与真实 PG 证据已交）。
- **可验收**：**否**（真实浏览器三入口与 L2 联合未完成）。
- **可启用**：**否**（未 push/未部署；生产开关默认关闭；未代签 G1–G5）。

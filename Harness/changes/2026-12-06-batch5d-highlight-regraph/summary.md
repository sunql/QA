# 变更：2026-12-06-batch5d-highlight-regraph

- **日期**：2026-12-06 ~ 2026-12-07
- **作者**：Claude / 6 任务批次（每任务独立审查 + 修复轮；T4/T5 控制器执行）
- **Phase**：交付 3/4 P3 尾项 —— 页内高亮 + REGRAPH（含 5a 遗留清理）
- **状态**：**done**（6 任务收口；端到端集成 3 用例 + 各任务审查通过）
- **迁移版本**：**无**
- **设计稿**：`docs/superpowers/specs/2026-12-06-batch5d-highlight-regraph-design.md`
- **计划**：`docs/superpowers/plans/2026-12-06-batch5d-highlight-regraph.md`
- **分支**：`feat/batch5d-highlight-regraph`

---

## 1. 需求

页内高亮（V0.1 §2「点击片段跳转原页或对应行列」）+ REGRAPH（§6.6 图谱通道独立启停、证据重建），
含批 5a 遗留 Clause 死代码清理。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 预览块锚点（渲染 blk-* + 锚点端点 + preview versionId） | done 审查 Approved（修复轮 1：_renderXls 重复定义） | `7fd4c225` `61403949` |
| 2 | 前端引用点击分流与滚动高亮 | done 复审 Approved（修复轮 1：silentErrors） | `92a05954` `0489d163` |
| 3 | REGRAPH 重建编排 + admin 端点 | done 审查 Approved | `e1581152` |
| 6 | 清理 5a 遗留 Clause 死代码 | done 复审 Approved | `33cba37d` |
| 4 | 端到端验证 | done 审查 Approved | `f38b2641` |
| 5 | 文档收口 | done | 本 commit |

## 3. 关键实现

### 3.1 页内高亮（按格式分档）

- Office/TEXT/MD 渲染 HTML 加 `id="blk-{n}"`；锚点端点 `GET .../preview/anchor`（ACL 同 `/source`，
  未知 id 忽略，无发布版本 404）；`/preview` 支持 `versionId` 与 `html=1`。
- **PDF/图片/HTML ⇒ 空锚点降级**（302 开原件；服务端无 PDF 渲染器；HTML 消毒嵌入 iframe 无 blk id）。
- 前端分流：锚点非空 ⇒ `/preview?versionId=…#blk-…`（可带 hash 的 URL）；空/失败 ⇒ 静默降级
  blob 原件（锚点查询 `silentErrors:true` 不弹 toast；`window.open` 被拦 ⇒ `location.assign` 回退）。

### 3.2 REGRAPH

`POST /api/v1/documents/{catalogId}/graph/rebuild`（admin + 密级闸）从**当前发布版本**的 ACCEPTED
候选重放图谱写入，**复用批 5a `publishFactToGraph`**（唯一写路径）⇒ 幂等；Neo4j 预检不可达 ⇒ 503；
逐条失败 ⇒ skipped + warning 返回 200。验收口径：**不同条款号 ⇒ 各自 1 个 Fact**（2 ACCEPTED
条款 = 2 Fact + 2 边；设计稿「1 Fact + 2 边」仅适用于同条款跨文档共享场景——已修正设计稿）。

### 3.3 死代码清理

`listClauseNodes` / `deleteClauseNodesByDocumentId` / `deleteClauseNodes` / `HAS_CLAUSE` 白名单项全删
（生产零残留）；**Clause label 保留**（GRF-001 不破）；`test_agent_tool_layer_contract` 的
DOCUMENT_ENTITY_LABELS 补 Clause（测试侧既有红修复：MASTER|DOCUMENT == BUSINESS_ENTITY_LABELS）。

## 4. 已知限制

- PDF 不做服务端渲染（区域高亮需渲染器，另批）；HTML 预览无 blk 锚点（消毒嵌入 iframe）。
- REGRAPH 预检后掉线窗口 ⇒ 200 + skipped（幂等只读管理动作，可后续严格化全失败转 503）。
- `_renderXls`/`MAX_PREVIEW_ROWS`/`_MAX_EXCEL_ROWS_PER_SHEET` 两个 2000 常量耦合（注释交叉引用，统一 defer）。
- 集成测试锚点对象键确定性 ⇒ 用例间用随机 catalog id 隔离（同 5b）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| 后端 | 渲染器锚点 id；锚点端点；preview versionId/html；REGRAPH service + 端点；DTO；死代码清理 |
| 前端 | 引用点击分流 + 锚点 hook + i18n + 打开兜底 |
| 图谱 | REGRAPH 写路径复用 5a；遗留 Clause 原语/关系删除 |

## 6. 硬验收项

- Office/TXT 锚点真出现在渲染 HTML；HTML/PDF/图片空锚点降级
- ACL/归属/未知 id 忽略；PDF 302 versionId 透传
- 分流：可高亮 ⇒ `/preview#blk`；降级静默；打开兜底
- REGRAPH：2 ACCEPTED ⇒ 2 Fact + 2 边；幂等；清图恢复；admin/密级闸；503
- 死代码零残留 + GRF-001 不破 + Clause label 保留

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| T1 渲染器单测 + source API | 60 passed |
| T2 前端引用/锚点/documentApi | 51 passed |
| T3 REGRAPH | 7 passed |
| T4 端到端 | 3 passed |
| T6 清理（7 文件） | 93 passed |
| 前端全量 | 300 files / 2935 passed；tsc 0 |

## 8. 部署验证

集成端到端（真实 PG + 真实测试 Neo4j）覆盖三链路；真栈容器冒烟随 T8 部署验证一并复核
（锚点端点/REGRAPH 端点均有集成覆盖，容器冒烟为可选复核项）。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-06-batch5d-highlight-regraph-design.md`
- 计划：`docs/superpowers/plans/2026-12-06-batch5d-highlight-regraph.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「页内高亮 / REGRAPH」节
- 批 5a：`Harness/changes/2026-12-05-batch5a-multi-evidence-facts/summary.md`

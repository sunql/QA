# 变更：ontology-tab-table-layout

- **日期**：2026-12-21
- **作者**：Claude
- **Phase**：Phase — 本体管理五 Tab 表格布局优化
- **状态**：done
- **关联变更**：[2026-12-02-pagination-and-document-type-dictionary](../2026-12-02-pagination-and-document-type-dictionary/summary.md)（通用分页模板原始批次）
- **迁移版本**：无（零 DDL、零后端改动）
- **MEMORY**：见 §9

---

## 1. 需求

用户对**本体管理（`/ontology`）下的五个 Tab** 提出两条布局诉求：

1. **操作列放到最前面**（原先在最后一列）；
2. **优化列的宽度**：
   - 内容**可以换行**；换行时**左右靠左对齐、上下居中对齐**；
   - 整个列表**尽可能保证不要左右拉滚动条**，除非内容特别长。

验收标准：① 五 Tab 的操作列均为第一列；② 长文本列换行展示（不截断）+ 单元格垂直居中；
③ 常规容器宽度下不出横向滚动条；④ 口径被守卫测试锁定（防回退）。

## 2. 设计评审

| 候选 | 做法 | 取舍 |
|---|---|---|
| **A. 显式列宽 + `scroll.x` 取合计宽 + `.cell-wrap` 换行类**（采纳） | 每列给显式宽度；`scroll={{x: 各列宽合计}}`；表格挂 `cell-wrap`（换行 + 垂直居中） | **采纳**。容器够宽 ⇒ antd 用 `min-width: 合计宽`、表格铺满容器 ⇒ **不出滚动条**；容器不够宽 ⇒ 仍可横向滚动兜底（保住旧实现「不压扁列宽」的约束） |
| B. 去掉 `scroll.x` 改 auto 布局 | 不给固定宽，让浏览器按内容分配 | 不采纳：auto 布局下列宽被内容带跑（长文本把表撑宽 ⇒ **照样**出滚动条），且列宽不可控 |
| C. 保留 `scroll.x="max-content"` 只调列宽 | 只改宽度不动滚动策略 | 不采纳：`max-content` 永远按内容撑宽 ⇒ **必然**出横向滚动条（这正是要消除的症状） |

**决定**：A。

### 两个反直觉点（实现期踩到）

1. **不能用 `word-break: break-word`**：会让**中文逐字竖排**（每行一个字）——这正是旧实现
   用 `scroll.x=max-content` 规避的退化形态（见旧注释「压扁会让中文逐字竖排并溢出单元格」）。
   ⇒ 改用 `overflow-wrap: anywhere` + `word-break: normal`：中文按正常规则换行，
   只有放不下的长英文标识（表名）才断词。
2. **`scroll.x` 不能省**：省掉 ⇒ antd 走 auto 布局 ⇒ 长文本把表撑宽 ⇒ 同样出滚动条。
   ⇒ 必须是**显式合计宽**。

### 复用还是新建 CSS 类

仓库已有 `.pd-table`（`index.css`）做「长文本换行」，但它同时带**表头改色**（淡蓝灰 + 去竖线）
且 `vertical-align: top`（与本需求「上下居中」相反）⇒ **不套用**，另建语义精确的 `.cell-wrap`。

## 3. 数据模型变更

无。零 DDL、零迁移、零后端改动。

## 4. 接口契约变更

无。前端纯布局改动，未动任何端点、DTO、状态机。

## 5. 实现要点

| 文件 | 改动 |
|---|---|
| `frontend/src/index.css` | 新增 `.cell-wrap`：`table-layout: fixed` + `white-space: normal` + `overflow-wrap: anywhere` + `word-break: normal` + 单元格 `vertical-align: middle` |
| `frontend/src/components/ontology/ClassTab.tsx` | 操作列前置（宽 96，按钮 `Space size={4} wrap`）；各列显式定宽；去掉 `ellipsis`；`scroll={{ x: includeExpired ? 1392 : 1312 }}` + `className="cell-wrap"`；版本历史弹窗表格同步归一（合计 640） |
| `frontend/src/components/ontology/PropertyTab.tsx` | 同上（合计 1032） |
| `frontend/src/components/ontology/MetricTab.tsx` | 同上（操作列仅 admin 可见 ⇒ 合计 `isAdmin ? 1468 : 1372`） |
| `frontend/src/components/ontology/JoinTab.tsx` | 同上（合计 1130） |
| `frontend/src/components/ontology/SemanticRelationTab.tsx` | 同上（合计 774） |
| `frontend/src/tests/ontologyTabLayout.test.ts` | **新增**结构守卫（21 项） |
| `Harness/wiki/ontology-model.md` | 新增「本体管理五 Tab 的表格布局口径」章 |

**列宽合计怎么算**：每列显式宽度之和 = `scroll.x`（ClassTab/MetricTab 有条件列 ⇒ 按条件取值）。
⇒ 列宽与滚动策略**同源**，不会出现「宽度改了但 scroll.x 没改 ⇒ 又出滚动条」。

## 6. 测试

**新增** `frontend/src/tests/ontologyTabLayout.test.ts`（21 项，源码级扫描，与仓库既有
`ontologyTabPagination.test.ts` 同款思路——结构性事实用源码扫描，不做渲染断言）：

| 用例 | 断言 |
|---|---|
| 操作列在第一列 | `columns` 数组的**第一个** `title` 含 `Columns.actions` |
| 挂 `cell-wrap` | 文件含 `className="cell-wrap"` |
| 不用 `max-content` | 无 `scroll={{ x: "max-content" }}`；且**有**显式数字合计宽 |
| 不用 `ellipsis` | `columns` 块内无 `ellipsis`（截断与换行互斥） |

**守卫非空转验证**：把改前代码（`git show HEAD:...`）喂给同一组判据 ⇒
**5 个 Tab 全红**（各命中 4–5 条）⇒ 该守卫真的能挡住回退，不是恒绿。

**既有守卫回归**：`ontologyTabPagination.test.ts`（五 Tab 分页接线）9 项全绿。

## 7. 安全审查

**未触发** security-reviewer：纯前端布局/样式改动，无认证、无密钥、无 SQL、无用户输入入库、
无外部 API、无文件操作 ⇒ 无 CRITICAL/HIGH/MEDIUM/LOW 条目。

## 8. 部署验证

- **前端镜像必须重建**（改前端必 rebuild，见 `Harness/wiki/operations-runbook.md`）：
  `docker compose -f docker/docker-compose.yml up -d --build frontend` ⇒ 生产发布时同样
  需重建并 tag 成引用名（`offline` / `qa-system_frontend`）。
- **人工冒烟**（本地栈 `/ontology`）：
  1. 五个 Tab 的**第一列都是「操作」**；
  2. 「类」Tab 的操作按钮**换行**排布（不再横向拉一长条）；
  3. 长描述/长表名**换行**显示（不再单行省略号），单元格内容**上下居中**；
  4. 浏览器窗口常规宽度下表格**不出现横向滚动条**（把窗口收窄则应可横向滚动）。
- **自动化输出**：
  ```
  ✓ src/tests/ontologyTabLayout.test.ts (21 tests)
  ✓ src/tests/ontologyTabPagination.test.ts + ClassTab*/V1*/OntologyPage（69 tests）
  tsc --noEmit → 0
  前端全量：326+ 文件 / 3205+ 用例全绿
  ```

## 9. 关联

- Wiki：[ontology-model](../../../wiki/ontology-model.md)（本体模型 + 五 Tab 布局口径章）·[frontend](../../../wiki/frontend.md)（前端架构）·[frontend-theme](../../../wiki/frontend-theme.md)
- Rules：[前端列表分页规范](../../rules/前端列表分页规范.md)（分页模板口径，本批沿用其 `useTablePagination` 接线）
- 守卫：`frontend/src/tests/ontologyTabLayout.test.ts`（本批新增）·`frontend/src/tests/ontologyTabPagination.test.ts`（既有）
- 变更：[2026-12-02-pagination-and-document-type-dictionary](../2026-12-02-pagination-and-document-type-dictionary/summary.md)
- Memory：`~/.claude/projects/.../memory/qa-system-ontology-tab-layout-convention.md`

---

## SSOT 校验清单

- [x] frontmatter 元数据齐全（无迁移 ⇒ 该项不适用）
- [x] 9 段都非空，无 TBD/占位
- [x] 第 2 段 ≥ 2 个候选方案对比
- [x] 第 3 段（无迁移）
- [x] 第 7 段（未触发 security-reviewer ⇒ 已说明理由）
- [x] 第 8 段 冒烟步骤 + 测试输出贴出
- [x] 第 9 段 ≥ 3 个跨文件链接
- [x] 相关 wiki 文档已更新（[ontology-model](../../../wiki/ontology-model.md) 新增布局口径章）
- [ ] 至少 1 条 MEMORY 索引已添加 —— 见 §9（随本批收口补齐）
- [x] 不涉及真实 SQL/DB 改动

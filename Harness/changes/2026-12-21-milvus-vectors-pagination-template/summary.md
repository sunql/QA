# 变更：milvus-vectors-pagination-template

- **日期**：2026-12-21
- **作者**：Claude
- **Phase**：Phase — 前端分页口径归一（存量欠账清理）
- **状态**：done
- **关联变更**：[2026-12-02-pagination-and-document-type-dictionary](../2026-12-02-pagination-and-document-type-dictionary/summary.md)（通用分页模板的原始批次）
- **迁移版本**：无（零 DDL、零后端改动）
- **MEMORY**：见 §9

---

## 1. 需求

用户指出：**「Milvus 向量库」的列表没有按通用的分页模版**。

该页（`/vectors` → `MilvusVectorsPage.tsx`）原先硬编码 `pageSize: 20` + `showSizeChanger: false`
⇒ 没有页大小切换、没有快速跳页、没有总条数，且页大小口径与全仓其它列表页不一致
（仓库口径是 `10/20/50/100`、默认 20）。这正是
[Harness/rules/前端列表分页规范.md](../../rules/前端列表分页规范.md) 要消灭的分口径分裂。

验收标准：① 该页接入 `useTablePagination()` 通用模板；② 从分页白名单移除；
③ 守卫测试覆盖到该页（防回退）；④ 过滤条件变化回到第 1 页。

## 2. 设计评审

| 候选 | 动作 | 取舍 |
|---|---|---|
| **A. 迁入模板（客户端分页）** | `useTablePagination()` + `pagination={pagination}`，数据仍是后端一次返回的全量行 | **采纳**。后端 `GET /api/v1/system/vectors/embeddings` **返回全部匹配行、无 limit/无分页参数**（`backend/app/api/v1/vectors.py:24-44`）⇒ 本就是客户端分页，模板的客户端模式直接适用 |
| B. 改成服务端分页 | 后端加 limit/offset + total，前端按页请求 | 不采纳：向端点加契约（+ 前端 state 算 offset）纯属本末倒置——数据量在本页场景（千级元数据行、不含向量值）本就不大，而服务端分页会引入新的 total 口径与前后端两处维护成本 |
| C. 继续留在白名单 | 只把白名单理由改准确（"服务端取数"实为客户端分页） | 不采纳：白名单是**只减不增**的存量欠账清单，理由写错也不该继续欠账 |

**决定**：A。

> ⚠️ 白名单原理由「行数大、服务端取数」**与实现不符**（实测后端无分页参数）⇒
> 这条欠账是**误分类**，不是真需求。

## 3. 数据模型变更

无。零 DDL、零迁移、零后端代码改动。

## 4. 接口契约变更

无。端点 `GET /api/v1/system/vectors/embeddings` 与 `GET /api/v1/system/vectors/stats`
的入参与返回**均未变**（本次只核对未改）。

## 5. 实现要点

| 文件 | 改动 |
|---|---|
| `frontend/src/pages/MilvusVectorsPage.tsx` | ① import `useTablePagination`；② `const { pagination, setPage } = useTablePagination()`（客户端模式，不传 `serverTotal`）；③ `<Table pagination={pagination}>` 替换硬编码；④ 类型筛选与搜索框的 `onChange` 各加 `setPage(1)`（**保留用户选的 pageSize**，不用 `reset()`——那会把 pageSize 打回 20） |
| `frontend/src/tests/paginationBaselineAllowlist.ts` | 删除 `"pages/MilvusVectorsPage.tsx": 1` 一行（该文件硬编码处数归零 ⇒ 整行删） |
| `frontend/src/tests/listPaginationTemplate.test.ts` | `TEMPLATE_REQUIRED_FILES` 增加 `{ rel: "pages/MilvusVectorsPage.tsx", wiredTables: 1 }` ⇒ 守卫从此盯住该页 |
| `frontend/src/tests/MilvusVectorsPage.test.tsx` | **新增**行为测试（见 §6） |
| `Harness/rules/前端列表分页规范.md` | 白名单基线计数 38 文件/44 处 → **37 文件/43 处**；补「注释里写字面量同样会被判违规」的坑说明 |

### ⚠️ 实现期踩到的坑：注释里的字面量会被守卫误判

守卫是**纯源码正则** `/pagination=\{\s*\{/g`（不解析 JSX）⇒ 在被扫描文件里**注释**中写
`pagination={{ pageSize: 20 }}` 这个字面量，也会被判成「残留硬编码分页」，
报 `仍残留硬编码分页` 而代码其实已经迁完（`utils/` 被排除在扫描外正是因为 hook 的
docstring 里有该字面量）。⇒ 注释里说明历史写法时**不要写属性字面量**。
已把这条写进规则文档，避免下一个迁移者重复踩。

## 6. 测试

**新增** `frontend/src/tests/MilvusVectorsPage.test.tsx`（3 个行为用例，非渲染快照）：

| 用例 | 断言 | 为什么这样断言 |
|---|---|---|
| 分页器带总数与页大小切换 | 出现「共 25 条」（模板的 `showTotal`）+ `.ant-pagination-options` 存在（`showSizeChanger`） | 硬编码版**两者皆无** ⇒ 这两条同时锁住"没接模板" |
| 翻页后改过滤条件回第 1 页 | 点到第 2 页（`.ant-pagination-item-active` = 2）→ 改搜索框 → 回到 1 | 锁住模板 `setPage(1)` 的语义（保留 pageSize，只回页码） |
| 过滤条件变化重新取数 | `listEmbeddings` 被以新 `search` 调用 | 锁住过滤链未被分页改动破坏 |

**既有守卫**：`listPaginationTemplate.test.ts` 9 项全绿（新增目标页断言 + 白名单双向相等 + 处数相等）。

**回归**：`tsc --noEmit` 通过；前端全量套件见 §8。

## 7. 安全审查

**未触发** security-reviewer：本次是纯前端展示层改动（分页控件接线），
无认证、无密钥、无 SQL、无用户输入入库、无外部 API、无文件操作。
⇒ 无 CRITICAL/HIGH/MEDIUM/LOW 条目。

## 8. 部署验证

- **前端镜像必须重建**（改前端必 rebuild，见 `Harness/wiki/operations-runbook.md`）：
  `bash scripts/build_frontend_image.sh` ⇒ 推生产时同时重建并 tag 成引用名
  （`offline` / `qa-system_frontend`），否则 compose 找不到镜像。
- **冒烟**（本地栈）：
  ```bash
  docker compose -f docker/docker-compose.yml up -d --build frontend
  # 打开 /vectors：分页器应出现「共 N 条」+ 页大小下拉（10/20/50/100）+ 快速跳页
  # 切到第 2 页 → 改类型筛选 ⇒ 应回到第 1 页
  ```
- **测试输出**：
  ```
  ✓ src/tests/MilvusVectorsPage.test.tsx (3 tests)
  ✓ src/tests/listPaginationTemplate.test.ts (9 tests)
  Tests  27 passed (27)   # 含 AdminAuditPage / ontologyTabPagination 回归
  TSC_EXIT=0
  ```

## 9. 关联

- 规则：[前端列表分页规范](../../rules/前端列表分页规范.md)（§强制口径 + §白名单基线 + 注释字面量坑）
- 模板实现：`frontend/src/utils/useTablePagination.ts`
- 守卫：`frontend/src/tests/listPaginationTemplate.test.ts` + `frontend/src/tests/paginationBaselineAllowlist.ts`
- 原变更：[2026-12-02-pagination-and-document-type-dictionary](../2026-12-02-pagination-and-document-type-dictionary/summary.md)（通用分页模板的原始批次）
- Wiki：[platform-storage-layers](../../../wiki/platform-storage-layers.md)（Milvus 存储层与向量运维面）·[admin-console-observability](../../../wiki/admin-console-observability.md)（管理台与可观测性）
- Memory：`~/.claude/projects/.../memory/qa-system-pagination-template-dictionary.md`（通用分页模板批次）

---

## SSOT 校验清单

- [x] frontmatter 元数据齐全（无迁移 ⇒ 该项不适用）
- [x] 9 段都非空，无 TBD/占位
- [x] 第 2 段 ≥ 2 个候选方案对比
- [x] 第 3 段（无迁移）
- [x] 第 7 段（未触发 security-reviewer ⇒ 已说明理由）
- [x] 第 8 段 冒烟命令 + 测试输出贴出
- [x] 第 9 段 ≥ 3 个跨文件链接
- [x] 相关 wiki 文档已更新（[platform-storage-layers](../../../wiki/platform-storage-layers.md) 的 Milvus 列表页口径）
- [x] 至少 1 条 MEMORY 索引已添加
- [x] 不涉及真实 SQL/DB 改动

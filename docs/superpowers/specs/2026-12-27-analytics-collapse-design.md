# 智能分析分区收口方案

- 日期：2026-12-27
- 状态：已确认实施（D1=A：报告入口下线；D2：旧链接下线，不做重定向）
- 范围：只处理「智能分析」分区（`section.analytics`）；**「研究」分区（`section.research`）保持现状，零改动**
- 关联：`Harness/wiki/system-capability-map.md`、`Harness/changes/2026-12-16-menu-baseline-seed/summary.md`、`Harness/rules/开发流程规范.md`、`Harness/rules/变更记录强制规范.md`

## 1. 背景与目标

现状：「智能分析」分区（`section.analytics`）在菜单基线里**整区默认隐藏**，下面挂 4 个叶子项，定位混杂：

| 叶子 | 路径 | 实际定位 | 与智能问答/应用中心的关系 |
|---|---|---|---|
| `item.supplier360` | `/supplier-360` | 供应商 360° 的直接入口页 | **与 /chat 的 `SUPPLIER_360` 意图完全重复**（同卡片组件、同后端 API） |
| `item.supplierRisk` | `/supplier-risk` | 供应商风险 Agent 的直接入口页 | **与 /chat 的 `SUPPLIER_RISK` 意图完全重复**（同卡片组件、同后端 API） |
| `item.reports` | `/reports` | M4 报告模板 MVP（模板生成 + admin 审批） | 部分是「我的报告」，与问答报告入口共用 `report_instance` 但按 `CHAT_` 前缀隔离 |
| `item.adminFeatureRules` | `/admin/feature-rules` | 特征规则阈值配置（后台 CRUD） | 不属于「分析」，是治理配置；设计器已把它当规则资源引用 |

目标（可测量）：

1. 侧边栏不再出现「智能分析」分区及其 4 个叶子；
2. 供应商 360° / 风险仍可通过**智能问答**获得（回归不退化）；
3. Feature 规则仍在可发现的治理/配置位置（`/admin/feature-rules` 功能不变）；
4. 报告按 §4.3 的决策门处置，不误删他人仍在用的能力；
5. 存量环境的菜单（DB 数据）有幂等的收口脚本，**不删除 `menu_config` / `permission_grant` 行**；
6. 研究分区 `section.research` 零改动（`git diff` 不触碰 `research` 相关文件）。

## 2. 非目标

- 不动 `section.research`（研究入口、状态机、8 张表、5 个前端路由、SSE、报告对比全部保持）;
- 不删除后端 `/api/v1/supplier-360`、`/api/v1/supplier-risk`（智能问答卡片与外部调用继续使用）；
- 不改智能问答的意图识别、卡片渲染、会话/计量链路；
- 不改应用中心（AI 应用）的清单、运行时、设计器；
- 不改 Feature 规则的后端 API、表结构、页面功能；
- 不做与收口无关的菜单整理（其他分区不动）。

## 3. 现状证据

### 3.1 菜单基线

- `backend/scripts/seed_menu_config.py:51`：`section.analytics` 一级类 `visible: False`。
- `backend/scripts/seed_menu_config.py:70-73`：4 个叶子项（supplier360 / supplierRisk / reports / adminFeatureRules）。
- `backend/scripts/seed_permission_grant.py:52,68-69,93-94`：组织 1、2 授权了 `item.supplier360` / `item.supplierRisk`；组织 1 授权了 `item.adminFeatureRules`。
- 守卫：`backend/app/tests/integration/test_menu_baseline_snapshot.py`（授权码必须在基线内、种子互不相交等）；
  `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py`（文档数字必须等于 `len(SECTIONS)` / `len(ITEMS)`，并硬编码基线并集 83 行）；
  `backend/app/tests/unit/test_menu_config_delete_guard.py`（`backend/scripts/**` 与根 `scripts/**` **禁止删除** `menu_config` / `permission_grant`）。

### 3.2 前端

- `frontend/src/App.tsx:155-157,164`：`/supplier-360`、`/supplier-risk`、`/reports`、`/admin/feature-rules` 四条路由。
- `frontend/src/pages/Supplier360Page.tsx:18`、`frontend/src/pages/SupplierRiskPage.tsx:19`：注释明写与 Chat 卡片共享组件。
- `frontend/src/pages/ReportsPage.tsx` + `frontend/src/api/reports.ts`：M4 报告页；除本页与测试外无其他前端消费者。
- `frontend/src/api/supplier.ts` / `frontend/src/api/supplierRisk.ts`：只被两个直接入口页与 `supplierApi.test.ts` 使用。

### 3.3 后端

- 智能问答已有 `SUPPLIER_360` / `SUPPLIER_RISK` 意图分支（`backend/app/services/chat_service.py:694-697`），返回 `supplier360` / `supplierRisk` 字段，前端 `MessageItem.tsx:373-386` 直接渲染卡片。
- `backend/app/api/v1/reports.py` 是 M4 模板报告 API；`backend/app/services/chat_analysis_store.py:3-16` 复用 `report_instance` 表但用 `CHAT_` 前缀隔离，**不依赖 `/reports` 页面或 API**。
- `backend/app/api/v1/feature_rules.py` 与页面功能无关收口，保持不动。

## 4. 处置方案（逐项）

### 4.1 供应商 360° / 供应商风险 —— 由智能问答替代

**决策**：下线两个直接入口页面，能力由 `/chat` 承接（已有，不需要新建能力）。

- 菜单种子：从 `seed_menu_config.py` 删除 `item.supplier360`、`item.supplierRisk`；
  从 `seed_permission_grant.py` 删除组织 1、2 对这两个码的授权。
- 前端：
  - 删除 `Supplier360Page.tsx`、`SupplierRiskPage.tsx`，以及只被它们使用的
    `api/supplier.ts`、`api/supplierRisk.ts`（`types/supplier.ts`、`types/supplierRisk.ts`、聊天卡片组件**保留**，仍被 chat 使用）；
  - 路由直接下线（不重定向）：删除 `/supplier-360`、`/supplier-risk` 两条路由；
    未知路径落入 `App.tsx` 现有 `path="*"` → `/` 的兜底行为；
  - 删除 `frontend/src/tests/SupplierRiskPage.test.tsx`、`frontend/src/tests/supplierApi.test.ts`；
  - i18n：删除 `supplier360Page` / `supplierRiskPage` 两个文案块（zh-CN 与 en-US 同步）。
    `menu.item.supplier360` / `menu.item.supplierRisk` / `menu.section.analytics` 菜单文案**保留**（存量 DB 行仍引用，且 `menuI18n.test.ts` 仍在校验；隐藏行不会渲染）。
- 后端：`/api/v1/supplier-360`、`/api/v1/supplier-risk` 与既有测试**保留不动**。
- 验收：在 `/chat` 问「供应商 360 <名称/编码>」「<供应商> 风险」仍返回原卡片（回归用例已有）。

### 4.2 Feature 规则 —— 迁出「智能分析」，归到「本体配置」

**决策**：只改归属，不改功能。

- `seed_menu_config.py`：`item.adminFeatureRules` 的 `parent` 由 `section.analytics`
  改为 `section.bizConfig`，`sort_order` 设为 365（紧跟 `item.features` 360，二者同属特征域）；
  `label_key`、`icon_code`、`path`（`/admin/feature-rules`）保持不变。
- `seed_permission_grant.py`：保持 `item.adminFeatureRules` 对组织 1 的授权（码不变，无需调整）。
- 前端路由 `/admin/feature-rules` 与 `AdminFeatureRulesPage.tsx` 不动。
- 验收：管理员登录后「本体配置」下可见「Feature 规则」，点击进入正常；菜单授权过滤结果不变。

### 4.3 报告（reports） —— 决策门 + 两种落地

**事实**：M4 报告页（`/reports`）是模板化报告 + admin 审批；智能问答的报告入口
（CHAT-02，`CHAT_` 前缀）**独立于它**，不依赖本页；本页未在 `seed_permission_grant.py`
里单独授权（挂在隐藏分区下）。

**执行前先核验使用方**（在目标环境做只读查询，记录到变更记录）：

```sql
SELECT template_code, count(*) AS rows, max(created_at) AS latest
FROM report_instance
WHERE template_code NOT LIKE 'CHAT_%'
GROUP BY template_code
ORDER BY rows DESC;
```

**已选决策 A（报告入口下线，保留后端 API 与数据）**：

- 从 `seed_menu_config.py` 删除 `item.reports`（`seed_permission_grant.py` 无需调整，原本未授权）；
- 删除 `/reports` 路由与 `ReportsPage.tsx`、`api/reports.ts`、`types/reports.ts`、
  对应测试 `ReportsPage.test.tsx`、`reportsApi.test.ts`，以及 `reports.*` 文案块（zh-CN/en-US）；
- **保留后端 `/api/v1/reports`、`report_template_service` 与 `report_instance` 数据**（后续清理另立变更，避免影响历史数据与 `chat_analysis_store` 的复用关系）。

**备选 B（未采用，保留记录）**：

- 保留页面、路由、API 与文案；只把 `item.reports` 迁出 `section.analytics`，
  暂挂 `section.foundation` 下（`sort_order` 428，`label_key` 改为明确的中文「报告」而不是 i18n 旧键或保持原键），并补组织授权；
- 后续再评估是否并入问答报告入口。

**裁决（2026-12-27）**：采用 **A** —— 下线 `/reports` 菜单入口、路由与页面，后端 `/api/v1/reports` 与 `report_instance` 保留。

### 4.4 一级类「智能分析」`section.analytics`

- **新装库**：上述叶子全部迁出/删除后，从 `seed_menu_config.py` 的 `SECTIONS`
  中移除 `section.analytics`（基线不再出现空隐藏分区）。
- **存量库**（本地/测试/生产）：菜单是 DB 数据且遵循 UI 优先策略；
  `test_menu_config_delete_guard.py` **禁止脚本删除** `menu_config` / `permission_grant`，
  且外键为 `ON DELETE CASCADE` ⇒ 一律用 **UPDATE** 收口，不删行：
  - 新增幂等脚本 `backend/scripts/collapse_analytics_menu.py`（仅 UPDATE，无 DELETE）；
  - 行为（幂等、可重复执行）：
    1. 若 `item.adminFeatureRules` 存在且当前 `parent_id` 仍指向 `section.analytics` ⇒
       UPDATE 到 `section.bizConfig`，`sort_order = 365`；若已被用户在菜单管理里挪走 ⇒ 跳过并报告；
    2. `item.supplier360` / `item.supplierRisk`（及决策 A 下的 `item.reports`）若存在 ⇒
       `visible = False`（保留行与授权，避免 CASCADE 误伤；隐藏行不会被 `/api/v1/menu-config` 返回）；
       若为决策 B ⇒ `item.reports` 仅在仍挂 `section.analytics` 时 UPDATE 到 `section.foundation`（`sort_order = 428`）；
    3. `section.analytics` 行保持存在并 `visible = False`（作为墓碑；不可见分区及其子项不渲染）；
    4. 输出每条变更摘要（code / 旧值 → 新值 / 跳过原因）；不触碰 `permission_grant`；
  - 脚本受 `test_menu_config_delete_guard.py` 约束（不得出现 `delete(MenuConfig)` /
    `delete(PermissionGrant)` / `DELETE FROM menu_config`）；
  - 部署顺序：备份 `menu_config` 与 `permission_grant` → 执行脚本 → 校验
    `GET /api/v1/menu-config` 不再返回「智能分析」→ 管理员菜单管理页确认。

### 4.5 守卫与测试更新

| 守卫/测试 | 变更 |
|---|---|
| `backend/scripts/seed_menu_config.py` docstring | 数字按程序定义更新（`adminFeatureRules` 迁出后仍计 1 项）：决策 A（reports 也下线）= 12 类 65 项 = 77 行；决策 B（reports 保留并归位）= 12 类 66 项 = 78 行 |
| `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py` | 把硬编码的基线并集 83 改为新值（A 为 79 = 77 + 编排 2；B 为 80 = 78 + 编排 2）；数字与 docstring 同步 |
| `backend/app/tests/integration/test_menu_baseline_snapshot.py` | 应保持绿；新增断言：种子不含 `section.analytics` 及 supplier 项、`item.adminFeatureRules` 的 parent 为 `section.bizConfig`、`seed_permission_grant` 不含被移除的码 |
| `backend/app/tests/integration/test_seed_menu_config.py` | 按程序定义推导本身应绿；更新注释里「智能分析隐藏 4 个叶子」的过时描述 |
| 新增 `backend/app/tests/integration/test_collapse_analytics_menu.py` | 真实 PG：运行脚本两次幂等；`adminFeatureRules` 改挂成功；supplier 项 `visible=False`；分区仍存在且隐藏；`permission_grant` 行数不变；已被用户挪走的条目不被覆盖 |
| 前端 | 删除供应商两页与 API 及对应测试；三条路由删除、不重定向（未知路径落入 `App.tsx` 的 `path="*"` → `/` 兜底）；按 §4.3 决策 A 删除报告页与路由；`AppLayout.test.tsx` / `useMenuConfig.test.tsx` / `navigationAdapter.test.ts` 里的通用夹具无需改（不引用真实种子） |
| 研究零改动守卫 | 确认 `git diff --name-only` 不含 `research` 相关文件；`test_seed_menu_research.py` 保持绿 |

### 4.6 文档更新

- `Harness/wiki/system-capability-map.md`：§2.2 删除「智能分析」分区与 4 个叶子映射；
  `item.adminFeatureRules` 移到 §2.6「本体配置」行；计数（类/项/行）与日期快照更新；
  研究 §2.4 保持不动。
- `Harness/wiki/business-domain.md`：供应商 360 / 风险「侧栏入口」改为「由智能问答意图消费」；
  后端 API 仍在。
- `Harness/wiki/feature-catalog-rules.md`：菜单归属说明更新（挂到本体配置）。
- `Harness/wiki/frontend.md` / `README.md`（若列了路由）：移除已下线页面路由。
- 新增 `Harness/changes/<日期>-analytics-collapse/summary.md`（按《变更记录强制规范》9 段），
  含报告使用方核验 SQL 结果与决策记录、部署脚本执行记录。

## 5. 实施顺序（TDD）

1. **核验报告使用方**（只读 SQL），记录结果并确认决策 A / B（待确认项 D1）。
2. **写失败测试（RED）**：后端菜单守卫/基线测试 + 新脚本集成测试；前端路由/菜单断言。
3. **改种子与授权种子**：`seed_menu_config.py`、`seed_permission_grant.py`；同步 docstring 数字与 `test_v14_d10_menu_seed_alignment.py`。
4. **写存量收口脚本** `backend/scripts/collapse_analytics_menu.py`（UPDATE-only、幂等、dry-run 可选）。
5. **改前端**：删除供应商页面与路由（不重定向）；Feature 规则菜单归位由种子+脚本生效；按决策处理报告；清理仅被删页面使用的 API/i18n/测试。
6. **更新文档与变更记录**；按需写入 MEMORY 索引（按规范第 10 阶段）。
7. **验证**（只跑定向用例，禁止本地全量）：
   - 后端：`uv run pytest -vv app/tests/integration/test_menu_baseline_snapshot.py app/tests/integration/test_seed_menu_config.py app/tests/unit/test_v14_d10_menu_seed_alignment.py app/tests/unit/test_menu_config_delete_guard.py app/tests/integration/test_collapse_analytics_menu.py`
   - 前端：对应页面/菜单/路由测试与 `npm run build`
   - 真实库：在隔离测试库（5434）与目标库只读核验后执行收口脚本，复核 `/api/v1/menu-config`
   - 智能问答回归：供应商 360/风险提问仍返回卡片
8. **code-review / security-review**（本方案触及菜单授权面，按规则必过安全审查）。

## 6. 风险与回滚

| 风险 | 说明 | 缓解 |
|---|---|---|
| 存量 DB 删行引发 CASCADE | 2026-12-16 事故教训；删分区会连带子项与授权 | 脚本只 UPDATE 隐藏/改挂，不 DELETE；执行前备份 |
| 种子与运行时 DB 不一致 | 种子只 INSERT，存量库不会因改种子自动变化 | 显式收口脚本 + 部署步骤 + 校验 `/menu-config` |
| 隐藏行仍引用 i18n 键 | 存量 DB 的 `label_key` 指向 `menu.item.supplier360` 等 | 保留菜单 i18n 键（不删） |
| 旧书签/外部链接访问 `/supplier-360` | 页面已删 | 路由已下线（D2 确认不重定向）；未知路径落入 `path="*"` → `/` 兜底 |
| 误判报告无使用方 | 可能存在未登记的使用方 | 先做只读 SQL 核验并留档；保后端 API 与数据；按决策门执行 |
| 研究被误改 | 用户明确要求保持现状 | 零改动守卫 + diff 核对 |

**回滚**：前端回退提交即可恢复页面；存量菜单脚本的变更可通过备份的 `menu_config` /
`permission_grant` 行级恢复（脚本打印变更摘要，可逆：把 `visible` / `parent_id` 改回原值）；
后端无表结构/接口变更，无需迁移回滚。

## 7. 待确认项

- **D1（报告去留）**：✅ 已确认 **A**（下线入口、保留后端）。
- **D2（旧 URL）**：✅ 已确认 **下线**（删除路由，不重定向到 `/chat`）。
- **D3（文案）**：`item.adminFeatureRules` 的 `label_key` 现为「Feature 规则」；本次沿用，不改成中文「特征规则」（若需要可在迁移时一并调整）。

## 8. 验收清单

- [ ] 侧边栏不再出现「智能分析」；新装库种子无 `section.analytics` 与 supplier/reports（A 下）条目；
- [ ] 存量库收口脚本幂等执行两遍结果一致，未删除任何 `menu_config` / `permission_grant` 行；
- [ ] `item.adminFeatureRules` 出现在「本体配置」下且页面可正常访问；
- [ ] `/chat` 的供应商 360 / 风险问答回归通过；
- [ ] 报告按 D1 结论处理（A：页面路由下线且后端保留；B：页面保留并归位）；
- [ ] 菜单守卫、种子测试、删除守卫、新脚本测试、前端构建全绿；
- [ ] 研究分区相关文件零改动；
- [ ] wiki 与 `Harness/changes/<日期>-analytics-collapse/summary.md` 已更新。

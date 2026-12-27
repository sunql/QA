# 变更：v15-ui-workbench（对象工作台界面中文化与说明）

- **日期**：2026-12-27
- **作者**：Claude / phase3-reconciler
- **Phase**：V1.5 · 界面可用性（ONT-02 / ONT-03 / ONT-04 / ONT-05 前端）
- **状态**：done
- **关联变更**：[2026-12-23-v15-batch-handover](../2026-12-23-v15-batch-handover/summary.md)（AI 建模界面中文化，同一问题的另一半）
- **迁移版本**：无（**纯前端**改动，不动后端契约、不加 alembic 迁移）
- **规则依据**：[界面可用性与可理解性规范](../../rules/界面可用性与可理解性规范.md)（强制）
- **使用说明书**：[OBJECT-WORKBENCH-MANUAL.md](./OBJECT-WORKBENCH-MANUAL.md)

---

## 1. 需求

**背景**：2026-12-26 用户实测反馈「界面开发好以后不会使用，操作过程很多都是英文不知道怎么操作」。
《界面可用性与可理解性规范》落地后，AI 建模页签已完成中文化（commit `95af50b6`），
但**对象工作台**（菜单 `/object-workbench` → `/business-objects/:code`）仍是裸枚举时代：
关系类型直出 `SUPPLIES`、治理面板直出 `UNKNOWN` / `BREAKING` / `PROPOSAL_REVIEW`、
字段数据类型直出 `DATETIME`、向导下拉直出 `STRING`，页头直出 `PROCUREMENT` / `PurchaseOrder`
（内部标识无中文解释），且**没有顶部说明、没有列说明、没有动作说明、没有字段归属标注**。

**验收标准（用户视角、可测量）**：

1. 界面上**没有一个裸英文枚举 / 状态码**（逐个渲染代码核对）；未知枚举**回退显示原值**。
2. 契约标识符（对象代码 / 主数据域 / 本体类 / 技术标识 / 源表）**保留原键**（能反查接口），
   且**旁边有中文解释**；内部键不直接示人。
3. 页面顶部有中文说明：这页干什么 / 一句话类比 / 几步工作流 / **副作用边界**。
4. 每个动作按钮有一句话说明（做什么 / 有无不可逆后果 / 冲突怎么办）。
5. 表格**每一列**都有「这一列是什么」的 tooltip。
6. 每个输入项标了**归属模块**（按用户心智分组），**「留空会怎样」写在字段旁**。
7. 前端禁用条件覆盖后端该动作的**全部拒绝前提**（状态 + 来源 + 类型 + 权限）。
8. 错误信息**中文 + 可操作**（不只给错误码）。
9. 依赖与顺序显式（向导六步、字段依赖已标注）。
10. 有面向非专家的中文使用说明书（含中英对照表与术语小词典）。

---

## 2. 设计评审

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A · 逐页就地改**（只在现有 JSX 里补文案） | 每个组件里直接写 `t(...)` | ❌ 枚举散落 8 个组件 ⇒ 同一枚举会出现 8 种译法；列说明重复写；文件顶破 800 行 |
| **B · 集中枚举表 + 共享构件**（**采用**） | 新增 `objectWorkbenchLabels.ts`（枚举分组与回退规则）+ `objectWorkbenchUi.tsx`（表头 tooltip / 归属标签 / 标识符徽标），各面板只调用 | ✅ 枚举单一来源；未知值回退规则只有一处；新增面板自动继承 |
| **C · 后端下发中文标签** | 后端在 DTO 里带 `label` | ❌ 要改所有后端契约 + 迁移 + 前后端联调；且**枚举是前端展示口径**，放后端不合理（且违反「本次不新增后端接口」的边界） |

**最终决定**：采用 **B**。

- **未知值回退**：枚举取值在 TS 里登记「已知全集」（`ENUM_GROUPS`）⇒ 已知走 i18n，
  **未知直接显示原值**（不丢信息、不显示空白、不显示 `undefined`）。
  取值全集来自后端枚举 / 常量（`backend/app/domain/enums.py`、
  `backend/app/services/ontology_governance_service.py`、
  `backend/app/services/semantic_diff_service.py`、
  `backend/app/services/ontology_impact_service.py`）。
- **文件行数红线**：`ObjectWorkbenchPage.tsx` 原本 **826 行**（已过 800 行上限）⇒
  新增说明必须抽文件。本批抽出 7 个新文件（详见 §5），页面本体降到 **476 行**。
- **命名空间**：全部文案落在 `objectWorkbench.*`（本模块自有命名空间）⇒ 与并行分支不冲突。

---

## 3. 数据模型变更

**无**。本批不改任何表 / 列 / 索引 / CheckConstraint，不加 alembic 迁移。

---

## 4. 接口契约变更

**无**。不新增 / 不修改任何后端 API、DTO 字段、状态机。

- 未新增 API 模块导出函数（`frontend/src/api/objectWorkbench.ts` **零改动**）。
- 未新增后端接口。
- 复用既有接口：列表页用 `GET /api/v1/business-objects`，详情页用 `GET /api/v1/object-workbench/{code}`，
  字段写入用 `PUT /api/v1/object-workbench/{code}/fields/{propertyId}`。

---

## 5. 实现要点

### 5.1 新增文件

| 文件 | 作用 |
|---|---|
| `frontend/src/pages/object-workbench/objectWorkbenchLabels.ts` | **枚举单一来源**：19 个枚举分组 + 已知取值全集；`enumLabel()` 负责「已知走 i18n / 未知回退原值 / 空值占位」 |
| `frontend/src/pages/object-workbench/objectWorkbenchUi.tsx` | 共享构件：`columnTitle()`（表头 + ? 图标 tooltip）、`ownedFieldLabel()`（字段名 + 归属模块）、`IdentifierTag()`（保留原键 + 中文类别旁注） |
| `frontend/src/pages/object-workbench/ObjectWorkbenchIntro.tsx` | 顶部中文说明块 + 页头身份区（契约标识符旁注） |
| `frontend/src/pages/object-workbench/ObjectWorkbenchBody.tsx` | 四个正文分区（数据与知识 / 业务能力 / 权限治理 / 版本与运行） |
| `frontend/src/pages/object-workbench/ObjectWorkbenchNav.tsx` | 左侧分组导航（目录 + 同域 / 相关对象） |
| `frontend/src/pages/object-workbench/ObjectModelingFieldsTable.tsx` | 建模向导的两张字段表（已有字段只读 + 新增字段可编辑） |
| `frontend/src/pages/object-workbench/objectKnowledgeColumns.tsx` | 实例与知识面板的三组列定义 |
| `frontend/src/tests/objectWorkbenchLabels.test.tsx` | 新增用例（枚举 / 双语键集守卫 / 界面说明到位） |

### 5.2 改造文件

| 文件 | 改动 |
|---|---|
| `ObjectWorkbenchPage.tsx` | 抽走页头 / 说明 / 四个分区 / 导航；页面本体 826 → **476 行** |
| `ObjectWorkbenchListPage.tsx` | 入口页加中文说明 + 卡片标识符旁注 + 动作说明 |
| `ObjectFieldTable.tsx` | 两张表全部加列说明；角色枚举中文化；来源表 / 技术标识保留原键 + tooltip |
| `ObjectFieldDrawer.tsx` | 数据类型中文化；5 个输入项加**归属模块** + **「留空会怎样」**；只读信息补中文解释 |
| `ObjectGovernancePanel.tsx` | 待办种类 / 状态、变更类型 / 严重度、影响结论 / 维度 / 条目种类、分区 —— 全部枚举中文化；各表列说明 |
| `ObjectModelingWizard.tsx` | 六步向导加顶部说明；数据类型下拉中文；4 个输入项加归属模块 + 留空说明；按钮加说明 |
| `ObjectKnowledgePanel.tsx` | 抽走列定义；实例行状态 / 关系类型 / 候选状态 / 依据状态 / 证据状态 / 原因 / 定位类型中文化；错误改中文 + 可操作 |
| `ObjectActionsPanel.tsx` | 六列加说明；表单 4 项加归属模块；**非管理员前置禁用保存**（后端 403 前提） |
| `ObjectKpiDrawer.tsx` | 指标状态中文化；数据源内部编号旁注 |
| `i18n/zh-CN.ts` / `i18n/en-US.ts` | `objectWorkbench.*` **同步加键**（含 `enums` / `colHint` / `actionHint` / `fieldOwner` / `blankHint` / `intro` / `listIntro`） |

### 5.3 关键取舍

- **「查询实例 / 发布」两个按钮本页不执行动作**（真正的入口在别处）⇒ 保留权限位禁用，
  并在 tooltip + 点击提示里说明「发布在『语义发布』页完成」，不让用户点了没反应。
- **「数据源 ID」等内部编号保留原值**（能反查接口），旁边加中文解释 —— 不做「内部键不示人」的
  极端处理，因为它们是**契约标识符**而非内部状态键。
- **角色码（`ONT05_OPERATOR` 等）不翻译** —— 它们是 ACL 标识符，没有字典；
  列说明里明确写「这是系统角色代码，请到『角色管理』查」。
- **前端禁用条件**：字段保存（共享类 / 无权限 → `editable=false`）、
  建模提交（校验未过）、能力绑定保存（**新增**：非管理员）⇒ 覆盖后端拒绝前提的
  状态 / 来源 / 类型 / 权限四类。

---

## 6. 测试

| 用例 | 覆盖 |
|---|---|
| `tests/objectWorkbenchLabels.test.tsx`（13 例，**新增**） | 已知枚举中文化 / 未知枚举回退原值 / 空值占位 / 每个枚举取值双语齐全 / `objectWorkbench` 双语键集完全一致 / 顶部中文说明 / 标识符旁注 / 关系类型中文化 + 未知回退 / 五个分区可打开 / 指标关联 / 建模向导说明 / 字段抽屉数据类型 + 留空说明 / 字段归属标签 |
| `tests/ont05Actions.test.tsx`（10 例，**改**） | 新增「非管理员：保存按钮前置禁用并解释原因」；其余用例改为**管理员身份登录**（绑定写面仅限管理员） |
| `tests/ont03Governance.test.tsx`（改） | `UNKNOWN` 断言改为中文「无法核验（不允许激活）」 |
| `tests/ont04Knowledge.test.tsx`（改） | `AUDIT_REPORT` 断言改为中文「审核报告」 |
| `pages/__tests__/ont_02_wizard.test.tsx`（改） | 数据类型下拉断言由 `DECIMAL` 改为「小数」 |

**结果**：`npx tsc -b` 通过；`npx vitest run --coverage` **退出码 0**、
**350 个测试文件 / 3427 个用例全绿**、**无 `Errors` 行**、
全局 **functions 82.64%**（≥ 80%）；本模块 `pages/object-workbench` **functions 80.1%**。

---

## 7. 安全审查

- 触发 `security-reviewer` 的条件：本次**不改认证 / 授权 / 数据库 / 文件系统 / 外部 API / 支付**代码 ⇒ 不触发。
- 唯一与权限相关的改动：`ObjectActionsPanel` **新增「非管理员前置禁用保存」** ——
  这是**收紧**（把原来「点下去吃 403」变成「按钮直接禁用 + 说明」），不放宽任何边界。
- 未引入新的用户输入落库路径；枚举取值仅用于 i18n 查表，**不做 HTML 拼接**。
- 未新增密钥 / 凭据 / 外部调用。

**结论**：无 CRITICAL / HIGH 问题。

---

## 8. 部署验证

- **纯前端改动** ⇒ 无需迁移、无需后端重建、无需真实数据脚本。
- 前端构建产物按既有流程发版（`docker/Dockerfile.frontend`）。
- 冒烟：本地 `npx tsc -b` 通过 + 全量前端测试绿（退出码 0）；
  界面截图验证由使用者在部署后确认（说明书 §2 / §3 与界面一致）。

---

## 9. 关联

- **使用说明书**：[OBJECT-WORKBENCH-MANUAL.md](./OBJECT-WORKBENCH-MANUAL.md)（面向非专家，含中英对照表 + 术语小词典）
- **规则**：[界面可用性与可理解性规范](../../rules/界面可用性与可理解性规范.md)、
  [国际化与多语言规范](../../rules/国际化与多语言规范.md)、
  [前端列表分页规范](../../rules/前端列表分页规范.md)
- **同批姊妹变更**：[AI 建模界面中文化](../2026-12-23-v15-batch-handover/summary.md)
- **wiki**：`Harness/wiki/business-object-workbench.md`（对象工作台架构）
- **分支**：`feat/ui-workbench`（基线 `c8bfceac`）

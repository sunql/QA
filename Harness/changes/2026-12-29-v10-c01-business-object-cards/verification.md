# C01 · 验证（verification）

- **被测代码**：`892ce5862f8c73469cf24931bef0e8900539764e`（分支 `feat/c01-business-object-cards`）
- **改前基线**：`d3d6731a`（`origin/main`）
- **纪律**：真实浏览器 + 真实隔离后端 + 真实 PostgreSQL；无 mock 冒充；未写 5433/生产；未改 i18n 文件。

---

## 1. 环境与数据

| 组件 | 地址 / 库 | 说明 |
|---|---|---|
| 后端（隔离） | `http://127.0.0.1:18011` | worktree `c01/backend` 源码 + `.worktrees/d01/backend/.venv`；`DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_c01`；`RATE_LIMIT_ENABLED=false`；`ENABLE_NAV_CENTERS=true`、`AUTH_MODE=real`、`WIKI_VECTOR_SYNC_ENABLED=false` |
| 前端（隔离） | `http://localhost:5191` | worktree `c01/frontend`（vite dev, `NAV_UI_BACKEND_URL=http://127.0.0.1:18011`） |
| 数据库 | 5434 `qa_metadata_test_c01`（`alembic 0234`） | 独立库；**未写 5433**；未碰他人专用库（`qa_metadata_test_ui06/dev12/...`） |
| 共享/他人资源 | 未触碰 5173/8000/5180/18000；未重建镜像；未生产写入 | — |

> **环境事实记录**：开工时 D01 隔离库 `qa_metadata_test_d01` 可用（5181→18001）；
> 23:43 写入本包种子（7 对象）后，23:46 实测该库被**外部进程重置**（`users/organizations/roles` 归零、
> `ontology_class/business_object` 清空），并非本包操作。为保证可重复与不干扰他人，本包改用 5434 上的
> **独立库 `qa_metadata_test_c01`** 与独立端口 5191→18011。`/tmp/qa_d01/d01.env` 的口令只经环境变量
> 传入，未写入仓库/证据/日志（`seed-c01.sql` 不含口令哈希）。

**种子**（`evidence/seed-c01.sql`，库名守卫 `qa_metadata_test_c01`）：8 个业务对象（矩阵见 §2）；
组织 3 / 用户 4（含只读身份 `c01_viewer` 角色 `c01_readonly`）；4 条 `semantic_release`
（ACTIVE / ARCHIVED / DRAFT / VALIDATED）与发布指针；7 个头表类（含幽灵标识与无对象类型）。

**账户口令**（只经环境变量）：admin（C01 本地重置，`must_change_password=false`）与只读 `c01_viewer`
均以 D01 环境变量中的口令哈希写入测试库；证据中不出现口令。

---

## 2. 真实数据矩阵覆盖

数据来源：`evidence/api-business-objects-list.json`（admin GET `/api/v1/business-objects`，HTTP 200，8 条）、
`evidence/run-c01-after.json`（真实浏览器卡片/列表读数）、`evidence/api-detail-C01BOTH.json`、
`evidence/api-detail-C01GHOST.json`。

| 对象 code | 责任部门 | 责任人 | 发布状态（API） | 卡片显示 | 列表显示 | 说明 |
|---|---|---|---|---|---|---|
| `C01BOTH` | D01 采购部 | D01 采购角色 | `PUBLISHED`（ACTIVE 指针） | 已发布（绿）· 责任部门：D01 采购部 / 责任人：D01 采购角色 | 同；图标 supplier | **都全 × 已发布** |
| `C01DEPT` | D01 法务部 | null | `null`（无指针） | 待维护 · 责任部门：D01 法务部 / 责任人：待维护 | 同；图标 order | **仅部门 × 待维护**（部门不冒充人） |
| `C01USER` | null（显示名） | D01 法务角色 | `ARCHIVED`（ARCHIVED 指针） | 已归档 · 责任部门：待维护 / 责任人：D01 法务角色 | 同；图标 receipt | **仅人 × 已归档 / 两视图一致** |
| `C01NONE` | null | null | `null` | 待维护 · 两行均待维护；超长名称省略 + tooltip | 同；图标 order | **都缺 × 待维护 + 长文本** |
| `C01GHOST` | 标识 `ghost_dept`→显示名 null | 标识 `ghost_user`→显示名 null | `DRAFT` | 草稿 · 两行均待维护（不显示幽灵标识/人名） | 同 | **标识解析不到实体**（B01 §5.3-2） |
| `C01CUSTOM` | D01 普通业务组 | D01 普通角色 | `PENDING`（VALIDATED 指针） | 待维护 · 两行有值；英文名/描述原文保留 | 同；图标 unknown | **自定义英文值不误翻译** |
| `C01UNBOUND` | null | null | `null` | 待维护 · 两行待维护 + 「待完善」 | 同 | 未绑头表类 |
| `C01MATERIAL` | D01 采购部 | null | `null` | 待维护 · 责任部门：D01 采购部 / 责任人：待维护；图标 material | 同 | 物料类型图标 |

**B01 反例核对**：
- `null` 状态不回落「已发布」（`C01DEPT/C01NONE/C01UNBOUND/C01MATERIAL` 均显示「待维护」）；
- 空责任不覆盖已发布（`C01BOTH` 已发布 + 有责任；另有单测覆盖「已发布 + 无责任 ⇒ 已发布 + 责任待维护」）；
- 未知状态字面量回退原文、不显示 undefined（单测 `CUSTOM_STATE` → `CUSTOM_STATE`）；
- 不读 `objectOwner` / 旧 `responsibility` / `owner` / `status`（单测钉住）。

---

## 3. 测试命令与退出码

执行目录：`.worktrees/c01/frontend`（`npx` 使用共享 `node_modules` 软链）。

| # | 命令 | 退出码 | 结果 | 日志 |
|---|---|---|---|---|
| 1 | `npx vitest run src/tests/c01BusinessObjectCards.test.tsx <15 个相邻既有测试文件>`（C01 新 20 例 + 业务对象/列表/视角/工作台/toast/身份恢复相关） | **0** | **16 files / 219 tests passed** | `evidence/vitest-related.log` |
| 2 | `npx vitest run --reporter=dot`（全量前端单测） | **0** | **410 files / 4261 tests passed** | `evidence/vitest-full.log` |
| 3 | `npx tsc -b` | **0** | 类型通过 | `evidence/tsc.log` |
| 4 | `git diff --check` | **0** | 无空白/log 问题 | — |
| 5 | `NAV_C01_PHASE=before … npx playwright test -c e2e/v13-c01.playwright.config.ts --workers=1` | **0** | 1 passed（8 场景 before 实拍） | `evidence/run-c01-before.json` + `evidence/shots/*_before_d3d6731a.png` |
| 6 | `NAV_C01_PHASE=after NAV_C01_SHA=892ce586 … npx playwright test -c e2e/v13-c01.playwright.config.ts --workers=1` | **0** | 1 passed（13 场景 after 实拍） | `evidence/playwright-c01-after.log`、`run-c01-after.json`、`shots/*_after_892ce586.png` |
| 7 | `NAV_C01_BACKEND_PID=… NAV_C01_BACKEND_CMD=… npx playwright test -c e2e/v13-c01-retry.playwright.config.ts --workers=1`（真实 SIGTERM 断后端 → 失败态 → 重启 → 真点「重试」） | **0** | 1 passed；**toastCount=1**；恢复后卡片可见 | `evidence/playwright-c01-retry.log`、`run-c01-retry.json`、`shots/C01_failure_after_892ce586.png`、`shots/C01_retry_recovered_after_892ce586.png` |
| 8 | 只读身份 HTTP 越权核对（真实 18011） | — | admin 200/8；viewer 列表 200 `[]`；viewer 详情/新建/改/删 **403** 且响应体无受限元数据 | `evidence/authz-check.log` |

> **历史过程说明**：首轮全量（宽度修正前）出现 1 例与本包无关的计时抖动
> `AiAppDesignerWizard > 发布冲突时提示刷新`（`expected spy 5 times, got 4`）；单跑该文件
> **13/13 通过**（`evidence/vitest-aiwizard-rerun.log`）；最终代码全量重跑 **4261/4261 通过**（exit 0）。

---

## 4. 逐项验收

### 4.1 任务书 §3 验收与反例

| 验收项 | 预期 | 实测 | 证据 | 状态 |
|---|---|---|---|---|
| 真实数据矩阵：仅部门/仅人/都缺/都全 × 已发布/待维护/归档 | 8 组合覆盖，缺项各自独立 | 见 §2 表（含 PENDING/DRAFT/未绑类/幽灵标识） | `api-business-objects-list.json`、`run-c01-after.json` | ✅ PASS |
| 两视图一致（列表/卡片） | 状态、部门、责任人同一映射 | 卡片与列表均调用 `readBusinessObjectCardMeta`；列表表头 `状态 / 责任归属`，行内两行独立；`C01DEPT` 列表显示 责任部门 D01 法务部 + 责任人待维护，与卡片一致 | `shots/C01_list_normal_after_892ce586.png`、`C01_card_normal_after_892ce586.png`、单测「列表与卡片两视图一致」 | ✅ PASS |
| 详情一致 | 详情页头展示同一状态/责任部门/责任人 | `C01BOTH` 详情页头：`状态：已发布`、`责任部门：D01 采购部`、`责任人：D01 采购角色`（与卡片/列表一致） | `shots/C01_detail_both_after_892ce586.png`、单测「WorkbenchIdentity 展示…」 | ✅ PASS |
| 责任部门/责任人独立；缺项各自待维护；不把部门当人 | 只有部门 ⇒ 责任人待维护 | `C01DEPT` 卡片/列表：责任部门=D01 法务部、责任人=待维护；单测覆盖仅部门/仅人/都缺/都全/幽灵标识/`objectOwner` | 单测、`run-c01-after.json` 卡片刻度 | ✅ PASS |
| 分组切换：对象类型 / 责任部门 / 责任人 + 未维护组 | 三组可用，未维护排最后，卡片与列表共用 | 实拍组标题：type=`主数据 Master / 交易单据 Transaction / 参考配置 Reference / 事件 Event / 未维护`；department=`D01 采购部 / D01 法务部 / D01 普通业务组 / 未维护`；user=`D01 采购角色 / D01 法务角色 / D01 普通角色 / 未维护`；列表分组 4 个表格 | `run-c01-after.json`、`shots/C01_group_*`、单测 | ✅ PASS |
| 卡片 code / 域 code 范围评估与修复 | 业务视角隐藏，技术保留 | 业务卡片 `linkText=供应商`（无 code）、domain=`采购域`（无域码）；技术列表仍含 `代码` 列且主/附域原码保留 | before/after 指标（§5）、`shots/C01_technical_list_after_892ce586.png`、单测 | ✅ PASS |
| 列表图谱标签评估 | 不隐藏有用业务标识 | 业务/技术列表与卡片均保留 `图标签`（本体类名） | 实拍、单测 | ✅ PASS（记后续=保留） |
| 对象类型图标（供应商/物料/订单/到货/未知兜底） | 4 类 + 兜底 | `data-kind`：C01BOTH=supplier、C01MATERIAL=material、C01DEPT/C01NONE=order、C01USER=receipt、C01CUSTOM/C01GHOST/C01UNBOUND=unknown | `run-c01-after.json`、单测 | ✅ PASS |
| 搜索 | 代码/名称模糊、不区分大小写；空态 | `q=幽灵`/`q=超长`/`q=Custom`/`q=不存在…` 均正确；空态展示既有文案 | `shots/C01_empty_search_*`、`C01_long_name_*`、`C01_english_custom_*`、单测 | ✅ PASS |
| 分页 | 卡片/列表/分组按 URL `page` | 单测 25 行：卡片第 1 页 20 / 第 2 页 5；分组第 2 页 5；列表沿用 `tablePagination` | 单测「分页（卡片与分组）」 | ✅ PASS |
| 空态 | 既有 Empty 文案 | `C01_empty_search` 实拍文案「没有匹配的业务对象…」 | `shots/C01_empty_search_after_892ce586.png` | ✅ PASS |
| 失败态可恢复 | 真实断后端 → 错误 Alert → 重启 → 点重试恢复 | 进程级 SIGTERM → 失败态截图 → 重启 18011 → 点「重 试」→ 卡片恢复 | `run-c01-retry.json`、`shots/C01_failure_*` / `C01_retry_recovered_*` | ✅ PASS |
| 重复 toast | 同一时刻最多 1 条全局错误提示 | 真实断后端后 `toastCount=1` | `run-c01-retry.json` | ✅ PASS |
| 权限：角色过滤 + 无权限操作服务端拒绝 | 非 admin 列表过滤；详情/写 403 不泄漏 | viewer 列表 200 `[]`；详情/新建/改/删 403，body 仅通用错误文案 | `authz-check.log`；只读 UI 写入口隐藏：既有单测 `ui07BusinessObjectPage` / `BusinessObjectPage` | ✅ PASS |
| 长文本 | 名称/描述省略可看完整值，不撑破 | 卡片 C01NONE 省略 + tooltip；列表名称/描述 `ellipsis` + title；实拍无越界/无横滚 | `shots/C01_long_name_*`、`C01_card_normal`、`C01_list_normal` | ✅ PASS |
| 保留自定义英文值，不误翻译业务数据 | 英文名/描述原样 | `C01CUSTOM` 卡片/列表显示 `Custom English Object`、`Custom English description retained as-is` | `shots/C01_english_custom_after_892ce586.png`、单测 | ✅ PASS |
| 技术字段与系统 labels 按标准 | 业务无线技术列/码，技术全在；中文 labels | `C01_list_normal` 表头无代码列；`C01_technical_list` 含代码列与原码；状态/责任 labels 中文（英文态走英文/兜底不裸 key） | 实拍、单测双语兜底 | ✅ PASS |
| i18n 文件未改 | 不得修改 `frontend/src/i18n/*.ts` | `git diff d3d6731a -- frontend/src/i18n` 为空；新文案字典优先 + 双语兜底 | `git diff` | ✅ PASS |

### 4.2 原型 / 视觉逐项差异（1440×900）

对照基准：`docs/1227/QA_Harness_下一批收口_V1.0/参考/最早确认UI原型.png`（883×912）与
`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`；沿用 UI-V15 已闭合项（不改样式值）。

| 判定点 | 原型 / 标准 | 改前实测（d3d6731a） | 改后实测（892ce586） | 结果 |
|---|---|---|---|---|
| 卡片信息顺序 | 图标 → 名称 → 中文域 → 状态（责任按需） | 图标→名称(+code)→域(+域码)→状态→责任人合并行 | 图标→名称（无 code）→中文域（无域码）→状态→**责任部门行+责任人行**→描述→图标签/附域 | ✅ 对齐（含本包业务语义） |
| 卡片对象码 / 域码 | 原型无；UI-V08「放详情技术区」 | `供应商C01BOTH`、`采购域PROCUREMENT` | 业务卡片 `供应商`、`采购域`；技术视角保留 | ✅ **FIX（GAP-04）** |
| 责任展示 | 原型未列；C01 要求独立 | 单行「责任人：D01 法务部」（部门当人） | 两行：责任部门 / 责任人，缺项各自待维护 | ✅ **FIX（GAP-01）** |
| 类型图标 | 4 类图标可区分 | 全部统一 Appstore | supplier=Shop、material=CodeSandbox、order=Profile、receipt=Inbox、unknown=Appstore | ✅ **FIX（GAP-05）** |
| 真实已发布绿 | #21966A | `rgb(33,150,106)` | `rgb(33,150,106)`（未回归） | ✅ PASS |
| 卡片外观/字号/标题色 | 16px 名称 / 正文 14 / 辅助 13 / #161B22 | — | 样式变量未改；实拍保持 | ✅ PASS（沿用 UI-V15 闭合） |
| 首排卡片顶 ≤260px | ≤260 | 239px | **239px** | ✅ PASS |
| 卡片列数 | 宽屏自适应 | 1440→3 | 1440→3（8 卡片） | ✅ PASS |
| 列表技术字段 | 业务隐藏对象码/域码 | 无代码列/无域码 | 无代码列/无域码；新增状态/责任列 | ✅ PASS（+GAP-02） |
| 分组 | —（新增业务语义） | 无 | 三种维度 + 未维护组（卡片/列表） | ✅ **FIX（GAP-03）** |
| 详情页头 | —（一致性） | 无状态/责任标签 | 状态/责任部门/责任人三标签（与列表卡片一致） | ✅ **FIX（GAP-07）** |
| 页标题文案 | 原型「业务对象管理」 | 「业务对象」 | 「业务对象」（DEV-10 待用户裁定） | ⚠️ 保持不改 |
| 英文态系统 labels | DEV-17 用户决定保留中文 | 保持 | 保持（业务数据英文原样） | ⚠️ 用户决定不修 |
| 空态 | 既有 Empty | 文案一致 | 文案一致 | ✅ PASS |
| 数据差异声明 | — | 7 个对象 | 8 个对象（改前实拍后补 `C01MATERIAL` 以覆盖物料类型图标；仅影响卡片数与行数，不影响结构/字号/色值/列数/分组判定） | 已声明 |

### 4.3 范围待确认项结论（逐条）

| 项 | 结论 | 依据 |
|---|---|---|
| 卡片对象码 | **修**：业务视角隐藏，技术视角保留 | UI-V08 §3.2 + 视觉标准通用行「技术字段泄漏」；原型无 code |
| 卡片域码原值 | **修**：同上（主域/附域/域标签） | 同上 |
| 卡片 tooltip / aria 中 code | **修**：业务视角仅名称 | 同上（避免技术字段经辅助技术泄漏） |
| 列表图谱标签（本体类名） | **记后续 / 保留** | 是有用业务标识；UI-V08 未列为技术字段；UI-V15 第 55 行业务列表含图标签判 PASS |
| 页标题 / DEV-17 | 不改（任务书明确） | DEV-10 待用户；DEV-17 用户决定保留中文 |

---

## 5. 改前 / 改后关键实测（原始数据 `run-c01-before.json` / `run-c01-after.json`）

**1440×900 卡片视图（业务视角）**

| 指标 | 改前 d3d6731a | 改后 892ce586 |
|---|---|---|
| 页标题 | 业务对象 / 20px/600 / #161B22 | 同（未改） |
| 首排卡片顶 | 239px | **239px** |
| 列数 | 3 | 3 |
| 卡片数 | 7 | 8（含新增 C01MATERIAL，见数据差异声明） |
| `C01BOTH` 链接文本 | `供应商C01BOTH` | `供应商`（业务视角无 code） |
| `C01BOTH` 域文本 | `采购域PROCUREMENT` | `采购域`（业务视角无域码） |
| `C01BOTH` 责任 | `责任人：D01 采购角色`（单行合并） | `责任部门：D01 采购部` + `责任人：D01 采购角色`（两行独立） |
| `C01DEPT` 责任 | `责任人：D01 法务部`（**部门当人**） | `责任部门：D01 法务部` + `责任人：待维护` |
| `C01GHOST` 责任 | `责任人：待维护`（单行） | `责任部门：待维护` + `责任人：待维护` |
| 已发布 Tag 计算样式 | rgb(33,150,106) / bg rgb(234,247,240) | 同（#21966A 未回归） |
| 图标 `data-kind` | 无（统一图标） | supplier / material / order / receipt / unknown |

**1440×900 列表视图**

| 指标 | 改前 | 改后 |
|---|---|---|
| 业务视角表头 | 名称 / 主数据域 / 附加数据域 / 图标签 / 描述 / 操作 | **名称 / 主数据域 / 附加数据域 / 状态 / 责任归属 / 图标签 / 描述 / 操作** |
| 技术视角表头 | 代码 / 名称 / 主数据域 / 附加数据域 / 图标签 / 描述 / 操作 | **代码 / 名称 / 主数据域 / 附加数据域 / 状态 / 责任归属 / 图标签 / 描述 / 操作** |
| 业务视角对象码/域码 | 隐藏 | 隐藏（未回归） |
| 责任列 | 无 | 两行独立（责任部门 / 责任人；缺项待维护） |
| 长文本 | 名称多行撑高 | 名称/描述省略 + title（不撑破、无横滚） |

**分组实拍结果（`run-c01-after.json`）**

| 场景 | URL | 组标题（实测） |
|---|---|---|
| 按对象类型 | `?perspective=business&view=card&group=type` | 主数据 Master（2）/ 交易单据 Transaction（2）/ 参考配置 Reference（1）/ 事件 Event（1）/ 未维护（2） |
| 按责任部门 | `?perspective=business&view=card&group=department` | D01 采购部 / D01 法务部 / D01 普通业务组 / 未维护（最后） |
| 按责任人 | `?perspective=business&view=card&group=user` | D01 采购角色 / D01 法务角色 / D01 普通角色 / 未维护（最后） |
| 列表 + 分组 | `?perspective=business&view=list&group=department` | 4 个分组表格 + 组标题 + 计数 |

**失败态 / 重试 / toast（`run-c01-retry.json`）**

```json
{"toastCount": 1, "status": "captured",
 "failureScreenshot": ".../C01_failure_after_892ce586.png",
 "recoveredScreenshot": ".../C01_retry_recovered_after_892ce586.png"}
```

---

## 6. 实拍清单（全部为整页真实截图，未 mock / 未改 DOM）

目录：`Harness/changes/2026-12-29-v10-c01-business-object-cards/evidence/shots/`

| 场景 | 改前（d3d6731a） | 改后（892ce586） |
|---|---|---|
| 卡片正常（1440） | `C01_card_normal_1440x900_before_d3d6731a.png` | `C01_card_normal_1440x900_after_892ce586.png` |
| 列表正常 | `C01_list_normal_1440x900_before_d3d6731a.png` | `C01_list_normal_1440x900_after_892ce586.png` |
| 缺字段（幽灵责任） | `C01_missing_responsibility_1440x900_before_d3d6731a.png` | `C01_missing_responsibility_1440x900_after_892ce586.png` |
| 空态 | `C01_empty_search_1440x900_before_d3d6731a.png` | `C01_empty_search_1440x900_after_892ce586.png` |
| 技术视角列表 | `C01_technical_list_1440x900_before_d3d6731a.png` | `C01_technical_list_1440x900_after_892ce586.png` |
| 长名 + tooltip | `C01_long_name_1440x900_before_d3d6731a.png` | `C01_long_name_1440x900_after_892ce586.png` |
| 自定义英文 | `C01_english_custom_1440x900_before_d3d6731a.png` | `C01_english_custom_1440x900_after_892ce586.png` |
| 详情页头 | `C01_detail_both_1440x900_before_d3d6731a.png` | `C01_detail_both_1440x900_after_892ce586.png` |
| 分组：类型 | — | `C01_group_type_1440x900_after_892ce586.png` |
| 分组：部门 | — | `C01_group_department_1440x900_after_892ce586.png` |
| 分组：责任人 | — | `C01_group_user_1440x900_after_892ce586.png` |
| 分组：列表+部门 | — | `C01_group_department_list_1440x900_after_892ce586.png` |
| 失败态 / 重试恢复 | — | `C01_failure_after_892ce586.png` / `C01_retry_recovered_after_892ce586.png` |

---

## 7. 未覆盖 / 待确认（不宣称完成）

| 项 | 说明 | 责任 |
|---|---|---|
| 控制器补 i18n key（9 个） | 未改 i18n 文件；当前由 `businessObjectUiText.ts` 双语兜底，缺键不裸 key（单测覆盖） | 控制器 / A 线 |
| 五档全量截图（1920/1280/1024/390/883） | 本包验收按 1440×900 前后实图；五档既有 UI-V15 证据未被覆盖；C02 可复用本包 spec 扩展 | C02 / D 线 |
| DEV-10 页标题、DEV-17 中文保留 | 任务书明确不改 | 控制器/用户 |
| 域/全局发布交叠 D-B01-01、存量指针回填 B03-6 | B01 已登记为已知限制/数据治理项 | 控制器 / D 线 / 业务 |

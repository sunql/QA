# UI-V15-A · V1.3 批次 1「记录改前 V31」实拍证据

> 状态：**改前实拍完成 ⇒ WAIT_USER**（按任务书 §3.3 首验交用户；用户未明确确认前不推广、不锁样板）
> 日期：2026-12-29 ｜ 责任线：D ｜ 分支：`feat/v13-d01` ｜ worktree：`.worktrees/v13-d01`
> 候选基线（改前 SHA）：**`f2e45d72`**（= #368 合入后、#369 UI-V01 视觉样板作用域合入前的 main）
> 任务书：`docs/1227/QA_NAV_UI_Harness_V1.3/任务/UI-V15_两阶段实拍与人工确认.md`
> 视觉标准：`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`
> 唯一设计依据：`docs/1227/QA_NAV_UI_Harness_V1.3/参考/最早确认UI原型.png`（883×912）
> 约束遵守：**真实浏览器 + 真实后端 + 禁止 mock**（未拦截 /api/v1、未造静态 HTML、未替换样式、未改 DOM 伪造状态）；
> **未写入 5433 `qa_metadata`**（全部写入 5434 `qa_metadata_test_ui06`）；未动 5180/18000 共享栈；未 push / 未开 PR / 未合并；
> 交付物**不含账号口令、密钥或客户数据**（口令只经环境变量传入，合成身份见 §1.3）。

---

## 1. 采集环境与身份

### 1.1 隔离栈（采集期间；采集完成后已全部停止）

| 组件 | 地址 | 代码基线 | 说明 |
|---|---|---|---|
| 后端（uvicorn） | `http://127.0.0.1:18010` | `f2e45d72`（worktree `backend/`） | 指向 **5434 `qa_metadata_test_ui06`**；`ENABLE_NAV_CENTERS/AI_APPLICATIONS/AI_APP_DESIGNER/AGENT_ORCHESTRATION=true`、`WIKI_VECTOR_SYNC_ENABLED=false`、`RATE_LIMIT_ENABLED=false`、`APP_ENV=development`；`JWT_SECRET` 仅存本机环境变量（不入库、不入证据） |
| 前端（vite dev） | `http://localhost:5182` | 同上 | `NAV_UI_BACKEND_URL=http://127.0.0.1:18010`；`/api` 反代到该后端 |
| 探活 | `GET /api/v1/health` → 200；`GET /api/v1/menu-config/navigation` → 200 | | 导航接口返回 **7 中心 / 61 个授权叶码** |

> 采集期间**未**触碰 5180 / 18000（其它会话可能占用）与 5433 `qa_metadata`（共享/生产同体库）。

### 1.2 身份（合成）

| 身份 | 用途 | 来源 | 说明 |
|---|---|---|---|
| 合成 admin | 全部基线与追加场景 | 5434 `qa_metadata_test_ui06` 的 `users` 表 | 口令哈希在**测试库**内重置（任务书允许）；角色 `admin`；**证据中只写「合成 admin」** |
| 合成只读身份 `v13viewer` | 只读场景 | 本包新增（见 §1.3 / 种子脚本） | 角色 `v13_viewer`（**不含 admin**）⇒ 前端 `canMaintain=false` ⇒ 页面出现真实只读提示条；只授 `item.businessObjects` 一个叶码 |

### 1.3 合成数据（真实写库，非 mock）

| 对象 | 说明 |
|---|---|
| `business_object.V13D01LONG`（长名） | 名称「供应商准入与年度寻源策略协同管理业务对象（含全生命周期）」⇒ 卡片省略号 + tooltip 场景 |
| `business_object.V13D01MULTI`（多域） | 主域 `PROCUREMENT` + 附域 `QUALITY`/`LOGISTICS` ⇒ 多域场景 |
| `business_object.V13D01RO`（只读可见对象） | 绑头类（`source_table=public.v13_ro_object`）+ 全表资产授权 ⇒ 只读身份可见 1 个对象 |
| `ontology_class` / `data_source` / `schema_cache` / `permission_grant` / `data_permission_asset_grant` / `roles` / `user_roles` / `users` | 只读身份与资产授权链（口径见 `backend/app/services/business_object_scope.py`） |

种子脚本：`docs/nav/evidence/UI-V15-A-before-seed.sql`（**只允许对 5434 测试库执行**；口令哈希经 `-v viewer_hash=` 传入，脚本内无明文）。

> 运维备注（实测踩坑）：`business_object` 新码必须**重启后端**才会进 `businessObjectRegistry` 缓存；
> 否则 `BusinessObjectRead` 的运行期校验抛 `Invalid business object code` ⇒ **整个列表接口 500**（见 §5 DEV-20）。

---

## 2. 采集命令与退出码

采集器：`frontend/e2e/v13-d01-before.spec.ts`（真实 Playwright + 真实后端；每场景**独立浏览器上下文**，避免 localStorage 视图偏好互相污染）。

```sh
cd frontend
# ① 五档基线 + 883×912 对照图 + 1440 追加场景 + 390 菜单展开
NAV_UI_BASE_URL=http://localhost:5182 NAV_UI_USERNAME=<合成admin> NAV_UI_PASSWORD=<口令> \
NAV_UI_SHA=f2e45d72 NAV_UI_SHOTS_DIR=shots/v13-before NAV_UI_RUN_FILE=run-v13-before.json \
NAV_UI_D01_STEP=main \
npx playwright test -c e2e/v13-d01-before.playwright.config.ts --workers=1 --reporter=list
# ⇒ exit 0（1 passed，≈36s）

# ② 只读身份实拍
… NAV_UI_D01_STEP=readonly NAV_UI_VIEWER_USERNAME=v13viewer NAV_UI_VIEWER_PASSWORD=<口令> …
# ⇒ exit 0（1 passed，≈3s）

# ③ 失败重试（真实 SIGTERM 断后端 → 失败态 → 重启后端 → 真实点「重试」恢复）
… NAV_UI_D01_STEP=retry NAV_UI_BACKEND_PID=<pid> NAV_UI_BACKEND_CMD='<重启命令>' NAV_UI_BACKEND_CWD=<worktree>/backend …
# ⇒ exit 0（1 passed，≈9s）
```

过程性失败（保留可追溯，均已修复后重跑通过）：

| 轮次 | 现象 | 处置 |
|---|---|---|
| 继承前序执行者 | 五档基线已采（`run-v13-before.json` 原有 5 条），长名/多域种子数据在其后插入 ⇒ 基线与数据不一致 | **重拍**全部基线（同一 phase/sha 同名覆盖），保证一套证据与一份数据自洽 |
| 第 1 轮本包 | 测试超时 180s（6 视口 + 9 场景 > 预算）；且「列表视图」把 `view=list` 偏好写进 localStorage ⇒ 后续卡片场景找不到卡片而挂起 | 超时改 900s；每场景独立上下文；`use.actionTimeout=30s` |
| ③ 第 1 轮 | `.ant-alert-error button` + `hasText:/重试/` 匹配不到 —— antd 对两个汉字的按钮插入间距，实际文案是 **「重 试」** | 改 `getByRole("button", { name: /重\s*试/ })` |
| ② 第 1 轮 | 只读截图出现「加载业务对象失败（500）」—— 新码未进 `businessObjectRegistry` 缓存（缓存只在后端启动时 warmUp） | 重启后端（warmUp）后重拍；**最终采集顺序固定为**：先跑 ① ③（后端在 ③ 末尾会重启，此时库里无 V13D01RO）→ 再写入 V13D01RO → 重启后端 → 再跑 ② |

---

## 3. 交付物

| 文件 | 说明 |
|---|---|
| `docs/nav/ui/shots/v13-before/**`（**20 张 PNG**） | 改前实拍原图（整页截图，未裁切、未局部替代） |
| `docs/nav/ui/run-v13-before.json` | 逐视口 / 逐场景运行记录（`schema=nav-ui-run/v1`，沿用既有字段并扩展 `rows.V31.scenarios[]`） |
| `docs/nav/evidence/UI-V15-A-before.md` | 本文件 |
| `docs/nav/evidence/UI-V15-A-before-seed.sql` | 合成只读身份 + 合成演示数据种子（仅 5434） |
| `frontend/e2e/v13-d01-before.spec.ts` | 本包采集 spec（真实浏览器/真实后端/禁 mock；只编排场景） |
| `frontend/e2e/support/v13D01Before.ts` | 采集脚手架（计算样式实测 / 截图落盘 / 运行记录合并 / 失败重试编排） |
| `frontend/e2e/v13-d01-before.playwright.config.ts` | 采集专用 Playwright 配置（固定浅色/中文/DPR 1/workers=1） |
| `frontend/e2e/support/navUiReal.ts`（**改**） | 前序执行者已改：`shotsDirRelative()`（`NAV_UI_SHOTS_DIR`）与 `runReportPath()`（`NAV_UI_RUN_FILE`）可配置 ⇒ 本批次证据**不覆盖** UI-06 既有 `shots/before` 与 `run-before.json` |

**未改动任何产品代码**（`frontend/src`、`backend/app` 零改动）；本包只新增采集器与证据。

---

## 4. 逐视口 / 逐场景清单（20 张）

### 4.1 五档基线 + 883 对照图（7 张）

| # | 视口 | 落地 URL | 导航接口 | 叶码 | 卡片列数 | 首排卡片顶 | 文件 |
|---|---|---|---|---|---|---|---|
| 1 | 1440×900 | `/business-objects` | 200 | ✔ | 3 | 423px | `V31_business_1440x900_before_f2e45d72.png` |
| 2 | 1920×1080 | `/business-objects` | 200 | ✔ | 4 | 423px | `V31_business_1920x1080_before_f2e45d72.png` |
| 3 | 1280×800 | `/business-objects` | 200 | ✔ | 3 | 423px | `V31_business_1280x800_before_f2e45d72.png` |
| 4 | 1024×768 | `/business-objects` | 200 | ✔ | 3 | 423px | `V31_business_1024x768_before_f2e45d72.png` |
| 5 | 390×844 | `/business-objects` | 200 | ✔ | 1 | 551px | `V31_business_390x844_before_f2e45d72.png` + `…_full.png`（长页整页） |
| 6 | **883×912**（与原型同尺寸） | `/business-objects` | 200 | ✔ | 2 | 423px | `V31_business_883x912_before_f2e45d72.png` |

### 4.2 1440 追加场景（13 张）

| # | 场景 | 落地 URL | 导航接口 | 文件 |
|---|---|---|---|---|
| 7 | 帮助展开 | `/business-objects`（抽屉展开） | 200 | `V31_help_1440x900_before_f2e45d72.png` |
| 8 | 技术视角 | `/local-import?perspective=technical` | 200 | `V31_technical_1440x900_before_f2e45d72.png` |
| 9 | 列表视图 | `/business-objects?view=list` | 200 | `V31_list_1440x900_before_f2e45d72.png` |
| 10 | 搜索后 | `/business-objects?q=采购` | 200 | `V31_search_1440x900_before_f2e45d72.png` |
| 11 | 长名 | `/business-objects`（V13D01LONG + tooltip） | 200 | `V31_longname_1440x900_before_f2e45d72.png` |
| 12 | 多域 | `/business-objects`（V13D01MULTI + 附域标签） | 200 | `V31_multidomain_1440x900_before_f2e45d72.png` |
| 13 | 真实发布与责任缺失 | — | — | **BLOCKED**（见 §6） |
| 14 | 只读 | `/business-objects`（只读身份，1 卡片） | 200 | `V31_readonly_1440x900_before_f2e45d72.png` |
| 15 | 空态 | `/business-objects?q=V13D01-NO-SUCH-OBJECT` | 200 | `V31_empty_1440x900_before_f2e45d72.png` |
| 16 | 失败重试（失败态） | `/business-objects`（后端断开 ⇒ 导航 500） | **500** | `V31_retry_1440x900_before_f2e45d72.png` |
| 17 | 失败重试（点「重试」后恢复） | `/business-objects` | 200 | `V31_retry_recovered_1440x900_before_f2e45d72.png` |
| 18 | 暗色 | `/business-objects`（antd darkAlgorithm） | 200 | `V31_dark_1440x900_before_f2e45d72.png` |
| 19 | 英文 | `/business-objects`（en-US） | 200 | `V31_en_1440x900_before_f2e45d72.png` |
| 20 | **移动端菜单展开** | 390 抽屉式导航 | 200 | `V31_menu_390x844_before_f2e45d72.png` |

全部 20 张均为**整页截图**（含品牌 + 一级导航 + 二级导航 + 工作区），未裁切、未用局部组件图替代。

---

## 5. 逐项判定表（视觉验收标准 × 实测计算样式）

> 实测口径：真实浏览器 `getComputedStyle` / `getBoundingClientRect()`（只读，不改 DOM），随截图同批写入 `run-v13-before.json` 的 `metrics`。
> 测点：1440×900 业务视角首屏（除注明视口外）。色值以 `rgb()` 原值换算十六进制。

### 5.1 通栏

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 1 | 高度 | 64±2px | **72px** | metrics `topbar.rect.height` | ✗ **DEV-01** |
| 2 | 白底贯穿 | #FFFFFF | rgb(255,255,255) ✔ | metrics | ✔ PASS |
| 3 | 无圆角 / 无投影 | 0 / none | `borderRadius=0px`、`boxShadow=none` ✔ | metrics | ✔ PASS |
| 4 | 无灰缝 | 无分隔线 | `borderBottom=1px solid #E2E8F0` | metrics + 图 1 | ✗ **DEV-02** |
| 5 | 单品牌 | Easy AI Plat 唯一 | 唯一品牌「Easy AI Plat」+ 站点图标 ✔ | 图 1 | ✔ PASS |
| 6 | 通知 / 个人入口右对齐 | 右对齐 | 站内消息铃铛 + 个人菜单在右端 ✔ | 图 1 | ✔ PASS |

### 5.2 一级

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 7 | 宽度 | 88±2px | **88px** ✔ | metrics `rail.rect.width` | ✔ PASS |
| 8 | 背景 | #172C48 | rgb(23,44,72) ✔ | metrics | ✔ PASS |
| 9 | 图标上文字下 | 纵向 | `flex-direction:column` ✔ | 图 1 | ✔ PASS |
| 10 | 选中底 / 字色 | #3267A2 / 白 | rgb(50,103,162) / rgb(255,255,255) ✔ | metrics | ✔ PASS |
| 11 | 普通文字色 | #B8CBE0 | **rgb(185,201,221) = #B9C9DD**（Δ≈1~2） | metrics | △ **DEV-03**（色差极小） |
| 12 | 文字字号 | 12px | 12px ✔ | metrics `rail.*.labelStyle.fontSize` | ✔ PASS |

### 5.3 二级

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 13 | 宽度 | 236±2px | 236px ✔ | metrics | ✔ PASS |
| 14 | 背景 | #F4F8FC | rgb(244,248,252) ✔ | metrics | ✔ PASS |
| 15 | 中心标题字号 | 18px | **16px / 600** | metrics `secondary.titleStyle` | ✗ **DEV-04** |
| 16 | 分组字号 | 16px | **14px / 500** | metrics `secondary.groupLabelStyle` | ✗ **DEV-05** |
| 17 | 叶字号 | 14px | 14px ✔ | metrics | ✔ PASS |
| 18 | 文件夹 + 展开箭头 | 有 | 分组标题带文件夹图标 + ▾/▸ 展开箭头 ✔ | 图 1 | ✔ PASS |
| 19 | 选中底色 | #DCE9FA | rgb(220,233,250) ✔ | metrics | ✔ PASS |
| 20 | 选中文字色 | #2563C5 | **rgb(33,91,164) = #215BA4** | metrics | △ **DEV-06**（近似） |
| 21 | **双视角只一组** | 1 组 | **2 组**：二级栏顶部 `perspective-switch`（203×29）+ 页头右侧 `nav05-perspective-switcher`（160×32） | metrics `perspectiveSwitch.secondaryCount=1 / pageCount=1`、图 1 | ✗ **DEV-07** |

### 5.4 工作区

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 22 | 连续白底 | 白 | 工作区滚动容器透明 ⇒ 连续白底 ✔ | metrics | ✔ PASS |
| 23 | 内边距 | 20～24px | 24px ✔ | metrics `workspace.contentLeftGap=24`、`scrollPadding=24px` | ✔ PASS |
| 24 | 标题字号/字重 | 20px / 600 | **22px / 600** | metrics `pageHeader.titleStyle` | ✗ **DEV-08** |
| 25 | 标题与操作同排 | 同排 | `PageHeader.headingRow` 同排 ✔ | 图 1 | ✔ PASS |
| 26 | 帮助默认收起 | 收起 | 默认收起（行内「ⓘ 使用帮助」触发器）✔；展开见图 7 | 图 1 / 图 7 | ✔ PASS |
| 27 | 正文字号 | 14px | 卡片域 **13px**、描述 **12px**、责任人 **12px**、编码 **12px** | metrics `cardTypography` | ✗ **DEV-09** |
| 28 | 辅助字号 | 13px | 12px（编码/描述/责任人） | metrics | ✗ **DEV-09** |
| 29 | 标题文案 | 「业务对象管理」（原型） | 「业务对象」 | 图 1 / 图 6 | △ **DEV-10**（原型为风格延展，仅记录） |

### 5.5 搜索

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 30 | 宽搜索占剩余宽度 | 占剩余宽度 | 工作区搜索框**固定 240px**（`ant-input-affix-wrapper` width=240px）；二级栏另有 211px 搜索 | metrics `search.toolbar/secondary` | ✗ **DEV-11** |
| 31 | 输入框圆角 | 8px | 8px ✔ | metrics | ✔ PASS |
| 32 | 1440 筛选不换行 | 不换行 | 工具条 3 行，各 36px 单行、不换行 ✔ | metrics `toolbarRows` | ✔ PASS |
| 33 | 首排卡片顶部 | ≤260px | **423px**（超 163px） | metrics `cards.first.topViewport` | ✗ **DEV-12** |

### 5.6 卡片

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 34 | 白底 + 1px #DFE6EF | ✔ | bg rgb(255,255,255)、border `1px solid rgb(223,230,239)` ✔ | metrics | ✔ PASS |
| 35 | 圆角 | 8～10px | 10px ✔ | metrics | ✔ PASS |
| 36 | 间距 | 14～16px | `gap: 14px` ✔ | metrics | ✔ PASS |
| 37 | 图标与名称 16px 突出 | 16px | 图标 16px ✔、**名称 14px/600** ✗ | metrics `cardTypography` | ✗ **DEV-13** |
| 38 | 中文域 | 中文域名 | 主域/附域均为中文名 + 原码 ✔（图 12） | 图 12 | ✔ PASS |
| 39 | 真实已发布绿 #21966A | 绿标 | **「待维护」灰标**（bg #FAFAFA / 边框 #E2E8F0 / 12px） | metrics `statusTagStyle`、图 1 | ⛔ **BLOCKED-B03**（+ DEV-14） |
| 40 | 责任信息 | 真实责任人 | 「责任人：待维护」 | 图 1 | ⛔ **BLOCKED-B03** |
| 41 | 无装饰条 / 无抬升 | ✔ | `boxShadow=none`、无位移 ✔ | metrics | ✔ PASS |
| 42 | 宽屏自适应列数 | 自适应 | 1920→4 列、1440→3 列、1024→3 列、883→2 列、390→1 列 ✔ | metrics `cards.gridColumns` | ✔ PASS |
| 43 | 长名 | 截断 + 完整值可达 | 省略号截断，hover 出完整名 tooltip ✔ | 图 11 | ✔ PASS |
| 44 | 多域 | 主域 + 附域 | 「采购域 PROCUREMENT」+ 蓝标签「物流域 LOGISTICS / 质量域 QUALITY」✔ | 图 12 | ✔ PASS |

### 5.7 通用

| # | 判定点 | 预期 | 实际 | 证据 | 结果 |
|---|---|---|---|---|---|
| 45 | 标题色 | #161B22 | **rgb(15,23,42) = #0F172A**（页标题 / 二级标题 / 卡片名同色） | metrics | ✗ **DEV-15** |
| 46 | 辅助色 | #64748B | 卡片编码 rgb(100,116,139) = #64748B ✔ | metrics `cardTypography.code` | ✔ PASS |
| 47 | 无遮挡 / 越界 / 无意义横滚 | ✔ | 常态无横滚、无遮挡 ✔；**但后端断开瞬间 13 条「请求失败（HTTP 500）」toast 纵向堆叠满屏** | 图 16 | ✗ **DEV-16** |
| 48 | 键盘可见 | ✔ | 卡片 `role=link tabIndex=0` + `:focus-visible` 轮廓 ✔ | 代码 + 图 11 | ✔ PASS |
| 49 | 触控目标 44px | 建议 | 一级项 72×68 ✔；顶栏菜单按钮 44×44 ✔ | metrics | ✔ PASS |
| 50 | 暗色 | 可用 | darkAlgorithm 生效（通栏 #17243A、标题 #F1F5F9）✔ | metrics + 图 18 | ✔ PASS |
| 51 | 英文 | 全英文 | 外壳已英文化（Data Center / Business view / Business Objects），但**二级叶标签「业务对象」与数据域名（数据域/物流域/采购域/质量域）仍是中文**；二级栏视角切换文案被截断成「Business vi…」 | 图 19 | ✗ **DEV-17** |
| 52 | 空态 | 空态 | antd Empty + 指引文案「没有匹配的业务对象。换一个关键词，或把筛选条件放宽一些。」✔ | 图 15 | ✔ PASS |
| 53 | 只读 | 只读提示 | 「业务视角只读说明」提示条 ✔；一级轨只剩「数据中心」、二级只剩「业务对象」✔；**但仍显示「新建对象并建模」入口（写面在只读身份下仍露出）** | 图 14 | ✗ **DEV-18** |
| 54 | 失败重试 | 有「重试」并可恢复 | 失败态有真实「重 试」按钮 ✔；后端恢复后点击 ⇒ 导航与工作区恢复 ✔；**但恢复后用户身份未恢复（头像显示「?」、用户名「—」、仍无「新建业务对象」）⇒ 恢复态停留在只读外观** | 图 16 / 图 17 | ✗ **DEV-19** |
| 55 | 列表视图字段 | 业务/技术字段分离 | 列表视图直接展示「对象代码」等技术字段（业务视角下） | 图 9 | ✗ **DEV-20** |
| 56 | 移动端菜单 | 折叠 + 展开图 | 390 抽屉式导航展开（中心 chips + 视角切换 + 搜索 + 分组/叶）✔ | 图 20 | ✔ PASS |
| 57 | 883 同尺寸对照 | 与原型同尺寸 | 883×912 原图已采，可与原型并排 ✔ | 图 6 | ✔ PASS |
| 58 | 原型顺序 | 一级 → 二级 → 工作区 | 一致 ✔（原型一级在左、二级在中、工作区在右） | 图 6 | ✔ PASS |

### 5.8 偏差编号汇总（20 条）

| 编号 | 一句话 | 判定 | 建议归属 |
|---|---|---|---|
| DEV-01 | 通栏 72px（标准 64±2） | ✗ | 视觉收口包（UI-V01 作用域） |
| DEV-02 | 通栏底边 1px #E2E8F0 灰缝 | ✗ | 同上 |
| DEV-03 | 一级普通文字 #B9C9DD（标准 #B8CBE0） | △ | 同上（色差极小） |
| DEV-04 | 二级中心标题 16px（标准 18px） | ✗ | 同上 |
| DEV-05 | 二级分组 14px（标准 16px） | ✗ | 同上 |
| DEV-06 | 二级选中文字 #215BA4（标准 #2563C5） | △ | 同上 |
| DEV-07 | **视角切换出现两组**（二级栏 + 页头） | ✗ | 同上（标准：双视角只一组） |
| DEV-08 | 页标题 22px（标准 20px/600） | ✗ | 同上 |
| DEV-09 | 卡片正文 12~13px（标准正文 14 / 辅助 13） | ✗ | 同上 |
| DEV-10 | 页标题文案「业务对象」vs 原型「业务对象管理」 | △ | 同上（原型为风格延展） |
| DEV-11 | 工作区搜索固定 240px（标准：宽搜索占剩余宽度） | ✗ | 同上 |
| DEV-12 | 首排卡片顶部 423px（标准 ≤260px） | ✗ | 同上 |
| DEV-13 | 卡片名称 14px（标准 16px 突出） | ✗ | 同上 |
| DEV-14 | 状态标签「待维护」灰标（标准：真实已发布绿 #21966A） | ⛔ | **B03**（真实发布状态字段未落地） |
| DEV-15 | 标题色 #0F172A（标准 #161B22） | ✗ | 视觉收口包 |
| DEV-16 | 失败瞬间 13 条 toast 堆叠满屏 | ✗ | 同上（遮挡） |
| DEV-17 | 英文态二级叶标签 / 数据域名未本地化 + 视角文案截断 | ✗ | 同上 |
| DEV-18 | 只读身份仍露出「新建对象并建模」写入口 | ✗ | 同上 |
| DEV-19 | 失败重试恢复后**用户身份未恢复**（头像「?」、无新建入口） | ✗ | 同上 |
| DEV-20 | 业务视角的列表视图暴露「对象代码」等技术字段 | ✗ | 同上 |
| （附） | 新增业务对象码未进 `businessObjectRegistry` ⇒ 列表接口整体 500 | 运维 | 后端（非 UI） |

---

## 6. BLOCKED 项

### BLOCKED-B03 · 「真实发布与责任缺失」

| 项 | 内容 |
|---|---|
| 需求 | 卡片上出现**真实**的已发布状态（绿 #21966A）与**真实**责任部门/责任人 |
| 现状 | 卡片状态恒为「待维护」、责任恒为「待维护」 |
| 根因（源码） | 前端 `frontend/src/pages/business-object/businessObjectCardMeta.ts` 只读 `status`/`publishStatus` 与 `responsibility`/`owner`/`objectOwner`；而后端 `backend/app/domain/schemas.py:4126 BusinessObjectRead` **不含这些字段** ⇒ 恒为 null ⇒ 恒显示「待维护」。真实字段需由 **B03** 落地 |
| 处置 | **标 BLOCKED，不伪造**：既没有用 mock 造接口返回，也没有把 `enabled` 之类布尔标记伪装成「已发布」（前端注释已明确禁止） |
| 待 B03 落地后 | 重拍「真实发布与责任缺失」场景，并补 DEV-14 的判定 |

### 其它前提缺失（未单列 BLOCKED 的项）

| 场景 | 说明 |
|---|---|
| 「真实发布与责任缺失」以外的 12 项 | 前提齐备，**全部真实复现**（含真实只读身份、真实后端断开与真实「重试」点击、真实暗色/英文切换、真实空态/长名/多域数据） |
| 二次元「列表视图」的技术字段 | 非缺前提，是**实测偏差**（DEV-20），故不标 BLOCKED |

---

## 7. 与原型的并排结论（摘要）

- **一致**：单品牌 + 通栏白底 + 一级深色轨（88px / #172C48 / 12px 文字 / 选中 #3267A2）+ 二级浅色栏（236px / #F4F8FC / 叶 14px / 选中 #DCE9FA）+ 工作区连续白底 24px 内边距 + 卡片白底 1px #DFE6EF / 10px 圆角 / 14px 间距 / 无投影 + 卡片自适应列数 + 原型顺序。
- **不一致（10 类）**：通栏高 72≠64、通栏灰缝、二级 16/14≠18/16、页标题 22≠20、卡片名 14≠16、搜索 240px≠宽搜索、首排卡片 423px≫260px、标题色 #0F172A≠#161B22、视角切换两组、英文态叶标签未本地化。
- **不能判定**：真实已发布绿标与真实责任人（B03 未落地 ⇒ BLOCKED）。

---

## 8. 剩余阻断与下游接收人

| 接收人 | 需要处理 |
|---|---|
| **用户（G1 确认人）** | 本批 20 张改前原图 + §5 逐项判定表 ⇒ 首验。**未获明确确认前保持 WAIT_USER，不推广、不锁样板**（任务书 §3.3） |
| **B 线 `v13-b03`** | BLOCKED-B03 / DEV-14：落地真实发布状态与责任字段后，回本包重拍「真实发布与责任缺失」 |
| **视觉收口责任包（UI-V01 作用域，#369 之后）** | DEV-01~DEV-13、DEV-15~DEV-20 共 18 条视觉偏差（通栏/二级字号/页标题/卡片字号/搜索宽度/首排卡片顶/标题色/双视角/英文态/只读写面/重试身份/列表技术字段/toast 遮挡） |
| **C 线 `v13-c0708`** | 采集器与证据格式（`docs/nav/ui/run-v13-before.json` 扩展 `rows.V31.scenarios[]`）可作改后复拍的同口径基线 |
| **后端（运维）** | 新增业务对象码需重启后端才进 registry（否则列表 500） |

---

## 9. 采集过程清理与事故记录

### 9.1 清理

- 采集完成后已停止本任务自起/继承的隔离进程：**后端 `127.0.0.1:18010`**、**前端 vite `localhost:5182`**（均已 kill，端口已释放）。
- 共享栈 **5180 / 18000** 全程未停止、未改动；**5433 `qa_metadata` 全程零写入**（仅在事故恢复时做过一次 `select 1` 只读探活）。
- 未 push / 未开 PR / 未合并；改动只在本包 worktree `feat/v13-d01`。

### 9.2 事故与恢复（如实记录）

| 时间 | 事件 | 影响 | 处置与现状 |
|---|---|---|---|
| 15:42 | 本人为重启本任务隔离前端，执行了 `lsof -nP -iTCP:5173 -sTCP:LISTEN -t \| xargs kill`（意图清掉误占 5173 的临时 vite）—— **该 PID 实为 Docker Desktop 的端口转发进程**，被 SIGTERM 后 Docker 虚拟机整体退出 | 本机所有 docker 容器停止：共享栈 `qa-postgres`(5433) / `qa-backend`(8000) / `qa-frontend`(5173) 等，以及本任务用的 `qa-pg-a1`(5434) / `qa-neo4j-test`(7688) | 已 `open -a Docker` 重启 Docker Desktop；带 restart 策略的共享容器自动拉起；**`qa-pg-a1`、`qa-neo4j-test` 的 restart 策略为 `no`，已手工 `docker start` 拉起**。已逐一探活：5173→200、8000→200、5433→`select 1` 正常、5434→`qa_metadata_test_ui06` 4 行数据完整、milvus/neo4j/mysql/objects/worker 均 healthy。**无数据丢失**；本任务已采证据在事故前完成，不受影响 |

> 教训（供后续 D 线复用）：在 Docker Desktop for Mac 上，`lsof -i:<published-port>` 返回的是 `com.docker.backend` 进程，**不可对其 kill**；清端口应改用 `docker stop <container>` 或按容器内进程 PID 处理。

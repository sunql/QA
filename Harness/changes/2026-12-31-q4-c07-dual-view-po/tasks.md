# Q4-C07 · tasks ｜ 双视角及采购五场景真实业务联调

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C07_双视角及采购五场景真实业务联调.md`
> 本包性质：**仅补验收证据**。已完成不重做、仅补证据项不改产品、发现新缺陷单独登记。

## 1. 任务书 §1「执行与边界」→ 逐条落地

| 任务书条款 | 本包动作 | 状态 | 证据 |
|---|---|---|---|
| §1.1 沿用 #345/#346/#356/#357。固定隔离服务的资产ID及版本，分别登录仅业务、仅技术、双权、无权四类账号。记录菜单、路由、API、刷新与回退，双权切换不复制实体 | 隔离栈 8017/5177 + 专用库 5434；资产固定为 **`SUPPLIER`**（工作台 `revision=c61262d9…`、字段 3702 `revision=ee5c9316…`）；**8 身份**（4 视角 + 无权 + 3 采购场景）逐个登录；菜单/路由/API/回退均取真实读数；**同一资产 business→technical 切换实测**（`/ontology?perspective=business` → `/ontology?perspective=technical`，URL 保持同一资产） | **DONE** | `evidence/01-nav-matrix.json`、`02-read-probes.json`、`shots/05-browser-walkthrough.json`、`shots/06-browser-shell.json`、`shots/perspective/07-browser-perspective-switch.json` |
| §1.2 获准副本内验证白名单字段保存读回、技术字段越权拒绝、锁版冲突、反馈和取消。采购使用隔离桩拦截副作用，不写真实业务、不外发 | **白名单保存读回**（S1/S2）✅、**技术字段越权拒绝**（S3，3 身份各 403）✅、**锁版冲突**（S4，409）✅、**取消**＝催货取消**未执行**（零写入零外发 ⇒ **不适用**，如实标注）；**采购隔离桩**＝本包以**只读探针**替代，未触发任何采购写路径 | **DONE**（「取消」项标注**不适用**：授权禁止采购写入） | `evidence/04-write-boundary.json`、`verification.md` §1.5、§2.6 |
| §1.3 按 NAV-R05 §4.4 逐项核验。①仅催货到 /procurement/chase ②仅运行到 Copilot 或首个授权入口 ③仅设计仅见 item.aiApplications 无采购卡 ④无权限无卡且与加载失败可区分 ⑤撤权后直达显示 procurement-workspace-out-of-scope，当前项与收藏不残留越权入口。分别测试开关及直接API | ①–④ 全部命中（`shots/05-browser-walkthrough.json`）；⑤ **本包补做**：部分撤权（保留 copilot、撤 pending-delivery）⇒ 直达 `/procurement/pending-delivery` 显示 **`procurement-workspace-out-of-scope`**、导航移除该项、收藏只剩 copilot；另做全量撤权（po_chase）⇒ 壳层「暂无授权菜单」。**开关**：新旧接口 + 浏览器双态实测；**直接 API**：11 探针 × 8 身份状态矩阵 | **DONE** | `shots/revoke-po-run/06-browser-revoked.json`、`shots/06-browser-revoked.json`、`shots/navcenters-off/`、`logs/toggle-nav-centers.log`、`evidence/02-read-probes.json` |

## 2. 任务书 §2「验收、交接与回退」→ 逐条落地

| 任务书条款 | 本包动作 | 状态 | 证据 |
|---|---|---|---|
| §2.1 四身份及五场景分别有预期、实际和轨迹 | 四身份（管理员/仅业务/仅技术/双权/无权）矩阵 + 五场景（仅催货/仅运行/仅设计/无权/撤权）逐条「预期 / 实际 / 轨迹」 | **DONE** | `verification.md` §1、§2 |
| §2.1 未授权访问全部拒绝 | 逐项列出所有 403/422/404 拒绝点及其码与文案 | **DONE** | `verification.md` §1.4、§2.2、§3.2 |
| §2.1 恢复测试资产并复核版本 | 字段 3702 回滚已复原（`restored=true`）；两轮撤权**均已复权**并逐条复核（授权集合与基线逐条一致）；未在 5433 产生任何写入 | **DONE** | `evidence/04-write-boundary.json` `afterRollback`、`verification.md` §6 |
| §2.1 交 `docs/nav/evidence/NAV-R07.md` 给 C04、D09 | **未交** —— `docs/nav/evidence/NAV-R07.md` **尚不存在**；本包按「仅补证据」只在本目录出六件套，**未在 `docs/nav/evidence/` 下新建文件**（避免与下游包抢占同一 SSOT 文件） | **待验 / 交由 D09 收口** | `summary.md` §6 C7 |
| §2.1 D06 六份正式回执另取 | 本包**不产出** D06 六回执（属 Q4-D06 范围） | **不适用** | — |
| §2.2 如取证失败，保留失败现场，停止相关写入，按原快照恢复隔离数据或回退本轮文档提交 | 未发生取证失败；**撤权实验的现场已保留**（`shots/revoke-po-run/`）且写操作已回滚复原 | **DONE** | `rollback.md` §3 |
| §2.2 按根目录 05 记录候选、授权、输入、预期、实测、证据与复核人 | `summary.md` §4 按 `05_验收规则与证据模板.md` 的「每包提交记录」表逐条登记 | **DONE** | `summary.md` §4 |
| §2.2 更新 02（`02_四线派单与交付台账.csv`） | **未改** —— `docs/1230/` 属任务书工作区、且台账为多包共用；本包**只在自己的产物目录**留档，状态回报给统筹统一登记 | **待统筹登记** | `summary.md` §6 C7 |
| §2.2 缺证记待验并指明补验条件 | 待验项逐条登记（见 `verification.md` §7） | **DONE** | `verification.md` §7 |
| §2.2 禁止代签、自动合并或发布 | 本包**未签任何签署栏**；未合并、未发布、未推 main、未开 PR | **DONE** | `summary.md` §6 |

## 3. 历史边界项 → 本包处理（**只执行本包范围**）

| 历史号 | 历史处理 | 主责 | 核验点 | 本包结论 |
|---|---|---|---|---|
| **NAV-05** | 仅补验收证据 | **Q4-C07** | 四身份同一资产切换与字段权限 | **DONE**：620 字段逐行比对（唯一差异 = `editable` 18/0）+ 同一资产 `/ontology` 切换（不复制实体）+ 白名单/技术键/403/409/回滚全链路 → `verification.md` §1 |
| **NAV-06** | 仅补验收证据 | **Q4-C07** | 采购单卡、原路径及功能开关联调 | **DONE**：采购卡片按授权计数（1/2/5 项）+ 采购七条旧路径 + `ENABLE_NAV_CENTERS` 新旧接口双态（404 / 旧接口 200 / 浏览器回落）→ `verification.md` §3 |
| **NAV-R05** | 仅补验收证据 | **Q4-C07** | 复用组件挂接，补真实身份与开关组合 | **DONE**：§4.4 五场景 ①–⑤ 全部实测（含本包补做的撤权两态）+ 开关组合 → `verification.md` §2、§3 |
| **NAV-R07** | 仅补验收证据 | **Q4-C07** | 补四身份和采购五场景原始记录 | **部分 DONE**：原始记录已在 `evidence/`（8 身份 × 11 探针 + 620 字段 + 浏览器遍历）；**「交 NAV-R07.md 给 C04/D09」未做**（见 §2 待办）→ `summary.md` §6 C7 |
| **D04** | 授权后实测 | Q4-D06 | 两应用三端六回执，采购零写入零外发 | **不适用**（D06 范围）；本包只核到「**采购零写入零外发**」这一条 | `verification.md` §2.6 |
| **UI-V04** | 仅补验收证据 | Q4-C01 | 核二级菜单和唯一当前视角 | **引用**（本包顺带观测到 `secondaryNavItems` 与 `activePerspective`，未下裁决） | `evidence/shots/06-browser-shell.json` |
| **UI-V10** | 开发补差 | Q4-C02 | 工作台双视角保留上下文，普通用户无建模入口 | **部分取证**（普通用户 `editable=0` ⇒ 无建模写入口）；上下文保留项归 C02 | `verification.md` §1.2 |
| **UI-V11** | 开发补差 | Q4-C03 | 目录与管理分开，设计运行授权互斥验证 | **取证**（仅设计身份：目录有设计入口、**无采购卡** ⇒ 设计/使用互不推导） | `verification.md` §2.1 场景③ |

## 4. 本包自建工作项

| # | 工作项 | 状态 | 落点 |
|---|---|---|---|
| C07-1 | 核验并归档前代理已落盘的 `evidence/01`–`04` + `shots/`（**不重跑、不改写**） | **DONE** | `baseline.md` §5、`verification.md` §1–§5 |
| C07-2 | 5433 只读复核（存量口径 17 隐藏 / 51 有效叶 / 193 表 / 0235 / publication 0 / roles 仅 2） | **DONE** | `baseline.md` §3 |
| C07-3 | 存量口径 vs 03 表基线口径差异归因（6 一致 + 11 存量多隐藏 + 1 存量多可见） | **DONE** | `baseline.md` §3.1、`verification.md` §5 |
| C07-4 | 双视角**同一资产**切换专项取证（补 NAV-05 的「不复制实体」现场证据） | **DONE** | `evidence/shots/perspective/` |
| C07-5 | 撤权实验：**部分撤权**（主证据）+ **全量撤权**（辅证），并复权复原 | **DONE** | `evidence/shots/revoke-po-run/`、`evidence/shots/06-browser-revoked.json` |
| C07-6 | `ENABLE_NAV_CENTERS=false` 对照栈（8018/5178）与双态取证，取证后停栈 | **DONE** | `logs/toggle-nav-centers.log`、`evidence/shots/navcenters-off/` |
| C07-7 | 采购本体绑定 seed 启动失败留档（脱敏） | **DONE** | `logs/seed-failure-8017.log` |
| C07-8 | 8 测试身份口令在**隔离库内**重置（因前代理口令未落盘、身份不可复现）并披露 | **DONE** | `baseline.md` §7、`rollback.md` §2 |
| C07-9 | 六件套编写 + 提交（仅本目录） | **DONE** | 本目录 6 个 `.md` |
| C07-10 | 交 `docs/nav/evidence/NAV-R07.md` 给 C04/D09；更新 `02_四线派单与交付台账.csv` | **待验**（避免与下游包抢同一 SSOT；交由 D09/统筹登记） | `summary.md` §6 C7 |

## 5. 纪律边界自查（逐条）

| 硬规则 | 自查结论 |
|---|---|
| 不代签 / 不自动发布 / 不合并 / 不推 main / 不开 PR | ✅ 全未触碰；未签任何签署栏 |
| 不改产品代码 | ✅ `backend/`、`frontend/` **零改动**（`git status` 仅本目录 + `tools/` 脚本） |
| 不改 `.github/workflows/` 与 CI 基线文件 | ✅ 未触碰 |
| 采购零写入零外发 | ✅ 全程只读；催货取消/批准、询价、SRM 发单一律未触发 |
| 不写 5433 | ✅ 仅 SELECT |
| 不用 mock 代替真实验收 | ✅ 全部真实 PostgreSQL + 真实 HTTP + 真实 Playwright 浏览器；**无 mock** |
| 不伪造/改写已落盘 evidence | ✅ `evidence/01`–`04` 与前代理 `shots/` **逐字未改**（md5 见 `baseline.md` §5）；本包新增文件另存 |
| 密钥/口令脱敏 | ✅ 口令只在环境变量；产物无口令/令牌；`logs/` 已脱敏 |
| 证据可复核 | ✅ 每条结论标注来源（接口/页面/命令/截图路径）+ md5 |
| 如实记录失败与不确定 | ✅ `verification.md` §7 待验清单 |
| 不把 fail-closed 的正确拒绝记成缺陷 | ✅ 422 `BINDING_MISSING_STATUS` 记为**正确行为**；seed 失败记为**既有缺口** |
| 只跑自己包的用例文件 | ✅ **未运行任何 pytest**（本包不新增测试文件，不动 CI 分片面） |
| 不起新容器占端口 | ✅ **零容器**；仅本机 uvicorn/vite，占 8017/5177（继承前代理）与临时 8018/5178（已停） |
| 先提交代码再写归档 | ✅ 抢救提交 `fd452d36`（工具+证据）**先于**本包六件套提交 |

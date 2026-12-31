# Q4-C01 · summary ｜ 样板集成补验与 0235 回归

**状态：DONE_WITH_CONCERNS**
**候选**：`430080a773c2ac21b1ff8854958c957dfb823460`（= main，W1 三包已合入）
**分支**：`feat/q4-c01-sample-integration-0235` ｜ **worktree**：`.worktrees/q4-c01`
**性质**：**仅补验收证据**（不改产品代码 / 不改迁移 / 不改 i18n / 不改 CI / 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR）

---

## 1. 一句话结论

在**最新候选 `430080a7` + 隔离库 0235**（5434 `qa_metadata_test_q4c01`）上完成了样板集成补验与 0235 回归：
真实触发三作用域发布（全局 + PROCUREMENT + QUALITY）→ 回滚 → 逐域归档 → 恢复，**API × DB × UI 三方一致**；
B02 三对象（已发布/已发布/未知）的卡片/列表/详情/刷新/回滚/普通用户全部实测；
九嵌套翻译键中英文 9/9 运行通过；真实登录/导航/过滤/分页/返回/撤权 403/失败重试均附请求轨迹；
**补出 UI-V00/V02/V03/V04/V06 五份证据**并新拍 32 张 0235 实拍（新目录，不改旧图）。
**旧图 25 张 / 22 场景已逐项映射**（14/22 重拍；8 项需 C04 复拍）。**未发现新缺陷**。

## 2. 核心交付物

```
Harness/changes/2026-12-31-q4-c01-sample-integration-0235/
├── baseline.md / design.md / tasks.md / verification.md / rollback.md / summary.md
├── tools/  q4c01_setup.py / q4c01_publish.py / q4c01_asset_grant.py / q4c01_snapshot.py
│           q4c01_http_trace.py / q4c01_run_stack.sh
│           playwright.q4c01.config.ts / q4c01_capture.spec.ts
├── evidence/
│   ├── 00-env-snapshot.json          专用库 + 5433 只读快照（0235 / 193 表 / 菜单 / 发布数据）
│   ├── 01-nav-snapshot.json          三身份导航接口快照（7/1/0 中心）
│   ├── 02-admin-main.json            外壳/边距/工具栏/列表/分组/分页/返回/刷新/详情/英文/九键
│   ├── 03-network-log-admin.json     浏览器网络日志（362 条，无 token/body）
│   ├── 04-user-noauth-revoke.json    普通用户 / 无权 / 撤权 403 / 恢复
│   ├── 05-publish-lifecycle.json     回滚 + 三作用域逐个归档（API × UI）
│   ├── 06-failure-retry.json         失败重试（真实进程级）
│   ├── 07-network-log.json           T2–T4 网络日志（728 条，含 403 ×5）
│   ├── 09-http-trace.json            脱敏 HTTP 请求/响应轨迹
│   ├── 10-old-shots-mapping.csv      旧 25 张 / 22 场景 → 新候选映射
│   └── playwright-q4c01-result.json  4 passed
└── logs/  alembic-current.log / backend-8041-excerpt.log / frontend-5191.log

docs/nav/evidence/UI-V00.md / UI-V02.md / UI-V03.md / UI-V04.md / UI-V06.md   （新增）
docs/nav/ui/shots/q4-c01-0235/**  （新增 32 张 0235 实拍）
docs/nav/ui/run-q4-c01-0235.json  （新增运行清单）
```

## 3. 关键实测结果

| 项 | 结果 |
|---|---|
| 0235 实际版本 | `alembic_version=0235`；`alembic current` = `0235 (head)`；193 表 |
| 0235 写路径（隔离库真实触发） | 关系表 10 行；`B02OBJ01 → {25,26,27,28,29,30}`、`B02OBJ02 → {25,28,29,30}`、`B02OBJ03 → ∅`；指针 2 行 |
| 三作用域交叠 | 归档 qual(27) 后仍 PUBLISHED(26) → 归档 proc(26) 后仍 PUBLISHED(29) → **最后**归档 global(29) 才 ARCHIVED |
| 未知不回落 | `B02OBJ03` 始终 `null` / UI「待维护」 |
| 回滚 | `POST /{global-v1}/rollback` → 新副本 29 ACTIVE，global-v2 归档；B02OBJ02 指向 29 |
| 卡片/列表/详情/刷新 | B02OBJ01/02 已发布（绿）、B02OBJ03 待维护；刷新一致（sameCards/sameStatus） |
| 普通用户 | 11 对象只读；无新建/编辑/建模入口；详情可读 |
| 撤权 403 | 撤资产授权 ⇒ 详情 403 `无权访问该业务对象` + 页面拒绝页；清菜单 ⇒ 空树；可恢复 |
| 失败重试 | 真实 SIGTERM → 「菜单加载失败 网络异常」+ 重试按钮 → 重启 + 点击重试 → 13 对象恢复 |
| i18n 九键 | zh 9/9、en 9/9（Responsibility / Group / No grouping / By object type / By department / By owner / Unassigned） |
| UI-V02 边距 | 顶栏 64px、无灰缝；rail 88 / secondary 236 / 工作区 x=324 / 内容边距 24；390 抽屉 324 |
| UI-V03 七中心 | sortOrder 10…70 = qa→app→knowledge→data→ops→security→system；admin 51 可见入口 / 17 隐藏；user 1 中心；noauth 0 |
| UI-V04 唯一视角 | 壳内切换 1 / 页内 0；恰 1 个 active；技术视角 `/local-import?perspective=technical` |

## 4. 交下游（D02 / B04 / C04）

- **D02（基线/索引）**：UI-V00/V02/V03/V04/V06 五份文档已建；旧图映射 `evidence/10-old-shots-mapping.csv`；未改共享 SSOT 文件（`02_台账` / `UI-V15*.md` / `verify_nav_baseline.py`）。
- **B04（联合候选）**：本包候选 `430080a7`；0235 发布链在隔离库真实可证（三作用域/回滚/未知）；无新缺陷待修。
- **C04（第一轮推广）需重拍项（8 项）**：1280×800、1024×768(+full)、883×912(+full)、长名、多域、空态、暗色、390 默认态；
  另建议补：表单弹窗（C02 双列/取消保护）、`/object-workbench` 新样式前后对照、单视角用户视角切换器隐藏。
- **缺陷回 B02**：无（0235 读侧/写侧行为与 B02 结论逐项一致）。

## 5. concerns（如实登记，不代签）

| # | concern | 性质 | 状态 / 责任 |
|---|---|---|---|
| C1 | **8/22 旧场景未在本包重拍**（长名/多域种子不在本库；其余已在映射表列明） | 证据覆盖缺口 | **待验**（U1）｜ C04 / D04 现场复拍 |
| C2 | **单视角用户的视角切换器隐藏未实测** | 证据深度不足 | **待验**（U2）｜ C04/C07 |
| C3 | **表单弹窗 / `/object-workbench` 新样式前后对照未拍** | C02 已登记待补 | **待验**（U3/U4）｜ C04 / D04 |
| C4 | **5433 上 0235 写路径仍从未被真实触发**（指针全空） | B03-6 既有数据治理缺口 | 非本包缺陷；本包只在隔离库触发，**未写 5433**（U5） |
| C5 | `publishedReleaseId` 在归档后仍可指向已归档发布（读侧口径域优先/大 id） | 与 B02 一致的行为口径 | 如实记录，不作缺陷 |
| C6 | 采集脚本曾出现 4 个装置问题（N1–N4） | 采集器问题，已修正重跑 | `verification.md` §6 |
| C7 | 专用库从 `qa_metadata_test_q4c07` 克隆（继承 C07 合成身份与数据） | 隔离测试库事实 | 不影响 5433；已建 `q4c01_*` 身份取证 |

## 6. 回退

见 `rollback.md`：零产品改动；停 8041/5191 即可；隔离库可丢弃/重建；旧图与共享 5433 零改动。

## 7. 提交记录

| SHA | 内容 |
|---|---|
| 见最终回报 | `docs(q4-c01): 样板集成补验与 0235 回归`（本包唯一提交；不含产品代码） |

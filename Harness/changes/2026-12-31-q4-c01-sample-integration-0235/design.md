# Q4-C01 · design ｜ 样板集成补验与 0235 回归

## 1. 验证设计总览

| 维度 | 方法 | 产出 |
|---|---|---|
| 版本核对 | 记录候选 SHA、隔离栈、alembic 版本；核对旧图 25 张 / 22 场景与 `b8979ad2..430080a7` 差异 | `baseline.md` §1、`evidence/00-env-snapshot.json`、`evidence/10-old-shots-mapping.csv` |
| 0235 发布链 | 隔离库真实触发：全局 + 两域 + 回滚 + 逐域归档 + 恢复；API × DB × UI 三方一致 | `tools/q4c01_publish.py`、`evidence/05-publish-lifecycle.json` |
| 样板集成（UI-V00/02/03/04/06） | 真实浏览器（Playwright，无 mock）+ DOM/计算样式实测 + 真实接口快照 | `docs/nav/evidence/UI-V00/V02/V03/V04/V06.md`、`evidence/02-admin-main.json` |
| 交互复核 | 真实登录 / 导航 / 过滤 / 分页 / 返回 / 撤权 403 / 失败重试 + 请求轨迹 | `evidence/03/07/09`、`evidence/04/06` |
| i18n 九嵌套键 | 中英文运行回归（DOM 渲染值，不只看源码） | `evidence/02-admin-main.json` → `findings.i18nZh/i18nEn` |
| 负面用例 | 资产撤权 403；菜单撤权空树；未知不回落；重复归档前仍 PUBLISHED | 同上 |

## 2. 判据表

| id | 判据 | 期望 | 取证 |
|---|---|---|---|
| C01 | 0235 实际版本 | 专用库 + `alembic current` = 0235/head；193 表 | `00-env-snapshot.json`、`logs/alembic-current.log` |
| C02 | 旧图核对 | 25 张 / 22 场景逐项映射；标明候选差异；旧图不改写 | `10-old-shots-mapping.csv`、`baseline.md` §1.1/§3 |
| C03 | 0235 写路径真实触发（隔离库） | 关系表落行；全局+两域覆盖；`published_release_id` 同步写 | `05-publish-lifecycle.json`、`00-env-snapshot.json` |
| C04 | 三作用域交叠派生 | 归档任意 1 个仍 PUBLISHED；**最后一个**归档才 ARCHIVED | `05-publish-lifecycle.json` → `archiveSteps` |
| C05 | 「未知」不回落 | 无覆盖对象 `publishStatus=null`，UI「待维护」 | `02-admin-main.json` → `b02Cards` / `detail03` |
| C06 | 回滚（副本式） | 回滚生成新 ACTIVE 副本；旧内容状态派生正确；关系行追加 | `05-publish-lifecycle.json` → `after-rollback` |
| C07 | 卡片/列表/详情一致 | B02OBJ01/02 已发布（绿）、B02OBJ03 待维护；责任两行独立 | `02-admin-main.json` → `b02Cards/b02List/detail01/detail03` |
| C08 | 刷新一致 | reload 后卡片集合与状态不变 | `findings.refresh` |
| C09 | 普通用户 | 非 admin：只读提示；无新建/编辑/建模入口；详情可读 | `04-user-noauth-revoke.json` → `userList/userDetail/userWorkbench` |
| C10 | 真实登录/导航 | 三身份登录 200；7/1/0 中心；当前叶唯一 | `09-http-trace.json`、`01-nav-snapshot.json` |
| C11 | 过滤/分页/返回 | 域过滤 2 行；搜索 3 张；10/页 → 2 页；后退保留 `q=B02` | `02-admin-main.json` → `qualityFilter/pagination/back` |
| C12 | 撤权 403 | 撤资产授权 ⇒ 详情 403 且页面显示拒绝；列表可见 0；清菜单 ⇒ 空树；可恢复 | `04-user-noauth-revoke.json` → `findings.revoke` |
| C13 | 失败重试 | 真实断后端 ⇒ 错误态 + 重试按钮；重启后点重试恢复 | `06-failure-retry.json` |
| C14 | UI-V00 运行环境/菜单快照/开关/迁移 | 记录完整、可复核 | `docs/nav/evidence/UI-V00.md` |
| C15 | UI-V02 通栏外框+边距 | 64px、无灰缝、rail 88 / secondary 236 / 内容边距 24；390 触控回退 | `UI-V02.md` |
| C16 | UI-V03 七中心次序 + 授权隐藏 | sortOrder 10…70；隐藏叶直授不出现；撤权即时 | `UI-V03.md` |
| C17 | UI-V04 二级菜单 + 唯一视角 | 二级栏 1 套；壳内视角切换 1、页内 0；恰 1 个 active | `UI-V04.md` |
| C18 | UI-V06 标题/帮助/工具栏/列表/发布状态 | 「业务对象管理」；帮助抽屉；工具栏全；列表无代码列；发布状态列 | `UI-V06.md` |
| C19 | 九嵌套翻译键中英文 | 9/9 在 zh/en 均渲染真正文案（无裸 key） | `02-admin-main.json` → `i18nZh/i18nEn` |
| C20 | 证据去敏 / 纪律 | 无口令/token/hash 入库；无 mock；5433 零写入；旧图零改写 | `verification.md` §6、§7 |

## 3. 场景与数据设计

### 3.1 三作用域交叠（复刻 B02 语义，真实状态机）

- 对象：`B02OBJ01`（主 PROCUREMENT + 附 QUALITY）；`B02OBJ02`（主 PROCUREMENT）；`B02OBJ03`（主 QUALITY，不覆盖）。
- 作用域：全局（`domain_code=NULL`）、`PROCUREMENT`、`QUALITY`。
- 序列：global-v1（覆盖 01/02）→ proc-v1（01）→ qual-v1（01）→ global-v2（01/02，顶替 v1）。
  - 此时 01 被 3 个 ACTIVE 覆盖（27/26/28）⇒ 域优先、取大 id ⇒ 27 `q4c01-qual-v1`；
  - 02 仅 global-v2 ⇒ 28；
  - 03 无覆盖 ⇒ `None`。
- 回滚：`POST /semantic/releases/{global-v1}/rollback` ⇒ 新 ACTIVE 副本 29，global-v2 归档 ⇒ 02 指向 29。
- 逐域归档：归档 qual-v1 ⇒ 01 仍 PUBLISHED（26）；归档 proc-v1 ⇒ 01 仍 PUBLISHED（29）；归档 global-rollback ⇒ 01/02 ARCHIVED。
- 恢复：新建 global-restored（30）⇒ 01/02 PUBLISHED。

### 3.2 权限设计

- 资产授权撤权（第 1 步）：删 `data_permission_asset_grant`（`tools/q4c01_asset_grant.py revoke q4c01_user`，仅测试库断言）⇒ 目录可见 0 / 详情 403。
- 菜单直授撤权（第 2 步）：`PUT /api/v1/users/{id}/permissions {menuCodes: []}`（admin API set-replace）⇒ 导航空树。
- 恢复：重跑 `tools/q4c01_setup.py`（幂等，恢复 12 码直授 + 8 行全表资产授权）并复核 200/11。

### 3.3 i18n 运行回归

- 中文：默认 zh-CN；列表视图表头「责任归属」；表头问号 `aria-label` 两条提示；分组下拉 4 选项；分组标题「未维护」。
- 英文：点 `user-menu-trigger` → `EN`；表头 **Responsibility**；英文提示；下拉 **No grouping / By object type / By department / By owner**；分组标题 **Unassigned**。
- 整页 `goto` 会重置内存 i18n ⇒ 分组英文场景在 goto 后重新切 EN（已实测处理）。

### 3.4 失败重试（真实进程级）

Playwright 进程内 `process.kill(pid, SIGTERM)` → 轮询 health 不可达 → `page.reload()` ⇒ `.ant-alert-error` 可见 →
`spawn(q4c01_run_stack.sh backend, detached)` → 轮询 health 200 → 真实点击「重 试」→ 恢复 13 对象。

## 4. 不确定项与处理

| # | 不确定项 | 处理 |
|---|---|---|
| U1 | 共享栈 5173 bundle 旧 | 不起共享栈，改起隔离栈 5191（最新源码） |
| U2 | 旧图场景中的长名/多域依赖 UI-V15 种子（本库没有） | 不重拍并在映射表标记「需 C04 复拍」 |
| U3 | 单视角用户是否隐藏视角切换器 | 本包只造双视角 `q4c01_user` ⇒ 标记「待验」 |
| U4 | 423/归档后 `publishedReleaseId` 显示的是最新覆盖发布（可能已归档）而非 ACTIVE 者 | 与 B02 读侧口径一致（域优先/大 id），按实测记录，不作缺陷 |
| U5 | 发布草稿走 `createDraftFromManifest`（服务层），校验/激活/归档/回滚走真实 HTTP | 与 B02 验证脚本同路径；说明见 `verification.md` §3 |

# NAV-07 · 5433 目标库授权快照与迁移彩排（2026-12-29）

> 目的：关闭 NAV-01 §6 结论② 的缺证项（目标库授权快照缺失）与现场冲突项，为 `5433 qa_metadata` 的
> NAV-07 存量菜单迁移提供**可复核的只读证据 + 已在副本上验证过的执行序列**。
> 本文件**不含任何真实用户 ID / 姓名 / 邮箱 / 令牌 / 生产快照明细**；逐用户明细留在受控目录（不入库）。

## 1. 目标库与快照锚点

| 项 | 值 |
|---|---|
| 目标库 | `localhost:5433 / qa_metadata`（本地共享栈 dev/prod 同体库） |
| 快照时间 | 2026-12-29 16:22（`pg_dump -Fc --no-owner --no-privileges`） |
| 备份文件 | `backups/pg/qa_metadata_2026-12-29_1622.dump`（`backups/` 已 gitignore，不入库） |
| 备份 SHA256 | `b22763e74b180a5aa57d386013dc36f3434f44f4b2228c861dcca4247e1a525a` |
| 备份大小 | 19 740 083 B（≈18.8 MiB） |
| 脱敏快照 | `backups/nav07/target-snapshot-5433_2026-12-29.json`（受控目录，含逐行明细，不入库） |

回滚锚点 = 上述 dump（`pg_restore` 可完整还原迁移前状态）+ NAV-07 工具自带的 `system_config` 快照
（`nav07.v1.*` 批次键，含 preMenu/postMenu 指纹与行级快照）。

## 2. 目标库脱敏统计（迁移前基线）

| 维度 | 值 |
|---|---|
| `menu_config` 总行 | 84 |
| 其中旧制叶（`path` 非空） | 71 |
| 其中旧制根（`path` 空） | 13（`section.*` 9 + `ontologycon` / `serviceconfig` / `sectionprocess` / `agentmg`） |
| 自隐藏叶 | 20 |
| `permission_grant` | 96 行 / 12 个主体 / 覆盖 44 个菜单码 |
| `user_menu_favorite` | 26 行 / 1 个用户 / 26 个菜单码 |
| 退役码（`item.reports` / `item.supplier360` / `item.supplierRisk`） | 均已 `visible=false`，授权引用 0 ⇒ 隐藏即可，无 DELETE 动作 |

> 收藏清单里出现 `item.aiapplication`（单数）1 条 —— 见 §4 根因。

## 3. 功能旗标现值（迁移与切换的判定输入）

| 旗标 | 值 | 来源 |
|---|---|---|
| `ENABLE_AI_APPLICATIONS` | `true` | 共享栈 `docker/.env` |
| `ENABLE_AI_APP_DESIGNER` | `true` | 同上 |
| `ENABLE_AGENT_ORCHESTRATION` | `true` | 同上 |
| `ENABLE_NAV_CENTERS` | **未设置（= 关）** | 同上；关闭时 `/menu-config/navigation` 返回 404，前端回退旧壳 |

> 旗标取值会直接影响迁移计划里的叶可见性判定（`flagLeaves` / `flagDisabledLeaves`）。
> 彩排与正式执行**必须使用与共享栈一致的旗标**，否则 dry-run 与 apply 的可见性结论会不一致。

## 4. 只读 dry-run（迁移前）：真实冲突清单

命令（只读；`--allow-prod-write` 仅用于越过「prod 同源库拒写」的守卫，dry-run 本身不写任何行）：

```
DATABASE_URL=…@localhost:5433/qa_metadata \
  python -m scripts.migrate_menu_centers_v1 --allow-prod-write dry-run
```

结果：`ok=false`，`conflicts` 2 条，**同一根因**：

| reason | code | 说明 |
|---|---|---|
| `UNKNOWN_CUSTOM` | `item.aiapplication` | 目标库存在该行（`menu_config.id=44067`，`path=/admin/ai-applications`，父 `agentmg`），但目标配置 `nav_config_v1.json` 的叶码是 **`item.aiApplications`（复数）** ⇒ 该行既不在「已知码」集合内，也不在目标树内 |
| `MISSING_LEGACY_PROJECTION` | `item.aiapplication` | 旧制投影要求每个旧制叶码能在 `legacyParents` 中找到旧父级；单数码不在 ⇒ fail-closed 命中 |

### 根因（不是数据损坏，是**码名漂移**）

- 现役 seed `scripts/seed_ai_applications_menu.py` 使用的码是 `item.aiApplications`（复数）；
- 但 5433 里落地的是**改名前**的旧码 `item.aiapplication`（单数）——seed 用
  `on_conflict_do_nothing(index_elements=["code"])`，改名后不会覆盖旧行 ⇒ 旧行长期残留；
- 前端 `frontend/src/navigation/knownRoutes.ts` 把路由 `/admin/ai-applications` 映射到
  **`item.aiApplications`（复数）** ⇒ 目标配置 / 前端 / seed 三者一致，**只有 5433 这一行是旧码**；
- 该行还被 1 条 `user_menu_favorite` 引用 ⇒ 收藏必须同步改名，否则切换后收藏指向已不存在的码。

⇒ 处置方向：**把该行与它的收藏引用统一改名为复数**（保留路由、位置、可见性、排序不变），
使目标库与目标配置对齐；**不删除、不新增重复叶**（避免同路由双入口）。

## 5. 迁移彩排（5434 副本，5433 状态 1:1 克隆）

| 步骤 | 结果 |
|---|---|
| 克隆 | `pg_restore` 5433 dump → `5434 / qa_metadata_test_nav07_rehearsal`，`menu_config` 84 行（与 5433 一致） |
| 改名（2 条 UPDATE） | `menu_config` 1 行、`user_menu_favorite` 1 行 |
| dry-run | **`conflicts: []`，`ok: true`**；`createCenters=7`、`createGroups=34`、`moves=71`、`flagDisabledLeaves=[]`（旗标同 §3）、`visibleDowngrades=0`、`hiddenAncestorLeaves=[]` |
| apply | `batchId=20261229T082240-49b2a1`；`created=41`、`menuRows 84 → 125`、`netChanges=71` |
| verify | `state=applied`；`rowDiffs/pathDiffs/effectiveDiffs/favoriteDiffs/grantDiffs` **全部为空**；`currentMenu` 指纹 = `postMenu` 指纹 |
| 导航实算 | 7 中心 / 29 组 / 53 页 / utilities=首页；`warnings` 13 条且全为 `OUTSIDE_CENTER`（旧根保留的**预期告警**，契约 `docs/nav/contract.md` §8.2：前端仅开发期记录，不渲染、不阻断） |
| 旧接口 | 迁移后仍走 `buildLegacyMenuConfigForUser`（旧父级投影）⇒ 关闭 `ENABLE_NAV_CENTERS` 即可秒回旧壳 |

> 彩排库名 `qa_metadata_test_nav07_rehearsal` 在工具白名单内（`qa_metadata_test*`），未触碰 5433。

## 6. 目标库 apply 记录（**2026-12-29 已执行**）

前置已就位：① 备份（§1）；② 彩排验证（§5）；③ 冲突根因定位（§4）。

| # | 动作 | 结果 |
|---|---|---|
| 1 | 改名 2 行 | `menu_config` 1 行 + `user_menu_favorite` 1 行（`item.aiapplication` → `item.aiApplications`）；仅改码名，路由/父级/可见性/排序未动 |
| 2 | dry-run 复核 | `conflicts: []`、`ok: true`；`preMenu` 指纹 `654489bc…` **与彩排库完全一致** ⇒ 目标库状态 ≡ 彩排状态 |
| 3 | apply | `batchId=20261229T082612-bf61c9`；`created=41`、`menuRows 84 → 125`、`netChanges=71`；`postMenu=d02ea4d0…` **与彩排库逐位一致** |
| 4 | verify | `state=applied`；`rowDiffs/pathDiffs/effectiveDiffs/favoriteDiffs/grantDiffs` **全空**；`currentMenu == postMenu` |
| 5 | 开开关 | `docker/.env` 追加 `ENABLE_NAV_CENTERS=true`（原文件备份 `docker/.env.bak_20261229_nav07`）→ **先改 .env 再 recreate**：`backend` + `agent-orchestration-worker` + `document-worker` 三个消费者一起 `--no-build --no-deps --force-recreate`；容器内 `env` 已确认 `ENABLE_NAV_CENTERS=true` |
| 6 | 冒烟 | 5433 实算导航：**7 中心 / 29 组 / 53 页**（admin 视角），utilities=首页；`warnings` 13 条全为契约预期的 `OUTSIDE_CENTER`（旧根保留）；5173 线上 bundle 含 `centersShell` / `nav.center` / 样板色 `b8cbe0·161b22·21966a` ⇒ 新壳与视觉样板均已就位 |

> **旧壳仍可秒回**：迁移后旧父级投影保持不变（逐项比对：11 个旧制 section、条目集合一致，
> 仅 `agentmg` 多出 1 条 —— 即此前因缺 `oldParent` 被丢弃的「AI 应用」，本次顺带修复）。
> 关闭 `ENABLE_NAV_CENTERS` 即回旧壳，数据无需回滚。

**回滚顺序**（先关开关，再回滚数据）：

1. `docker/.env` 移除 `ENABLE_NAV_CENTERS=true`（或改回 `false`）→ recreate 三个消费者 ⇒ 前端立即回旧壳（数据仍在，不影响）；
2. 需要彻底还原数据时：`python -m scripts.migrate_menu_centers_v1 --allow-prod-write rollback --batch-id 20261229T082612-bf61c9`
   （用 `nav07.v1.*` 快照还原）或直接 `pg_restore` §1 的 dump；
3. 改名 2 行如需还原：把码名改回 `item.aiapplication`（收藏同步）。

## 7. 仍需业务/产品签字的项（不阻塞迁移，阻塞「按新壳交付业务功能」）

- NAV-01 §6 结论② 的 P-01～P-06（业务属性授权、指标同码、业务治理页、应用目录、权限汇总页、业务写面）
  仍按契约**保守口径**处理（只读 / 有权入口），不得静默放宽权限；
- `item.aiapplication` 的归属确认（本文件建议「并入 `item.aiApplications`」，与 seed/前端/目标配置一致）需业务/菜单管理员签字。

## 8. 脱敏声明

- 本文件只写菜单码、路径、聚合计数、指纹与哈希；无真实用户 ID/姓名/邮箱/令牌；
- 逐用户明细（授权/收藏原始行）仅存在于 §1 的受控目录（`backups/`，已 gitignore）与本机 pg_dump 中；
- 彩排库与备份均在本地测试实例 / 本机，未连接生产服务器、未执行发版。

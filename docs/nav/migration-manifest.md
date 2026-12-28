# NAV-07 · 存量迁移清单（Migration Manifest v1）

> 代码提交：`b7d12b8a` ｜ 配置版本：`nav-config-v1` ｜ 元数据 SHA-256：`7b4d42fd7c9c361b03beaf2293942d276e32b9619fd202fe8077e67ce565961f`
> 目标库 `qa_metadata` @5433：**未执行**（待 NAV-01 结论②现场核对关闭，见 `evidence/NAV-07.md` §7）。

## 1. 迁移输入 / 输出

| 项 | 值 |
|---|---|
| 输入 | 存量 `menu_config`（旧 12/13 类树）+ `permission_grant` + `user_menu_favorite`（只读，不改） |
| 输出 | 7 个 `center.*` 根 + 34 个 `group.*` 分组 + 原叶子按 `code` 重挂原 `id` 到目标分组；旧分区根原样保留（墓碑不参与旧投影）；退役 3 行重挂 `group.app.retired` 且隐藏 |
| 授权/收藏 | 不修改、不删除；引用全部保留（无丢失） |
| 隐藏项 | 7 个自隐藏保持隐藏；祖先隐藏（如隐藏 `section.analytics` 下 4 项）降级为自身 `visible=false` 保持等效隐藏 |
| 展示位置 | `placement` 不改变 `visible`（workspace/utility 语义在元数据中，不落 DB 列） |
| alembic | 不新增迁移（head 维持 `0233`）；无新表；批次快照写入 `system_config` 的 `nav07.v1.batch.<id>` / `nav07.v1.latest` |

## 2. 检查项（冲突即停止写入，列出并零部分提交）

- 库标识：`assertSafeTarget`（仅 `qa_metadata` / `qa_metadata_test*`；默认拒绝正式库）+ `assertNoTargetOverride` + `SELECT current_database()` 复核；
- 版本/哈希：`configVersion == nav-config-v1`；`nav_config_v1.json` SHA-256 写入批次，verify/rollback 核对；
- 结构：重复码 / 缺父 / 环（`analyzeMenuStructure` warnings）；
- 未知定制：不在 `nav_config_v1.json` 的 center/group/leaf/retired/旧分区集合的行（含 `item.aiapplication`）；
- 退役行：不可见；若自身 `visible=true` 且祖先链可见 ⇒ `RETIRED_VISIBLE`（先 collapse）；
- 引用：授权悬空码、收藏悬空码（忽略 `__cleared__` 哨兵）；
- 灰度：叶子元数据 flag 必须为已知开关；报告 `flagLeaves` / `flagDisabledLeaves`；
- 隐藏祖先：记录 `HIDDEN_ANCESTOR_PRESERVED` 并作等效隐藏降级；
- 旧投影：`missingLegacyProjectionCodes(叶码集合)` 必须为空（非空禁止切换）。

## 3. 子命令与文件

| 子命令 | 行为 | 写入 |
|---|---|---|
| `dry-run`（默认） | 列出计划/冲突/指纹；事务回滚 | 零写入 |
| `apply` | 咨询锁 + `FOR UPDATE` + 复核；创建中心/分组、重挂叶子、快照/批次入库 | 单事务提交；冲突/失败零提交；二次 apply 净变化 0（不写新批次） |
| `verify` | 按最新/指定 `--batch-id` 比对；applied 与 rolledBack 两态；逐用户匿名 key 比对授权/有效叶码/收藏/路径/定制/开关 | 只读 |
| `rollback` | 按批次 + 写后指纹反向恢复本批 `parent_id`/降级 `visible`；逐列冲突跳过；删除本批创建且未改/无子行的分组→中心；批次标记 `rolledBack` | 单事务；失败零提交 |

## 4. 目标库复跑清单（阻塞解除后）

1. NAV-01 现场核对关闭（自定义项处置、隐藏漂移、collapse 状态、旗标状态、P-01～P-06 签字）；
2. 导出目标库授权/收藏/菜单脱敏快照并留受控环境；
3. 完成目标库当日备份；
4. `dry-run` 确认 `conflicts=[]`；
5. `apply`（显式 `--allow-prod-write`）→ `verify`（ok=true，差异为空/签字例外）；
6. 核对 `missingLegacyProjectionCodes(迁移叶码) == ()` 后，再开 `ENABLE_NAV_CENTERS=true`；
7. 回退：先关 `ENABLE_NAV_CENTERS=false` 验证旧接口投影；数据回滚用 `rollback --batch-id <id>` + `verify`。

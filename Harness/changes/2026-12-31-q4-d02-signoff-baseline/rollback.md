# Q4-D02 · 签认记录校正与路由基线 · rollback

> 任务书 §5：「恢复原文档版本并追加更正记录，菜单只读核对。」

## 1. 变更面（决定回退成本）

| 类别 | 变更 | 回退成本 |
|---|---|---|
| 产品代码 | **零改动**（`frontend/src/**`、`backend/app/**` 均未触碰） | 无需回退 |
| 数据库 | **零写入**（5433 只 SELECT；5434 `qa_metadata_test_q4d02` 未播种、未改行） | 无需回退 |
| seed / 迁移 | 未执行任何 seed / alembic | 无需回退 |
| 共享文件（主表） | **未改** `docs/nav/evidence/UI-V15.md` / `UI-V15-G1-签认单.md` | 无需回退 |
| 本包产出 | 新增目录 `Harness/changes/2026-12-31-q4-d02-signoff-baseline/`（8 个文件） | 一次 `git revert` / `git rm -r` 即可 |

⇒ **本包回退 = 撤销本包提交**，不存在数据回滚、不存在环境回滚、不存在镜像回滚。

## 2. 回退办法

### 2.1 提交后、合并前发现错误

```bash
# 方式 A：改写本包分支（未 push 时）
cd <repo>/.worktrees/q4-d02
git reset --soft HEAD~1        # 保留文件，重新编辑后再提交
# 或直接删目录后重做
rm -rf Harness/changes/2026-12-31-q4-d02-signoff-baseline/

# 方式 B：已 push 但未合并（本包按纪律不 push，此路径仅备用）
git revert <sha>
```

### 2.2 合并后发现错误（**按纪律本包不合并**，此处仅列口径）

- 主控合并本包后若发现产出有误：回退提交为 `git revert`（**保留历史，不改写已发布历史**），
  按任务书 §5「恢复原文档版本并**追加更正记录**」——
  在 `Harness/changes/2026-12-31-q4-d02-signoff-baseline/` 内**追加**一节更正说明，
  **不改写**已发生的判定与实测值（沿用本仓「历史报告只作时点记录」的规矩）。

### 2.3 主表建议 diff 被主控套用后需要撤回

本包**未**改主表。若主控后续套用了 `baseline.md` §3.3 的建议 diff 又需撤回：

1. 恢复 `docs/nav/evidence/UI-V15.md` 与 `docs/nav/evidence/UI-V15-G1-签认单.md` 的原版本
   （`git revert` 主控的对应提交，**不要** `git checkout` 覆盖他人后续改动）；
2. **追加**一条更正记录（记录「建议 diff 已撤回、签认状态回到签认单 :86 的口径」），
   保留历史而非抹除。

## 3. 菜单回退（**本包未触碰，引用既有口径**）

本包对菜单**只读核对**，未做任何菜单变更 ⇒ 无菜单回退动作。
若下游（B09 / D09）执行菜单相关操作，其回退口径**沿用既有证据**，本包不重定义：

| 场景 | 回退口径 | 出处 |
|---|---|---|
| 关新导航壳（`ENABLE_NAV_CENTERS`） | `docker/.env` 去掉 `ENABLE_NAV_CENTERS=true` → recreate `backend` + `agent-orchestration-worker` + `document-worker` 三个消费者 ⇒ 前端立即回旧壳，**数据仍在、无需回滚** | `docs/nav/evidence/NAV-07-5433-target-snapshot.md` §6 |
| 还原 5433 菜单数据 | `python -m scripts.migrate_menu_centers_v1 --allow-prod-write rollback --batch-id 20261229T082612-bf61c9`，或 `pg_restore` 备份 dump（sha256 `b22763e7…`，`backups/` 已 gitignore） | 同上 §1/§6 |
| 退役叶码 | **只隐藏不删除**（FK `ON DELETE CASCADE` 会带走授权/收藏） | `docs/1230/…/06_投影与停用项复核.csv` |
| 菜单迁移批次 | `batchId=20261229T082612-bf61c9`；快照存 `system_config` 的 `nav07.v1.*` 键 | `NAV-07-5433-target-snapshot.md` §6 |

## 4. 回退演练与验证

本包**无副作用变更** ⇒ 回退演练＝「删除本包目录后重跑只读工具仍应成立」：

| 步骤 | 命令 | 预期 | 说明 |
|---|---|---|---|
| 1 | `git status --short` | 干净 | 回退前基线 |
| 2 | `python3 -I Harness/changes/2026-12-31-q4-d02-signoff-baseline/tools/check_nav_baseline_q4d02.py --matrix <03 表>` | exit 0 | 回退前自检 |
| 3 | `rm -rf Harness/changes/2026-12-31-q4-d02-signoff-baseline/` | 无报错 | 回退动作 |
| 4 | `git status --short` | 干净（若已提交则需 `git revert`） | 回退后确认 |
| 5 | `python3 -I docs/nav/tools/verify_nav_baseline.py` | **仍 exit 1** | **预期不变**：该工具的失效是既有缺陷（DEF-Q4D02-01），与本包无关；本包回退**不会也不应**修复它 |

> 第 5 步是**刻意记录的反向断言**：确保回退本包不会「顺手」改变既有缺陷状态，也提醒
> DEF-Q4D02-01 的修复责任仍在 Q4-D10 / NAV-01 主责。

## 5. 回退代价评估

| 维度 | 评估 |
|---|---|
| 数据风险 | **无**（零写入） |
| 环境风险 | **无**（零进程/容器改动；5434 库未播种，无需清理） |
| 代码风险 | **无**（零产品代码改动） |
| 文档风险 | 低（仅新增目录；主表零改动 ⇒ 下游不会读到半成品口径） |
| 协作风险 | 低（目录独占；主控套用建议 diff 前，本包产出对其它包**无口径影响**） |

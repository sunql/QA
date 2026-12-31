# Q4-C07 · rollback ｜ 双视角及采购五场景真实业务联调

## 1. 本包自身的回退

**本包不产生产品变更** ⇒ 无代码/迁移需要回退。

| 项 | 回退方式 |
|---|---|
| 产物 | `Harness/changes/2026-12-31-q4-c07-dual-view-po/`（**六件套 .md + tools/ 取证脚本 + evidence/ 原始产物 + logs/ 原始日志**） |
| 回退 | `git revert <本包提交 SHA>`（或 `git rm -r Harness/changes/2026-12-31-q4-c07-dual-view-po/`） |
| 副作用 | **无**。未改 `backend/`、未改 `frontend/`、未改迁移、未改 `.github/workflows/`、未改任何 CI 基线文件 |
| 工具改动 | 仅本包 `tools/` 下：`q4c07_browser_perspective.mjs`（**新增**）、`q4c07_revoke.py` 与 `q4c07_browser_v2.mjs`（**参数化**：身份/菜单码/观察路径改由环境变量传入，**行为不变**）。**均非产品代码**，不参与运行时 |
| 临时进程 | 本包临时起的对照栈 **8018 backend / 5178 frontend 已停**（`lsof -nP -iTCP:8018 -sTCP:LISTEN -t` / `5178` 均无输出）。**8017 / 5177 为前一个代理所起、接管时已在运行，本包沿用未停** |
| 5433 | **未做任何写入** ⇒ 无需回退 |

## 2. 测试库（5434）状态复原

### 2.1 对象字段写入（唯一一次写入）

| 步 | 对象 | 写前 | 写后 | 复原方式 | 复原核验 |
|---|---|---|---|---|---|
| S1/S2 | `SUPPLIER` / 字段 **3702**（`DWD_AP_INVOICE_DTL.SUPPLIER_NAME`） | `businessName=供应商名称`、`revision=ee5c9316…` | `businessName=供应商名称-Q4C07`、`revision=5951d1ec…` | S5 反向保存（`expectedRevision=5951d1ec…`，`businessName=供应商名称`） | `afterRollback.businessName=供应商名称`、`afterRollback.restored=**true**`（`evidence/04-write-boundary.json`） |
| S4 | 同上 | — | 一次 **409**（无写入） | 无需回滚 | 响应含 `current` 快照 |

⚠️ **`revision` 不回退**（字段写入使工作台 `revision` 由 `c61262d9…` 前滚到 `8e77c6aa…`）：这是**版本语义的正常表现**（单调 revision），**业务内容已复原**，**不是脏值残留**。

### 2.2 撤权实验（两轮）

| 轮 | 身份 / 菜单码 | 操作 | 复原 | 复原核验（SELECT） |
|---|---|---|---|---|
| ① | `q4c07_po_chase` / `item.procurementChase` | `DELETE FROM permission_grant …` + 清该码收藏 | `restore`（`INSERT … ON CONFLICT DO NOTHING`） | `permission_grant` 中 `subject_id=999` ⇒ `item.procurementChase` **在** |
| ② | `q4c07_po_run` / `item.procurementPendingDelivery` | 同上 | `restore` | `subject_id=1000` ⇒ `item.procurementCopilot` + `item.procurementPendingDelivery` **均在** |

**全量复核**：复原后逐条 SELECT，8 身份的直授集合与 `tools/q4c07_setup_identities.py` 的 `IDENTITIES` 表**逐条一致**
（995 → 5 码 / 996 → 11 码 / **997 → 18 码** / 999 → 1 码 / 1000 → 2 码 / 1001 → 1 码；994=admin 无直授、998=noauth 无直授）。
⚠️ 997（双视角）的 **18 个直授**中只有 **14 个**出现在导航里 —— 差额 4 个（`item.kpiGovernance` + `item.dataQualityGenerate/Report/RuleParams`）是**存量 `visible=false`** 隐藏所致（见 `baseline.md` §3.1 ②类）。

### 2.3 ⚠️ 隔离库的口令重置（**主动披露**）

前一个代理创建 8 个身份时，口令**只从环境变量读**、**未落盘** ⇒ 接管后该口令不可复现，8 个身份**无法登录**。
为使证据可复跑，本包**在隔离克隆库内重置了这 8 个测试身份的 `password_hash`**（仅写 `users.password_hash`，仅 `qa_metadata_test_q4c07`）。

| 项 | 结论 |
|---|---|
| 影响范围 | **仅 8 个 `q4c07%` 测试身份**（`users.id` 994–1001），**仅隔离克隆库** |
| 对 5433 | **无影响**（5433 无这 8 个用户） |
| 口令是否落盘 | **否** —— 临时口令只在执行环境变量中，未写入本目录任何文件 |
| 是否需要回退 | **否**（测试库身份，口令由测试方掌握） |
| 复跑方式 | `Q4C07_PASSWORD=<任意口令> python tools/q4c07_setup_identities.py`（**幂等**，会按同一口令重写 hash） |

### 2.4 隔离库的可丢弃性

`qa_metadata_test_q4c07` 是 **5433 的只读克隆 + 本包 8 个测试身份**，**无生产价值** ⇒ 任何时候可 `DROP DATABASE` 重建。
若需回到「纯克隆」状态：

```bash
# 删除本包创建的 8 个测试身份（仅隔离库）
psql "$Q4C07_DSN" -c "delete from users where username like 'q4c07%';"
```

### 2.5 对照栈（8018/5178）的回退

该栈**只读连同一个隔离库**、仅改两个环境变量（`ENABLE_NAV_CENTERS=false`、端口 8018/5178）⇒ **无任何数据残留**。
停栈命令（已执行）：

```bash
kill $(lsof -nP -iTCP:8018 -sTCP:LISTEN -t)   # backend
kill $(lsof -nP -iTCP:5178 -sTCP:LISTEN -t)   # frontend
```

## 3. 失败现场的保留（任务书 §2.2）

| 项 | 状态 |
|---|---|
| 取证失败 | **未发生**（本包所有判据均取得实测读数） |
| 撤权实验现场 | **已保留**：`evidence/shots/revoke-po-run/`（JSON + 5 张实拍）与 `evidence/shots/06-browser-revoked.json`（+ 4 张实拍） |
| seed 失败现场 | **已保留**：`logs/seed-failure-8017.log`（含 `RuntimeError` 原文行） |
| 采购本体绑定缺口 | **未尝试修复**（不在本包授权；未手动跑 `scripts.seed_procurement_bindings`，避免在无授权下改本体绑定） |

## 4. 不需要回退的项（**明确列出，避免误操作**）

| 项 | 为何不需回退 |
|---|---|
| 5433 / `qa_metadata` | **零写入** |
| 采购业务数据（催货草稿 10 条、询价草稿、绑定 10 条） | 全程只读 |
| `menu_config` 存量 `visible` 标记 | 后端启动的 `menu_config seed: 106 rows upserted` **不覆盖**存量 `visible`（两库逐码复核一致，§5.3） |
| `business_object` / `semantic_release` | 未触碰 |
| `business_object_release_publication` | 未写入（仍 0 行） |
| 生产 / 共享栈（8000 / 5173 / 5433 写） | 未触碰 |

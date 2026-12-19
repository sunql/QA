# D07 · V1.4 —— 回退（Rollback）

QA-System　｜　Harness V1.4　｜　P0-09　｜　分支 `feat/v14-d07`　｜　基线 `9b375b1f`

## 0. 回退对象极小（本包是验收包）

| 维度 | 事实 |
|---|---|
| **生产代码改动** | **零** —— `git diff --stat` 对 `backend/app` 非测试路径**为空**（§2.4 的三组变异**已全部还原**并复验 `3 passed`）|
| **新增文件** | **1 个 integration 测试文件**：`backend/app/tests/integration/test_v14_d07_layers.py`（sha256 `426bedb0…7412`）|
| **新增归档** | `Harness/changes/2026-12-17-v14-d07/`（9 个文件，全部为 markdown / csv 文档）|
| **路由改动** | **无** |
| **数据库迁移** | **无**（本包未新增迁移；测试库 head 停在 0218 = 主干当前 head）|
| **CI 配置改动** | **无**（`.github/` 未动；**未切分片算法**）|
| **生产部署** | **无**（纪律：不部署生产、不扩大灰度）|
| **push / PR** | **无**（纪律：未 push、未开 PR ⇒ **尚未进入主干**）|

⇒ **本包无生产回退面**：不存在需要「关闭入口 / 回滚镜像 / 回滚迁移」的动作。

## 1. 任务书 §6 的回退要求逐条对照

> 「不扩大灰度，关闭受影响入口，保留旧路由与受限访问，复验恢复后再评审。」

| 要求 | 本包如何满足 |
|---|---|
| **不扩大灰度** | 本包**零生产改动** ⇒ 无灰度面可扩。测试库 `qa_metadata_test_v14d07` 仅本包使用，且**不连其它 `qa_metadata_test_v14*`** |
| **关闭受影响入口** | 本包**未新增/改动任何路由** ⇒ 无受影响入口需关闭。**受影响的是"证据面"**（新增测试文件）⇒ 见 §2 撤销方案 |
| **保留旧路由与受限访问** | `Harness/rules/` 与上游包归档**只读引用**（未改写）⇒ 旧口径与受限访问**原样保留**。上游 V1.3 归档 `2026-12-16-v13-d07-p0-09/` **未被覆盖**（本包是**增量目录** `2026-12-17-v14-d07/`）|
| **复验恢复后再评审** | §2.3 给出复验命令；§2.2 给出**恢复后的验收基线**（64 passed）|

## 2. 撤销方案（未合并状态 ⇒ 撤销 = 本地清理）

### 2.1 撤销步骤

```bash
# ① 确认工作区无未提交改动（否则先决定去留）
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-d07
git status --short

# ② 删除归档目录与新增测试文件
git rm -r Harness/changes/2026-12-17-v14-d07
git rm backend/app/tests/integration/test_v14_d07_layers.py

# ③ 删除分支与 worktree（在仓库根执行）
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
git worktree remove --force .worktrees/v14-d07
git branch -D feat/v14-d07

# ④ 清理专用测试库（仅本包专用库；⚠️ 勿碰其它 qa_metadata_test_v14*）
PGPASSWORD=<本包口令> psql -h localhost -p 5434 -U qa_user -d postgres \
  -c "DROP DATABASE IF EXISTS qa_metadata_test_v14d07"
```

### 2.2 撤销后**不影响**什么（回退安全性）

| 项 | 状态 |
|---|---|
| 生产环境 | **完全不受影响**（本包零生产改动、未部署）|
| 主干 `main` | **不受影响**（未 push、未开 PR ⇒ 撤销不产生任何主干回滚）|
| 上游 13 个包的交接物 | **不受影响**（只读引用）|
| V1.3 D07 归档 | **不受影响**（独立目录，未覆盖）|
| D07 差异台账 | **不受影响**（`2026-12-17-v14-d07-ledger/README.md` 未改写；本包是**在其上续写**的独立交付目录）|
| CI 基线 | **不受影响**（本包未合并 ⇒ 基线未因本包变化；`prod-pending.csv` 第 7 行的重算义务随撤销自动消失）|
| 上游已合并包的取证结论 | **不受影响**（本包只引用，不改写）|

### 2.3 撤销后复验（恢复确认）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
git log --oneline -1                     # ⇒ 应回到 9b375b1f
git worktree list | grep v14-d07         # ⇒ 应无输出
ls Harness/changes/ | grep 2026-12-17-v14-d07   # ⇒ 只应有 2026-12-17-v14-d07-ledger

# 主干功能面复验（本包零改动 ⇒ 主干不受影响；跑既有定向套件确认绿）
cd .worktrees/v13-d07 2>/dev/null || cd <任一已有工作区>
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py
```

**恢复后的验收基线**：**7 passed**（`test_p0_09_v13_d07_scope.py` 4 + `..._doc.py` 3）。
若该基线不为 7 ⇒ 说明有**其它包**改动了同一路径 ⇒ **本包撤销不等于恢复**，须回到「受影响场景」表（`design.md` §4）逐条复核。

## 3. 若将来**已合并**后的回退（预案，当前不适用）

| 步骤 | 动作 |
|---|---|
| ① | 关闭受影响入口：**无**（无路由改动）|
| ② | 回退提交：`git revert <merge-sha>`（本包**零生产改动** ⇒ revert 只移除测试文件与归档）|
| ③ | 保留旧路由与受限访问：自动满足（未改路由）|
| ④ | **CI 基线**：因移除 1 个 integration 文件 ⇒ 分片**再次轮转** ⇒ **需再重算一次基线**（`gen_baseline.py`，见 `Harness/rules/测试规范.md`「目录分片稳定性」④）|
| ⑤ | 复验：重跑 §2.3 的 7 条基线 + 64 条全量 |

## 4. 未做之事（明确登记，避免误读为已回退）

- **未部署生产**、**未扩大灰度**、**未外发业务内容**、**未代签验收**。
- **未轮换任何密钥**（**SECRET_KEY 绝不轮换**）。
- **未修改** `Harness/rules/`、上游包归档、CI 配置、迁移目录。
- **未 push、未开 PR** ⇒ 本包的「放行」需由**发布负责人 / 签署人**另行授权（总控 §5：「切换由发布负责人另行授权」）。

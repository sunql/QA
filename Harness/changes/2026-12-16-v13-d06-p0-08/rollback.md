# D06 · P0-08 —— 回退方案与演练

2026-12-16 ｜ 包号 **D06 · P0-08** ｜ 基线 SHA `993e7718`

## 1. 本包改了什么（回退面）

| 文件 | 改动 | 回退代价 |
|---|---|---|
| `backend/app/api/v1/session_guard.py` | admin 分支新增「**写**（`write=True` / `claim=True`）拒绝」一段（22 行，含注释） | 1 段代码；回退后管理员恢复「可写他人 / 无主会话」（**把属主锁死的缺陷同时回来**） |
| `backend/app/services/messages_zh.py` | 新增 1 条文案常量 `MSG_SESSION_ADMIN_WRITE_FORBIDDEN` | 1 条常量（回退后不再被引用） |
| `backend/app/tests/integration/test_session_guard_api.py` | 新增 13 条用例（+433 行） | 测试；回退后**新用例必然转红**（这正是回退演练的判据） |
| `backend/app/tests/integration/test_chat_history_api.py` | 种子行加 `owner` 参数（默认 NULL=历史无主）+ 2 处删除用例显式带归属者 | 3 处小改；回退后 2 条删除用例会因「无主不可删」而转红 |

**无迁移、无 DDL、无数据模型变更、无接口路径变更** ⇒ 回退不需要 `downgrade`，
不需要重建库，只需回退代码。

## 2. 回退演练（已执行，隔离环境）

判据：**关闭新增治理读路径（回退守卫改动）后，本包新用例必须转红**（证明新用例真的
在钉这个行为），**恢复后必须转绿**。

| 步骤 | 命令 | 期望 | 实测 | 退出码 |
|---|---|---|---|---|
| ① 正常态 | `git stash push backend/app/api/v1/session_guard.py` ⇒ 跑 D06 新用例 | 绿 | 见 `verification.md` §3 | 0 |
| ② 回退态 | 同上（守卫改动已 stash） | **红**（管理员写路径用例转红） | 见 `verification.md` §3 | 非 0（预期红） |
| ③ 恢复 | `git stash pop` | 绿 | 见 `verification.md` §3 | 0 |

演练全程在**隔离库** `qa_metadata_test_v13d06`（可销毁）内；**生产未接触**。

## 3. 回填 / 回退演练（复用既有流程）

复用 `Harness/changes/2026-12-15-p0-08-batch1/batch-restore.md` 的七步，命令与实测
见 `verification.md` §5 与 `evidence/`。

要点：回退**不恢复无主放行** —— 回退只撤销本批写入，守卫始终保持 P0-08 严格语义
（这是既有设计，本包未改）。

## 4. 生产预案（本包**未执行**）

本包**未部署生产、未切流量、未外发业务内容、未代签验收、未 push**。

若发布负责人后续要把本包合入主干并启用，**建议顺序**：

1. 先合代码（不改生产数据）⇒ 生产行为变化仅在「管理员写入他人 / 无主会话」这一条
   路径上（由放行变 403）。**该变化可能影响现网排障习惯**（管理员原本可以往用户
   会话里追问）⇒ 需提前通知运维。
2. 生产归属盘点（**只读**）：

   ```bash
   # 只读预演：不写任何表；输出只含脱敏 sessionId 与计数
   cd backend
   DATABASE_URL=<生产只读连接> python -m scripts.session_ownership_backfill dry-run
   ```

   判据：
   - 退出码 `0`；
   - `counts.total` = `personal + organization + public + unknown + conflict`（互斥完备）；
   - `conflict` / `unknown` **不为 0 是正常的**（存量无主 / 混合会话本就该隔离），
     **不得为了好看填 0**；
   - `personal` 占比异常高（接近 100%）⇒ 停下来复核：是否存在历史批量打标。

3. 生产回填（**不在本包范围**）：需发布负责人显式确认
   （`apply --operator <who> --i-understand --allow-non-test`），且先跑 dry-run。

## 5. 一键回退（若需要在本分支内撤销本包）

```bash
cd <worktree>
git revert --no-edit <本包代码提交 SHA>     # 只回退代码提交，不动档案提交
# 或（仅回退守卫行为）：
git checkout <基线 SHA> -- backend/app/api/v1/session_guard.py backend/app/services/messages_zh.py
```

回退后必须复跑：

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d06" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v13d06" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_acceptance.py \
  app/tests/integration/test_p0_08_c05.py
```

（回退后 `TestD06AdminWriteBoundary` 的 5 条会红 —— 这是**预期**的：它们钉的正是
被回退掉的行为。）

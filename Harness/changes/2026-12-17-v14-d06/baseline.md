# D06 · V1.4 —— 基线（HEAD / 环境 / 起始回归）

## 1. 代码基线

| 项 | 值 |
|---|---|
| 工作区 | `.worktrees/v14-d06`（分支 `feat/v14-d06`） |
| 基线 SHA | `5f6e6e99`（`origin/main`，与 `docs/1211/1214` 台账一致） |
| 上游已合入 | #232（V1.3 D06 `03c40e2a`）· #238（V1.3 D07 `3b39650d`）· #254（V1.4 D07 `8d7fb658`）· D01 `926c6a24` · D02 `ca419a56` |
| 迁移 | head = **0218**（`alembic upgrade head` 在专用测试库 exit 0；**本包无迁移**） |
| 生产代码改动 | **0**（`backend/app` 仅新增测试文件） |

## 2. 环境隔离（别名 `v14-d06`）

| 项 | 值 |
|---|---|
| 测试库 | **`qa_metadata_test_v14d06`** @ `localhost:5434`（`TEST_DATABASE_URL` = `DATABASE_URL` 同库；守卫 R4 端口 5434） |
| 凭据 | 从主检出 `backend/.env` 抄入 `/tmp/d06_env.sh`（**口令不入档**） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14d06`（未 drop `default` 库；flush 配额 0.1 qps） |
| 守卫 R3 | 测试代码不读 `settings.databaseUrl` ⇒ 走 `resolveTestDatabaseUrl()` |
| pytest | 全程经 `python3 /tmp/qa_pytest_lock.py` 串行（同机另有 v14-d04 会话） |
| 生产 | **未连接、未写、未部署**；业务源未连接 |

## 3. 起始回归（修改前 / 新增测试前）

命令（`backend/` 下，`source /tmp/d06_env.sh`）：

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_chat_history_api.py
```

| 项 | 结果 | 退出码 |
|---|---|---|
| 起始三套件 | **72 passed in 65.48s** | 0 |
| `alembic upgrade head` | 0205…0218 全部升级成功 | 0 |

⇒ 起始基线全绿；本包后续无既有红。

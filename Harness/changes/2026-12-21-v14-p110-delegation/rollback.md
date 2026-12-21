# 变更：v14-p110-delegation · 回滚方案（P1-10 委托授权接线）

## 1. 回滚触发条件

| 触发 | 判定 |
|---|---|
| 开放 REST 面出现越权取数 | 任意 C03/C04/C08 用例红，或审计出现「授权用户取了未授权数据」 |
| 审计写入把请求面拖垮 | `audit_outbox` 写入失败率 > 1% 或 P99 延迟抬升 > 100ms |
| 默认行为与接线前不一致 | 「开关关」场景的对外响应码/文案与 `CLIENT_NOT_AUTHORIZED` 不一致 |

## 2. 回滚方式（**不需要迁移回滚**）

本包**零新增迁移**（head 仍 0223）⇒ 回滚**不涉及** `alembic downgrade`。

### 2.1 一级回滚（秒级，**首选**）：关闸

```bash
# 关闭 AI 应用开关 ⇒ 委托解析 fail-closed（403 CLIENT_NOT_AUTHORIZED），
# 开放 REST 面恢复「接线前」的拒绝行为；路由与其它功能不受影响。
# （写在后端 .env / 容器环境变量，重启后端生效）
ENABLE_AI_APPLICATIONS=false
```

- 影响面：仅 P1-08 应用管理路由不注册 + 开放 API 委托拒绝；
- **不需要**回滚代码、不需要重建数据库、不影响既有会话与运行记录。

### 2.2 二级回滚（分钟级）：回退代码

```bash
cd <repo>
git revert --no-commit <本包提交>
git commit -m "revert(p1-10): 撤回委托授权接线（开放 API 恢复 fail-closed 占位）"
# 或：git checkout <基线 commit> -- backend/app/services/open_api_delegation.py \
#        backend/app/api/v1/open_api.py backend/app/services/open_api_adapter.py \
#        backend/app/services/open_api_errors.py
```

回退后开放 API 的主体解析回到 `UnconfiguredDelegationResolver` ⇒ 一律 403
`CLIENT_NOT_AUTHORIZED`（**行为等价**），无需清库。

### 2.3 测试文件回滚

```bash
git checkout <基线 commit> -- backend/app/tests/integration/test_v14_p110_delegation.py \
  backend/app/tests/integration/_v14_p110_delegation_support.py \
  backend/app/tests/integration/test_v14_p110_open_api_mcp.py \
  backend/app/tests/integration/test_v14_p110_external_tools.py \
  backend/app/tests/unit/test_v14_p110_open_api_adapter.py
```

## 3. 数据面处置

| 数据 | 处置 |
|---|---|
| `ai_application` / `ai_application_version` / `ai_application_grant` | **不动**（P1-08 的权威表，本包只读） |
| `audit_outbox` 里的 `open_api_delegation_created` 行 | **保留**（审计留痕不可删）；如需清理按 `entity_type='open_api_delegation'` 归档到冷表，**不**直接 `DELETE` |
| `users` / `user_sessions` | 不动（撤销用 `user_sessions.revoked_at`，回滚不恢复已撤销的凭据） |

## 4. 回滚后回归（**必跑**）

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14deleg" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14deleg" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_p110_open_api_mcp.py \
  app/tests/integration/test_v14_p110_external_tools.py \
  app/tests/unit/test_v14_p110_open_api_adapter.py \
  app/tests/unit/test_route_auth_guard.py app/tests/unit/test_app_wiring.py \
  app/tests/integration/test_v14_d09_route_dedup.py
```

判据：全部通过（0 failed / 0 skipped）；「开关关」场景的对外响应码仍为
403 `CLIENT_NOT_AUTHORIZED`。

## 5. 未做（明示）

- **未部署生产**、未放行流量、未改任何生产配置；
- 未触碰生产数据库；未代签 G1 / G2 / G3。

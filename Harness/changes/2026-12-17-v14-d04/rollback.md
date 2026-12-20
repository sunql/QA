# V1.4 D04 · 回退与恢复（rollback）

- 分支：`feat/v14-d04`；无新迁移、无批量数据改写、无历史配置重写。
- 回退目标：恢复原新建页默认与显示、保留许可控制与用量流水；不批量重写历史配置；不删除已产生账本行。

## 1. 代码回退（按包/提交）

代码提交（`git log --oneline 5f6e6e99..bcfe876f`）：

| commit | 内容 | 回退方式 |
|---|---|---|
| `d8ed3a25` | 模型默认值后端唯一来源（schemas / model_config API / 前端 ModelConfigPage） | `git revert d8ed3a25` |
| `e8619406` | 研究 SQL 计量 + 研究许可交集 | `git revert e8619406` |
| `2d317fdf` | 导入增强/DQ/特征规则统一计量 | `git revert 2d317fdf` |
| `fb37b4ef` | Embedding 门面统一计量 + 各入口 purpose | `git revert fb37b4ef` |
| `c854506a` | Agent 直跑计量钩子 + 许可校验 | `git revert c854506a` |
| `3816bd59` | 亲和四调用/窗口测试（只测试） | `git revert 3816bd59` |
| `35eb9d7d` | 差异分类 + 供应商 unknown 对账 | `git revert 35eb9d7d` |
| `4f7aa45c` | 超时/并发测试（只测试） | `git revert 4f7aa45c` |
| `bcfe876f` | 研究执行上下文（executionId=runStateId） | `git revert bcfe876f` |

- 整包回退（保留归档）：`git revert --no-commit bcfe876f^..d8ed3a25`（按实际拓扑）→ 提交。
- 无 Alembic 迁移需要 `downgrade`；0217 / 0218 为上游既有迁移。

## 2. 回退后行为核对

1. 新建模型页恢复旧默认（1 / 1 / 4096）——**已知风险回归**（成本阈值 20 倍偏差）；若只因紧急问题回退页面，可只回退前端提交、保留后端 `/models/defaults` 端点（无破坏性）。
2. 历史配置与管理员显式值：任何回退都不执行历史行重写；`llm_config` 已有行不受影响。
3. 用量流水：`session_token_usage` 为追加账本，回退代码不会删除已写行；新增 purpose（`research_sql`/`feature_rule_parse`/`dq_rule_parse`/`import_schema_enhance`/`embedding:*`/`agent_runtime_direct`）历史行可保留，读取侧按 purpose 过滤即可。
4. 许可控制：`model_gateway/*` 与路由层交集（#233）不受本包回退影响；研究/Agent 直跑的新增交集回退后回到 V1.3 状态（对应入口无 datasourceId 判定的历史口径）。
5. 路由策略：本包未改 `ModelRouterService` 亲和、预算、阈值、加权实现；回退前后 V38 现状一致。
6. 无明文凭据/无生产数据写入；回退不需要清理测试库之外的数据。

## 3. 回退验证命令

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py \
  app/tests/unit/test_llm_retry_policy.py app/tests/unit/test_v13_d04_retry_budget.py \
  app/tests/unit/test_v13_d04_route_authorization.py app/tests/unit/test_v13_d04_usage_reconcile.py \
  app/tests/unit/test_v13_d04_concurrency_quota.py \
  app/tests/integration/test_v13_d04_route_policy.py \
  app/tests/integration/test_v13_d04_usage_reconcile.py
cd ../frontend && npm run build && ./node_modules/.bin/vitest run src/tests/ModelConfigPage.test.tsx
```

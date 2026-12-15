# P0-01 统一数据权限 — V1.2 批次汇总

## 工作包信息

```
工作包  P0-01 统一数据权限（派单序号 03/09，V1.2 增量）
基线    origin/main 6edf8468（计划审查基线 d4dfb459）
分支    feat/p0-01-data-permission（未 push、未合并；任务书限制）
结论    代码与契约夹具可交接；生产调度核对/灰度未执行；T03 夹具交 ONT-01 消费
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/scripts/p0_01_asset_key_backfill.py` | `_applyPlan` 用 `DataSource.database_name` 构造资产键（修迁移后判定不命中） |
| `backend/app/services/data_permission_resolver.py` | 未解析视图（`VIEW` 且无基表依赖）fail-closed |
| `backend/app/services/data_permission_object_scope.py`（新） | 业务对象 → 完整资产键的目录可见范围契约（未绑类仅维护、附域不授权） |
| `backend/scripts/p0_01_schedule_identity_audit.py` | 按启用状态统计 + `source_conflict` |
| `backend/app/tests/integration/test_p0_01_acceptance.py` | +T02/T04/T05 RED→GREEN 用例 |
| `backend/app/tests/integration/test_p0_01_execution_wiring.py` | +分组/X01/T05 执行前拒绝用例 |
| `backend/app/tests/integration/test_agent_scheduler_identity.py` | +toggle 保持身份用例 |
| `backend/app/tests/unit/test_p0_01_object_scope_fixtures.py`（新） | scope 夹具 3 用例 |
| `backend/app/tests/unit/test_p0_01_access_matrix.py` | 矩阵路径切新归档、增补测试文件/类方法正则/`directory` 族 |

无迁移、无数据写入、无接口契约变更。

## 未重写的现有能力（复用）

契约、资产键解析、执行守卫/改写/脱敏、三级主体并集、回填/调度 CLI、跨入口矩阵、灰度回滚。

## 测试结果

| 集合 | 结果 |
|---|---|
| P0-01 九套件（acceptance / cross_entry / execution_wiring / table_acl_e2e / scheduler_identity / p0_09_t01 / 3 个单测） | **93 passed**（exit 0） |
| 相关回归（P0-07 acceptance + P0-08 c05） | **18 passed**（exit 0） |
| 定向覆盖率（changed 模块，`--cov-fail-under=0`） | 47 passed；object_scope 100% / resolver 70% / backfill 52% / scheduler_audit 49%，合计 59%（非门禁） |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `access.csv` | 41 行入口矩阵（含目录 `BO01`；每行一正一负 + SQL 前/交付前检查点） |
| `asset-diff.csv` | shadow 差异 2 行（multi_match / zero_match：旧放行→新拒绝） |
| `scheduler-check.md` | 隔离库调度身份核对（active/inactive 拆分 + source_conflict + 预演），生产数未知单列 |
| `scope-fixtures.json` | 全权 6 / 两对象 2 / 无权 0 三份夹具 + 对象→资产映射 + 附属域不授权 + 未绑类维护说明 |
| `evidence/*.json` | asset dry-run/shadow/apply×2、scheduler audit/plan |

## 未解除阻塞 / 待决

1. **生产调度身份核对**：生产启用任务缺身份数**未知**（不得写零）；需维护窗口只读
   audit/plan 取得可信零值后才能建议开放；补录写操作需审批与备份。
2. **生产灰度未开始**：仅测试库验证单源切换与回滚。
3. **ONT-01 消费**：目录 API 需接入 `deriveObjectScope` / `scope-fixtures.json`
   （P0-01 负责契约，ONT-01 负责接口过滤；`PR #197` 已标 C02/C04 阻塞于此）。
4. **真实 Oracle/MySQL 业务库执行对照**：三方言仅判定层验证，真实 PG 业务表执行已验。
5. **CI 全量门禁**：本包未 push；合并后由 CI 运行。

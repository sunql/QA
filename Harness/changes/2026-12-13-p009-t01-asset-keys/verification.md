# P0-09 T01 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p009`
（专用 scratch 库），`TEST_NEO4J_URI=bolt://localhost:7688`。每条命令独立进程、串行。
Oracle 方言（owner 与未加引号标识符均大写 ⇒ 与 `schema_cache` 字面拼写一致）。

## 1. RED（修复前）

```
pytest app/tests/integration/test_p0_09_t01_asset_key_gate.py -q
6 failed, 1 passed
```

关键失败（J01）：

```
assert 'FINANCE 口径的旧回答（应被隔离）' not in resp.text
  → 实际返回 200 且**包含** FINANCE 的正文
```

其余失败：`requiredAssets` 契约不存在（TypeError）、asset 模式裸名未拒绝、
legacy 模式资产键未拒绝、空目录未隔离。

唯一通过的是「目录里查不到的表」——旧裸名口径本来就按「缺失表」拒绝了它。

## 2. GREEN（修复后）

```
13 passed in 15.87s
```

覆盖：

1. 同名异 owner：PURCHASE 回答保留、FINANCE 回答隔离（J01）；
2. 隔离是**逐条**的：同会话另一条合法回答不受牵连；
3. 多步汇总（顶层 `sql=NULL`，结果在 `steps_snapshot`）引用 FINANCE ⇒ 隔离；
4. 多步汇总全部步骤在授权内 ⇒ 正常展示（防过度隔离）；
5. 敏感闸门直接调用：PURCHASE 键通过、FINANCE 键 403；
6. 声明依赖却缺数据源 ⇒ 503；缺主体 ⇒ 503；
7. asset 模式收到裸表名 ⇒ 503（不按名字放行）；
8. legacy 模式收到资产键 ⇒ 503（口径不混用）；
9. asset 模式 + 空目录 ⇒ 该条隔离（200 + 中性占位，不是整段交失败）；
10. 目录里查不到的引用 ⇒ 隔离；
11. `table_acl_enabled=false` + asset 编排 ⇒ **不隔离**（与执行层同序）；
12. 一条历史请求内目录只加载一次（`loadDatasourceAssetCatalog` 调用计数 == 1）；
13. `data_access_guard._assetModeOf` 与 `sensitive_access_gate.assetModeOf`
    在 `None/""/legacy/asset/ASSET/" asset "/weird` 上逐值一致。

## 3. 回归（每条命令独立进程）

| 套件 | 结果 |
|---|---|
| `test_p0_07_acceptance.py` | 11 passed |
| `test_p0_08_c05.py` | 7 passed |
| `test_p0_01_acceptance.py` | 15 passed |
| `test_p0_01_cross_entry_matrix.py` | 9 passed |
| `test_p0_01_execution_wiring.py` | 12 passed |
| `test_table_acl_end_to_end.py` | 9 passed |
| `test_data_access_guard.py` | 13 passed |

## 4. 独立审查（security-reviewer Opus + code-reviewer Sonnet）

核心泄漏已确认关闭；无 CRITICAL。采纳并修复：

| 级别 | 发现 | 处置 |
|---|---|---|
| HIGH | **多步快照绕过**：顶层 `sql=NULL`，每步 SQL 与结果行在 `steps_snapshot` ⇒ 只看 `message.sql` 会整段漏检 | asset 模式下逐步复核（用例 3/4）；legacy 行为不变 |
| MEDIUM | 视图基表展开是死代码（`viewDependencies` 无写入方），而新 docstring 声称已生效 | 修正文档：明确「与执行路径同为 no-op」；补内省列为后续 |
| MEDIUM | 声明依赖却 `datasourceId/userId=None` 时闸门直接放行 | 改为 503（用例 6） |
| MEDIUM | 每条 SQL 消息重读整表 `schema_cache`（limit 可达 1000） | 请求级目录缓存（用例 12） |
| MEDIUM | `_resolveRefs` 循环在执行/历史两处重复 | 抽出共享 `_resolveRefs()`，两处同一实现 |
| LOW | 解析失败异常里带 SQL 前 80 字 | 改为 `sql_parse_failed(len=…)`，不带原文 |
| LOW | 目录读失败无服务端日志 | 补 `logger.warning(..., exc_info=True)` |
| LOW | 403 明细回显资产键（可解码出库/schema/表名） | 明细只进服务端日志，客户端中性文案 |

未采纳 / 记录为残余：

- **多步以外**的图表/明细表消息（无 SQL、单数据源）仍按会话级复核放行 ——
  属 T02「统一可见消息集合」范围（B5）。
- **无表引用 SQL**：执行与历史同样不可见 ⇒ 不隔离（存量盲区，已在 summary 记录）。
- **跨数据源键**：规范键不含 datasourceId，但比对只发生在**当前源**的授权集上；
  同逻辑名跨源不会越权（安全复核确认）。

## 5. 静态检查

```
ruff check（4 个改动/新增文件） → All checks passed
```

## 6. CI 实证（2026-12-13）

- run `49105669860`（PR #190，head `5940180d`）：**9/9 job success**（~55 分钟）。
- 新增的 `test_p0_09_t01_asset_key_gate.py` 落在 integration **shard 2**，该分片 success。
- unit shard 0–3 全绿（B1 的无条件 SECRET_KEY 覆盖在干净环境同样成立）。
- merge-gate：`exit 6 = CI_SURFACE_CHANGED`，**净新增 0 / 净丢失 0**（本 PR 改判据面，
  属预期的 CODEOWNER 仲裁，不是测试失败）。

> 🔒 凭据脱敏（2026-12-14 评审要求）：本文档曾含明文测试库连接串；已替换为占位符。
> 实际口令见本地 `backend/.env`（不入库）。轮换决策见下一批交付清单。

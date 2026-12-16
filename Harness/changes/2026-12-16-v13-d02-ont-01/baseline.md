# D02 · ONT-01 业务对象目录授权 —— baseline

- 日期：2026-12-17
- 包号：**D02 · ONT-01（业务对象目录授权）**
- 任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D02_ONT-01_业务对象目录授权_Harness_V1.3.md`
- 分支 / 工作区：`feat/v13-d02-ont-01` / `.worktrees/v13-d02`
- 基线 SHA：`8234970b`（origin/main）
- 代码提交：`f895e1f7`（主体实现）+ `a55ebcd8`（详情直达前端门禁；**当前代码 HEAD**）
- 归档提交：本目录随下一提交入库（`docs(ont01): D02 · ONT-01 归档`）

## 1. 环境与隔离

| 项 | 值 |
|---|---|
| 元数据库（测试） | `qa_metadata_test_v13d02` @ `localhost:5433`（独立可销毁；未连 `qa_metadata` / `qa_metadata_test` / 其他 v13 线库） |
| 环境变量 | `TEST_DATABASE_URL=DATABASE_URL=postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_v13d02` |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（未碰 7687） |
| Milvus | `MILVUS_DB_NAME=qa_v13d02`（未 drop 共享 `default` 集合） |
| 迁移 | 无需新增迁移；沿用基线 head（测试夹具自动 `alembic upgrade head`） |
| 业务源 | Oracle 只读未连（本包只验证目录元数据/授权行） |

## 2. 已有实现与复用依据

| 能力 | 位置 | 复用/核对结论 |
|---|---|---|
| 目录对象 → 可见范围判定 | `backend/app/services/data_permission_object_scope.py`（`deriveObjectScope` / `DirectoryObject` / `ObjectScopeResult`） | **直接复用**（P0-01 `p0-01-scope-v1` 契约；纯函数） |
| 完整资产键/目录解析 | `data_asset_key.py`、`data_asset_catalog.py`、`data_permission_asset_service.py` | **直接复用**（`canonicalAssetKey` / `parseAssetKeyReference` / `loadDatasourceAssetCatalog` / `defaultOwnerFor` / `resolveEffectiveAssets`） |
| 目录 DTO/装配 | `BusinessObjectService.listObjectReads`（ONT-01 T05 批量 2 条 SQL） | 复用，并增加可选 `rows` 入参以先过滤再装配 |
| 目录页面交互 | `frontend/src/pages/BusinessObjectPage.tsx`、`ObjectWorkbenchListPage.tsx`、`BusinessObjectCardGrid.tsx` | 复用列表/卡片/筛选/URL/分页/返回定位 |
| D01 交接夹具 | `.worktrees/v13-d01/Harness/changes/2026-12-16-v13-d01-p0-01/` | **只消费交接文件，不移植 D01 分支代码**；归档副本见本目录 `d01-scope-proof.json`、`d01-asset-check.csv`、`d01-identity-audit.csv`（`directoryHandoff` 稳定键 + 三组期望 6/2/0） |
| D03 结论 | `.worktrees/v13-d03/Harness/changes/2026-12-16-v13-d03-ont-02/read-policy.md` | 只读参考：本体类页读开放；业务对象目录授权归 D02；未改类页与工作台后端 |

## 3. 基线实测（改动前，真实 PG + 完整 API 链路）

| 套件 | 结果 | 退出码 |
|---|---|---|
| `app/tests/integration/test_ont_01_acceptance.py`（`-vv -p no:randomly`） | 3 passed（T01 基线 / T02 冻结样本 / T05 批量 2 SQL） | 0 |
| `test_business_object_api.py` | 11 passed | 0 |
| `test_business_object_registry.py` / `_entity_type_fk.py` / `_migration.py` | 6 / 5 / 1 passed | 0 |
| 前端 `ont_01.test.tsx` + `BusinessObjectPage.test.tsx` | 27 passed | 0 |

## 4. 基线缺口（先写失败测试再修）

1. **目录 list/get 只有登录依赖，无对象资产范围过滤**：任意登录账号 `GET /business-objects` 返回全部对象；无权账号可直达 `GET /business-objects/SUPPLIER` 并拿到名称/域/类等受限元数据（C02/C04/X01/V13-01）。
2. **未绑类对象维护语义未接入**：NCR 是否可见未按维护位区分；普通用户与 admin 无差别。
3. **前端身份切换无重拉 / 脏数据风险（X02/C06）**：页面只在 mount 拉取；切身份后不刷新；迟到旧响应虽有 seq 保护但无新请求触发；无跨身份清理。
4. **超时/失败出现假零（C08）**：`共 {filteredRows.length} 个` 在加载失败/加载中仍渲染 `共 0 个`。
5. **列表返回滚动/焦点恢复失效（C05）**：`restoredRef` 在初始空渲染即置 true，返回列表时不再执行恢复。
6. **详情路由无前端门禁**：`/business-objects/:code` 直接挂载工作台，越权直达页面未先复核目录范围。

## 5. 失败复现（RED 实证）

新增测试先跑（改代码前）：

```bash
cd backend
TEST_DATABASE_URL=.../qa_metadata_test_v13d02 TEST_NEO4J_URI=bolt://localhost:7688 \
  MILVUS_DB_NAME=qa_v13d02 .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_ont_01_acceptance.py -k "D02"
# → 7 failed, 3 deselected（无权直达 200 含受限元数据；two 用户列表返回 6；撤权后仍返回旧对象）
```

最小可复现差异：同一账号（仅授权 `PURCHASE.PURCHASE_ORDER` / `..._LINES`）请求列表，期望 2 条，实测 6 条；直达 SUPPLIER 期望 403，实测 200 且响应体含「供应商 / QUALITY / Supplier」。

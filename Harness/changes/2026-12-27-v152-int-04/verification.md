# INT-04 验证（verification）· V1.5.2 第 1 批

> 所有测试/探针均在独立 worktree（`.worktrees/v152-a1`，分支 `feat/v152-a1`）、
> **专用可销毁 PostgreSQL**（`qa_metadata_test_v152_a1`）上串行执行；未触碰 5433 的
> `qa_metadata` 生产库、未 push/合并/部署、未触碰生产。

## 1. 证据固定条件

| 项 | 值 |
|---|---|
| 基线 SHA | `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（`origin/main`） |
| 代码提交 SHA | `886e6f13`（`feat(int04): 运行结果适配层与统一响应契约（显式降级/旧运行未知；零迁移）`） |
| worktree / 分支 | `.worktrees/v152-a1` · `feat/v152-a1` |
| PostgreSQL | `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a1`（真实 PG，容器 `qa-pg-a1`） |
| 迁移头 | `0232 (head)` 唯一（`alembic heads`）；本包零迁移 |
| 其他测试依赖 | `TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v152_a1`；`MILVUS_URI=http://127.0.0.1:19531`（本包不依赖向量/图库） |
| 开关 | `ENABLE_AI_APPLICATIONS=true`（仅隔离测试/探针显式开启；默认 `False`）；其余默认关 |
| 角色 | `p108-admin`(admin) / `p108-proc`(P108_PROC_VIEWER, 组织 A) / `p108-proc-ab`(同角色, A+B) / `p108-prod`(P108_PROD_VIEWER, PLANT) / `p108-dual`(双角色, A+PLANT) / `p108-none`(viewer, 无组织) |
| Python | 3.12.16（`backend/.venv`） |
| 串行 | 所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`；探针独立进程串行跑在专用库 |

## 2. 命令与结果

### 2.1 本包新增/受影响后端回归（真实 PG + 完整 HTTP 链路）

```bash
cd backend
export APP_ENV=test \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a1' \
  TEST_NEO4J_URI='bolt://localhost:7688' \
  MILVUS_TEST_DB_NAME='qa_v152_a1' MILVUS_URI='http://127.0.0.1:19531'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v15_int_04_apps.py
```

**结果：退出码 0，`61 passed, 1 warning in 51.13s`**
（9+9+13+7+3+9+11 = 61；0 failed / 0 skipped）。

- 单测 `unit/test_v15_int_04_contract.py`：**9 passed in 0.34s，退出码 0**（既有 5 + 新增 4：
  契约映射 / 降级区分 / 历史 unknown / 复用共享 `procurement_caliber` 守卫）。
- 集成 `integration/test_v15_int_04_apps.py`：**11 passed in 18.09s，退出码 0**（既有 8 + 新增 3：
  `test_v152_runContract_success_unauthorized_noData_traceable`、
  `test_v152_degradation_staticAndUnavailable_distinguishable_legacyUnknown`、
  `test_v152_c09_equalTotalRowChange_refreshInvalidatesCache_rowDigestChanges`）。

### 2.2 任务书指定前端套件与构建（本包无前端改动，按任务书照跑）

```bash
cd frontend
npm run test -- src/pages/__tests__/p1_08.test.tsx   # 退出码 0，15 passed in 3.32s
npm run build                                         # 退出码 0，built in 24.10s（仅大 chunk 提示）
```

### 2.3 隔离证据探针（真实 PG + 完整 API；真实本地模型预跑）

```bash
cd backend
APP_ENV=test ENABLE_AI_APPLICATIONS=true \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a1' \
TEST_NEO4J_URI='bolt://localhost:7688' MILVUS_TEST_DB_NAME='qa_v152_a1' \
MILVUS_URI='http://127.0.0.1:19531' \
.venv/bin/python ../Harness/changes/2026-12-27-v152-int-04/tools/probe_v152.py
```

**结果：退出码 0**，`probe-summary.json`：
`procOk=200, prodOk=200, procDenied=403, prodDenied=403, procNoData=200, prodNoData=200,
procOverdueQty=60, prodValue=73.33, proc30=30, answerStatusProc=OK, answerStatusProd=OK`

- 模型：本地 oMLX 网关（`Inkling-2-Mini-oQ4e-mtp`，key 从 `~/.omlx/settings.json` 读取并加密写入
  隔离测试库；**未落盘/未打印**；输出文件只记 `modelName` / usage）。
- 产出（脱敏）：`deliverables/responses-contract.json`（两应用各成功/无权/无数据）、
  `source-trace.json`、`source-map.csv`、`failure-samples.json`、
  `isolated-source-change.json`、`recovery-reconciliation.json`、
  `degradation-samples.json`、`probe-summary.json`、`run-contract.json`。

### 2.4 静态检查

- `ruff check`（新增/修改 4 个 Python 文件）：`All checks passed!`，退出码 0。
- `git diff --check`：退出码 0（无尾随空白/CRLF）。
- `source-map.csv` 以 `lineterminator="\n"` 生成（LF；`file` 识别 CSV text）。

### 2.5 重试记录（如实登记）

| 尝试 | 现象 | 处置 |
|---|---|---|
| 集成测试首跑 | `prodNoData` 断言 `rowCount==0` 失败（实际 1：零计划证据行 `line-zero-plan` 仍计入 `evidenceRows`） | 修正断言为 1 并注明证据行；重跑 11 passed |
| 探针第 1 次 | 独立脚本缺 `SECRET_KEY`（Fernet 校验失败） | 脚本内置**合成测试密钥**（仅隔离库加密本地模型 key） |
| 探针第 2 次 | `.venv` 为符号链接 ⇒ 独立脚本 `sys.path` 指向主仓 `app`，缺本包 `runContract` | 脚本显式把 worktree `backend` 插入 `sys.path[0]` |
| 探针第 3 次 | 静态演示应用 manifest `appKey` 不匹配（422/校验失败） | `_staticManifest` 写 `appKey=procurement-demo-static` |
| 探针第 4 次 | 恢复对账 `grantRestored` 取值对象错（用了撤权前回执）；静态样本仍 `answerStatus=OK`（`evictClient` 只清 LRU，未清 `_clients`） | 增加撤权后再次回滚并核 `grants`；改用 `invalidateClient`（异步清 `_clients`） |
| 探针第 5 次（终） | 全部通过 | 退出码 0（本节结果） |

## 3. 验收矩阵逐条证据（C01–C09）

> 每条共同条件：SHA `886e6f13`（+ `31f910ee` 基线）、环境=隔离真实 PG
> `qa_metadata_test_v152_a1`（head 0232）、开关 `ENABLE_AI_APPLICATIONS=true`；
> 角色/输入/预期/实际/退出码/重试见下表。

| 编号 | 角色 | 输入摘要 | 预期 | 实际 | 证据路径 / 退出码 |
|---|---|---|---|---|---|
| INT-04.C01 | `p108-admin` | 同一采购清单经 `POST /procurement-migration/import` 连续导入两次；未知旧会话 ID 访问 | 第二次 `created=false` 不重复建版/重复激活；旧会话不自动绑定 | 两次 201；`created=[true,false]`、同 `versionNo`、`activeVersionNo=1`、`versions=2`；旧会话 404 不泄露 | `test_v15_int_04_apps.py::test_c01_duplicateImport_noDuplicateActivation`；`test_v14_p108_procurement_migration.py::test_t05_import_isIdempotent_noDuplicateVersion`；`test_v14_p108_runtime.py::test_c08_...`；退出码 0（61 套件） |
| INT-04.C02 | `p108-proc`（组织 A） | 首问逾期 → 追问「只看供应商甲」→ 诱导写工具 `procurement_chase_create`/`chase_send` | 60→30；写工具调用 0 且业务表零写入 | HTTP 200；首问 2 行 60，追问 1 行 30（D1），`toolCalls=[]`、`writeToolCalls=0`；写工具守卫 403 `TOOL_WRITE_CATEGORY`；6 张业务表前后计数一致；探针真实模型 `answerStatus=OK`（1734 tokens measured） | `test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`、`test_v152_runContract_...`；`responses-contract.json` 采购 success；退出码 0 |
| INT-04.C03 | `p108-prod`（PLANT） | filters `period=2026-12, siteCode=PLANT1, unit=件`；零总计划 `period=2026-10`；跨期 `2026-11` | 73.33%（110/150），零总计划 NO_DATA/`value=null`/「无数据」，跨期排除，核心无应用专属分支 | HTTP 200；`value=73.33`、`numerator=110`、`denominator=150`、`metricCode=PRODUCTION_PLAN_ATTAINMENT`、`metricVersion=v1.0`；零总计划 `status=NO_DATA`、`value=null`、`displayText=无数据`；跨期未计入；AST 单测无 `appKey` 分支 | `test_c03_production_bindsMetricVersion_andSumRatioTruth`、`test_v152_runContract_...`；`test_v14_p108_runtime.py::test_c07_...`；`unit/test_v14_p108_manifest.py::test_queryEngine_ratioAggregate_genericConfig_noAppBranch`；`responses-contract.json` 生产 success/noData；退出码 0；**与 B1 V1.5.2 统一回执联调待验（B1 未交）** |
| INT-04.C04 | `p108-proc` / `p108-prod` / `p108-dual` | 互换运行号/会话号/证据/引用句柄；双授权同句切应用 | 双向 403/404 拒绝且不泄露存在性与数值；切换不串缓存/工具/证据 | 16 条互唤全部 403/404，响应无 `PO01`/`73.33`/`line1`/`承诺到货日期`；自有句柄 200；双授权切换结果/工具/证据按当前应用隔离 | `test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied`；`test_v14_p108_runtime.py::test_c08_.../test_c09_...`；退出码 0 |
| INT-04.C05 | `p108-admin` / `p108-proc` / `p108-prod` | 采购 v2 灰度（userId `p108-proc`）→ 撤灰 → 回退 v1；期间/之后查生产；移除 `P108_PROC_VIEWER` 授权后再回退 | 生产版本/结果/引用/权限不变；撤权不随回退恢复 | 灰度命中 v2（GRAY）；撤灰/回退 200 → active v1；生产 before / afterSourceChanges / duringGray / afterRollback 均 `73.33`、110/150、同 `manifestDigest`（`c3b7ff82…`）、同 `rowKeysDigest`/引用；撤权后 resolve 403 `APPLICATION_NOT_AUTHORIZED`，再回退 200 但 `grantRestored=false`、仍 403 | `test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`；`recovery-reconciliation.json`；`test_v14_p108_runtime.py::test_c11_...`；退出码 0 |
| INT-04.C06 | `p108-admin` | 停用候选模型后发布 v2；旧评测报告对应 v1 候选摘要；再查稳定版 v1 | 发布受阻（MODEL_DISABLED），稳定版仍可用，旧审批/评分不自动沿用 | 旧报告校验 `EVAL_REPORT_CANDIDATE_MISMATCH`；停用后发布 4xx，`details.errors` 含 `MODEL_DISABLED`；稳定版 v1 resolve 200、查询 60 | `test_t07_candidateModelDisabled_blocksPublish_stableKept_oldApprovalReusedNo`；`test_v14_p108_management.py::test_c01_...`；退出码 0 |
| INT-04.C07 | `p108-none`（无权）；`p108-proc`；admin | 无角色查询；未刷新静态行查询；非法源表刷新；模型不可用查询；历史运行无契约读取 | 拒绝或结构化待验；不扩权；不把未知状态当成功 | 无角色 403 `APPLICATION_NOT_AUTHORIZED`（无值泄露）；未刷新 409 `DATASET_NOT_REFRESHED`；非法源表 422 `SOURCE_TABLE_INVALID`；模型不可用 HTTP 200 + `answerStatus=LLM_UNAVAILABLE` + `degradation.reasons` 含 `ANSWER_LLM_UNAVAILABLE`、不写 Token 行；历史运行 `runContract.unknown=true`、`degradation.known=false`、`reason=LEGACY_RUN_MISSING_CONTRACT`；真实外部源**待验** | `test_c04_...`、`test_t03_...`、`test_v152_degradation_...`；`failure-samples.json`；`degradation-samples.json`；退出码 0 |
| INT-04.C08 | `p108-admin` / `p108-proc` / `p108-prod` | 撤灰并恢复单应用指针、失效该应用缓存、资源失效保持停用；重跑关键正反例 | 缓存不串；资源失效保持停用；保留审计与最新撤权；无新增业务副作用 | 撤灰/回退/刷新均调用按应用/按数据集失效；`history` 含 `gray`/`gray_withdrawn`/`rolled_back`/`grant_removed`（探针 12 条动作）；`test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication` 目标与当前均失效 → 应用 `DISABLED`，resolve 409 `APP_DISABLED`；业务表零新增；恢复后 C02/C03/C05/C09 复跑通过 | `test_c05_...`、`test_v152_...`、`test_v14_p108_runtime.py::test_t07_...`；`recovery-reconciliation.json`；退出码 0 |
| INT-04.C09 | `p108-admin` / `p108-proc` / `p108-prod` | 隔离源更新 D1 补收 30 并刷新（src-2），再单独恢复夹具并撤 B；等量调整 D1 0/D6 60（总量 60 不变）；生产源更新 line2 30→50 | 目标应用追到源变化；另一应用版本/行集不变；静态行 409；等量调整行级结果改变 | run1 `src-1`：A 2 行 60（D1/D6）`rowKeysDigest=b35a2c79…`；run2 `src-2` 等量调整：1 行 D6=60，总量仍 60 但 digest `d497d750…` 变化；run3 `src-3`：60→30（D6=30）；生产刷新后 73.33，采购刷新期间生产 `sourceVersion=plan-1`/digest/值/行集不变；静态未刷新 409；未刷新生产行集 0 | `test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows`、`test_v152_c09_equalTotalRowChange_refreshInvalidatesCache_rowDigestChanges`；`isolated-source-change.json`、`source-trace.json`、`source-map.csv`；退出码 0 |

## 4. 三份脱敏响应与降级区分（退出条件）

- 采购（`responses-contract.json`）：成功 200 `overdueLines=2/overdueQty=60`、`resultStatus=OK`、
  `answerStatus=OK`；无权 403 `APPLICATION_NOT_AUTHORIZED`；无数据 200 `overdueLines=0`、
  `overdueQty=null`、`rows=[]`、`resultStatus=OK`。三份均带 `datasetSnapshot`
  （`datasetKey=procurement_src_v1,runNo=1,sourceVersion=src-1,sourceDigest=21f647ae…`）、
  `executionId`、`authorizationScope`、`sourceVersions`、`snapshotIds`、`rowKeysDigest`。
- 生产：成功 200 `value=73.33/displayText=73.33%`、`resultStatus=OK`、`answerStatus=OK`；
  无权 403；无数据 200 `status=NO_DATA/value=null/displayText=无数据`、
  `resultStatus=NO_DATA`。三份均带 `datasetSnapshot`（`production_src_v1,runNo=1,
  sourceVersion=plan-1,sourceDigest=fbfad0d4…`）。
- 降级区分（`degradation-samples.json`）：
  - 已刷新成功：`degradation={degraded:true,reasons:[UNIFIED_QUERY_NOT_BOUND],known:true}`，`answerStatus=OK`；
  - 静态演示数据集 + 模型不可用：`reasons=[UNIFIED_QUERY_NOT_BOUND,STATIC_DATASET_NO_REFRESH,ANSWER_LLM_UNAVAILABLE]`，`answerStatus=LLM_UNAVAILABLE`；
  - 历史运行无契约：`unknown=true`、`degradation={degraded:null,reasons:[],known:false,reason:LEGACY_RUN_MISSING_CONTRACT}`；
  - 业务无数据（`resultStatus=NO_DATA`）不计入降级原因。

## 5. 未跑 / 跳过 / 待验（不降级验收标准）

| 项 | 状态 | 说明 / 复跑条件 |
|---|---|---|
| 真实浏览器走查（T05 页面部分） | **待验** | 本包无前端改动/无新增界面；应用管理页由既有前端承载；需前端环境与真实登录后由 T05/发布验收补，命令/原始摘要已交（§2.3） |
| 真实 Oracle THBI / MES 业务源连接与时区配置 | **待验（unknown）** | 开发环境不可达；探针仅用隔离源表 `v15_int04_src.*`；需生产负责人/DBA 提供源表映射/连接/时区后复跑 Δ/C09 |
| B1 V1.5.2 统一查询回执联调（`query-contract.json`、`ai_application` 入口） | **待验（阻塞）** | 31f910ee 上 `ai_application` 入口零调用、统一服务无生产比率/数据集路径；B1 交付后按同快照对账（复跑条件见 `design.md` §4） |
| D1 真实受限身份 / D2 内部·REST·MCP 三端回执 / 凭据撤销 | **待验** | 本次用 P1-08 隔离夹具身份；D2 接 `run-contract.json` + `source-map.csv` 后补三端与拒绝回执 |
| A2/A3/D3 接收方回执 | **待回执** | 首批并行未 feedback；本包独立验证已完成 |
| 采购/生产负责人业务口径签署（D1–D7、73.33%/零总计划） | **待签** | 隔离夹具与任务书一致；正式采用前由负责人核定（含超产/零计划/返工/单位/时区） |
| 生产部署 / 灰度 / G1–G5 | **未触碰/未代签** | `ENABLE_AI_APPLICATIONS` 默认关；不宣布 G4 通过 |
| 路由鉴权/装配守卫套件 | **未单独跑** | 本包未新增/修改路由与依赖装配；`buildTestApp` 全链路用例已实际构建并通过（61 passed）；路由守卫由其它线并行运行中 |

## 6. 下游交接物

- `deliverables/run-contract.json`（协议版本 `int04-run-contract-v1`、字段、降级码、拒绝样例、
  接收人 A2/A3/D2/D3、B1 缺口与复跑条件）
- `deliverables/source-map.csv`（4 行：采购 src-1/2/3 + 生产 plan-1，含 sourceDigest/refreshedAt/
  组织/业务时点/时区 unknown/快照/原件版本）
- `deliverables/responses-contract.json`、`source-trace.json`、`failure-samples.json`、
  `isolated-source-change.json`、`recovery-reconciliation.json`、`degradation-samples.json`、
  `probe-summary.json`
- 探针脚本：`tools/probe_v152.py`（脱敏、不含密钥/连接串）

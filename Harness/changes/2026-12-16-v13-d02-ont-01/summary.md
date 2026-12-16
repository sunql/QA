# D02 · ONT-01 业务对象目录授权 —— summary

## 1. 实际 SHA 与环境

| 项 | 值 |
|---|---|
| 包号 | **D02 · ONT-01（业务对象目录授权）** |
| 基线 SHA | `8234970b`（origin/main） |
| 代码提交 | `f895e1f7`（后端范围过滤 + 前端身份/超时/返回定位）→ `a55ebcd8`（详情直达前端门禁） |
| 当前代码 HEAD | `a55ebcd8` |
| 分支 / 工作区 | `feat/v13-d02-ont-01` / `.worktrees/v13-d02`（未 push、未合并） |
| 测试库 | `qa_metadata_test_v13d02` @ localhost:5433（独立可销毁） |
| Neo4j / Milvus | `bolt://localhost:7688` / `MILVUS_DB_NAME=qa_v13d02` |
| 数据版本 | 冻结六对象夹具 + THBI 目录 + D01 授权夹具（全为演示测试数据；无迁移、无生产数据） |
| 责任边界 | 未部署生产、未切流量、未外发业务内容、未代签验收；未改 D03 类页与工作台后端；未移植 D01/D03 分支代码 |

## 2. 复用 / 改动

**复用**
- P0-01 契约 `data_permission_object_scope.deriveObjectScope` + 完整资产键/目录/有效授权解析（`data_asset_key` / `data_asset_catalog` / `data_permission_asset_service`），未另造授权规则。
- D01 交接 `scope-proof.json::directoryHandoff`（三组 6/2/0 + 稳定键）；归档副本 `d01-scope-proof.json` / `d01-asset-check.csv` / `d01-identity-audit.csv`。
- 业务对象既有卡片/列表/筛选/URL/分页/返回定位与 `listObjectReads` 批量装配（只增加可选 `rows` 入参）。
- D03 `read-policy.md` 边界：本体类页读开放、业务对象目录归 D02。

**改动（均先写失败用例）**
- 后端：
  - 新增 `backend/app/services/business_object_scope.py`：按身份 + 数据源上下文解析目录可见/可查询/可维护集合（每请求实时读权威授权，无跨请求缓存；失败/身份不可解析 fail-closed；伪冒 admin 查无 DB 账号拒绝）。
  - `backend/app/api/v1/business_object.py`：list 先过滤可见 code 再装配；get 直达复核范围，无权 403 通用文案无受限元数据；两接口 `Cache-Control: no-store`。
  - `backend/app/services/business_object_service.py`：`listObjectReads` 支持传入已过滤 `rows`；`messages_zh.py` 新增通用拒绝文案。
- 前端：
  - `frontend/src/pages/BusinessObjectPage.tsx`：身份变化清空重拉 + 丢弃迟到响应；错误/加载时不显示「共 0 个」假零，重试不重拉整页依赖；修复列表返回滚动/焦点恢复；详情路由先经 `GET /business-objects/{code}` 门禁，越权仅显示通用拒绝。
  - `frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx`：同一目录 API 消费页补身份变化清空重拉/迟到响应丢弃。
- 测试：后端 `test_ont_01_acceptance.py` 新增 9 条（D02 范围/直达/维护/撤权/fail-closed/矩阵证据/伪冒拒绝）；前端 `ont_01.test.tsx` 新增 7 条、`ObjectWorkbenchListPage.test.tsx` 新增 2 条；新增浏览器层 mock e2e 截图 spec `frontend/e2e/v13-d02-directory-scope.spec.ts`。

## 3. 实测结论

- 后端验收 `test_ont_01_acceptance.py`：**12 passed**（退出码 0，`evidence/backend-acceptance.log`）。
- 回归：business_object 4 套件（11/6/5/1）+ ont_02（26）+ P0-01 单测（3/8）+ business_object_service（5）+ object_workbench_service（18）全部通过（`evidence/backend-regression.log`）。
- 前端：`ont_01.test.tsx` + `BusinessObjectPage.test.tsx` + `ObjectWorkbenchListPage.test.tsx` **40 passed**；`npm run build` 通过；e2e 截图 1 passed（`evidence/frontend-tests.log` / `frontend-build.log` / `e2e.log`）。
- 覆盖率（定向，80% 门槛未放宽）：后端变更模块合计 **89%**（scope 94% / API 97% / service 85%）；前端 `BusinessObjectPage.tsx` 语句 93.57% / 分支 82.7% / 函数 81.57%（`evidence/coverage-*.log`）。
- 回退演练：临时回退前端入口到 `8234970b`、保留后端范围校验 ⇒ 后端 D02 用例 9 passed、旧前端基线 18 passed；恢复后工作区干净（`evidence/rollback-drill.log`，详见 `rollback.md`）。

## 4. 三角色业务对象目录可见范围（实测）

| 角色（脱敏别名） | 真实身份方式 | 列表可见（6/2/0） | 搜索/联想 | 越权直达结果 | 结论 |
|---|---|---|---|---|---|
| admin | DB 账号带 admin 角色（生产为 JWT） | **6**：GR / MATERIAL / NCR / PO / PO_LINE / SUPPLIER（SUPPLIER 跨两域仅 1 条；NCR 未绑类维护可见不可查询） | 「供应商」→ SUPPLIER | SUPPLIER/PO/NCR 200（admin 全权+维护） | PASS |
| analyst | DB 账号仅 USER 授权 `PURCHASE.PURCHASE_ORDER` / `..._LINES`（+同名异 owner 干扰授权） | **2**：PO / PO_LINE（SUPPLIER 挂 QUALITY 附域也不可见） | 供应商 → 0 条 | SUPPLIER 403、NCR 403、PO 200；403 响应无名称/域/类/源表 | PASS |
| readonly（只读/无权） | DB 账号无任何授权行 | **0**：空数组、共 0 个 | 无结果 | SUPPLIER/PO/NCR 均 403；无受限元数据 | PASS |
| 撤权后（V13-02） | analyst 删除授权行后立即请求 | **0**（无缓存旧记录，`no-store`） | 无 | PO 403 | PASS |

证据：`directory-matrix.csv`、`responses/role-{admin,analyst,readonly}.json`、`responses/revoked.json`、`evidence/01..05-*.png`。

## 5. 专项交付与归档路径

目录：`Harness/changes/2026-12-16-v13-d02-ont-01/`
- 六件套：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 专项：`directory-matrix.csv`、`responses/`（三角色脱敏响应 + 撤权）、`evidence/01-admin-list.png`、`02-admin-card.png`、`03-analyst-list.png`、`04-analyst-search-supplier-empty.png`、`05-readonly-list.png`
- 交接夹具副本：`d01-scope-proof.json`、`d01-asset-check.csv`、`d01-identity-audit.csv`
- 日志：`evidence/*.log`

交付接收方：**D03（ONT-02）/ D07（跨线联合验收 G1）**。

## 6. 剩余阻塞与未执行项

| 项 | 状态 | 原因 | 复跑条件 / 命令 |
|---|---|---|---|
| N-1 生产/同构 `AUTH_MODE=real` 未登录与 JWT 吊销 | 未执行 | 本地 stub 模式；已补伪冒 admin fail-closed 用例 | 生产同构无 Authorization 请求 `/api/v1/business-objects` ⇒ 401/403 |
| N-2 真实浏览器 + 真实后端联验 | 未执行 | 截图 e2e 用自包含 mock；真栈需协同环境 | 起 Vite+后端（`qa_metadata_test_v13d02`）后 `npx playwright test e2e/v13-d02-directory-scope.spec.ts` |
| N-3 `/object-workbench/{code}` 无权读侧 403 | 外部待决 | 属 D03/ONT-02 既有契约（200 + 能力位 false）；本包未改以不破坏 D03 证据 | D03/D07 决策后由对应包处理；D02 详情页面已先经 `/business-objects/{code}` 门禁 |
| N-4 生产部署 / 灰度 / 放行 | 未执行 | 未获批准、规则禁止 | 待 G1 联合验收与发布负责人批准 |

## 7. 判定（逐项）

- **能否交接**：**能**。代码提交（`a55ebcd8`）、六件套、`directory-matrix.csv`、三角色脱敏响应、界面截图、D01 夹具副本、实测日志与复跑命令齐全；未执行项均列原因与复跑条件。
- **能否验收**：**可提交 D07 联合验收**（D02 范围内 C01–C08 / X01–X02 / V13-01–V13-02 均有自动化节点与实测证据）；**尚不能算生产验收**：N-1/N-2/N-3 外部待验或需 D03 协同决策，N-4 生产放行未批准。
- **是否可启用**：**可在测试环境合入评估**；**不得切换生产流量**（未部署、未获批准、真机/real-auth 联验未完成）。

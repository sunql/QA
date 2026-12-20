# 变更：P1-04 运行态语义编译（V1.4 第四批）

- **日期**：2026-12-20
- **作者**：Claude（P1-04 执行）
- **Phase**：V1.4 第四批 · P1-04（运行态语义编译 / C4 受控查询契约）
- **状态**：in-review（可执行部分完成；正式验收项按任务书标真实阻塞）
- **关联变更**：[ONT-03 本体治理与发布影响](../2026-12-17-v14-ont03/summary.md)、
  [A02 Chat 编排真实绑定](../2026-12-17-v14-a02/summary.md)、
  [A03 结论↔证据](../2026-12-17-v14-a03/summary.md)、
  [D03 本体卡片](../2026-12-17-v14-d03/summary.md)
- **迁移版本**：**无**（唯一 head `0220`；零新增表 / 列 / 索引）
- **MEMORY**：未修改全局 memory 索引（本包信息归档于本目录）
- **归档**：`Harness/changes/2026-12-20-v14-p104/`

---

## 1. 需求

**背景**　V1.4 第四批把 P1-04 的「可提前做」定义为**冻结语义查询输入输出（C4）与语义版本标识**：
在已发布本体与语义之上，核实现有语义编译链路，冻结并补齐受控查询契约 C4（对象 code、
受控条件、粒度、时间、分页、实例引用）与语义版本标识，使 ONT-04 / ONT-05 / P1-08 / ONT-06
消费同一份权威编译结果。

**验收标准（用户视角）**

| # | 做完是什么样 |
|---|---|
| 1 | 合法语义输入（对象/指标/维度/条件/粒度/时间/分页）→ 通过**已发布**语义编译，输出契约字段齐全（粒度/单位/过滤/时间窗/**语义版本标识**/实例引用） |
| 2 | 非法关联（类/属性/指标不匹配）→ fail-closed，稳定原因码，不返回猜测结果 |
| 3 | 越权查询（无权列/对象/组织）→ 执行层拒绝；不泄露受限列或可反推汇总 |
| 4 | 同一语义输入重复编译 → 确定性：SQL/结果摘要一致（不含易变时间） |
| 5 | 未发布/已失效语义版本 → 不进入运行态编译（按发布版本裁决） |
| 6 | PG 实测通过；Oracle/MySQL 无实例如实标待验（不写 0） |
| 7 | 多步计划与步骤号/执行号对齐，每步可定位 |
| 8 | 直接 API 绕过浏览器（伪造角色/组织/数据源）→ 服务端确定身份与来源，拒绝前端覆盖数据源 |

---

## 2. 设计评审（摘要，完整见 `design.md`）

| 决策 | 候选 | 采纳 | 理由 |
|---|---|---|---|
| C4 契约归属 | 塞进知识 Facade / ONT-04 自建 / 独立契约模块 | **独立契约模块** | 知识 Facade 是 C5 编排；消费方不得自建第二份权威规则 |
| 语义版本体系 | 新建版本表 / 复用 ONT-03 发布版本 | **复用 ONT-03**（`releaseId/version/manifestHash/schemaVersion/baseReleaseId`） | 不建第二套版本体系；`base_release_id` 审批基线口径保留 |
| 语义来源 | 治理表直读 / 降级直读 / 只读发布快照 | **只读发布快照（fail-closed）** | 治理表原地 UPDATE 无版本可引；未发布/失效不得进入运行态 |
| 授权边界 | 信任请求 / 纯编译器判 / 编译器组织 + 执行层守卫 | **两层** | 组织由服务端推导（403）；表/列/行/脱敏归 `data_access_guard` 唯一安全边界 |
| API 开关 | 复用知识开关 / 无开关 / 独立开关 | **`ENABLE_SEMANTIC_QUERY` 默认关** | 关 ⇒ 整组 404；回退 = 关开关（只读无状态） |
| 迁移 | 新增表/列 / 无迁移 | **无迁移** | 复用 `semantic_release` / 权限表 / `schema_cache`；唯一 head 0220 |

---

## 3. 数据模型变更

**无**。不新增/修改表、列、索引、CheckConstraint；`alembic current` 维持 `0220 (head)`。
旧数据兼容：v2 快照（含 `sourceBindings`）可直接编译；v1 快照无绑定分区 ⇒ 运行态返回
422 `c4_source_not_bound`（不猜表）；未发布/草稿不进入运行态。

## 4. 接口契约变更

- **新增只读 REST 端点**（开关 `ENABLE_SEMANTIC_QUERY`，默认关 ⇒ 整组 404）：
  `POST /api/v1/semantic/query/plan` → `ControlledQueryPlanRead`
  - 请求 `ControlledQueryRequest`（`extra="forbid"`）：`objectCode` / `conditions` /
    `dimensions` / `metrics` / `grain` / `timeWindow` / `pagination` / `instanceRef` /
    `orgCodes` / `source` / `semanticVersion` / `releaseId`。
  - 响应：语义版本标识（`semanticVersion`/`semanticReleaseId`/`semanticManifestHash`/
    `semanticSchemaVersion`/`semanticReleaseDomain`/`semanticReleaseStatus`/
    `semanticBaseReleaseId`）+ `source` + `dimensions`/`metrics`/`filters`/
    `effectiveOrgCodes`/`grain`/`timeWindow`/`pagination`/`instanceRef`/
    `instanceKeyContract`/`unit`/`maskedProperties`/`queryHash`/`rows`/`total`。
  - 稳定原因码（`c4_*`；详见 `C4-contract.md` §8），映射 422 / 403 / 404 / 409 / 503。
  - 门禁：`mustChangePasswordGuard` + `rateLimitDep`（60/min，`semantic:query`）+
    `getDataAccessScope` + 登录即可；`Cache-Control: no-store`。
- **服务入口**（供 ONT-04 / ONT-05 / P1-08 / ONT-06 直调）：
  `runtime_semantic_compiler.compileRuntimeControlledQuery`、
  `semantic_version_ref.resolveSemanticVersionRef`。
- **配置**：`ENABLE_SEMANTIC_QUERY`（`config.py:302`，默认 `False`）；`main.py:952` /
  `_testapp.py:378` 平行挂载；`test_feature_flags_two_state._ROUTE_GATES` 已登记。

## 5. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/app/domain/controlled_query_schemas.py`（新） | C4 输入/输出 DTO、稳定原因码、错误类型（422/403/404/409/503） |
| `backend/app/domain/semantic_version.py`（新） | `SemanticVersionRef`（复用 ONT-03 发布版本标识；含 `baseReleaseId`） |
| `backend/app/services/semantic_version_ref.py`（新） | `resolveSemanticRelease`：ACTIVE 裁决 / 钉住 / 域级回退 / 完整性校验 |
| `backend/app/services/controlled_query_manifest.py`（新） | manifest 索引、对象/源绑定/维度/条件/组织收窄校验（纯函数） |
| `backend/app/services/controlled_query_validation.py`（新） | 指标关联、粒度、时间窗（左闭右开 / monthsBack 复用）、分页、实例键、`queryHash` |
| `backend/app/services/controlled_query_compiler.py`（新） | 纯编译入口 `compileControlledQueryPlan` + 结果组装 |
| `backend/app/services/runtime_semantic_compiler.py`（新） | 运行态加载：身份→快照→编译→对象授权（`resolveObjectTableAccess`）→ 列/表/脱敏（`assertTablesAllowed`） |
| `backend/app/api/v1/semantic_query.py`（新） | 只读编译端点、限流桶、`no-store` |
| `backend/app/config.py` / `main.py` / `tests/_testapp.py` | 开关 + 路由挂载 |
| `backend/app/domain/exceptions.py` | `statusForError` 增加 `ControlledQueryUnavailableError → 503` |

**未改**：`semantic_compiler.py`、`kpi_sql_compiler.py`、`nl2sql_semantic_guard.py`、
`nl2sql_dialects.py`、`semantic_registry_service.py`、`semantic_release_service.py`、
`business_db_pool.py`、`data_access_guard.py`、`chat_multistep.py`、`chat_stream_multistep.py`、
`execution_context.py`。

## 6. 测试

| 文件 | 内容 | 结果（详见 `verification.md`） |
|---|---|---|
| `backend/app/tests/unit/test_v14_p104_contract.py`（新） | C01–C05 纯逻辑（50 用例） | 见 verification |
| `backend/app/tests/unit/test_v14_p104_runtime.py`（新） | C04/C06/C07 纯逻辑（7 用例） | 见 verification |
| `backend/app/tests/integration/test_v14_p104_contract_api.py`（新，**1 个新增 integration 文件 ⇒ 需重算 CI 基线**） | 真实 PG + 完整 API 链路：C01/C02/C03/C05/C06/C07/C08 + 回退（8 用例） | 见 verification |
| `backend/app/tests/unit/test_feature_flags_two_state.py`（改） | 登记 `ENABLE_SEMANTIC_QUERY` 两态 | 通过 |
| 既有回归（任务书 §5 6 个套件 + D09） | 未改算法，验证无回归 | 见 verification |

**新增 integration 文件清单（合并后须重算 CI 基线）**：
- `backend/app/tests/integration/test_v14_p104_contract_api.py`

（unit 文件为路径哈希分片，不轮转；新增 `test_v14_p104_contract.py` / `test_v14_p104_runtime.py` 不触发重算。）

## 7. 安全审查

按 `security-reviewer` 口径自查（认证 / 授权 / 用户输入 / 外部数据 / 数据源选择）：

| 级别 | 项 | 结论 |
|---|---|---|
| CRITICAL / HIGH | — | **无** |
| MEDIUM | 请求体伪造角色/组织/数据源/任意 SQL | **已缓解**：DTO `extra="forbid"`（422）；组织由服务端 `CurrentUser` DB 角色/组织推导，请求只能收窄且越权 403；来源由发布绑定解析，覆盖被拒；集成 C08 实测 |
| MEDIUM | 对象 / 列 / 脱敏权限 | **已缓解**：对象级 `resolveObjectTableAccess`；表/列/行/脱敏 `assertTablesAllowed`；无权列 403 `c4_column_forbidden` 且不回显列名/值；脱敏列回填 `maskedProperties`；集成 C03 实测 |
| MEDIUM | 物理表名出现在 `sourceKey` | **接受并登记**：仅逻辑来源 `datasourceName:schema.table`，无主机/端口/凭据/SQL；是否进一步遮蔽待下游确认 |
| LOW | `queryHash` 含语义元数据 | 仅语义字段，无数据值；`Cache-Control: no-store` |
| — | 密钥 / 个人信息 / 未脱敏业务正文 | 无；样例已脱敏；测试密码为占位哨兵 |
| — | 业务库写入 | 无：C4 编译只读；`assertTablesAllowed` 仅做权限判定（不连业务库）；无 LLM 外发 |

## 8. 部署验证

- **未部署生产 / 未变更生产**（任务书禁止）。
- 隔离环境：真实 PG `qa_metadata_test_v14p104`（5434，`0220 head`）+ 完整 API 链路
  （`_testapp.buildTestApp` + `AsyncClient/ASGITransport`）+ 真实库对象（`semantic_release` /
  `data_source` / `schema_cache` / `data_permission_asset_grant` / `multi_step_run|step`）。
- Neo4j 未触碰（`TEST_NEO4J_URI=bolt://localhost:7688` 仅环境隔离）；Milvus 用死端口
  `MILVUS_URI=http://127.0.0.1:19531` / 逻辑库 `qa_v14p104`（本包不触碰向量）。
- 回退演练见 `rollback.md`：关 `ENABLE_SEMANTIC_QUERY` ⇒ `/api/v1/semantic/query/plan` 404，
  既有发布管理 API 仍 200；零迁移、零数据删除。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Batch4_Harness_V1.4/P1-04_运行态语义编译_Harness_V1.4.md`
- 设计：`docs/1211/03_P1详细设计_V1.0.md` §P1-04、`docs/1211/1214/QA_Development_Plan_V1.4.md` §6、
  `docs/1211/1214/QA_ONT_Harness_V1.1/QA_Ontology_Upgrade_V1.0.md` §3.4（C4 契约）
- 同主题归档：[ONT-03](../2026-12-17-v14-ont03/summary.md)、[A02](../2026-12-17-v14-a02/summary.md)、
  [A03](../2026-12-17-v14-a03/summary.md)、[D03](../2026-12-17-v14-d03/summary.md)、
  [ONT-01](../2026-12-15-ont-01/summary.md)
- 专项：`C4-contract.md`（契约冻结）、`semantic-compiler-map.md`（现状映射 + 同权对照 + 复跑命令）、
  `deliverables/c4-query-sample.json`、`deliverables/semantic-version-sample.json`
- Rules：[`Harness/rules/测试规范.md`](../rules/测试规范.md)（新增 integration 文件 ⇒ 重算 CI 基线）、
  [`Harness/rules/变更记录强制规范.md`](../rules/变更记录强制规范.md)
- Memory：本包未修改全局 memory 索引；关键结论见 `baseline.md` / `C4-contract.md`

---

## 附：分类清单与交接结论

**已复用**：`semantic_compiler`（manifest 唯一事实源）、`semantic_registry_service`（ACTIVE 快照
+ 哈希完整性）、`semantic_release_service`（发布流程 / 基线 / 影响闸门）、`kpi_sql_compiler`
（确定性 KPI SQL）、`nl2sql_semantic_guard`（占比守卫）、`business_db_pool` 只读校验、
`data_access_guard` + `data_permission_resolver`（表/列/行/脱敏唯一安全边界）、
`object_workbench_access.resolveObjectTableAccess`、A02 `ExecutionContext` +
`stepExecutionScope` / `stepDependencyId` + 多步持久化。

**仅补测**：C04 确定性（C4 `queryHash` + KPI SQL）、C06 方言编译级差异与 PG 真实执行、
C07 多步步骤号/执行号对齐与两条入口接线（AST）、C01 月窗口径 / 继承属性 / 实例引用 rowKey。

**实际修改（缺口最小修改）**：C4 契约 DTO + 纯编译核心 + 运行态加载/授权接线 + 语义版本解析
+ 只读端点与独立开关（见 `baseline.md` §3 G-1..G-5）。

**真实阻塞（登记，未实现 / 未测）**：
1. **G1/G2 未签署** ⇒ 正式验收（标准语义识别 ≥95%、Oracle/MySQL/PG 对照）以 G1/G2 验证版本
   为基线，本机无法执行 ⇒ 结果记 `unknown`，不写 0、不替代签署、不计入 G3；
2. **Oracle / MySQL 实例不存在** ⇒ 仅编译级方言差异（单测）与 PG 实测；Oracle/MySQL 实测待验；
3. **ONT-04 消费接线未联调**（并行线当前仍走 legacy 口径并如实标 `c4.available=false`）；
   联合回归（ONT-03/ONT-04 切版、G3 300 题回放、P1-09 题库）归后续批次；
4. **生产开关未开启**：`ENABLE_SEMANTIC_QUERY` 默认 `False`（本包不部署生产）。

**后续负责包**：ONT-04（消费 C4 编译结果 / 实例行 `instanceRef`）、ONT-05（用
`resolveSemanticVersionRef` 替换自造版本号）、P1-08（应用清单引用发布版本三件套）、ONT-06
（只读演示按 `releaseId` 钉版）、P1-09（G3 联合回放与退化拦截）。

| 结论 | 判定 | 理由 |
|---|---|---|
| **能否交接** | **是** | 六件套 + `C4-contract.md` + 现状映射 + 脱敏样例齐备；命令/退出码/证据路径可复算；C4 契约 DTO/服务入口可直接消费 |
| **能否验收** | **部分**（本包可执行项 PASS；正式验收项阻塞） | C01–C08 可执行断言均有真实测试节点（含真实 PG + 完整 API 链路）；正式验收要求 G1/G2 签署 + Oracle/MySQL/PG 对照 + 识别率 ≥95% ⇒ **未达成（unknown，真实阻塞）** |
| **是否可启用** | **是（默认关闭）** | `ENABLE_SEMANTIC_QUERY` 默认 False；开启后仅只读编译端点 + 服务入口；无生产变更建议；启用前需下游按 `C4-contract.md` 消费并确认组织过滤/脱敏回填 |

**合规自检**：无明文凭据 / 个人信息 / 未脱敏业务正文；无生产变更 / 生产库 / 生产流量；
无采购实际催交 / 发送 / ERP 写回；未擅自推送 / 合并 / 开 PR；未代签 G1/G2；未把模拟结果计入 G3；
未修改 `raw/` 原始素材。

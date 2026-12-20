# ONT-04 · Tasks（T01–T08 / C01–C12 对照）

图例：**已复用** = 直接消费既有实现；**仅补测** = 行为已存在只补验证；**实际修改** =
本包新增/改动；**真实阻塞** = 依赖未交付，不能宣称通过。

## 1. T01–T08

| 任务 | 结论 | 已复用 | 仅补测 | 实际修改 | 真实阻塞 |
|---|---|---|---|---|---|
| **T01 R1 固定业务真值** | 部分满足 | `OPEN_QTY_SANITY_MAX`、`dateWindowPredicate`、`receiptAggregate` | 既有 `pending_delivery_query` 缺组织/状态键的复现 | `object_instance_query.py`（组织键/状态键强校验 + 关闭行排除 + 净收货/下限0 + 异常单列 + PG 方言）；`receiptAggregate(groupColumns)`；`SqlDialect(postgresql)`；D1–D7 夹具与对账表 | 生产 THBI 绑定缺组织键/状态键（归 P1-04/采购查询服务）；Oracle 现役不可达（PG 替身）；冲销若为独立标志列则绑定不可表达 |
| **T02 R1 权限边界** | 部分满足 | `resolveObjectTableAccess`、`business_db_pool` 守卫（行/列/脱敏）、`policy_version_service`、P0-08 会话归属 | 既有执行守卫经 `_SqlaAdapter` 真实生效验证 | 新增实例/指标/知识/证据端点权限门；缓存 key 身份+范围+权限版本+语义/知识版本；403 不回显总数金额；前端身份变化清空；C05 列白名单拒绝 + 缓存版本隔离 | 列隐藏后的完整回放/复制/导出全链路复用既有 P0-07/P0-09（本包未重跑其套件）；仅接入采购订单明细对象 |
| **T03 R2 实例列表** | 部分满足 | 工作台 `GET /{code}`、对象能力位、采购只读服务 | — | `GET /instances`（筛选/稳定分页/行键/行详情/供应商跳转/恢复位置/四类状态）；前端面板 + `ProcurementPendingDeliveryPage` 接受 `supplierKeys` 入参 | 仅支持头表=待交付订单行的对象（其它对象 `OBJECT_SOURCE_NOT_SUPPORTED`）；生产绑定缺口同上 |
| **T04 R2 指标解释** | 部分满足（契约） | `BusinessObjectKpi` + `KpiCatalog` 定义（粒度/单位/公式） | — | `GET /metrics/{metricCode}` + `object_metric_service.py`；C4 未交付如实标 `available=false`/`semanticVersion=null`/`requiredContract`；普通未交/逾期/缺日期/异常行分离；前端指标卡 + 下钻 | **C4（P1-04）未交付** ⇒ 不能消费 C4 结果/语义版本/编译粒度；跨单位不直接加总仅契约声明未做运行时校验 |
| **T05 R2 关联知识** | 部分满足 | P1-05 `relation_access`（生效判定/授权查询/候选表）、`KnowledgeFacade` 权限口径 | — | `GET /knowledge`：正式依据/候选分区、依据状态五态（VERIFIED/EXPIRED/NOT_YET_EFFECTIVE/CONFLICT/MISSING_BASIS）+ 降级 UNAVAILABLE 保留事实；候选审核跳转 | 关系级有效期 schema 缺失（`valid_from/valid_to` 归 D02/D03）；真实引用证据 id 未从 claim 关联回填（面板以证据 ID 定位） |
| **T06 R2 证据定位** | 部分满足 | A03 证据信封 / `resolveLocatorForBlocks` / `resolveEvidenceTarget` / 文档密级闸 / P0-08 会话归属 | A03 既有定位符测试沿用 | `GET /evidence/{evidenceId}`：白名单脱敏 locator（无 address/pointer/摘录）、每次重验 `ai_context_enabled` + 密级 + 版本归属 + 会话归属/数据权限 | 真实业务文档语料不可得（用 A03 合成两版夹具）；claim-map 执行级视图未在工作台展开（复用同一证据行/信封） |
| **T07 R3 联验** | 阻塞 | — | — | 仅完成本地隔离测试（A03 证据夹具 + D1–D7）与前端 e2e mock | **P1-04 C4 未交付；G1/G2 未签署；ONT-03 合练/换版联验未执行；Chat 与工作台同权同版本对照未跑；A05 题号未引用** |
| **T08 R4 交付** | 部分满足 | — | — | 交付 `instance-evidence.csv`、`C4-C5-map.md`（含脱敏实例引用 + 授权重查协议）、`source-query-reconciliation.*`、`locator-evidence.md` + 脱敏截图；C12 零副作用测试 | ONT-05/ONT-06 现场联调未执行；生产环境只读演示未做 |

## 2. C01–C12 验收矩阵（每项绑定真实测试节点）

| 编号 | 结论 | 绑定测试节点（真实路径） | 说明 / 残余 |
|---|---|---|---|
| **C01** | 通过（隔离） | `app/tests/integration/test_v14_ont04_instances.py::test_c01_cross_org_same_po_number_is_separated`、`::test_c01_missing_org_binding_rejects_ambiguity` | 跨组织同号分开；缺组织键拒绝歧义且 total=null；生产绑定缺口真实待验 |
| **C02** | 通过（隔离） | `...test_v14_ont04_instances.py::test_c02_d1_d7_truth_pagination_and_excluded_rows`、`::test_t04_metric_explanation_truth_and_c4_blocked` | A 逾期 2 行 60 件；分页无重行/合计独立；异常行单列 `EXCLUDED_ROWS=1` |
| **C03** | 通过（隔离） | `app/tests/integration/test_v14_ont04_knowledge_evidence.py::test_c03_evidence_locator_pdf_excel_and_republish` | PDF 页 3 框/坐标；Excel Sheet+范围+image anchor；换版不跳新版 |
| **C04** | 通过（隔离） | `...test_v14_ont04_knowledge_evidence.py::test_c04_old_reference_located_then_revoked_denies_everything` | 先定位 v1，撤权后 403 且无 pointer/bbox/source；直链 403；服务端无缓存 |
| **C05** | 部分满足 | `...test_v14_ont04_instances.py::test_c05_hidden_amount_column_blocks_details_and_cache_is_versioned`；前端 `src/tests/ont04Knowledge.test.tsx` 403 不显示汇总 | 列白名单移除 ORDER_AMT ⇒ 403 且无明细/汇总，缓存按权限版本隔离；历史回放/复制/导出复用既有 P0-09 机制（未在本包重跑其套件） |
| **C06** | 通过（隔离） | `...test_v14_ont04_knowledge_evidence.py::test_c06_revoked_policy_blocks_source_preview_and_locator` | 密级 L3 + AI 上下文关 ⇒ 证据/原文/预览均 403，无摘录/框 |
| **C07** | 通过（隔离） | `...test_v14_ont04_knowledge_evidence.py::test_c07_knowledge_unavailable_keeps_verifiable_facts` | 知识检索异常 ⇒ `UNAVAILABLE` + 保留对象/KPI 定义事实；实例查询仍 200 |
| **C08** | 通过（隔离） | `...test_v14_ont04_instances.py::test_c08_data_revoked_policy_still_readable_without_instance_values`、`::test_t02_no_grant_forbidden_without_totals` | 数据撤权 403；制度仍可读，响应不含实例值/rowKey |
| **C09** | 通过（隔离） | `...test_v14_ont04_instances.py::test_c09_supplier_and_scope_expansion` | A+甲（逾期下钻）1 行 30；A+B 3 行 140（租户行谓词 + 过滤） |
| **C10** | 通过（隔离） | `...test_v14_ont04_knowledge_evidence.py::test_c10_other_users_session_evidence_rejected_object_still_works` | 他人会话证据 403；对象实例仍 200；会话所有者 200 |
| **C11** | 通过（隔离） | `...test_v14_ont04_instances.py::test_t02_no_grant...`；`...test_v14_ont04_knowledge_evidence.py::test_c11_states_no_binding_and_empty`、`::test_c11_unavailable_state_missing_status_binding`；前端 `src/tests/ont04Knowledge.test.tsx`「迟到响应不得覆写当前对象（C11）」 | NO_BINDING / EMPTY / UNAVAILABLE / FORBIDDEN 区分；迟到响应被请求序号丢弃；切换用户清空旧结果 |
| **C12** | 通过（隔离） | `...test_v14_ont04_knowledge_evidence.py::test_c12_switch_off_old_entries_work_and_no_side_effects`；前端 `src/tests/ont04Knowledge.test.tsx` 404 空态 + 页签探测；`e2e/ont_04.spec.ts` | 开关关：新路由 404；旧工作台 200；旧采购汇总 200；无 chase 任务写入（0→0） |

## 3. 提交记录（本地，不 push）

1. `50eadd0c` feat(ont04): 对象实例/指标受控查询底座与知识证据 API（开关默认关）
2. `2e37de40` test(ont04): 真实 PG 全链路验收 C01–C12（D1–D7 真值/组织键/指标/知识/证据撤权）
3. `9aa113d7` refactor(ont04): 拆分指标服务与集成测试（文件规模/可维护性）
4. `2a61ab38` feat(ont04): 前端对象实例与知识面板（页签注册 + 渐进加载 + 撤权/状态区分）
5. `7a2d5a43` test(ont04): 新开关 ENABLE_OBJECT_KNOWLEDGE 登记两态路由闸门表
6. `f507b1df` feat(ont04): 采购待到货页支持 supplierKeys 入口参数（实例行供应商跳转生效）
7. 本文档 / 归档提交（见 `git log`）

## 4. CI 基线（关键）

- **新增 2 个 integration 测试文件** ⇒ **合并后需重算 CI 基线**：
  - `backend/app/tests/integration/test_v14_ont04_instances.py`
  - `backend/app/tests/integration/test_v14_ont04_knowledge_evidence.py`
- 辅助模块 `backend/app/tests/integration/_v14_ont04_support.py` 不是 `test_*.py`，不改变分片清单。
- 本包**不**修改 CI 分片清单；由 B03 在本批全部包合入后统一重算一次。

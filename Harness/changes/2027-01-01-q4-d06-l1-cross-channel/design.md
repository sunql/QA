# Q4-D06 · design ｜ L1 采购与生产双应用三端联验

## 1　三端定义（与 L1 合同一致）

| 端 | 入口 | 鉴权 | 说明 |
|---|---|---|---|
| 界面端（UI） | `GET /api/v1/ai-applications/{appKey}/resolve` → `POST /sessions` → `POST /query`（+ `/api/v1/me/ai-applications` 目录） | 真实 Bearer（用户登录态） | 与前端 `/chat?appKey=` 应用模式同一调用序列；前端 component/store 契约由 `vitest 36 passed` 佐证（含深链、双击只建一次会话、切换应用作废迟到回包、不伪造数据源） |
| REST 端 | `POST /api/v1/open/apps/{appId}/query`（+ `/runs/{runId}/evidence`） | 真实 Bearer（委托主体） | 开放面七类错误分类法；需 `ENABLE_OPEN_API_DOMAIN_PORT=true` |
| MCP 端 | `/mcp/` JSON-RPC：`initialize` → `tools/list` → `tools/call app_query`（`app_evidence`） | 真实 Bearer | 错误文案 `[CATEGORY] CODE: message` 与 REST reason code 同源 |

**同一身份 / 快照 / 版本 / 权限 / trace 关联**：每端各自产生独立 `runId`/`executionId`（三端两两不同），
并从 DB `ai_application_run` 核对 `app_key / version_no / manifest_digest / principal / roles_snapshot / org_scope` 逐字一致；
事实元组（rowKey/metric/value/unit）三端相等；委派审计（`audit_outbox` `open_api_delegation_created`，ALLOW/DENY）含原因码且无令牌/密钥。

## 2　23 行 → 实现映射

| 行 | 断言 | 实现要点 |
|---|---|---|
| 1 | L1.01 设计器复制/保存/重开/试运行 | 经真实设计器：目录（PUBLISHED 规则可选、DRAFT 不列）→ 预检（含 `rules.items`）→ 落草稿 → 应用详情 + `designer/selections` 回读 → 同配置重复保存幂等（不新增版本）→ 校验 → 发布 → 试运行 resolve/session/query；负例：选择键多余字段 422、应用更新非法字段 422、草稿规则预检 422（RULE_NOT_PUBLISHED） |
| 2 | L1.02 并发/旧评测失效/非法或过期 409/422 零写入 | 两管理员（admin / smoke4a_admin）基于同一 `expectedRevision` 并发发布两个草稿 ⇒ `[200,409]`、仅一条 published 审计、loser 仍 VALIDATED；发布演练副本规则 v1 并绑评测报告（APPROVED）→ 下线 v1/发 v2 后沿用旧评测 ⇒ `EVAL_REPORT_CANDIDATE_MISMATCH` 校验失败、发布 409、活动版本/修订不变；坏规则版本/过期规则预检+落草稿 422 且版本数不变；旧修订 PUT 409 零写入 |
| 3 | L1.02 灰度/撤灰/旧灰度会话 | 未发布已验证版本按 `audience.userIds=[d06-proc-gray]` 灰度：甲 v3（GRAY）60 件、乙 v1 STABLE、丙 resolve/query 403 且目录 total 0；撤灰后新会话回 v1；旧灰度会话/运行仍钉住原版本 v3 重验通过（不静默迁移） |
| 4 | L1.03 /home 入口深链 | `/me/ai-applications` total=1 卡片与 resolve 同 appKey/versionNo；resolve 两次（进入+刷新）摘要一致；resolve→sessions→query 60/2；同会话再查不新增会话；无通用问答请求 |
| 5 | L1.03 选择器/禁默认数据源 | 选择器与 resolve 同应用；同会话复用不重复建会；query 夹带 `datasourceId` 422；隔离库 `data_source#1.is_active=false` 时应用数据集路径仍 200/60 且不伪造数据源，而依赖默认数据源的 chat-analysis 下钻返回 `UNAVAILABLE`（`BINDING_UNAVAILABLE`，rows=[]、total=null，不伪造） |
| 6 | L1.04 采购真值 | A：2 行 60（`A:PO01:10`/`A:PO04:10` 各 30）；D2 `DUE_TODAY`（不逾期）；D4 `MISSING_DATE` 于 `anomaliesNoDate`；D7 `CLOSED_EXCLUDED` 于 `excludedClosed`；D3 `SETTLED`；D5（`B:PO01:10`）不可见；结果含 ruleCode/Version/Digest、citations、runId/executionId、证据接口引用 |
| 7 | L1.04 筛供应商甲 | 服务端 `supplierKeys=[甲]` ⇒ 1 行 30（D1）；A 用户显式请求 B ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`；D5 不出现 |
| 8 | L1.04 重置/扩 A+B | 重置回 60；AB 身份 A+B ⇒ 3 行 140；规则 factsDigest 随授权范围变化且 ruleDigest 一致，overdueRowKeys 含 B 行；A 仍 60、请求 B 403 |
| 9 | L1.04 下钻/收藏/报告 | 应用 runId 下钻（`UNIFIED_SEMANTIC_QUERY_ENTRIES=workbench_drilldown,workbench_summary` + 固定业务日 2026-12-14）→ READY 2 行 60；改 objectCode/metricCode/filters ⇒ 409 `ANALYSIS_TARGET_*` 且不回行；收藏只存定义（无 rows/total/result），重开按权重查 2 行 60；report 导出可下载；重登后历史列表/下载/旧 runId 下钻仍 READY |
| 10–12 | L1.05 采购三端回执 | 三端各自独立 runId/executionId；事实 `A:PO01:10=30 件`、`A:PO04:10=30 件`；版本 v1；三端 DB 运行快照一致；未授权 403 `APPLICATION_NOT_AUTHORIZED` 逐端一致；REST/MCP 越权组织 `SCOPE_INSUFFICIENT`、缺参 `INVALID_ARGUMENT` 逐码一致；审计 ALLOW/DENY 无秘密 |
| 13–15 | L1.05 生产三端回执 | 三端 `aggregate:line1,line2 = 73.33 %`（110/150）；零总计划运行快照 `NO_DATA`/「无数据」（开放面 fact value=null 不伪造 0）；跨期/他单位不外溢；未授权与错误码同采购；三端 DB 快照一致 |
| 16 | L1.05 延迟回包不串 | 进程内给采购 `evaluateApplicationQuery` 注入 1.2s 延迟：并发发起采购查询→切生产查询先完成（73.33）→采购迟到返回 60/2；生产结果再读仍 73.33；runId/executionId 不串；跨应用证据 404；前端 store 请求代次作废由 vitest 用例覆盖 |
| 17 | L1.05 生产口径 | 110/150=73.33%（行比例平均 70.00% ≠ 73.33%）；零总计划 `NO_DATA`+「无数据」+value null；跨期 `line-cross-period` 仅在其期间查询可见、12 月查询排除；他单位独立；缺维度 422 显式拒绝 |
| 18 | L1.05 统一入口降级 | 关 `UNIFIED_SEMANTIC_QUERY_ENTRIES` ⇒ 无 `unifiedQuery`、`degradation.degraded=true` 且含 `UNIFIED_QUERY_NOT_BOUND`；开 `ai_application` ⇒ 带 `unifiedQuery` 追溯（source/queryHash/orgs/asOfDate）、无 `UNIFIED_QUERY_NOT_BOUND`、factsDigest 与直查一致；恢复后行为一致 |
| 19 | L1.06 登出重登恢复 | 登出后旧 Bearer 401；真实账号口令登录（隔离库随机口令）→ 新 Bearer；会话/运行索引/详情/证据可恢复且只读（会话与运行计数前后相等）；版本摘要/角色/组织一致 |
| 20 | L1.06 撤组织 B | 成员关系删 B + 行级资产授权收窄 `["A"]` + 推进策略版本：新查询/旧会话查询/下钻/收藏重开/报告下载/复制均收窄为 2 行 60（无 B/140）；**但 `GET /runs/{runId}` 仍返回旧快照 140 ⇒ 失败（D-Q4D06-01）** |
| 21 | L1.06 撤应用授权 | 删除 `D06_PROC_VIEWER` 授权行：resolve/query/sessions/run/evidence 全 403/404，目录 total=0；**但 chat-analysis 旧下钻/收藏重开/报告下载/复制仍 200 按数据权限返回 2 行 ⇒ 失败（D-Q4D06-02）**；行末恢复授权供第 22 行 |
| 22 | L1.06 回退采购版本 | 发布待定版本 v3（活动 v3，采购 60/2）→ 生产仍 73.33/110/150；回退 `targetVersionNo=1` → 活动 v1；版本行数不变（副本式不删历史）、v1/v3 均 PUBLISHED；history 含 `published`/`rolled_back`；授权行未变、AB 仍仅 A（60/2）；**旧运行详情仍泄漏旧 140 ⇒ 失败（D-Q4D06-01）** |
| 23 | L1.06 交 D07 脱敏标识 | `deliverables/d07-l3-handoff-identifiers.json/.md`：原题/真值/runId/executionId/行键/版本；脱敏扫描 9 条模式：Bearer/eyJ/sk-/连接串/口令键值/人名/邮箱/测试口令 均 0 命中 |

## 3　负面用例与缺口

- 零总计划：`NO_DATA`/「无数据」/value=null（非 0%）；缺维度 422；跨期与单位不混算；
- 待到货 422：在**克隆态**（= 共享 5433 事实）先探针记录 `BINDING_MISSING_STATUS`（原因：订单行绑定缺行状态属性；源表无状态列；非回归），记录验收影响（入口可用性缺口，fail-closed 正确，不得以空结果充当成功）；
- 第 9 行下钻需要 ONT-04 受控实例查询世界（`data_source#1` + `thbi` 替身表 + 类 v2 状态/单位绑定）⇒ 在**探针之后**对该隔离库种入；共享 5433 未改（其 `ontology_class#19` 仍无状态属性，仍 422）；
- 缺陷发现按纪律登记（`deliverables/defects-d06.md`），未改产品。

## 4　复现与工具

- `tools/d06_env.py`：隔离库断言、开关、ASGI 客户端、Bearer 签发、脱敏请求日志；
- `tools/setup_world.py`：克隆态待到货探针 + 身份/数据集/世界种子 + 下钻替身；
- `tools/provision_apps.py`：第 1 行（设计器/发布/试运行）；
- `tools/run_rows_admin.py`（2–3）、`tools/run_rows_proc.py`（4–9）、`tools/run_rows_receipts.py`（10–18）、`tools/run_rows_close.py`（19–22）、`tools/row_23_handoff.py`（23）、`tools/build_report.py`（汇总）。

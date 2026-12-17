# 知识体系批次「实现≠直觉」发现项 —— 检查验证方案 V1.0

- 日期：2026-12-17
- 输入：2026-12-17 Harness/wiki 知识体系批次（commit `88435c05`）中 10 个撰写 agent 报告的 38 项发现
- 目标：对每项发现给出**可复现的验证步骤**，产出「CONFIRMED / REFUTED / PARTIAL」裁决表，
  作为修复排期（立即修 / 挂账 / 仅文档化）的依据
- 原则：**先验证、后修复**；验证阶段零代码修改（只新增测试/临时脚本，落在专用分支）

---

## 1. 总体分级

| 级 | 含义 | 数量 | 验证深度 |
|---|---|---|---|
| **P0** | 生产可用性/安全/资损风险 | 6 | T1 代码证据 + T3 靶向测试 + T4 运行时复现 |
| **P1** | 正确性/口径/静默失效 | 20 | T1 + T2/T3（按项选择） |
| **P2** | 文档/注释漂移（代码行为本身正确） | 9 | T1 引用核对即可 |
| **P3** | 设计确认类（可能是有意为之，需产品裁决） | 3 | T1 + 记录双方证据，交用户裁决 |

> ⚠️ 所有 `file:line` 引用来自 subagent 报告，**每项验证的第一步都是重新定位并核对行号**——
> 允许行号有 ±10 漂移，但语义必须对得上；对不上的直接记 REFUTED 并写明实际代码。

---

## 2. 发现项总表

### P0（验证优先级最高，6 项）

| ID | 一句话声明 | 关键位置 |
|---|---|---|
| V1 | `auth` router 被挂载两次，第二次永不可达；限流仅靠挂载顺序巧合生效 | `backend/app/main.py:949, 960-964` |
| V2 | `ENABLE_WORKFLOW` 关闭 ⇒ `/api/v1/procurement/rfqs` 被连带摘掉（同一 if 块） | `main.py` workflow 挂载块 + `procurement_rfqs` 挂载点 |
| V3 | `feature_rule_registry` 一次写操作清空**全量**规则且直到进程重启不恢复 ⇒ 供应商风险全部判 LOW | `feature_rule_registry.py:108-121, 130-132` |
| V4 | RFQ 五连：① FAILED 不在 DB CHECK ⇒ 500；② `validateDraft` 写死 `"VALIDATING"` ⇒ 终态可复活；③ 详情/写动作无归属校验 ⇒ 跨用户读写；④ `idempotency_key` 全局唯一且不带用户 ⇒ 跨用户返回他人草稿；⑤ `expectedVersion` 未传服务层 ⇒ 乐观锁失效 | `procurement_rfq_service.py:195, 349`；迁移 `0160:50-54` |
| V5 | 禁用/删除 Agent 工具后**路径 A 仍可调用**：tool config 写操作从不 `registry.invalidate()`，缓存命中时不检查 `enabled` | `agent_runtime_service.py:240-255` + tool config service |
| V6 | 催货单 `FAILED` 状态同样不在 DB CHECK 白名单（迁移 `0172`）⇒ 外发失败分支触发即 500 | 迁移 `0172:31-33` + `procurement_chase` service |

### P1（正确性/口径，20 项）

| ID | 一句话声明 | 关键位置 |
|---|---|---|
| V7 | Token 计量 5 条链路漏计（导入增强/DQ 规则/特征规则/研究步骤 SQL/本体发现）+ Embedding 全量零计量 + REST 直跑 Agent 不落账 ⇒ 用量看板是下界 | token_usage 写入点全量 grep |
| V8 | 前端新建模型默认 `weight=1`/`costThreshold=1` vs 后端默认 `10`/`0.05` ⇒ 熔断阈值 20 倍，几乎不熔断 | `ModelConfigPage.tsx` + `model_router_service.py` |
| V9 | 采购 Agent 目录的 `runnable` 只看工具 `enabled`，不查 `agent.status` ⇒ deprecated 仍显示可运行，调用 409 | `agent_catalog.py:44-46` |
| V10 | 会话亲和「轮数」按 `session_token_usage` 行数计（一轮 4 行）⇒ 默认窗口 3 一轮即失效 | `model_router_service.py` 亲和段 |
| V11 | Workflow 审批 holder：读路径比写路径宽（任务行 `approver_role` 兜底）⇒ 待办列出决策接口 404 的任务；未实名降级四处行为不一（403/`[]`/404/SAVEPOINT） | `matchesHolder` + 4 个调用点 |
| V12 | 催货默认答复期限按 UTC 日界（今天+3 的 23:59:59 UTC）⇒ 对外函日历日多一天 | chase service 期限计算 |
| V13 | 催货回查 WHERE 不含 `open_qty` 过滤（统计口径有 0<q<1M）⇒ 被统计剔除的脏数据行仍可被催（有 isDirty 红标，需确认是否故意） | chase 回查 SQL |
| V14 | `createClass` 不跑继承环检测（只有 `updateClass` 跑，且在 Neo4j 上）⇒ 可经创建接口造环；Neo4j 不可用时 updateClass fail-closed | `ontology_service.py` |
| V15 | `POST/PUT/DELETE /business-objects` 只挂登录鉴权无 `requireAdmin`，而工作台字段写端点挂了 ⇒ 权限面不一致 | `business_object.py` vs `object_workbench.py` |
| V16 | `feature_definition.entity_type` DTO 用严格注册表类型 ⇒ 一行坏数据使 `GET /features` 整表 500（pydantic 装配阶段，422 handler 接不住） | `schemas.py:1216/1237/1253/1288` |
| V17 | `feature_rule.feature_name` 弱引用无 FK ⇒ 删特征 ⇒ 规则静默失效 ⇒ 风险等级静默降 LOW 无告警 | 模型定义 |
| V18 | 文档删除序红线：`published_version_id` 指针必须先清否则 500 半删除态；产物前缀回收须带尾斜杠；MinIO 媒体/源对象不随删；`document_version.id` 与 `document_catalog.id` 独立序列；实体关联行按 `DOC-xxx` 删 | `document_artifact_cleanup.py:55-59` + 删除链 |
| V19 | Wiki 导入：page_id 后缀仅 32 bit；指纹不一致只累加 failed_pages 不 409；重试不重跑分类；删除后重建 `dimension=None` 不进覆盖度矩阵 ⇒ 重试悄悄拉低覆盖率；全命中重复时状态 SUCCEEDED(success=0) | wiki_import service |
| V20 | 文档关联复核（B 线）：无四眼、无审计、REJECTED 会被 worker 重抽取重新排队（existing 集不含 REJECTED）；A 线四眼检查先于终态检查（422/409 错位）；`MERGED` 死状态计入验收率分母 | `document_relations_review` + `contract_clause` service |
| V21 | 采购知识：统一编排 `KnowledgeScopeError` fail-closed（正确）但其它异常回落旧路径（增强不打挂问答）；`matchScore` 取组内最大且只看 enterprise_key ⇒ 中文名命中恒 0.6 | knowledge 编排 + 实体打分 |
| V22 | 绑定 `/effective` 的 `propertyCount` 须走 `onlyEffective` 口径否则候选/失效行经条数泄漏；确认=版本冻结 409 / 父失效 422；有效期嵌套 `子 valid_to ≤ 父 valid_to` | bindings service |
| V23 | Milvus：`has_connection` 假活（须 `list_collections`）；`ef≥limit` 服务端硬校验（写死 ef=64 而 limit>64 必炸）；集合命名 SSOT 分散两处（v1/v2 文件）；flush 超时≠写失败 | `milvus_client.py` + registry 两文件 |
| V24 | Research 孤儿任务 reaper：启动期调用（`main.py`），需验证回收条件（超时阈值/状态白名单）与「正在跑但心跳还在」的误杀防线 | `research_task_service.reapOrphanedTasks` |
| V25 | 启动期鉴权校验三件套（semanticRelease/semanticRegistry/knowledgeFacade/workflowAuth）**只告警不阻塞** ⇒ 生产错配仍能起服务 | `main.py` + `config.py` 校验函数 |
| V26 | Copilot：槽位只拼问题文本无强制注入；conflictKeywords 命中 ⇒ 槽位值整个丢弃；必填校验仅在无主句时；seed 补丁每次跑会回滚管理员手工改宽；场景可见性前端 fail-open | `copilot_scenario_render.py:117,127,143` + `seed_copilot_scenarios.py:367-371` |

### P2（文档/注释漂移，9 项 — 代码行为正确，改文档即可）

| ID | 声明 |
|---|---|
| V27 | `seed_menu_config.py:153` docstring「9 个一级类+60 叶=69」vs 实际 13+68=81 |
| V28 | `agent-loop.md` `max_iterations` 写 5 实为 10；`AgentLoopResult` 字段过时 |
| V29 | `agent-runtime.md` 行号过时 + 「②status→③bindingCache」顺序与代码相反 |
| V30 | `model-router.md` 「降级记 zero-token」「只覆盖 NL2SQL+回答两步」与现实现不符 |
| V31 | `data-model.md` Neo4j/Milvus 节过时（`id`→`unified_id`、单集合→多集合） |
| V32 | `chat-service-assessment.md` 「L4 由 AGENT_RUN 单独触发」与代码冲突（L4 走关键词，AGENT_RUN 走 run） |
| V33 | `agent-tool-maintenance.md` 白名单快照「七个」实为 19 |
| V34 | 前端 `DocumentQaCitationList.tsx:128-133` 注释与硬验收测试仍宣称「/preview 302 丢 versionId」——行为已在 `documents.py:327-330` 修复且有集成测试钉住 |
| V35 | `schema_introspection_service` docstring 写 MD5 实为 sha256；`routing_metrics_service.py:15` 仍含 L3（后端恒返回空 L3 桶，前端已删）——并入 V34 类「注释撒谎」组 |

### P3（设计确认类，3 项 — 需产品/架构裁决，验证只提供双方证据）

| ID | 议题 |
|---|---|
| V36 | 催货脏数据行可被催（V13 确认后）：isDirty 红标是「刻意设计」还是「缺口」？ |
| V37 | 文档关联复核 B 级无四眼/无审计（V20 确认后）：低风险有意从简，还是待补？ |
| V38 | 会话亲和按 token 行计轮（V10 确认后）：改口径还是放大默认窗口？ |

---

## 3. 验证方法论（五级证据，按需取用）

| 级 | 手段 | 适用 | 退出判据 |
|---|---|---|---|
| **T1 代码证据** | Read + grep 精确定位，摘录原文片段 | 全部 | 摘录含 `file:line`，语义与声明一致/不一致明确 |
| **T2 静态论证** | 全仓 grep 调用点/导入点；AST 级确认（守卫类禁止纯正则） | 声明形如「从不调用 X」「零调用方」 | grep 输出证明调用点集合为空/非空 |
| **T3 靶向测试** | 新写最小 pytest（真实 PG，**专用库** `qa_metadata_test_wikiaudit`） | 状态机/CHECK 约束/权限/乐观锁类 | 测试红=声明成立；测试绿=须写明为什么绿（防假绿） |
| **T4 运行时复现** | 本地栈起服务，按用户路径操作（curl/前端） | 挂载/开关/缓存类 | 观察到的 HTTP 行为与声明一致 |
| **T5 变异反证** | 临时注释掉被测守卫，确认测试由绿转红 | 「守卫存在且有效」类声明 | 变异后必须变红；不变红=守卫是死的 |

### 假绿防线（本项目已知雷，验证时必须遵守）

1. **真实 PG + 完整 API 链路**：禁止 sqlite 内存库 + 直调 service（`Harness/rules/测试规范.md`）。
   本地测试库端口 **5433**（不是 5434）。
2. **单库不可并发跑 pytest**：靶向测试串行执行；先 `ps` 抓僵尸 pytest。
3. **裸 pytest 会碰 Milvus 线上/删线上**：涉及 Milvus 的项（V23）只在专用库 + `MILVUS_*` 环境指到本地实例，或纯 T1/T2。
4. **不信任既有绿测试**：既有测试绿只说明「作者想到的场景绿」；本方案要的是**声明场景**的专门测试。
5. **不信任 docstring/注释**：多处已证实注释撒谎（V27/V34/V35）；一切以代码执行路径为准。
6. **守卫类声明必须 T5 变异反证**（本项目「变异反证 25/24 捕获」方法论）。
7. 依赖 `getSettings()` 的开关在测试里走 `os.environ` 覆盖（`getSettings` 是 lru_cache）。

---

## 4. 逐项验证步骤

> 格式：**声明 → 步骤 → 判定**。步骤里的命令均为只读或专用库操作。

### V1 auth 双挂载（P0）

1. **T1**：Read `backend/app/main.py` 940-975 行，确认两处 `include_router` 引用的是同一个
   `app.api.v1.auth` 模块的同一个 `router` 对象（`auth.py:31` 仅一个 APIRouter）。
2. **T2**：`grep -n "authRouter\|auth.router" backend/app/main.py` —— 确认恰两次挂载。
3. **T4**：本地栈起服务后：
   - `curl -i http://localhost:8000/api/v1/auth/password-policy` 连发 20 次（不带 token），
     观察是否出现 429 ⇒ 证明第一次挂载（带 rateLimitDep）生效；
   - 检查 `/docs` OpenAPI JSON：`jq '.paths | keys | map(select(.["/api/v1/auth"]))'`
     与 operationId 去重计数 ⇒ 证明重复注册。
4. **T3（钉住）**：新增单元测试 `test_auth_mounted_exactly_once`：构建 testapp 后遍历
   `app.routes` 统计 `/api/v1/auth/login` 路径出现次数，断言 == 1（当前应为红=2，修复后绿）。

**判定**：2 次挂载 + 429 仍生效 + operationId 重复 ⇒ CONFIRMED。

### V2 ENABLE_WORKFLOW 连带摘掉 RFQ（P0）

1. **T1**：定位 `procurement_rfqs` 的挂载行，确认其是否位于 `if settings.ENABLE_WORKFLOW:`
   （或等价条件）块内；摘录该 if 块首尾行。
2. **T4**：本地栈以 `ENABLE_WORKFLOW=false` 启动：
   - `curl -i /api/v1/workflow/definitions` ⇒ 预期 404（预期行为）；
   - `curl -i /api/v1/procurement/rfqs`（带合法 token）⇒ 若 404 则 CONFIRMED。
3. **T3**：`testapp` 上以 `ENABLE_WORKFLOW=false` 重建 app，断言 rfq 路由存在 ⇒ 红=证实。

**判定**：if 块摘录 + 运行时 404 ⇒ CONFIRMED；若 rfq 挂载在块外则 REFUTED（并修正 wiki）。

### V3 feature_rule_registry 全量清空（P0）

1. **T1**：Read `feature_rule_registry.py` 全文（~150 行），摘录 `invalidate()` / `reloadOne()`
   / `getEnabledRules()`，确认：`invalidate()` 清 `_rules` 但**不置 `_loaded=False`**；
   `getEnabledRules` 无 `_loaded` 检查 ⇒ 无懒加载。
2. **T2**：`grep -rn "invalidate()" backend/app --include="*.py" | grep -i feature` ——
   确认每个写路径（create/update/delete/toggle）都调 invalidate。
3. **T3**（专用库，串行）：
   a. seed 2 条 enabled 规则 → `GET /supplier-risk`（或直接调 `_decideLevel_via_rules`）记录 `level_source`；
   b. `DELETE /api/v1/feature-rules/{code}`（走完整 API 链路）；
   c. 再次决策 ⇒ 断言规则仍生效 ⇒ **当前应为红**（规则消失、`level_source="no_match"`）⇒ CONFIRMED。
4. **T5 变异反证**：把 `invalidate()` 里 `self._loaded = True` 的保持行为变异（改为 `_loaded=False`），
   重跑 3c ⇒ 由红转绿 ⇒ 证明根因确是「清了规则但自以为已加载」。

### V4 RFQ 五连（P0，拆 5 个子验证）

| 子项 | 步骤 |
|---|---|
| V4a FAILED⇒500 | T1：Read 迁移 `0160` 摘录 `ck_rfq_draft_status` 白名单，确认无 `FAILED`。T3：专用库直插/走 API 构造端口返回非 SENT ⇒ 断言 500 且日志含 IntegrityError ⇒ 红=证实。 |
| V4b 终态复活 | T1：摘录 `procurement_rfq_service.py:195` 附近 `assert ... == "VALIDATING"` 字面量。T3：造一个 SENT 草稿 → 再次 validate 且校验不通过 ⇒ 断言状态仍 SENT ⇒ 红=被改写 NEEDS_CORRECTION ⇒ CONFIRMED。 |
| V4c 跨用户读写 | T3：用户 A 建草稿 → 用户 B（另一 token）`GET /drafts/{id}` / `POST validate` ⇒ 断言 404/403 ⇒ 红=200/成功 ⇒ CONFIRMED。 |
| V4d 幂等键跨用户 | T3：A 用 `idempotency_key=K`+payload P 建草稿；B 用同 K 同 P ⇒ 断言得到 B 自己的草稿 ⇒ 红=返回 A 的 ⇒ CONFIRMED。 |
| V4e 乐观锁失效 | T1：摘录 approve/reject/send 三端点 DTO→service 调用链，确认 `expectedVersion` 在哪一层被丢弃。T3：并发/错版本提交 ⇒ 断言 409 ⇒ 红=静默成功 ⇒ CONFIRMED。 |

### V5 禁用工具仍可调（P0）

1. **T2**：`grep -rn "invalidate\|refreshOne" backend/app/services/agent_tool_config_service*` ⇒
   确认 toggle/update/delete 无缓存失效调用。
2. **T1**：摘录 `agent_runtime_service.py:240-255` `_resolveTool`，确认缓存命中分支不查 `enabled`。
3. **T4**：本地栈：对某 Agent 的工具 `POST /api/v1/agent-tools/{name}/toggle`（disable）→
   立即 `POST /api/v1/agents/{code}/run`（路径 A，绑定不变）⇒ 若工具仍执行 ⇒ CONFIRMED。
4. **T3**：同场景写测试（toggle 后不重启进程，同 app 实例内调用）⇒ 红=仍可调。

### V6 催货 FAILED 不在 CHECK（P0）

同 V4a 方法：摘录 `0172` 状态 CHECK 白名单 → T3 构造外发失败路径（模拟端口非 SENT）⇒ 断言 500。

### P1 组（每项 2-4 步，方法同上，此处只列关键判据）

| ID | 关键判据（其余按 T1→T3 套路） |
|---|---|
| V7 | T2：`grep -rn "recordUsage\|_recordDirectUsage" backend/app/services backend/app/api | 按调用方归类` ⇒ 得出「记/不记」矩阵；对 5 条漏计链路各找一个真实入口函数确认无调用；Embedding 搜 `embedding` + `recordUsage` 双向 ⇒ CONFIRMED 出「计量覆盖表」 |
| V8 | T1：前端新建表单默认值 vs 后端 `model_router_service.py` 默认；T4：UI 新建模型不填字段 → 查 DB 行值 ⇒ 20 倍差 ⇒ CONFIRMED |
| V9 | T1：`agent_catalog.py` runnable 判定；T4：置一个 agent.status=deprecated + 工具 enabled ⇒ 目录仍列 ⇒ CONFIRMED |
| V10 | T1：亲和窗口计数的 SQL/查询（按 session_token_usage count）；T3：一轮对话 4 行后第二轮断言换模型 ⇒ CONFIRMED |
| V11 | T1：`matchesHolder` 逐行；T3：矩阵指定「人」的任务，构造任务行带 approver_role 的兜底路径 ⇒ 待办可见但决策 404 ⇒ CONFIRMED |
| V12 | T1：期限计算 `datetime.utcnow()+3d 23:59:59`（UTC）；T3：固定 clock 断言对外函渲染日历日 ⇒ CONFIRMED |
| V13 | T1：统计 SQL vs 回查 SQL 的 WHERE 对比摘录；**双口径并列呈现交 V36 裁决** |
| V14 | T1：`createClass` 无环检测调用；T3：A→B 后 create C(child=B,parent=A) ⇒ 断言 4xx ⇒ 红=创建成功+schema 文本死循环 ⇒ CONFIRMED |
| V15 | T1：对比 `business_object.py` 与 `object_workbench.py` 的依赖声明；T3：非 admin 用户 POST /business-objects ⇒ 断言 403 ⇒ 红=201 ⇒ CONFIRMED |
| V16 | T1：四个 DTO 的 entity_type 类型；T3：专用库直插一行 `entity_type='ONTOLOGY_CLASS'` → `GET /features` ⇒ 断言 200 ⇒ 红=500 ⇒ CONFIRMED |
| V17 | T2：确认无 FK；T3：删特征后规则决策 ⇒ level_source=no_match 且无任何日志/告警 ⇒ CONFIRMED |
| V18 | T3：完整删除链集成测试（真实 PG + MinIO 本地）：删有发布版本的文档 ⇒ 断言 200 且无半删残留（version 行/向量/产物四方面对账）⇒ 红=500 半删态 ⇒ CONFIRMED；带尾斜杠 vs 不带的产物回收行为对拍 |
| V19 | T1：`page_id` 生成位宽；T3：重试导入已删除条目 ⇒ 断言 coverage 矩阵计数不变 ⇒ 红=下降 ⇒ CONFIRMED |
| V20 | T1：B 线 service 全文无 `audit_log` 写入 + worker existing 集合条件；T3：B 线 approve 后查 audit 表 0 行 ⇒ CONFIRMED |
| V21 | T1：编排 except 分支摘录；T3：构造非 scope 异常 ⇒ 断言回落旧路径 ⇒ CONFIRMED（此为设计行为，报告里标注「确认+评估是否合理」） |
| V22 | T1：`propertyCount` 查询的 onlyEffective 条件；T3：失效父下挂候选属性 ⇒ /effective 条数 ⇒ 泄漏则 CONFIRMED |
| V23 | T1+T2 为主（见假绿防线 3）：`has_connection` 实现摘录；`hnswSearchParams` 唯一实现确认；集合命名两文件并列；**本地 Milvus 才可 T4** |
| V24 | T1：reaper 的 SQL/过滤条件（状态白名单+超时阈值）；T3：造一条 RUNNING+心跳过期 与 RUNNING+心跳新鲜 两条 ⇒ 只有前者被回收 ⇒ CONFIRMED |
| V25 | T1：四个 `*AuthMisconfiguration` 返回值在 main.py 的消费方式（log vs raise）；T4：错配 env 启动 ⇒ 服务仍起 ⇒ CONFIRMED（是否应改 fail-fast 交裁决） |
| V26 | T1：render 三处摘录 + seed `on_conflict_do_nothing`；T3：seed 后改宽 min/max → 再跑 seed ⇒ 断言保留管理员值 ⇒ 红=回滚 ⇒ CONFIRMED |

### P2 组（V27–V35，纯 T1，半天内全部完成）

对每项：摘录「文档说法」+「代码现状」两栏对照表，修正动作归入**文档修复 PR**（不碰代码）。
V34 特殊：需同时评估「硬验收测试是否也要更新」（测试断言的是旧行为则测试本身是钉错桩）。

---

## 5. 执行安排

| 阶段 | 内容 | 并行性 | 预估 |
|---|---|---|---|
| Phase 1 | P2 全部（T1 引用核对）+ P0 的 T1/T2 证据摘录 | 高（纯读，3 个并行 agent） | 0.5 天 |
| Phase 2 | P0 的 T3/T4：V1/V2/V4/V5/V6 靶向测试 + 运行时复现 | **串行**（共用专用库+本地栈） | 1 天 |
| Phase 3 | P1 逐项（T1 为主，选配 T3/T4/T5） | 按域切 4 组并行（读为主）；涉 T3 的串行 | 1-1.5 天 |
| Phase 4 | T5 变异反证（V3/V14 + Phase 2 中新出现的守卫类声明） | 串行 | 0.5 天 |
| Phase 5 | 汇总裁决表 + 修复排期建议 + P3 三项裁决材料 | 单人 | 0.5 天 |

**环境约定**：
- 分支 `audit/wiki-findings-verify`（从当前 main `88435c05` 拉出）
- 专用库 `qa_metadata_test_wikiaudit`（5433）；Milvus/Neo4j 一律本地实例或不触
- 新增测试全部落 `backend/app/tests/audit_verification/`，文件名 `test_v<id>_*.py`
- 运行时复现只打本地栈（`docker compose` 本地 profile），**禁止指向生产**

**产出物**：`Harness/changes/2026-12-17-wiki-findings-verification/verification-report.md`
- 裁决总表：ID / 级 / 声明 / 裁决（CONFIRMED·REFUTED·PARTIAL）/ 证据（file:line+测试名）/ 建议处置
- 每项一节：步骤执行记录 + 观察输出摘录
- REFUTED 项须同步回改对应 wiki 条目（第二轮小 PR）

**退出判据**：38 项全部有裁决；P0 六项各有可重复执行的红→绿对照（或绿→红变异）；裁决表经人工复核。

**处置规则（Phase 5 输出后执行）**：
- CONFIRMED + P0 → 修复任务包（每项独立分支 + 靶向测试先行）
- CONFIRMED + P1 → 排期挂账（`Harness/backlog.md`），高危口径类优先
- CONFIRMED + P2 → 文档修复 PR（含 wiki 条目 + 代码注释 + 过时验收测试）
- P3 → 汇总双方证据，交用户裁决后归档

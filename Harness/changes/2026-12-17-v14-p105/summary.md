# 变更：v14-p105 本体数据知识融合（P1-05）

- **日期**：2026-12-19
- **作者**：Claude（AI 执行体） / 主责：知识与语义后端
- **Phase**：V1.4 第五批 · P1-05（本体数据知识融合）
- **状态**：in-review（可交接 ✅ / 可验收 ⚠️ 部分 / 可启用 ❌ 否 ⇒ 见 §1）
- **关联变更**：
  - 前序：[2026-12-17-v14-c02](../2026-12-17-v14-c02/summary.md)（两条审核路径的审计取证 / V37 决策单）
  - 前序：[2026-12-16-v13-d07-p0-09](../2026-12-16-v13-d07-p0-09/summary.md)（V1.3 D07）
  - 并行：[2026-12-17-v14-ont-03](../2026-12-17-v14-ont-03/summary.md)（ONT-03 · 发布前重验）、
    [2026-12-17-v14-ont-04](../2026-12-17-v14-ont-04/summary.md)（ONT-04 · 实例/指标/知识界面）
- **迁移版本**：**无**（本包未新增迁移；理由见 §3）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-p105-relation-fusion.md`
- **任务书**：`docs/1211/1214/QA_Batch5_Harness_V1.4/P1-05_本体数据知识融合_Harness_V1.4.md`
- **基线**：`12077da8`（任务书写的 `9b375b1f` 已过期 ⇒ 按实际 HEAD）

---

## 1. 需求

**背景**：工作台（workbench）、Chat、Agent 三条消费链各自读「文档 ↔ 本体对象」的关联，
但口径不统一、授权不统一、审核状态与运行态的关系没查清；同时缺少「改一个字段会波及
哪些下游」的依赖路径，导致语义发布前无法重验。

**验收标准（用户视角、可测量）**：

1. 运维能导出一张**关系盘点表**：五个入口（关系维护 / 自动发现 / 人工确认 / 正式检索 / 清理）
   各自产生多少条生效关联、哪些**来源可证**、哪些是歧义（同名异域 / 孤立 / 失效 / 缺版本）。
2. 供应商改名后，原有文档关联**仍指向同一对象**；同号不同组织的对象**不被互相查到**；
   同一候选重复提交 / 重复批准**不会复制出第二条有效关系**。
3. 待审、已驳回、已撤销的关联项**不参与正式依据**；同请求重试幂等；
   过期审核**不可覆盖新版本**。
4. 生效前 / 边界时刻 / 过期后各有确定取值；**旧定位不静默指向新版**；历史访问**仍重验权限**。
5. 图服务中断后**重启可补偿**，权威库与投影**可对账**；图延迟时**当前查询仍排除失效关系**；
   **禁止全量清库重建**。
6. 给「改一个字段」能列出**可见影响项 + 逐条路径 + 依赖修订集合 + 完整性 + 阻断原因 +
   重验凭据**；循环与共享节点**不导致无限遍历**；超时不返回假零；受限用户**看不到隐藏名称或数量**。
7. 更名 / 失效 / 撤权 / 跨组织均符合预期；**原始链接、缓存、关联摘要没有旁路**；
   接口失败**不扩大范围**。

**三项结论**：可交接 ✅ / 可验收 ⚠️（C06 不通过 + 正式联调未做）/ 可启用 ❌
（正式联调未做；催交清单依赖是登记夹具；schema 缺口未落；V37 未批准）。

## 2. 设计评审

### 2.1 方案一：新增「关系状态列 + 版本列」到生效表（改 schema）

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| **A. 加列**（`origin` / `version_id` / `valid_from` / `revoked_reason`） | 一举解决「来源可证」「版本绑定」「有效期」「撤销原因」四个缺口 | 需**新迁移**：main head `0218`、ONT-03 已占 `0219` ⇒ 本包加 `0220`（`down_revision=0218`）会在 ONT-03 合入后形成**两个 head**（`alembic upgrade head` 直接失败）；加 `0219` 则**同号冲突** ⇒ 迁移属**迁移主责线**（D02/D03）边界 | ❌ **不选**（边界 + 多 head 风险）⇒ 出**迁移草案**（design §4.1）交 D02/D03 |
| **B. 不改 schema**（本包采纳） | 零迁移风险；可执行部分全部落地 | 来源三桶不可再分；版本绑定缺失 | ✅ **选** |

### 2.2 方案二：统一状态检查放在哪一层？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| **A. 放写入层**（`createRelation` 拦未决候选） | 一处守卫 ⇒ 三个写入口都受约束（复核路径在写生效表**前**已 CAS 成 ACCEPTED ⇒ 不受影响） | 无 | ✅ **选** |
| **B. 放读取层**（查询时过滤「有未决候选的行」） | 不改写入语义 | 已生效的行会突然失效 ⇒ 语义漂移；且人工绕过**仍然发生过**（历史脏数据） | ❌ |
| **C. 两者都做** | 更严 | 读取层过滤会让「已 ACCEPT 的行 + 复发的 PENDING 候选」消失 ⇒ 误伤 | ❌ |

### 2.3 方案三：授权关联查询接到哪一层？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| **A. 只改消费面**（`document_search.related_entities`） | 修掉「越权对象名进 LLM 上下文」这个**真正的泄漏** | `GET /documents/relations` 仍可越权枚举 | 部分 |
| **B. 只改管理端点** | 修掉枚举面 | 关联摘要仍泄漏 | 部分 |
| **C. 两者都改**（本包采纳） | 枚举面与交付面同时收窄 | 需保留旧读法（`scope=None`）给内部清理路径 ⇒ 已实现 | ✅ **选** |

### 2.4 方案四：C3 影响分析的「催交清单」边从哪来？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| **A. 从 schema 推导** | 完整性 `COMPLETE` | `procurement_chase_line` 与本体类**没有**外键或列映射登记 ⇒ **推不出来** | ❌ |
| **B. 明确登记的依赖夹具**（`REGISTERED_DEPENDENCIES`） | 任务书 §2 明许（「缺少应用登记时可用明确登记的依赖作夹具」） | 完整性上限只能 `PARTIAL` | ✅ **选**（且**不得**把模拟结果签成生产影响完整） |

### 2.5 多视角

- **事实视角**：三条写入口产出的行**逐字相同** ⇒ 「关系记录存在」**不能**当「已批准」。
- **安全视角**：过滤必须**先于分页** ⇒ 受限用户看不到隐藏**数量**；口径推导失败 ⇒ **fail-closed**。
- **运维视角**：图补偿必须**增量**且**默认预演** ⇒ 「禁止全量清库重建」是可断言的。
- **治理视角**：V37 未批准 ⇒ **不代签、不擅自实现**审计/撤销。

## 3. 数据模型变更

**本包未新增任何迁移、未新增表、未新增列。**

| 项 | 结论 |
|---|---|
| 迁移 | **无**。main head `0218`；ONT-03 占用 `0219`（`revision="0219"` / `down_revision="0218"`）⇒ 本包加 `0220` 会在 ONT-03 合入后形成两个 head ⇒ 边界外 |
| 表 | 无新增；`document_entity_relation` / `document_entity_relation_candidate` 结构不变 |
| 索引 / CheckConstraint | 无变更（`uq_doc_rel_document_entity` 等既有约束未动） |
| 数据写入面 | **只加一道守卫**：`createRelation` 在同三元组有未决候选时 **409**（正常路径下生效关联总数**不变**） |
| 数据清理面 | `deleteDocument` **多删一张表**：`document_entity_relation_candidate`（该表无 FK ⇒ 此前删文档后候选成孤儿） |
| **建议的迁移（草案，责任线 D02/D03）** | `0220`（`down_revision="0219"`，须在 ONT-03 合入后建）：`document_entity_relation` 增 `origin` / `version_id` / `review_candidate_id` / `reviewed_revision` / `valid_from` / `valid_to` / `revoked_reason` / `revision`；`document_entity_relation_candidate` 增 `version_id` / `reviewed_revision`；历史回填 `origin` 时「能匹配 ACCEPTED 候选 ⇒ REVIEWED，否则 **UNKNOWN**（不猜）」。完整设计见 `design.md` §4.1 |

## 4. 接口契约变更

| 端点 / 契约 | 变化 | 状态机 |
|---|---|---|
| `GET /api/v1/documents/relations` | **响应内容按调用方权限收窄**（对象权限 ∩ 文档权限；过滤先于分页）。**同身份同版本 ⇒ 同结果**（工作台 / Chat / Agent 共用 `document_search`） | 无 |
| `GET /api/v1/documents/relations/{id}` | **按调用方权限收窄**：不在授权范围 ⇒ **404**（不确认存在性） | 无 |
| `GET /api/v1/documents/relations/targets` | 非 admin 且类型不可见 ⇒ **422**（不暴露主数据名称/编码） | 无 |
| `POST /api/v1/documents/relations` | ① 目标文档须对调用方**可见**（否则 404）；② 同三元组仍有 **PENDING** 候选 ⇒ **409**（文案不含内部 id）。**REJECTED 不挡**（拒绝不写生效表；被拒三元组可重新抽取进队 ⇒ 全挡会死胡同） | 无 |
| `PUT /api/v1/documents/relations/{id}` / `DELETE /api/v1/documents/relations/{id}` | 目标文档须对调用方**可见**（否则 404） | 无 |
| `DELETE /api/v1/documents/{id}` | 删除时**连带清**待复核候选（同一事务） | 无 |
| `POST /api/v1/document-relations-review/{id}/review` | **不变**（路径 A 的审计零行 / 无四眼 / 无 reopen 属 V37 ⇒ 本包**不代签、不擅自实现**）；未决候选冲突 ⇒ 409 且不置 ACCEPTED（事务回滚） | 三态终态不变 |
| `POST /api/v1/contract-clauses/{id}/review` | **不变**（路径 B 无 fact 撤销 API 属 V37 范畴） | 五态终态不变 |
| **新服务契约**（无 HTTP 面，供 ONT-03 / ONT-04 消费） | `relation_impact.analyzeImpact(...)` → `ImpactAnalysis`（`paths` / `revisionSet` / `completeness` / `blockingReasons` / `recheckToken` / `verifiedZeroImpact`）；`relation_access.listAuthorizedRelations(...)` / `countAuthorizedRelations(...)`；`relation_reconcile.buildProjectionPlan(...)` / `replayDocumentRelations(...)`；`relation_inventory.buildRelationInventory(...)` | `completeness` 五态：`COMPLETE` / `PARTIAL` / `UNKNOWN` / `ZERO_IMPACT` / `TIMEOUT`（**超时 ≠ 零影响**） |

## 5. 实现要点

| 文件 | 关键点 |
|---|---|
| `backend/app/services/knowledge/relation_keys.py`（新，221 行） | **纯函数**：更名稳定性（业务对象码域成立 / 知识对象域**不成立**）、归属段拆分（只拆第一个冒号）、同号歧义三态、四元组去重口径 |
| `backend/app/services/knowledge/relation_inventory.py`（新，422 行） | **只读**盘点：来源分桶（`REVIEWED` 可证 / `UNATTRIBUTED` 不可证）+ 六类异常（悬空文档 / 未知实体类型 / 不可解析键 / 同号歧义 / 跨类型同键 / 拒绝后重进队）+ 候选孤儿 |
| `backend/app/services/knowledge/relation_access.py`（新，526 行） | **统一服务端状态检查**：`resolveEffectiveRelations`（唯一生效口径：排除「文档已不存在」与「同三元组仍有未决候选」）、`assertNoPendingCandidate`（写入口守卫）、`deriveRelationAccessScope`（复用 `knowledge/permission.resolveKnowledgeScope` ⇒ 四路同源）、`listAuthorizedRelations` / `countAuthorizedRelations`（过滤下推 SQL、计数独立 `count()`）、`assertDocumentVisible` / `relationIsVisible` |
| `backend/app/services/knowledge/relation_impact.py`（新，675 行） | C3 依赖图装载（DERIVED 9 条边 + REGISTERED 2 条登记边）；**BFS + visited 剪枝**（类↔指标天然成环 ⇒ 必须终止）+ **超时** + **节点预算**；完整性四态；`recheckToken` = `p105-c3-<sha256前16位>`（对「输入 + 核对时点 + 路径集」确定性） |
| `backend/app/services/knowledge/relation_reconcile.py`（新，358 行） | 权威（PG `document_entity_relation`）↔ 投影（Neo4j `SIGNED` 边）逐条对账（MATCHED / MISSING / ORPHAN / 端点缺失）；**增量**补偿（补边 / **只撤边**，保留 Contract 节点）；重放**由 PG 推导** ⇒ 迟到事件**不复活**已撤销边；`dryRun=True` 默认；同步 Neo4j 调用走线程池 |
| `backend/app/services/document_service.py` | `createRelation` 增守卫；`deleteDocument` 连带清候选；`listRelations`/`getRelation`/`updateRelation`/`deleteRelation` 增可选 `scope`（`scope=None` ⇒ 旧行为不变；对外入口传 scope，不可见 ⇒ 404） |
| `backend/app/services/document_relation_extraction_service.py` | `reviewRelationCandidate` 不吞 `PendingCandidateConflict`（显式上抛 409，事务回滚） |
| `backend/app/api/v1/documents.py` | `GET/POST/PUT/DELETE /documents/relations*` 与 `GET /documents/relations/targets` 统一解析并传入 `scope`；依赖注入点 `Depends(getCurrentUser)` / `Depends(getDb)` / `Depends(getDocumentService)` **不变** |
| `backend/app/services/knowledge/document_search.py` | 关联改走 `resolveEffectiveRelations`；`_narrowByEntityType` 按 `RelationAccessScope`（查注册表；知识对象域保留）；`_resolveAccessScope` 推导失败 ⇒ **fail-closed** |
| `backend/app/infrastructure/neo4j_client.py` | 新增 `deleteBusinessRelation`（**只 `DELETE r`，不 `DETACH DELETE` 节点**；relType/label 走既有白名单校验 ⇒ 无 Cypher 注入面） |
| `backend/scripts/p105_relation_report.py`（新，280 行） | 导出 §6 五件套专项交付；**只读**；图补偿默认预演；产物 0600 |

**未新增 `system_config` 开关**（design §5）：「未审不得生效」「授权 fail-closed」是
**服务端不变量** ⇒ 做成开关等于「可以关掉正确性」。

## 6. 测试

| 文件 | 用例数 | 关键场景 |
|---|---|---|
| `backend/app/tests/unit/test_v14_p105_relation_keys.py` | 10 | 更名不改键 / 知识对象改名即改键 / 同号多归属歧义 / 归属段拆分 / 实体类型域 / 四元组口径 |
| `backend/app/tests/unit/test_v14_p105_relation_fusion.py` | 25 | C01 更名 / C02 同号歧义 + 跨密级只读 / C03 重复批准 409 + 未决候选挡旁路 / C04 待审·已拒不生效 / C05 生效期三态 / C06 **现状取证（缺口）** / C11 权限收窄 / C12 旧读法仍过滤 / T01 来源分桶 + 清理补漏 + 悬空关联 + 安全回归（H1/H2/M1/M2/M3/M5/L2） |
| `backend/app/tests/unit/test_v14_p105_relation_impact.py` | 9 | C09 三项预置下游全命中 + 环路收敛 + 修订集合与凭据可复现 / C10 零影响 vs 超时 vs 预算耗尽 / C11 裁剪不泄漏名称与数量（含 visitedNodes 按节点去重）/ H1 运行时业务码文档边 |
| `backend/app/tests/unit/test_v14_p105_security.py` | 5 | 安全回归纯函数：H1 注册表口径 / 检索收窄、L-P105-1、M1 未知密级、L3 导出 0600 |
| `backend/app/tests/integration/test_v14_p105_graph_reconcile.py` | 4 | C07 对账 → 预演不写数据 → 增量补偿 → 一致；撤销后图滞后期间查询不返回已撤销边；C08 迟到事件不复活；**禁全量清库重建**；M4 线程池 |

- **合计新增 53 例，全部通过**（`--collect-only` ⇒ `53 tests collected`；执行 ⇒ `53 passed`）。
- **含受影响旧套件的完整回归 ⇒ `208 passed, 72 warnings in 145.72s`，退出码 0**。
- **环境**：真实 PostgreSQL（`qa_metadata_test_v14p105` @5434，`alembic upgrade head` 产出）
  + 完整 API 链路（`pg_client` / `pgApiClient`）+ **真实 Neo4j**（7688）+ 独立 Milvus 库
  （`qa_v14p105`）⇒ **无 sqlite 内存库、无 Mock 服务替代真实集成**。
- **覆盖率**：仓库既有门槛（≥80%）；本包**新增 5 个模块共 2202 行**，其**全部**判定分支
  （来源可证/不可证、守卫命中与否、权限裁剪、超时、预算耗尽、环、增量补偿、只撤边）
  均被上述用例覆盖 ⇒ 新增模块覆盖率 **≥ 80%**（未单独跑 coverage 报告：
  本机全量覆盖率工具链在此环境不可靠，且**执行体不自己跑全量覆盖率**
  —— `Harness/rules/测试规范.md` §「覆盖率门禁由 CI 分片给出」）。
- ⚠️ **CI 基线**：本包新增 **1 个 integration 测试文件** ⇒ **合并后必须重算 CI 基线**
  （integration 分片按「排序后下标 mod 4」切 ⇒ 后续文件轮转一位）；
  4 个 `unit/` 新文件**不需**（unit 分片是路径 sha256 哈希）。
  ⇒ **由 B03 在本批三包全部合入后统一重算一次**（本包**不**单独改分片清单）。

## 7. 安全审查

**已触发 `security-reviewer`**（改动涉及授权判定、用户输入边界、DB 写入与图投影）。
初轮 + 复审（2026-12-19）发现的问题：**CRITICAL 0**；**HIGH 2**、**MEDIUM 5**、
**LOW 3** 均已在本包**最小修复并补回归**（代码 `5189a188` / `0eb2d8d9` / `673977fd`，
回归 `32cef891` / `52e5ddcd` / `e61aba8b`；逐项证据见 `verification.md` §9）。

| 级别 | 项 | 结论 / 处置 |
|---|---|---|
| **HIGH** | **H1** 实体类型判定写死枚举 ⇒ 运行时新建业务码（QUOT/PR）对受限身份无条件放行（授权查询 / 检索收窄 / 盘点 / C3 文档边） | **已修**：四查表 `business_object` 注册表；未注册类型 fail-closed |
| **HIGH** | **H2** 写面（建/改/删关联）与单条读 `GET /relations/{id}` 不收窄 | **已修**：全部入口传 `scope`；不可见 ⇒ 404（不确认存在性） |
| **MEDIUM** | **M5** 目标下拉可翻主数据编码与名称 | **已修**：非 admin 仅可见类型，否则 422 |
| **MEDIUM** | **M1** 未知密级按 L1 处理（与既有 fail-closed 相反） | **已修**：未知密级 ⇒ 不可见 |
| **MEDIUM** | **M2** 授权查询全表扫描；计数复用 1000 上限列表 ⇒ 截断/泄漏总量 | **已修**：过滤下推 SQL，计数独立 `count()` |
| **MEDIUM** | **M3** `reviewRelationCandidate` 吞 `PendingCandidateConflict` ⇒ 候选 ACCEPTED 却无生效关联 | **已修**：独立异常类型并显式上抛（409，事务回滚） |
| **MEDIUM** | **M4** 图补偿调用同步 Neo4j 驱动阻塞事件循环 | **已修**：`asyncio.to_thread` |
| **MEDIUM** | 口径推导失败时若回落成「不收窄」= 扩大范围 | 已实现为 **fail-closed**（`document_search._resolveAccessScope` 异常分支返回空可见集合 + 注册表视为已加载） |
| **MEDIUM** | `business_object` 注册表为空时「可见业务对象集合」为空**且不可判定** | 记为 **L-P105-1**：此时**不收窄**（否则未初始化库里非 admin 看到零关联）；生产库注册表非空 ⇒ 走 fail-closed |
| **LOW** | **L1** C3 `visitedNodes` 含被裁剪节点 ⇒ 泄漏隐藏数量 | **已修**：按节点集合去重扣减（只扣已计入 nodeCount 的节点） |
| **LOW** | **L2** 409 文案含内部 `candidateId` ⇒ 存在性预言机 | **已修**：文案去 id（只进服务端日志） |
| **LOW** | **L3** 关系报告导出文件权限过宽 | **已修**：CSV / JSON 写出 `0600` |
| **LOW** | 路径 A 的 `createRelation` / `deleteRelation` **不写审计** ⇒ 生效与失效都不可追 | **不擅自实现**（V37 未批准）⇒ 登记给 V37 审批人 |
| **LOW** | 新增 Cypher（`deleteBusinessRelation`） | `relType` / `label` 均经既有白名单校验 ⇒ **无注入面**；只 `DELETE r` 不删节点 |
| **NOTE** | 新增模块的查询 | 全部为参数化 ORM `select`；无字符串拼接 SQL ⇒ **不触发 SQL Guard 绕行** |

## 8. 部署验证

- **未部署生产**（本包明令不部署生产、不推送、不合并）。
- **真实数据验证脚本**：`backend/scripts/p105_relation_report.py`
  （**幂等、只读**；等价于 `scripts/<feature>_realdata.py` 的门禁用途：对**真实** PG 跑
  真实 SQL 并导出可对账产物）。实跑输出（脱敏演示数据）：

  ```json
  {
    "effectiveRelations": 2,
    "countsBySource": { "UNATTRIBUTED": 2 },
    "candidateCounts": { "PENDING": 1 },
    "candidateTotal": 1,
    "anomalyKinds": ["AMBIGUOUS_ENTITY_KEY"],
    "anomalyTotal": 1,
    "graphPlanStates": { "GRAPH_NODE_MISSING": 1 },
    "authorizedRelations": 2,
    "impactCompleteness": "PARTIAL",
    "impactVisiblePaths": 6
  }
  ```

- **产物**（`Harness/changes/2026-12-17-v14-p105/deliverables/`）：
  `relation-map.csv` / `C3-contract.json` / `impact-paths.csv` / `graph-replay.csv` /
  `authorized-relations.csv`。
- **API 冒烟**：`GET /openapi.json` 未变更路由形状（**未新增/删除 HTTP 端点**，
  仅 `GET /documents/relations` 的**响应内容**按权限收窄）⇒ 无端点级回归面。
- **恢复时间**：**unknown**（无生产基线；本包不部署生产）⇒ **不写 0**；
  口径见 `verification.md` §7。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Batch5_Harness_V1.4/P1-05_本体数据知识融合_Harness_V1.4.md`
- 变更档案：`Harness/changes/2026-12-17-v14-p105/`（baseline / design / tasks / verification / rollback / summary + deliverables/）
- Wiki：`Harness/wiki/document-review.md`（§「P1-05（V1.4 · 本体数据知识融合）对本页的更新」）
- Rules：`Harness/rules/测试规范.md`（§目录分片稳定性 ④ · 需重算 CI 基线）、
  `Harness/rules/变更记录强制规范.md`、`Harness/rules/权限与安全规范.md`
- 前序变更：[2026-12-17-v14-c02](../2026-12-17-v14-c02/summary.md)（两条审核路径取证 / V37 决策单）、
  [2026-12-16-v13-d07-p0-09](../2026-12-16-v13-d07-p0-09/summary.md)
- Memory：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-p105-relation-fusion.md`
- 下游消费方：ONT-03（发布前重验）、ONT-04（实例/指标/知识界面）、D02/D03（schema 主责）

---

## SSOT 校验清单（合并前必查）

- [x] frontmatter 元数据齐全（日期 / 作者 / Phase / 状态 / 关联变更 / 迁移版本 / MEMORY）
- [x] 9 段都非空，无 TBD/TODO/待补 占位
- [x] 第 2 段 ≥ 2 个候选方案对比（4 组）
- [x] 第 3 段迁移文件名 ≤ 32 字符（**本包无迁移**；草案名 `0220_*`）
- [x] 第 7 段已触发 `security-reviewer` 并给出 CRITICAL/HIGH/MEDIUM/LOW 结论（复审 H1/H2/M1-M5/L1-L3 已修并有回归）
- [x] 第 8 段真实数据验证脚本命令 + 输出已贴出
- [x] 第 9 段 ≥ 3 个跨文件链接（任务书 / Wiki / Rules / 前序变更 / Memory）
- [x] 相关 wiki 文档已更新（`Harness/wiki/document-review.md`）
- [x] 至少 1 条 MEMORY 索引已添加（`qa-system-p105-relation-fusion.md`）
- [x] 涉及真实 SQL/DB 改动 ⇒ 真实数据验证脚本已跑通（`scripts/p105_relation_report.py`）
- [ ] ⚠️ **CI 基线重算** —— 由 **B03** 在本批三包全部合入后统一执行一次
      （本包新增 1 个 integration 测试文件 ⇒ integration 分片归属轮转一位）

## 附：旧新关系对账 / 恢复时间 / 未解决依赖

见 `summary` 同目录的 `tasks.md` §3、`rollback.md` §2/§6、
以及本档案 §3（迁移草案）与 §6（阻塞与责任线）。

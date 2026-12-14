# QA-System 第一阶段联合验收整改与第二阶段研发评估报告

- **评估基线**：`009a6c1d`（= 当前 `main` HEAD，工作区除 `docs/1211/` 未跟踪设计文档外干净）
- **评估方式**：**只读代码核查 + 隔离库实测**。未修改任何业务代码、未执行生产迁移/回填、未推送、未调整分支规则。
- **评估日期**：2026-12-13
- **证据约定**：本文所有「实测」均标注命令与结果；无实测支撑的项标为「静态分析」。

---

## 0. 三个问题的直接回答

**Q1：P0-09 八项，哪些已完成 / 仅补测试 / 需改代码？**

| 分类 | 任务 |
|---|---|
| **已完成（无需改动）** | 无（T06 已可升级降级，但仍缺旧库演练证据） |
| **仅缺证据（不改代码）** | **T06**（迁移链线性、空库往返实测通过）、**T08**（两个脚本已具备 dry-run/apply + 护栏） |
| **仅缺小代码修复 + 证据** | ~~T05~~ **已修复**（B1：conftest 无条件覆盖 SECRET_KEY + 白名单清零） |
| **需要改代码** | 无（T02 已于 2026-12-13 完成，见下） |
| **本轮已修复** | **T03**（B3：公共副本写隔离 + 无主/混合归属管理员审计 + fork；19 条验收）· **T01**（B4：历史/敏感路径按完整资产键判定 + 多步逐步复核；13 条验收）· **T02**（B5：四入口共用可见消息集合 + 证据详情/历史预览 + 续问状态过滤；15 条验收）。见 `Harness/changes/2026-12-13-p009-{t03-public-copy,t01-asset-keys,t02-visible-history}/` |
| **待执行（已有工具链）** | **T07**（同版三轮完整回归） |

**Q2：哪些缺口阻止 G1 / 只影响生产？第二阶段可到哪一步？**
- 阻止 G1：**T07（同版三轮回归）**。
  ~~T01（J01）~~ 已修（B4）；~~T02（J02/J03）~~ 已修（B5）；~~T03（J06）~~ 已修（B3）。
- 只影响生产：T06 旧库副本演练、T08 存量身份/资产映射、灰度与多副本监听观测。
- 第二阶段：**可立即开工** P0-02/P0-03/P0-04 的样本与原型、P1-02/P1-03 的接入设计；**权限敏感验收**等 B4/B6 完成。

**Q3：如何用一份权限依赖记录同时支撑历史重授权与第二阶段追溯？**
- 复用现有 `SessionMessage` / `Evidence` / `SessionQueryState` 行，**不新增并行表**；
- P0-09 只加 **4 个可空字段**（`execution_id`、`assets`、`column_dependencies`、`policy_fingerprint`）并落隔离/重授权逻辑；
- P1-03 在同一行扩展出处、结论与原文定位；两阶段交付边界：P0-09 = 判定与隔离（B4/B5），P1-03 = 追溯与展示（B6）；
- 人日：P0-09 侧 2–3（含在 T02 内），P1-03 侧 3–5（原估不变）。

---

## 1. 三项判定

| 判定项 | 结论 | 解除条件 |
|---|---|---|
| **第二阶段研发启动** | **通过（有条件）** | 与 P0-09 并行即可开工；P1-02/P1-03 的权限敏感路径等 P0-09 冻结依赖字段后再做最终验收 |
| **G1 正式验收** | **阻塞** | 需关闭：~~T07~~（**已完成**：同一 SHA `be7a2247` 三轮 attempt 1/2/3 全 9/9 绿，run `49217254558`；闸门每轮 exit 5 净丢失 6 条 = B1 修复显形，已人工确认）。G1 剩余：J03（阻塞于 P1-03.T01 策略指纹）+ 迁移全链演练（空库 0205→0208 + 脱敏旧库副本）。~~T01（J01）~~、~~T02（J02/J03）~~、~~T03（J06）~~、~~T04~~、~~T05~~ 已于 2026-12-13 修复 |
| **生产发布** | **阻塞** | G1 全部条件 + 存量调度身份 `pending=0` + 资产映射差异核对 + 灰度 + 多副本监听观测 |

**一句话**：**并行启动 P0-09 与第二阶段独立研发，暂不签署 G1、暂不放行生产。** 与任务书建议一致，且有本文新增证据支持（见 §3 具体失败场景）。

---

## 2. 逐项差距表

### 2.1 P0-09（联合验收与遗留整改）

| 任务 | 现状 | 当前 SHA 下的文件与函数 | 测试证据 | 剩余改动 | 依赖 | 估算 | 责任角色 |
|---|---|---|---|---|---|---|---|
| **T01 资产标识统一** | **已完成（2026-12-13，B4）** | 原缺口：`sensitive_access_gate._assertAssetModeStillAllowed` 把授权键降成裸名再 `.upper()`；`session_access_revalidation` 用裸名抽取 ⇒ **J01 实测泄漏**（只授权 PURCHASE 的用户能看 FINANCE 同名表的历史）。现：`requiredAssets` 完整键契约 + 共享 `_resolveRefs` + 多步快照逐步复核 + 请求级目录缓存 | `test_p0_09_t01_asset_key_gate.py` **13 passed**；回归 10 套件全绿 | 无（残余：视图基表展开无写入方=执行同款；行列收窄需策略指纹 → B6；无表引用 SQL=存量盲区） | 无 | 完成 | 安全后端 |
| **T02 历史内容一致性** | **已完成（2026-12-13，B5）** | 原缺口：逐条隔离只接在 `/messages`（P0-08 C05）；导出直出 SQL/图/多步、续问上下文直读正文+SQL+query_state、证据只有会话级复核、历史面板预览直出正文。现：`history_visibility` 统一求值器接四个入口 + 证据详情 + 历史预览 + 续问状态；legacy/asset 双口径逐行复核；请求级授权快照 | `test_p0_09_t02_visible_history.py` **10 passed** + `test_history_visibility_state.py` **5 passed**；回归 15 套件全绿 | 无（残余：行列收窄需策略指纹 → B6；用量/费用读面仍会话级，另批） | 无 | 完成 | 安全后端 |
| **T03 公共示例与管理员** | **已完成（2026-12-13，B3）** | 原缺口：`session_guard.py:109` `if facts.is_public: return` —— **读写删续问一律放行**；管理员审计**仅在 `facts.owners` 非空时**写，无主会话**不留痕**（RED 实测：删除公共副本返回 **204**、无主会话审计行 **0**）。现：`write`/`copy` 双口径 + 公共副本写/删 403 + 新增 `POST /sessions/{id}/fork` + 无主/混合归属审计 + 无主审计失败 503 | `test_p0_09_t03_public_example.py` **19 条**（真实 PG + 完整 API 链路） | 无（残余：fork 的消息级隔离归 T02；`public-example` 用户名预留另跟进） | 无 | 完成 | 安全后端 |
| **T04 核心集合** | **已完成（2026-12-13，B2）** | 原缺口：34 个核心套件**均不含** 6 个 P0 套件；`enforcedBy` 谎称「净新增失败不再是判据」。现：**41 个**核心套件（+6 个 P0 + 公共副本用例），`enforcedBy` 恢复「failure-set-diff 净新增/净丢失始终生效」；`ci_surface` 补入 `ci-core-test-set.json`（改定义不再绕过人工仲裁） | 逐套件收集数：15/9/12/11/17/7/19（共 **90**）；分片 0/1/2/3/0/1/2；`test_real_absolute_verdict_is_red_when_core_fails` 证明核心失败即红 | 无（残余：三轮同版回归归 T07） | 无 | 完成 | 测试负责人 |
| **T05 密钥豁免** | **已完成（2026-12-13，B1）** | 原缺口：`conftest.py` 用 `os.environ.setdefault("SECRET_KEY", ...)`（env 预设 ⇒ 兜底不生效）；`cache_clear`/`resetFernet` 只在 `settings` fixture。现：无条件覆盖 + 导入后清缓存；`.github/ci-known-flaky-tests.json` **清零（0 条）** | **实测**：`SECRET_KEY=ci-invalid-placeholder…` 下 `test_datasource_service_probe.py` **12 passed**（同文件本地形态亦 12 passed）；13 个 CI/crypto 相邻套件全绿 | 无（残余：无效配置负例由 `test_jwt_secret_startup_guard.py` 等既有覆盖） | 无 | 完成 | 测试负责人 |
| **T06 连续迁移** | **仅缺证据** | 迁移链线性 `0204→0205→0206→0207`，三个均有 `downgrade`；`alembic heads` = `0207` 单头 | **实测**：空库 `upgrade head` **2s**、`downgrade 0204` **1s**、再 `upgrade head` OK、四张新表齐全（§3 R3） | ① 脱敏旧库副本升级演练；② 行数/约束/授权差异记录；③ 镜像摘要与恢复耗时 | 无 | 1–2 人日 | 平台后端/DB |
| **T07 联合回归** | **第 1 轮已具备（待补 2 轮）** | `ci.yml`：unit/integration 各 4 分片、超时 90 分钟、`cancel-in-progress: true`；merge-gate 45 分钟 | **实测基线轮 `49043979687`（`009a6c1d`）：8/9 job success**，唯一失败 unit shard 3 = 6 条白名单密钥用例；四个 integration 分片全绿；闸门 `core_check=0`、`tool_exit_code=5`（净丢失=历史修复）。用例量：unit **598 文件 / 10332 用例**、integration **442 文件 / 4369 用例** | 再跑 2 轮同版完整 CI（典型 2.5–4.5h/三轮）；保存分片与判定；区分取消/未收集/跳过/失败。**T07 三轮（2026-12-14 完成）**：run `49217254558` attempt 1/2/3 @ `be7a2247`（main 合并后，同一 SHA）均 **9/9 job success**，unit shard 3 由 6 条白名单红转为绿；闸门 `exit 6 = CI_SURFACE_CHANGED` 属预期（改判据面需 CODEOWNER 仲裁）。注意闸门读 main 的定义（34 套件），41 套件合并后才强制 | ~~T04~~（已完成，B2） | 1–2 人日 | 测试负责人 |
| **T08 存量核查准备** | **仅缺证据** | `backend/scripts/p0_01_schedule_identity_audit.py`（dry-run/apply + `--i-understand` + `--allow-non-test`，`:227-240,85`）、`p0_01_asset_key_backfill.py`（同款护栏 `:368-369`） | 仅测试库演练 | ① 目标环境只读参数核对；② 预演、差异处理、恢复步骤；③ `pending=0` 上线条件 | 生产环境访问（运维） | 1 人日 | 运维 + 安全 |

**合计**：10–16 人日（与任务书初估一致；按 T05 可立即做、T06/T08 仅缺证据可并行压缩）。

### 2.2 第二阶段六包（逐包核查）

> ⚠️ 仓库内已有官方现状修订 `docs/1211/05_P0现状核查修订_V1.0.md`，其结论与本次代码核查**一致**（P0-02 剩切换门控、P0-03 剩区域级路由、P0-04 ≈ 2b-iii-b 挂账四条、P0-05 剩评测与规则门）。本节为其提供行号级证据，**不构成新立项**。

#### P0-02 知识版本与索引一致性 —— **部分实现**

已实现（行号级）：
- `document_index_models.py:88` `document_index_run`（`run_no/model_id/chunk_profile/expected_count/written_count/state` 六态）
- `document_index_publish_service.py:215` 发布前计数+抽样对账；`:82` **条件 CAS** 切 `published_index_run_id`；`:98` 同事务晋升 VERIFIED + 切指针
- `:338` 退役保留 2 批 + `deleteDocumentChunksV2ByRun`；`:424` `rollbackToVerifiedRun` CAS 回退；`:576` 同版本悬挂清扫
- `rag_service.py:100-121` `_filterHitsByPointer` fail-closed（命中 run ≠ 指针即丢弃）

缺口：
- **R1**：无独立离线一致性审计脚本（只有发布时内联对账 `:215`；`backfill_document_embeddings_v2.py` 是回填非审计）
- **R2**：**同事务 Outbox 事件缺失**（`audit_outbox` 未接发布链）
- **R3**：无**进程崩溃 / 提交前后 kill** 注入；无**跨版本重启孤儿**恢复（`sweepStaleIndexRuns` 仅同版本 `:576`）
- **R4**：跨库对账有；回退演练仅测试级（`test_reindex_and_rollback.py:434`），无生产 runbook 演练记录

#### P0-03 PDF 混合解析 —— **部分实现**

已实现：`document_parser_routing.py:50,99,201,310,414`（逐页文字层探测 / 无文字页 sidecar OCR / tesseract 降级 / `sourceMethod` 四态）；`parse_engine_client.py:83-140`（子集页重映射 + `bbox`）；`document_table_blocks.py:83` 表格行级化；`document_artifact_service.py:278` per-page `coverage`；引擎对决报告 `scripts/eval/results/duel-*.json`。

缺口：**R1** 30 份人工标注集无（`corpus_raster/` 16 文件、`golden-raster.json` 12 文档/24 用例，非 30 份标注集）· **R2** 无**区域级** OCR 路由（仅零字符页才 OCR，`routing.py:48-50`）、无坐标去重、无跨页表头合并 · **R3** 解析级低置信复核闸无（`confidence_service.py` 是答案 claim 置信度）· **R4** 分类型误差报告无。

#### P0-04 Excel 解析与换版 —— **部分实现**

已实现：`office_adapters.py:431,487,451,406,543,423,561`（xlsx/xls、`data_only` 公式缓存、`mergedRegions`、`visible`、行级化 + locator）；`drawing_extractor.py:17,261,518` + `graphic_persistence.py:117,146,153`（隐藏表跳过、锚点、媒体 SHA-256 去重）；迁移 0182/0183/0185/0186；`workbook_persistence.py:125` `readParseProfileForJob`。

缺口：**换版接口不收 `parseProfile`**（`document_versions.py:306-312`）且模板选择未持久化（重识别回 UNKNOWN）；**无文档版本 diff**（`semantic_diff_service.py` 是语义发布 diff）；**无模板继承**；XLS 转换端点存在但非"按需"。

#### P1-02 统一知识服务 —— **部分实现**

已实现：`knowledge/facade.py:93,106,131,149`（四路编排 + 去重 + scope 推导）；`rag_route.py:143,198,204`（语义路 + `RegistryFilter` 权限下推）；`permission.py:172,247`；`document_search.py:62,149,202`（普通文档 chunk 检索 + `ai_context_enabled` 过滤）。

缺口：**两条路径未统一**（facade RAG 走 `searchRegistryEmbeddings`，文档走 `RagService.searchDocuments`，无统一 `KnowledgeSearchRequest`）· **授权未先于召回**（文档路径先召回后 catalog 核验，`document_search.py:166-183`）· **无跨通道融合重排/统一预算**（仅 `top_k` + 键去重）· 无 Recall@10 基线。

#### P1-03 统一证据链 —— **部分实现**

已实现：`wiki_models.py:350-388`（`claim_id` 一对多、`source_type`、`page/section/paragraph` 定位、`payload` JSONB、`session_id`）；`evidence_record_service.py:94,113`（SQL_QUERY 六字段 payload）；`evidences.py:60-66` 二次授权；`citation_anchor.py:80`（`versionId/parseRunId/pageNumber/paragraphNo/blockIds`）。

缺口：**字段未冻结**（无 `version`/`parse_run_id`/查询执行 ID/策略版本；`payload` 仅 result_hash/datasource_id）· **七类枚举未统一**（`source_type` 自由串）· **SQL/METRIC 证据 `claim_id` 恒 NULL**（`evidence_record_service.py:118` 上层未实现）· 无统一证据预览回放端点。

#### P0-05 文档与问数融合验证 —— **部分实现**

已实现：`chat_document_context.py:27,30,40` 两个**独立开关且默认关**；`:118` `wrapUntrusted` 注入防护；`chat_stream_query.py:466` / `chat_service.py:1330,1688` 两阶段分离注入；`document_search.py:202-210` `ai_context_enabled` 人工开关过滤；两个单测覆盖提示词与透传。

缺口：**无「仅审核规则可约束 SQL」的审批门**（唯一门是人工开关）· 无规则版本与生效期概念（仅文档 `effective_date`）· **40 道融合题基线无**（A5 answer-parity / retrieval_eval 不覆盖）。

| 包 | 原估 | 现状 | 主要缺口 | 剩余估算 |
|---|---:|---|---|---:|
| P0-02 | 6–10 | 部分实现 | 离线审计脚本 / 事务 Outbox / 崩溃与跨版本恢复 / 生产演练 | 5–8 |
| P0-03 | 4–6 | 部分实现 | 30 样本集 / 区域级 OCR+去重+跨页表头 / 低置信复核闸 / 误差报告 | 4–6 |
| P0-04 | 4–6 | 部分实现 | 换版配置继承 / 模板持久化 / 版本 diff | 3–5 |
| P1-02 | 4–7 | 部分实现 | 两路径统一 / 融合重排与预算 / Recall 基线 | 3–5 |
| P1-03 | 3–5 | 部分实现 | 4 类字段冻结 / 七类枚举 / claim 关联闭环 | 3–5 |
| P0-05 | 4–6 | 部分实现 | 40 题基线 / 仅审核规则约束 SQL | 4–6 |

### 2.3 J01–J08 联合验收场景：静态预判

> 依据代码路径判断**当前 HEAD 是否会通过**；未运行（场景需合成数据与四入口联动，属 T07/联合回归的范畴）。

| 编号 | 预判 | 依据 |
|---|---|---|
| **J01** 同名异 owner 表，撤其一 | **会失败** | `sensitive_access_gate.py:167-173` 把资产键归成裸名集合 ⇒ 另一个 owner 的授权仍在 ⇒ 已撤的仍通过 |
| **J02** 同会话两回答依赖不同表，撤其一 | **部分失败** | 逐条隔离仅 `/messages`（`session.py:227`）；续问经 `chat_context.py:485-497` 直接注入、导出 `buildExportPayload` 不隔离 |
| **J03** 行范围缩小/列不可见，旧汇总仍展示 | **会失败** | 无消息级 `column_dependencies`/行谓词指纹 ⇒ `_shouldIsolate` 只能判「表是否仍授权」（`session_access_revalidation.py:130-147`） |
| **J04** 撤文档、留数据权限 | **部分通过** | `citations` 判定存在但只在 `/messages`（`:126-128`），且与图表/多步互斥（只走引用判定） |
| **J05** 导出生成与交付间撤权 / 权威库不可用 | **部分通过** | 单请求内 `session.py:303-307` 已复核、权威不可用 503；**两段式交付闸 `SensitiveArtifactRegistry` 无生产调用方**（`getSensitiveArtifactRegistry` 仅测试引用） |
| **J06** 公共示例读/复制/续问/改/删 | **会失败** | `session_guard.py:109` `is_public ⇒ return`，读写删一律放行 |
| **J07** 无主/混合归属/管理员/治理人员 | **部分通过** | 无主/混合 ⇒ 拒绝 ✓；管理员对**无主**会话**不写审计**（`:98-105` 仅 `facts.owners` 非空时审计） |
| **J08** 旧消息缺依赖 / 策略变化后恢复 | **部分通过** | 隔离 + 恢复重判存在（仅 `/messages`）；asset 模式下逐条 SQL 判定仍退化为裸名 |

⇒ **J01/J06 会确定性失败，J02/J03 主路径失败**，其余为「仅 `/messages` 生效」的部分通过。这与 §1 的 G1 阻塞判定一致。

---

## 3. 关键风险

按影响排序。「实测」= 本次在隔离环境验证；「静态」= 仅代码审查。

| # | 风险 | 依据 | 最小测试 | 实际结果 |
|---|---|---|---|---|
| **R1** | **门禁语义与文档不一致**：`ci-core-test-set.json` 的 `enforcedBy` 写「净新增失败不再是判据」，但 `ci_judge.py:441-446` 仍以 `diff.added` 阻断合并 | 静态（`ci_judge.py:441`；`ci-core-test-set.json:12`） | 构造一次「基线绿→本轮红」的对差 | **未执行**（需构造 run）。结论：描述漂移，**判据实际仍是净新增** |
| **R2** | **6 条密钥豁免可消除**，且仓库内查不到「CI 预设无效 SECRET_KEY」的来源 | 实测：临时密钥下 12 passed；`ci.yml`/`.yml`/`.sh` 无 `SECRET_KEY=` 赋值 | `SECRET_KEY=<临时> pytest test_datasource_service_probe.py` | **12 passed / 9.04s**（§证据 A） |
| **R3** | **迁移仅验证了空库往返**，未验旧库副本 | 实测：空库 2s 升级 / 1s 降级 / 再升级 OK，四表齐全 | 脱敏生产副本升级 + 回滚 | **部分执行**（空库已验，旧库副本未做） |
| **R4** | **证据链缺权限依赖字段**：`Evidence` 仅有 `claim_id/source_type/source_id/page/section/paragraph/content_hash/session_id`，无 `execution_id`/`asset_keys`/`column_dependencies`/`policy_version` | 实测：`wiki_models.py:350-393` 字段清单 | 读一条历史证据，追溯其表/列/策略版本 | **字段缺失已确认**（静态 + 模型字段实测） |
| **R5** | **公共示例可被任意登录用户写入/删除** | 静态：`session_guard.py:109` 直接 return | 普通用户对公共副本 POST 续问 / DELETE | **未执行**（代码路径已确认无拦截分支） |
| **R6** | **同名异 owner 表在敏感复核中被合并**（J01 会失败） | 静态：`sensitive_access_gate.py:167-173` 归成裸名集合 | 两 owner 同名表各授权，撤其一后复核 | **未执行**（代码路径已确认） |
| **R7** | **续问把失权历史正文喂给 LLM** | 静态：`chat_context.py:485-497` 直接读 `SessionMessage.content`；路由层只做会话级复核 | 撤权后在同一会话续问，检查 prompt | **未执行**（代码路径已确认） |
| **R8** | **Milvus `flush()` 曾无超时**（已修） | 实测：`1b61978f` 前无限阻塞；修复后 120s 抛错 | 复现挂起 | **已修并验证**（`milvus_timeouts.py`） |
| **R9** | **integration 分片稳定性不足**：曾出现分片撞 90 分钟上限被 cancel（`cancelled` ⇒ 失败集合为空 ⇒ 闸门判 UNUSABLE_JOBS） | 实测：`49017833682` 的 shard 2 cancelled；修复 flush 超时（`1b61978f`）后 **`49032998046` 与 `49043979687` 的 4 个 integration 分片均全绿** | 连续三轮 | **连续 2 轮全绿（`1b61978f` + `009a6c1d`），第 3 轮未做** |
| **R10** | **测试用库/集合共享风险**：本地曾因多个 pytest 并发共用同一测试库导致夹具挂起 | 实测（本会话多次） | — | 已确认属执行纪律问题，非产品缺陷 |

---

## 4. 分批实施建议

按「独立可回退的提交」拆分；每批单独立项、单独验证。

### 第一批（可立即开工，互不依赖）

| 批次 | 内容 | 影响文件 | 迁移 | 测试命令 | 回退 | 验收人 |
|---|---|---|---|---|---|---|
| **B1** ✅ | T05 密钥豁免消除（**2026-12-13 完成**） | `backend/app/tests/conftest.py`（无条件覆盖 SECRET_KEY + 导入后 `cache_clear`/`resetFernet`）、`.github/ci-known-flaky-tests.json`（6 → **0**） | 无 | `SECRET_KEY=<invalid> pytest app/tests/unit/test_datasource_service_probe.py` **12 passed** | 恢复 conftest 与白名单条目 | 测试负责人 |
| **B2** ✅ | T04 六个套件进核心集合 + 修正 `enforcedBy` 描述（**2026-12-13 完成**） | `.github/ci-core-test-set.json`（34 → 41）、`backend/app/utils/ci_surface.py`（+核心集合定义）、`backend/app/tests/unit/test_ci_surface.py`（+用例） | 无 | `check_core_test_set.py --run <id>`（absolute 判据未改，只扩集合） | 还原 JSON + 还原 surface pattern | 测试负责人（CODEOWNER） |
| **B3** ✅ | T03 公共副本写隔离 + 无主管理员审计（**2026-12-13 完成**，分支 `feat/p009-b3-t03`） | `session_guard.py`（`write`/`copy`）、`session.py`（`DELETE` + `POST /{id}/fork`）、`session_fork_service.py`、`session_ownership_service.py`、迁移 **0208** | 0208（放宽 `source` CHECK 到 `fork`，可逆） | `test_p0_09_t03_public_example.py` **19 passed**；回顾 13 套件全绿 | 还原 guard 早退分支 + 迁移 downgrade（fork 行降标为 claim） | 安全复核 |
| **B4** ✅ | T01 敏感复核改用完整资产键（**2026-12-13 完成**） | `sensitive_access_gate.py`（`requiredAssets`）、`session_access_revalidation.py`（分流+多步）、`data_permission_resolver.py`（`resolveReferencedAssets`/`_resolveRefs`） | 无（进程内契约） | `test_p0_09_t01_asset_key_gate.py` **13 passed**；P0-01/07/08/ACL 回归全绿 | 还原 requiredTables 裸名口径 | 安全复核 |

### 第二批（依赖 B4）

| 批次 | 内容 | 影响文件 | 测试 | 回退 |
|---|---|---|---|---|
| **B5** ✅ | T02 统一可见消息集合 + 四入口接线（**2026-12-13 完成**） | `history_visibility.py`（新）、`session_history_service.py`、`chat_context.py`、`chat_service.py`、`rag/wiki_qa_service.py`、`evidences.py`、`recall_datasource_filter.py` | 无 | `test_p0_09_t02_visible_history.py` 10 + 状态 5 + 召回 3 + 位图 1；回归 15 套件 | 逐入口还原为会话级复核 | 安全复核 |
| **B6** | P1-03 依赖字段冻结（`execution_id`/`asset_keys`/`column_dependencies`/`policy_fingerprint`） | `wiki_models.py`、证据写路径、迁移 0208+ | 证据回查 + 撤权回放 | 迁移 downgrade |

### 第三批

| 批次 | 内容 | 说明 |
|---|---|---|
| **B7** | T06 旧库副本升级演练 + T08 生产存量预演 | 需运维提供副本与只读访问 |
| **B8** | T07 同版三轮完整回归 | 依赖 B2；**严格串行**（`cancel-in-progress: true`） |

**建议顺序**：B1/B2/B3 并行 → B4 → B5/B6 并行 → B7 → B8。

---

## 5. 待决事项（需业务/运维明确）

| # | 事项 | 默认建议 | 不同选择的影响 |
|---|---|---|---|
| D1 | **公共示例的写权限**：是否允许普通用户「续问生成个人副本」？ | 允许（生成个人副本），禁止改删原副本 | 若禁止续问：用户无法基于示例提问，体验下降 |
| D2 | **无主历史会话的处理**：管理员是否需要「显式授权 + 审计」才能读正文？ | 需要：默认隔离，授权后审计放行 | 若默认放行：等于保留 fail-open |
| D3 | **T01 完整资产键改造的兼容窗口**：`requiredTables` 从裸名升为完整键，是否保留双读窗口？ | 保留一个发布周期的双读（裸名命中 + 完整键命中），之后只认完整键 | 直接切换：第三方调用方（若有）会断 |
| D4 | **同名异 owner 的历史数据**：存量授权行是裸名，是否需要一次性回填为完整键？ | 用 `p0_01_asset_key_backfill.py` 预演后回填（只处理唯一匹配，歧义进待认领） | 不回填：存量数据在 asset 模式下会被判「未映射」而拒绝 |
| D5 | **Milvus flush 超时阈值**：120s 是否合适？ | 保持 120s（可 `MILVUS_FLUSH_TIMEOUT_SECONDS` 覆盖） | 调低：大集合 flush 可能误报；调高：故障时等待更久 |
| D6 | **G1 的「同版三轮」是否接受 6.75h 最坏墙钟**？ | 接受，安排在低峰期串行执行 | 不接受：需先做 integration 分片提速（独立工作） |

---

## 6. 证据附录

### 证据 A：T05 密钥豁免实测

```
$ KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
$ SECRET_KEY="$KEY" TEST_DATABASE_URL=...pytest app/tests/unit/test_datasource_service_probe.py -q -p no:randomly
12 passed in 9.04s
```

### 证据 B：T06 迁移往返实测

```
空库 upgrade head   → exit 0，耗时 2s
downgrade 0204      → exit 0，耗时 1s
re-upgrade head     → exit 0
四张新表存在：data_permission_asset_claim / data_permission_asset_grant /
              permission_policy_version / session_ownership
alembic heads → 0207（单头）
```

### 证据 C：T04 核心集合实测

```
len(coreIntegrationTests) = 34
[c for c in core if 'test_p0' in c] = []
```

### 证据 D：T07 用例量与耗时

```
unit:        598 files / 10332 tests（collect-only）
integration: 442 files / 4369 tests（collect-only）
单轮墙钟：典型 45–79 分钟；merge-gate 另 5–35 分钟
三轮：典型 2.5–4.5h；最坏 6.75h
```

### 证据 E：模型字段盘点（3.1 逻辑要素对照）

| 逻辑要素 | 现状 | 位置 |
|---|---|---|
| `session_id / message_id` | 有 | `SessionMessage.session_id` |
| `execution_id` | **缺** | 无 |
| `datasource_id` | 有（会话级） | `SessionQueryState.datasource_id` |
| `asset_keys` | **缺**（消息级）；授权表有 | `DataPermissionAssetGrant.asset_key` |
| `column_dependencies` | **缺** | `DataPermissionAssetGrant.allowed_columns`（授权侧有，依赖侧无） |
| `row_policy_fingerprint` | **缺**（有 `policyVersion` 纯函数值） | `data_permission_contract.PermissionDecision.policyVersion` |
| `policy_version`（持久化） | 有 | `PermissionPolicyVersion(scope_key, version)`（0207） |
| `document_versions / semantic_release_id` | 部分（会话级 release；文档版本在 catalog） | `SessionQueryState.semantic_release_id`、`document_catalog` |
| `evidence_ids` | 有（`Evidence.claim_id` + `session_id`） | `wiki_models.Evidence` |

⇒ **结论**：最小授权依赖记录**可以复用现有表**，但必须新增 4 类字段（`execution_id`、消息级 `asset_keys`、`column_dependencies`、`policy_fingerprint`）。建议 P0-09 只在**消息/证据行**加这 4 个可空字段，P1-03 再扩展出处与原文定位——两阶段共用同一行，不新增并行表。

---

## 7. 与任务书建议的差异说明

| 任务书建议 | 本报告结论 | 依据 |
|---|---|---|
| 「建议并行启动 P0-09 和第二阶段独立研发，暂不签署 G1 或生产放行」 | **一致**，另补充：第二阶段中 P1-02/P1-03 的权限敏感路径应等 B4/B6 完成后再验收 | §2.2、§4 |
| 「P0-09 的八项哪些已完成…」 | T06/T08 仅缺证据；~~T01/T02/T03/T04/T05~~ 已于 2026-12-13 修复；T07 待执行 | §2.1 |
| 未提及 | **新增发现**：门禁文档与代码语义漂移（R1）、`Evidence` 缺 4 类依赖字段（R4）、公共副本可写（R5） | §3 |

### 证据 F：基线轮 CI 实测（`009a6c1d`）

```
CI run 49043979687（head 009a6c1d）
  Frontend / typecheck + coverage           success
  Backend / unit shard 0 / 1 / 2            success
  Backend / unit shard 3                    failure ← 仅 6 条白名单 SECRET_KEY
  Backend / integration shard 0 / 1 / 2 / 3 success   ← 四片全绿
merge-gate 49048038821
  tool_exit_code      = 5   （净丢失 = 历史修复，需人工确认）
  core_check_exit_code = 0  （核心集合 absolute 通过）
```

⇒ **T07 第 1 轮成立**：除已登记白名单外零失败；配合前一轮 `1b61978f`（同样四片 integration 全绿），
「分片稳定性」已连续 2 轮成立，第 3 轮待跑即可满足 G1 的「同版三轮」要求（需同一 SHA）。

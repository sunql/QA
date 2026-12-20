# D10 · 验证（verification）

- **日期**：2026-12-20
- **分支 / 提交**：`feat/v14-d10`；`e536d733`（测试）→ `5c2540d9`（纯说明）→ `ee82d5c4`（ruff）→ 本归档
- **环境别名**：测试库 `qa_metadata_test_v14d10` @ `localhost:5434`（`qa-pg-a1` 隔离实例）；
  Neo4j `bolt://localhost:7688`（`qa-neo4j-test`）；Milvus 隔离库名 `qa_v14d10`
- **串行纪律**：全部经 `python3 /tmp/qa_pytest_lock.py` 串行执行
- **凭据**：只读本地隔离库；**未连生产**、未读生产库 / 生产 Milvus / 生产 MinIO

---

## 1. 起始套件（任务书 §5 的文件匹配规则）

```bash
cd backend
git ls-files app/tests | grep -E "/test_.*(routing_metrics|document_preview|schema_introspection|seed_menu).*\.py$" | sort -u
```

⇒ 命中 8 个文件：

| 文件 | 层次 |
|---|---|
| `app/tests/integration/test_schema_introspection_cache.py` | integration |
| `app/tests/integration/test_seed_menu_config.py` | integration |
| `app/tests/unit/test_document_preview_kinds.py` | unit |
| `app/tests/unit/test_document_preview_renderer.py` | unit |
| `app/tests/unit/test_routing_metrics_service.py` | unit |
| `app/tests/unit/test_schema_introspection_batched.py` | unit |
| `app/tests/unit/test_schema_introspection_service.py` | unit |
| `app/tests/unit/test_seed_menu_research.py` | unit |

```bash
source /tmp/d10env.sh   # DATABASE_URL / TEST_DATABASE_URL = qa_metadata_test_v14d10@5434
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=180 <上述 8 文件>
```

⇒ **102 passed / exit 0**（首次采集：`--collect-only -q` = 102 tests collected / exit 0）

## 2. 本包新增守卫（5 个 unit 文件，121 例）

| 文件 | 用例数 | 钉住的东西 |
|---|---|---|
| `app/tests/unit/test_v14_d10_menu_seed_alignment.py` | **73**（4 docstring + 1 唯一性 + 68 参数化） | V27：菜单数字（模块 docstring / 函数 docstring / 总行数 / 基线 83 行 / 结构自检） |
| `app/tests/unit/test_v14_d10_tool_whitelist_alignment.py` | **21**（5 + 16 参数化） | V33：白名单可重算 + seed 三级命中 + 只读白名单 ⊆ BUILTIN |
| `app/tests/unit/test_v14_d10_agent_runtime_guard_order.py` | 2 | V29：绑定缓存先于 status |
| `app/tests/unit/test_v14_d10_schema_version_and_metrics_bucket.py` | **6** | V35：sha256 指纹 + AST 证明生产不写 L3 + docstring 不再宣称 MD5 |
| `app/tests/unit/test_v14_d10_wiki_doc_alignment.py` | **19** | V28 / V29 / V31 / V32 / V33 / V34：wiki 快照 ↔ 程序定义 |

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=180 app/tests/unit/test_v14_d10_*.py
```

⇒ **121 passed / exit 0**（ruff 修复后复跑，仍 121 passed）

### 2.1 RED → GREEN 对照（预先失败 vs 新回归）

**提交 `e536d733`（测试先行，未改任何说明）时的 RED**（= 漂移证据）：

```
FAILED test_v14_d10_menu_seed_alignment.py::TestMenuSeedDocstringAlignment::test_seed_function_docstring_counts_match_program_definition
      （函数 docstring 写 9/60/69，程序定义 13/68/81）
FAILED test_v14_d10_agent_runtime_guard_order.py::TestAgentRuntimeGuardOrder::test_binding_cache_is_checked_before_agent_status
FAILED test_v14_d10_schema_version_and_metrics_bucket.py::TestSchemaIntrospectionDocstring::test_module_docstring_does_not_claim_md5
FAILED test_v14_d10_wiki_doc_alignment.py::TestAgentLoopDocAlignment::test_agent_loop_result_fields_match_dataclass
FAILED test_v14_d10_wiki_doc_alignment.py::TestAgentLoopDocAlignment::test_max_iterations_default_matches_doc
FAILED test_v14_d10_wiki_doc_alignment.py::TestAgentRuntimeDocAlignment::test_binding_cache_precedes_status_in_run_chain
FAILED test_v14_d10_wiki_doc_alignment.py::TestAgentRuntimeDocAlignment::test_read_only_handler_count_matches_constant
FAILED test_v14_d10_wiki_doc_alignment.py::TestToolMaintenanceDocAlignment::test_snapshot_counts_match_code[BUILTIN handler-17]
FAILED test_v14_d10_wiki_doc_alignment.py::TestToolMaintenanceDocAlignment::test_snapshot_counts_match_code[arg_extractor-15]
FAILED test_v14_d10_wiki_doc_alignment.py::TestDataModelDocAlignment::test_milvus_collection_names_are_documented[...]
FAILED test_v14_d10_wiki_doc_alignment.py::TestDataModelDocAlignment::test_neo4j_node_identity_uses_unified_id
FAILED test_v14_d10_wiki_doc_alignment.py::TestL4TriggerDocAlignment::test_chat_assessment_does_not_claim_agent_run_triggers_l4
FAILED test_v14_d10_wiki_doc_alignment.py::TestL4TriggerDocAlignment::test_agent_loop_doc_does_not_claim_agent_run_triggers_l4
FAILED test_v14_d10_wiki_doc_alignment.py::TestPreviewRedirectDocAlignment::test_no_stale_claim_that_preview_302_drops_query[...]
⇒ 18 failed, 103 passed
```

⚠️ 其中 **2 条 RED 是本包用例自身的写法问题**（不是漂移证据），已当场修正并复跑：
- `test_binding_cache_is_checked_before_agent_status`：断言用了模糊关键词，
  改为按错误消息里的**确切标记**（`未绑定工具` / `status=`）判定先后；
- `test_schema_version_helper_is_importable`：导入路径写错（`services.…` → `app.services.…`）。

⇒ **提交 `5c2540d9`（纯说明）后复跑：121 passed / exit 0（GREEN）**。

**新回归**：无（起始套件在改动前后都是 102 passed）。

## 3. 相邻套件（回归半径）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=180 \
  <起始套件 8 文件> app/tests/unit/test_agent_tool_assembly.py app/tests/unit/test_agent_runtime_service.py
```

⇒ **146 passed / exit 0**（含菜单 / 工具装配 / Agent 运行时 / schema 自省 / 路由计量 / 预览渲染）

## 4. V34 行为证据（既有集成用例，定向跑）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=90 \
  "app/tests/integration/test_document_source_api.py::test_preview_pdf_redirect_preserves_version_id" \
  "app/tests/integration/test_document_source_api.py::test_preview_redirects_pdf_to_source"
```

⇒ **2 passed in 3.33s / exit 0**
⇒ 证明：`/preview`（PDF/图片）302 的 Location **带** `?versionId=`（V34 判定依据）。

⚠️ **已知既有现象（非本包引入）**：整份 `test_document_source_api.py` 在本机跑到
约 5 分钟无输出（IO 挂起，仓库已知「全量套件不作门禁」），故按 C01 的做法**定向跑**
两个相关用例。本包**未改该文件**，未影响其内容。

## 4.1 前端

**本包零前端代码改动**（只改 wiki 与两个后端 docstring；前端相关仅在归档里**引用**
`frontend/src/...` 的既有文件）⇒ 按任务书 §5「前端**有改动**先按锁文件准备依赖并跑受影响组件测试」，
本轮**不适用** `npm run build`（无前端产物差异）。V34 涉及的前端文件（组件与测试）**未被本包修改**。

## 5. 静态检查

```bash
.venv/bin/python -m ruff check app/tests/unit/test_v14_d10_*.py
```

⇒ **All checks passed! / exit 0**

⚠️ `app/services/schema_introspection_service.py:825` 的 SIM102 是**既有**问题
（本次只改该文件模块 docstring），不在本包范围 ⇒ 不代改。

## 6. 验收矩阵（任务书 §4，逐行 PASS / FAIL / BLOCKED / N-A）

| 用例 | 条件与动作 | 判定依据 | 结论 |
|---|---|---|---|
| **D10-C01** | V27 菜单、V28 循环和结果、V29 缓存顺序 —— 分别有定义与实际路径 | 菜单：`SECTIONS`/`ITEMS` 常量 + `test_v14_d10_menu_seed_alignment`（73 例绿）；循环/结果：`run_agent_loop` 签名 + `AgentLoopResult` dataclass + `TestAgentLoopDocAlignment`（2 例绿）；缓存顺序：`agent_binding_cache` → status，`test_v14_d10_agent_runtime_guard_order`（2 例绿）+ `TestAgentRuntimeDocAlignment`（2 例绿） | **PASS** |
| **D10-C02** | V30 模型计量、V31 存储模型、V32 Chat 路由 —— 列出对应版本或待验原因 | V30：`_callWithFallback`（`chat_service.py:2690`）+ 三 purpose 调用点枚举；V31：`milvus_collections.py` 6 常量 + `neo4j_client.py` MERGE 键 + B01 交接件；V32：`chat_l4.py:42/39` vs `chat_service.py:704`。**待验原因**：V30/V32 的权威口径在 A02（chat 编排），本包按 T1/T2 取证并已登记待确认（`diff-list.md` D-04） | **PASS**（附 1 条待确认登记） |
| **D10-C03** | V33 工具清单 —— 数量来源可重算 | `len(BUILTIN_HANDLERS)`=17 / `len(NL2SQL_HANDLERS)`=1 / `len(ARG_EXTRACTORS)`=15 / `len(READ_ONLY_HANDLER_REFS)`=17（全部从程序定义推导）；`test_v14_d10_tool_whitelist_alignment`（21 例绿）+ `TestToolMaintenanceDocAlignment`（3 例绿） | **PASS** |
| **D10-C04** | V34 预览 —— 重定向保留请求版本，有行为测试 | `documents.py:325-330` + `test_preview_pdf_redirect_preserves_version_id` 实跑 2 passed（§4） | **PASS**（残留：前端测试注释 ⇒ D-02） |
| **D10-C05** | V35 哈希及 L3 桶 —— 注释、计算和兼容策略一致 | 哈希：`test_v14_d10_schema_version_and_metrics_bucket` 6 例绿（sha256 逐字 / 64 位 / MD5 排除 / 键序无关 / docstring 不再宣称 MD5）<br>L3 桶：**注释一致** ✅（AST 证明生产不写 L3）；**兼容策略** ❓（删桶 or 保留历史兼容属 routing_metrics 模块的行为决定，本包不代改 ⇒ `diff-list.md` D-01） | **哈希 PASS / L3 桶 BLOCKED（待 A 线裁决）** |

**逐行小结**：PASS 4 行 + 部分 PASS 1 行（哈希侧）；BLOCKED 1 项（L3 桶兼容策略）。
**无「仅有历史报告 / 环境错误 / 跳过 / 未运行」充数的情形**——本轮每条结论都有实跑或代码证据。

## 7. 覆盖与已知欠账

- 本包新增用例全在 **unit** 层（断言对象 = 文档陈述 ↔ 程序定义，均为进程内事实）⇒
  **未新增 integration 文件 ⇒ 不需要重算 CI 基线**（P0-06 的基线重算规则不触发）。
- 未做 T4 运行时复现（不部署、不起栈）；V30/V32 的调用面结论基于 T2 静态枚举。
- 生产侧数量（DB enabled 工具行数、生产 Milvus 集合行数、生产 `schema_cache` 版本列）
  **未取证**（不读生产）⇒ 全部数字口径 = **代码定义**。

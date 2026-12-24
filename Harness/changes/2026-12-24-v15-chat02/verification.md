# CHAT-02 · 验证（逐条回填 C01–C09）

- **环境**：本地隔离测试库 `qa_metadata_test_v153a`（PG @ localhost:5434）、
  Neo4j `bolt://localhost:7688`、Milvus `qa_v153a`；真实 PG + 完整 API 链路；
  **零迁移**（迁移 head 仍 0229）。
- **夹具**：ONT-04 / INT-01 的 D1–D7 采购真值世界（真实 PG + 真实只读事务）。
- **命令**（全部经 `/tmp/qa_pytest_lock.py` 串行）：

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v153a"
export TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v153a" MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_chat_02_analysis.py
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_02_export.py
```

## 1. 本包新增用例（退出码 0）

| 命令 | 结果 |
|---|---|
| `pytest app/tests/integration/test_v15_chat_02_analysis.py` | **9 passed**（退出码 0，18–41s） |
| `pytest app/tests/unit/test_v15_chat_02_export.py` | **3 passed**（退出码 0，3.4s） |
| `npm test -- src/pages/__tests__/v15_chat_02.test.tsx` | **7 passed**（退出码 0） |
| `npx tsc -b` | 退出码 0（无输出） |
| `npm run build` | 退出码 0（`✓ built in 6.21s`） |
| `npm test`（全量前端） | **334 files / 3277 tests passed**（退出码 0） |

## 2. 受影响既有套件（回归）

| 命令 | 结果 |
|---|---|
| `pytest app/tests/integration/test_reports_api.py app/tests/unit/test_report_templates.py app/tests/unit/test_report_sections.py app/tests/unit/test_feature_flags_two_state.py app/tests/integration/test_governance_write_route_auth.py` | **180 passed**（退出码 0，213s） |

⚠️ 其中 `test_feature_flags_two_state.py` 覆盖本包新开关的**两态**（开 ⇒ 端点可用，
关 ⇒ 404）与**集合相等**守卫（`config.py` 的 `ENABLE_*` ≡ 两态表登记项）。

## 3. 验收矩阵逐条回填

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 | 证据（测试节点） |
|---|---|---|---|---|---|
| **C01** | T02 | 点击 60 件返回两行再返回 | D1/D6 各 30；原筛选与分页保留 | ✅ 通过 | `test_c01_drilldown_truth_filters_and_pagination`：`total=2`、`summary.overdueQty=60.0`、`filters.orgCodes=["A"]`、`filters.overdueOnly=true`、`filters.supplierKeys=["JIA"]`；追问甲 `total=1 / 30.0`；A+B `total=3 / 140.0`；`limit=1` ⇒ 1 行 + `nextOffset=1`；无权用户 403 且响应体**不含** `overdueQty` |
| **C02** | T03 | 收藏 A+B 后撤 B | 不再显示旧 140 件或旧标题中的敏感值 | ✅ 通过 | `test_c02_favorite_definition_only_and_reopen_after_revoke`：收藏响应**无** `total/summary/rows/unit` 字段；撤 B（行级授权收窄 + `bumpPolicyVersion`）后重开 ⇒ `total=2 / overdueQty=60.0`，响应体**不含** `140`；收藏列表**不含** `140`；他人打开 ⇒ 404 |
| **C03** | T04 | 跨页、长文本、公式样式字符串 | 行数与授权集合一致；普通文本不被解释为公式 | ✅ 通过 | 集成：`test_c03_excel_export_rows_match_authorized_set`（追加 250 行 ⇒ 导出 252 行 == 授权集合；`=SUM(1,2)` 单元格 `data_type != "f"` 且以 `'=` 开头；口径页含 `UNIFIED_SEMANTIC_QUERY` / `unknown` / `overdueQty=310`）；单测：`test_excel_formula_style_text_is_not_a_formula`、`test_excel_long_text_is_truncated_with_marker`（40000 字 ⇒ 截断并标注） |
| **C04** | T05 | 含缺失条款的采购分析 | 显示证据缺口；报告不补造条款 | ✅ 通过 | `test_c04_report_lists_gaps_without_fabricating` + `test_report_has_caliber_version_source_and_gaps`：报告含 `## 口径 / ## 版本 / ## 来源 / ## 证据缺口`；缺口含「缺承诺日行」「不补造」；版本为 `unknown`（无 ACTIVE 发布，**不编造**） |
| **C05** | T06 | 生成后下载前撤权 | 拒绝原文件或重建授权件；审计含原因 | ✅ 通过 | `test_c05_c09_old_link_after_revoke_narrowed_scope`：撤 B 后旧下载链接 ⇒ 200 且**按新范围重建**（明细只剩 A 的 2 行，组织集合 == {"A"}）；审计 `entity_type="chat_analysis_access"` 有 `DOWNLOAD` 事件且 `decision` 非空。**拒绝分支**（403 / 409）另有 C07 用例覆盖 |
| **C06** | T07 | 中断报告生成再重试 | 不暴露半成品；不重复发放链接；临时件可回收 | ⚠️ 部分通过 | `test_c06_failed_generation_leaves_no_artifact_and_revoke_works`：数据源停用 ⇒ 生成 409 且 `report_instance` **无** CHAT_ 行（无半成品）；恢复后重试 ⇒ 201；撤销 ⇒ 下载 **410**。**未覆盖**：进程级中断（kill -9）演练 ⇒ 见 `tasks.md` T07 |
| **C07** | T08 | 权限不足 / 依赖不可用时重复首个相关场景 | 拒绝或报告待验；不扩权；不把未知当成功 | ✅ 通过 | `test_c07_no_privilege_escalation_and_unavailable_is_not_success`：无权用户收藏可存（只存定义），**重开 ⇒ 403**；无权导出 ⇒ 403；数据源停用 ⇒ `state=UNAVAILABLE` 且 `total=null`、`rows=[]`（**不是**零值成功） |
| **C08** | T08 | 关闭新增下载与分享；失效本包生成件链接；历史仍按权读取 | 恢复后重跑关键正反例；保留审计及最新撤权；无新增业务副作用 | ✅ 通过 | `test_c08_flag_off_closes_new_delivery_history_still_readable`：关开关 ⇒ 下载 404、分享 404；**历史列表仍 200** 且只含本人件（他人看不到）；开回来后撤销 ⇒ 下载 410 |
| **C09** | Δ | 生成后收窄组织权限，再取历史下载件 | 拒绝或按新范围重建；旧链接不泄漏原始明细 | ✅ 通过 | 同 C05 用例（撤权动作 = 行级授权 A,B→A **且** `bumpPolicyVersion` ⇒ 缓存键随权限版本失效，**不是**靠清缓存得到新值） |

## 4. 撤权负例的**具体证据**

1. 生成：`A+B` + `overdueOnly` ⇒ 快照 `totalRows=3`，口径串含 `组织 A,B`。
2. 撤权：把该用户的 `data_permission_asset_grant.row_predicate.values` 从 `["A","B"]`
   收窄为 `["A"]`，并 `bumpPolicyVersion(datasourceIds=[1])`（**推进权限版本**）。
3. 旧下载链接（同一 `exportId`，未撤销、未换令牌）⇒ 200，但 Excel「明细」sheet
   **只有 A 的 2 行**、组织集合 == `{"A"}` ⇒ **拿不到 140 件汇总，也拿不到 B 明细**。
4. 同一时刻用**新查询**（收藏重开）⇒ `total=2 / overdueQty=60`（A 的 60 件），
   响应体**不含** `140`。

## 5. 导出合计一致性

| 场景 | 授权集合 | 导出行数 | 导出合计 | 断言 |
|---|---|---|---|---|
| A + 追加 250 行 | 252 行（250 × 1 件 + D1 30 + D6 30） | **252** | `overdueQty = 310` | 明细 sheet `max_row-1 == 252`；口径页 `overdueQty=310` |
| A（撤权后重建） | 2 行 | **2** | `overdueQty = 60` | 组织集合 == `{"A"}` |

## 6. CI 基线

- **需重算基线**：新增 `backend/app/tests/integration/test_v15_chat_02_analysis.py`（1）
  与 `backend/app/tests/unit/test_v15_chat_02_export.py`（1）。
- **未改** `baseline.csv`（按纪律交 INT-08 统一核）；本包**不自行调分片**。
- 分片归属由 INT-08 按既有规则（integration 排序后下标 mod N / unit `ci_shard` 哈希）计算。

## 7. 未跑 / 跳过的项（单列）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量后端套件 | 本机同机串行 + 时限；只跑本包 + 直接受影响者 | CI 或空闲机 |
| 进程级中断演练（kill -9） | 未实现（见 C06） | 补一个「生成中途杀进程」的用例后复跑 |
| 生产计划行口径（110/150） | 统一服务未覆盖生产计划行；口径为演练假设 | B 线接入生产计划行 + 生产负责人核定后 |
| 真实模型 / 真实下载件交付到用户本地 | 生产环境未触碰 | 发版窗口由主控安排 |

## CI 修复（PR #301 · Frontend / typecheck + coverage 红）

- **现象**：测试全绿（334 files / 3277 tests）但
  `ERROR: Coverage for functions (79.93%) does not meet global threshold (80%)`。
- **根因**：`src/pages/__tests__/v15_chat_02.test.tsx` 用 `vi.mock` 把
  `src/api/chatAnalysis.ts` **整体 mock 掉** ⇒ 该模块的 **9 个导出函数从未被执行**
  （coverage 报告 `chatAnalysis.ts functions 0%`，未覆盖行 `125-197`）⇒ 拉低全局 functions 覆盖率。
- **修复**：新增 `src/api/__tests__/chatAnalysis.test.ts`（9 用例）——
  直接 import **真实现**、只 mock 底层 `httpClient`，逐个断言 HTTP method / URL / payload 原样传递 /
  返回值取 `res.data`（`downloadChatExport` 取 blob）。
  ⚠️ 与既有 `aiApplications.test.ts` 同一写法（该文件 docstring 已记录同样的坑：
  「模块被页面测试整体 mock ⇒ 真实现从未被执行」）。
- **结果**：`chatAnalysis.ts` **100%**（四列）；`All files` functions **79.93% → 80.18%** ✓ 过阈值；
  全量 **335 files / 3286 tests passed**。

## CI 修复 2（PR #301 · Backend / integration shard 3 红 —— **既有测试的脆弱断言**）

- **现象**：`app/tests/integration/test_v14_ont06_cache_revocation.py::test_t05_revoke_b_computes_new_query_and_isolates_history`
  报 `assert '140' not in '[{"stepNo":...}]'`。
- **根因**：该断言用 `'140' not in json.dumps(stepsBody)` 检查**整个步骤体**，
  而步骤体含 **ISO 时间戳**，其**毫秒部分可能恰好出现 "140"**
  （本次实测命中 `...T06:10:43.938140Z`）⇒ **概率性假红**，与 CHAT-02 无关
  （ONT-06 的既有测试；此前只是运气好没撞上）。
- **修复**：断言前先 `re.sub` **剥掉 ISO 时间戳**再检查
  ⇒ 保留原意（步骤体**不含 140 这项业务数值**），消除时间巧合。
  ⚠ 紧邻的 `assert "80" not in json.dumps(stepsBody[0].get("outputJson"))` 只取
  `outputJson`（**不含时间戳**）⇒ **保持不动**。
- 复跑：`test_v14_ont06_cache_revocation.py` ⇒ **4 passed**。

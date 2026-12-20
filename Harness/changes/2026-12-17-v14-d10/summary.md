# 变更：D10 · V1.4 知识文档与守卫测试对齐（FIX-07 · V27–V35）

- **日期**：2026-12-17 ~ 2026-12-20
- **作者**：Claude（phase3-reconciler）
- **Phase**：V1.4 W1–4 · D 线 · D10
- **状态**：done（本包范围内）
- **关联变更**：[2026-12-17-v14-d08](../2026-12-17-v14-d08/summary.md)（V29/V33 权威口径）·
  [2026-12-17-v14-b01](../2026-12-17-v14-b01/summary.md)（V31 存储模型）·
  [2026-12-17-v14-a01](../2026-12-17-v14-a01/summary.md)（V30/V32 归属说明）·
  [2026-12-17-v14-c01](../2026-12-17-v14-c01/summary.md)（V34 预览行为）
- **迁移版本**：**无**（本包不需要迁移；0220+ 保持空置）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-d10-doc-guard.md`

---

## 1. 需求

FIX-07 把 9 项「实现 ≠ 直觉」发现（V27–V35，全部 P2 级文档/注释漂移）派给 D10。
任务书给 D10 的定位是：**「汇总 + 对齐」包，不是开发包**。

- **背景**：wiki 知识体系批次（commit `88435c05`，本机未取到）里 10 个撰写 agent 报了
  38 项发现；其中 9 项属 P2（代码行为正确、文档过时）。
  wiki 里因此长期带着与代码不符的数字 / 字段名 / 顺序 / 算法名。
- **验收标准（用户视角、可测量）**：
  1. 9 项各有「编号 → 原文 → 实际符号 → 回归节点」的对照，且能判定已修 / 未修 / 缺证 / 不可判定；
  2. 凡是「文档说了某个数字」的地方，数字**从程序定义推导**，不再手抄；
  3. 需要别人改的差异有清单（哪个包 / 哪个断言 / 依据），**本包不代改**；
  4. 纯说明与执行测试**分开提交**；
  5. 归档可交接、可复核。

## 2. 设计评审

| 候选 | 内容 | 取舍 |
|---|---|---|
| A. 只汇总不改 | 只出对照表 + 差异清单 | ❌ 漂移留在仓库，下轮复发；「对齐」落空 |
| B. 全改（含他人模块测试） | 文档 + 代码 + chat/routing/引用面的测试一起改 | ❌ 越权：与 A02 / C 线并行工作抢改；任务书明写「不要自己去改别人的模块测试」 |
| **C. 文档与自有守卫本包改；模块测试只登记** ✅ | ① wiki + 代码 docstring 的**事实性错误**直接校正（纯说明）；② 本包新增守卫用例；③ 他人模块的守卫测试 / 行为改动进差异清单 | **采纳** |

判定线：**改的是「事实陈述」还是「行为」？** 事实陈述本包可改；行为、口径、断言本包只登记。
详细设计见 [design.md](./design.md)。

## 3. 数据模型变更

**无**。本包不新增 / 修改 / 删除任何表、列、索引、约束；**无迁移**。

## 4. 接口契约变更

**无**。未改任何 API、DTO 字段、状态机。改的只有 wiki 条目的**陈述**与两个代码 docstring。

## 5. 实现要点

| 文件 | 改动 | 钉住的东西 |
|---|---|---|
| `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py`（新增） | 菜单数字守卫 | V27：`len(SECTIONS)`/`len(ITEMS)` 推导 + 文档对照 |
| `backend/app/tests/unit/test_v14_d10_tool_whitelist_alignment.py`（新增） | 工具清单守卫 | V33：白名单派生一致性 / 只读白名单 ⊆ BUILTIN / seed 三级命中 |
| `backend/app/tests/unit/test_v14_d10_agent_runtime_guard_order.py`（新增） | 守卫顺序 | V29：绑定缓存先于 status（用「先命中哪个 409」做证据） |
| `backend/app/tests/unit/test_v14_d10_schema_version_and_metrics_bucket.py`（新增） | 指纹 + 指标桶 | V35：sha256 逐字 / AST 证明生产不写 L3 |
| `backend/app/tests/unit/test_v14_d10_wiki_doc_alignment.py`（新增） | 知识文档守卫 | V28/29/31/32/33/34：wiki 快照 ↔ 程序定义 |
| `backend/scripts/seed_menu_config.py` | **docstring only** | V27：9/60/69 → 13/68/81 |
| `backend/app/services/schema_introspection_service.py` | **docstring only** | V35：MD5 → SHA256 |
| `Harness/wiki/agent-loop.md` | 说明 | V28（字段集 / 默认值 / 行号）+ V32（L4 触发） |
| `Harness/wiki/agent-runtime.md` | 说明 | V29（六步链路顺序 / 行号 / 只读白名单个数） |
| `Harness/wiki/model-router.md` | 说明 | V30（降级计量口径 + 覆盖三步） |
| `Harness/wiki/data-model.md` | 说明 | V31（`unified_id` + 多集合） |
| `Harness/wiki/chat-service-assessment.md` | 说明 | V32（L4 触发条件） |
| `Harness/wiki/agent-tool-maintenance.md` | 说明 | V33（17/1/15） |
| `Harness/wiki/document-center.md` / `document-pipeline.md` / `document-review.md` | 说明 | V34（302 保留 versionId） |

**核心手法**：期望值一律**从程序定义推导**（`len()` / `inspect.signature` /
`dataclasses.fields` / AST 扫描 / 常量表），文档里的数字只作为**被校验对象**
⇒ 代码改了文档没跟上 ⇒ 守卫变红。

## 6. 测试

| 套件 | 条数 | 结果 |
|---|---|---|
| 本包新增（5 个 unit 文件） | 121 | **全绿**（exit 0） |
| 任务书 §5 起始套件（8 文件） | 102 | **全绿**（exit 0） |
| 起始套件 + `test_agent_tool_assembly` + `test_agent_runtime_service` | 146 | **全绿**（exit 0） |
| V34 既有集成用例（定向 2 例） | 2 | **全绿**（exit 0） |
| `ruff check app/tests/unit/test_v14_d10_*.py` | — | **All checks passed**（exit 0） |

- RED → GREEN 对照见 [verification.md](./verification.md) §2.1（18 red → 121 green；
  其中 2 条 red 是本包用例自身的写法问题，已当场修正并登记）。
- **未新增 integration 文件 ⇒ 不需要重算 CI 基线**。
- 覆盖率：本包交付物是**文档 + 守卫**，守卫本身即覆盖「事实陈述 ↔ 程序定义」这条链路；
  未对生产代码做覆盖率测量（生产代码零改动）。

## 7. 安全审查

- **未触发 security-reviewer**：本包**零运行时行为改动**、零迁移、零新接口、
  零 SQL / 零文件写入 / 零凭据；新增文件只在 `backend/app/tests/unit/` 下读源码与 wiki 文本。
- 审查结论：无 CRITICAL / HIGH / MEDIUM / LOW 项。
- 附带确认：本包**未读生产库 / 生产 Milvus / 生产 MinIO**，未外发任何业务内容，
  未代业务签核，未部署生产。

## 8. 部署验证

- **不适用**（无代码行为改动 ⇒ 无需部署）。
- 真实数据验证脚本：**不需要**（未涉及真实 SQL / DB 改动）。
- 环境验证：专用隔离库 `qa_metadata_test_v14d10`（5434，head = 0219）、隔离 Neo4j
  （7688）、隔离 Milvus 库名 `qa_v14d10`；pytest 全程经 `qa_pytest_lock.py` 串行。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D10_知识文档与守卫测试对齐_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（FIX-07）
- 原始验证方案：`docs/superpowers/plans/2026-12-17-wiki-findings-verification-plan.md`（§2 P2 组）
- 本包归档：[task.md](./task.md) · [design.md](./design.md) · [tasks.md](./tasks.md) ·
  [verification.md](./verification.md) · [rollback.md](./rollback.md) ·
  **专项：[verdict-table.md](./verdict-table.md)（编号对照表）· [diff-list.md](./diff-list.md)（差异清单）· [wiki-verdict.csv](./wiki-verdict.csv)**
- wiki：[agent-loop](../../wiki/agent-loop.md) · [agent-runtime](../../wiki/agent-runtime.md) ·
  [model-router](../../wiki/model-router.md) · [data-model](../../wiki/data-model.md) ·
  [chat-service-assessment](../../wiki/chat-service-assessment.md) ·
  [agent-tool-maintenance](../../wiki/agent-tool-maintenance.md) ·
  [document-center](../../wiki/document-center.md) · [document-pipeline](../../wiki/document-pipeline.md) ·
  [document-review](../../wiki/document-review.md)
- rules：`Harness/rules/测试规范.md`（真实库纪律）· `Harness/rules/变更记录强制规范.md`（SSOT 9 段）
- MEMORY：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-d10-doc-guard.md`

---

## 10. 结论：能否交接 / 能否验收 / 是否可启用

| 判据 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **可以交接** | 六件套 + 编号对照表 + 差异清单 + CSV 齐备；V27–V34 与 V35-哈希侧均有「原文 → 实际符号 → 回归节点 → 依据」；差异清单逐条写明「哪个包 / 哪个断言 / 依据」 |
| **能否验收** | ✅ **可以验收**（范围 = 本包职责范围） | 验收矩阵 D10-C01 ~ C05 逐行判定：C01/C02/C03/C04 = PASS，C05 = 哈希 PASS + L3 桶 BLOCKED（待 A 线裁决，属他包行为决定）；实跑 121+102+146+2 全绿；ruff 全绿 |
| **是否可启用** | ✅ **可启用**（文档 + 守卫生效） | 守卫是**新增**的 unit 用例 ⇒ 合入即生效，不依赖任何开关 / 迁移 / 配置；**但** D-01（L3 桶）尚未裁决 ⇒ 那一项**不得**由本包单方面启用（涉及 routing_metrics 行为变更，须走 A 线的评审 + 回退预案） |

⚠️ **未做**：不 push、不开 PR、不部署生产、不代业务签核。

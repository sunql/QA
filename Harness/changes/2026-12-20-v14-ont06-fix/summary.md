# 变更：ONT-06 缺口修复线（C03/C04 查询口径 · C10 缓存新鲜度 · C07 撤权历史重验）

- **日期**：2026-12-20
- **分支**：`fix/v14-ont06-gaps`（**未 push、未开 PR、未合并**）
- **基线 HEAD**：`58b3d15c`（最新 main）
- **上游归档**：`Harness/changes/2026-12-20-v14-ont06/`（缺口编号与证据路径见本归档各文件）
- **迁移**：**无**（alembic head 保持 `0221`；零 DDL）
- **CI 基线**：**本线无需重算**（未新增 integration 文件；新增 1 个 unit 文件走路径哈希分片；
  未触碰 `config.py` / `main.py` / `_testapp.py` / 迁移）
- **生产**：未部署、未触生产/共享库、未执行采购写操作；生产 Oracle/绑定条件 **unknown**

---

## 1. 一句话结论

修复 ONT-06 在 main 上已复现并登记的 3 类功能缺口：**C07 撤权后历史未重验（安全）**、
**C03/C04 查询口径（组织/关闭/无日期/净收货）**、**C10 同日缓存新鲜度**；同步把 ONT-06
缺口复现用例断言更新到真值并补回归；**保留真实阻塞（C11 术语治理、P1-08、G1/G2、生产验证）
与未关闭缺口（`UNIT_GROUPING`）如实登记**。

## 2. 三类缺口修复结论

| 缺口 | 结论 | 实现要点 | 证据 / 测试 |
|---|---|---|---|
| **C07** 撤权后 Copilot 会话 / Agent 运行仍返回旧 `final_answer` | ✅ **已修** | 执行层记录策略依赖快照（SQL+指纹，随 TOOL 步骤 observation）；新增 `agent_run_visibility` 复用 `HistoryVisibility` + `assertSensitiveAccessCurrent`；run 读路径（详情/列表/轨迹/恢复/取消）隔离旧回答/步骤观测；完全失权 403；无依赖记录/未撤权保持正常读取 | `test_v14_ont06_cache_revocation.py::test_t05_*`（2 例）+ `test_agent_run_visibility.py`（5 例）；`evidence/revocation-gap.json` |
| **C03/C04** A=3 行 80、A+B=4 行 70、D4 未单列、D7 未排除 | ✅ **已修** | 绑定能力单一判定（缺组织/状态 ⇒ fail-closed 422；来源键两侧一致才分组）；`receiptAggregate` 按 来源→组织→PO_NO→PO_LINE_NO 分组 JOIN；未交量下限 0；关闭态排除；`summary.missingDateLines/missingDateQty` + `missingDateRows` 单列；行含 `orgCode`；种子脚本能力属性 fail-fast | `test_v14_ont06_fixture_scope.py::test_t01_*`；`test_pending_delivery_contract.py`（新增 2 例）；`evidence/reconciliation.csv`（A=2/60, A+甲=1/30, A+B=3/140 全 YES）、`binding-gaps.json` |
| **C10** 同日补收后同参仍命中旧缓存 | ✅ **已修** | 新增源数据新鲜度探针 SQL（订单/收货计数、数量合计、最大日期）→ 戳进 `_pendingCacheKey(data=...)`；命中缓存时仅重跑轻量探针，主查询+MDM 仍复用；跨身份/权限版本/绑定/日期隔离不变 | `test_v14_ont06_cache_revocation.py::test_t04_same_day_receipt_change_is_seen_without_clearing_cache`；`evidence/cache-staleness.json` |

**未关闭 / 真实阻塞（如实登记，不伪造）**：
- `UNIT_GROUPING`：绑定仍无单位属性、未按单位隔离（`BINDING_GAPS` 保留）；
- **C11 术语治理**（T07/E10）：P1-09 `approvedCount=0`、无候选确认流程 ⇒ 不代签/不发布（ONT-06 `gap-ticket.md`）；
- C02/C05/C06/C12 与正式联验：P1-08 未交付、G1/G2 未签署；
- 生产 Oracle 行为/绑定现状与生产数字：**unknown**（未连接、未写 0）；
- 边界：C07 执行时策略指纹依赖仅 asset 口径产生（legacy 口径沿用 D05/D06 既有边界）。

## 3. 提交

- `fa2c88df` `fix(query): C03/C04/C10 待到货按来源组织订单行汇总净收货、关闭排除、无日期单列与数据新鲜度戳`
- `6c2a24ef` `fix(security): C07 撤权后采购 Copilot 会话与 Agent 运行历史按当前权限重验`
- `53202650` `refactor(query): 拆分待到货 SQL 构形到 pending_delivery_sql 并复用运行可见性辅助`
- （本归档提交）`docs(ont06-fix): 归档六件套 + 同步更新 ONT-06 用例真值/证据/归档注记`
> 均在 `fix/v14-ont06-gaps`，**未 push / 未开 PR / 未合并**。

## 4. 对 ONT-06 测试与归档的变更（写明）

- **测试（真值更新 + 回归）**：
  - `backend/app/tests/integration/test_v14_ont06_fixture_scope.py`：A=2 行 60 / A+B=3 行 140 /
    D4 单列（summary+lines）/ D7 排除 / orgCode 分组；`fixture-truth.json` 等证据改为全 YES。
  - `backend/app/tests/integration/test_v14_ont06_cache_revocation.py`：C10 改为不清缓存即见补收；
    C07 改为正常读取保留 + 收窄隔离 + 完全撤权 403 + 步骤观测隔离；**新增 1 个用例**（文件 3→4 例）。
  - `backend/app/tests/unit/test_v14_ont06_fixture_truth.py`：剩余缺口断言改为仅 `UNIT_GROUPING`，
    已关闭缺口保留在 `RESOLVED_GAPS`。
  - `backend/app/tests/integration/_v14_ont06_fixture.py` / `_support.py`：绑定列补
    `ORG_CODE`/`SOURCE_SYSTEM`/`ORDER_STATUS`/`RCV_DATE`；`BINDING_GAPS` → 剩余 + `RESOLVED_GAPS`。
- **归档（追加注记，不改写历史原文）**：
  - `Harness/changes/2026-12-20-v14-ont06/evidence/{binding-gaps,cache-staleness,fixture-truth,reconciliation,revocation-gap,scope-switch-cache}`
    由测试重新生成；`timeout-proof.json` / `zero-write-proof.json` 未改。
  - `summary.md` §10、`verification.md` §9/§12、`tasks.md` §2/§4、`e-c-mapping.csv` 追加修复线状态与引用。

## 4.1 测试摘要

- 修复后 ONT-06 4 套件（15 例，含证据落盘）：**15 passed**（16.91s，exit 0）；
- 汇总回归（36 套件）：**320 passed in 322.89s**（exit 0，`/tmp/v14_gapfix_final_regression.log`）；
- 拆分后定向回归（14 套件）：**120 passed in 81.38s**（exit 0，`/tmp/v14_gapfix_post_refactor.log`）；
- 环境：PG 5434 `qa_metadata_test_v14gapfix` / Neo4j 7688 / Milvus 死端口 19531；
  pytest 全程经 `/tmp/qa_pytest_lock.py` 串行。详见 `verification.md`。

## 5. 判定

| 项 | 判定 | 依据 |
|---|---|---|
| **能否交接** | ✅ 能 | 六件套 + 更新后的证据/测试 + 命令/退出码（`verification.md`）；缺口/阻塞逐条登记 |
| **能否验收** | ✅ 可提交（缺口修复部分可验；C11/正式联验仍阻塞） | C03/C04/C07/C10 可执行判据 PASS；C11 等真实阻塞不代签 |
| **是否可启用生产** | ❌ 不可 | 未部署/未 push；P1-08/P1-09/G1/G2 未就绪；生产数字 unknown；采购只读演示约束不变 |

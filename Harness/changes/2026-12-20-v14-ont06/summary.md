# 变更：ONT-06 · 采购只读演示与运营验证（V1.4 第七批）

- **日期**：2026-12-20
- **作者**：Claude Code（执行）／`phase3-reconciler`（提交身份）
- **Phase**：V1.4 · 第七批 · ONT-06（采购只读演示与运营验证）
- **状态**：in-review（可执行部分完成；正式联验与若干缺口如实标阻塞/失败）
- **分支**：`feat/v14-ont-06`（**未 push、未开 PR、未合并**）
- **基线**：实际 HEAD `e8a82983`（任务书写的 `e7e1eeb0` 更早，按任务书「核对实际 HEAD」取当前 HEAD）
- **迁移**：**无**（alembic head 保持 `0219`；零 DDL）
- **生产代码改动**：**无**（仅新增测试/支撑 + 归档 + 脱敏静态素材）
- **任务书**：`docs/1211/1214/QA_Batch7_Harness_V1.4/ONT-06_采购只读演示与运营验证_Harness_V1.4.md`

---

## 1. 一句话结论

复用现有采购 Copilot / 待到货 / 明细 / 权限 / 证据链，完成 **T01（D1–D7 真值与三身份访问范围）**、
**T06（E06R–E08R 只读负例与零写入）** 及 **T04/T05 可独立复验部分**，并交付脱敏 PDF/Excel
素材与定位登记；**已复现 3 类缺口**（绑定口径、缓存新鲜度、撤权历史重验）与 **1 类治理阻塞**
（术语候选/批准）均如实登记，**未改预期迁就实现、未代签、未发布、未触碰生产**。

## 2. 四分类（已复用 / 仅补测 / 实际修改 / 真实阻塞）

### 已复用（未改生产代码）

- 采购 Copilot 入口/会话：`api/v1/procurement_copilot.py`、`services/procurement_copilot.py`、`procurement_copilot_conversation.py`；
- 待到货确定性统计/明细：`procurement_analytics.py`、`pending_delivery_query.py`；
- 权限引擎：`resolveEffectiveAssets`（资产键 + 行谓词）、`assertTablesAllowed`、`resolveObjectDirectoryScope`、`computeFeatureAccess`；
- 既有证据：A01/A02/A03、D01/D03/D05/D06、ONT-03 语义发布/回滚、A04 `approvedCount=0`。

### 仅补测（新增测试 / 支撑）

- `backend/app/tests/unit/test_v14_ont06_fixture_truth.py`（6 例）：D1–D7 独立复算真值（纯函数）；
- `backend/app/tests/integration/test_v14_ont06_fixture_scope.py`（3 例）：T01 / C01 / C03 / C04；
- `backend/app/tests/integration/test_v14_ont06_readonly.py`（2 例）：T06 / C08 / C09；
- `backend/app/tests/integration/test_v14_ont06_cache_revocation.py`（3 例）：T04 / T05 可独立部分；
- `backend/app/tests/integration/_v14_ont06_support.py`（三身份元数据夹具 / 隔离 schema 水合清理 / 撤权模拟 / adapter 注入）+ `_v14_ont06_fixture.py`（D1–D7 数据 / 独立复算 / 证据落盘 / 固定时钟 / 真实守卫本地适配器）；
- 复用既有前端节点：`ProcurementCopilotPage.test.tsx`（32）+ `ProcurementPendingDeliveryPage.test.tsx`（5）⇒ **37 passed**；`npm run build` **exit 0**。

### 实际修改

**无生产代码修改**（本包为测试 + 归档 + 脱敏素材）。仅新增测试/支撑文件与归档文件。

### 真实阻塞（外部依赖未就绪，不代签）

| 阻塞 | 影响任务 | 责任 / 条件 |
|---|---|---|
| **P1-08 采购只读应用未开工** | T02–T05 正式联验、T08 演示/截图/E09 入口关闭演练 | P1-08 交付 + G1/G2 候选/签署 |
| **P1-09 正式批准题 = 0；术语字典无候选确认流程** | T07 / C11 | 授权人确认 + 治理流程（不擅自发布） |
| **G1/G2 未签署** | 正式验收 / G3/G4 放行 | 不替代签署、不把模拟计入 G3 |
| **生产环境 / Oracle 不可达** | 生产数字、Oracle 真实执行 | 只读生产核对需授权；本包写 `unknown` 不写 0 |

### 已复现功能缺口（登记，不标通过）

1. **绑定/查询口径缺口（C03/C04/C10 基线）**：当前绑定未消费组织/关闭/单位/来源列，`_receiptJoin` 只按 PO_NO+PO_LINE_NO 汇总 ⇒ A 实测 3 行 80（真值 2 行 60，D7 未排除）；A+B 实测 4 行 70（真值 3 行 140，D1/D5 同号跨组织碰撞 + D7）；A+供应商甲=1 行 30 一致；D4 无日期异常未单列；冲销负数量可表示（D6=30）。**交采购查询 / 绑定线**。
2. **同日结果缓存无数据新鲜度戳（C10）**：补收 30 后同参仍命中旧缓存（30）；清缓存可见 D1 交齐（0），复原夹具后回 30。**交 P1-08 / 采购查询**。
3. **撤权后 Copilot 历史未按当前权限重算/拒绝（C07）**：新查询按仅 A 重算 PASS；`GET /copilot/conversations/{id}` 与 `GET /agent-runs/{id}` 仍返回旧 `final_answer`（含 B/140）；复制/导出端点不存在（404，不新建）。**交 Copilot / D05-D06 历史可见性线**。

## 3. 测试摘要

| 集合 | 命令摘要 | 结果 |
|---|---|---|
| 起始回归（改动前） | 任务书 §5 旧 4 套件 | **82 passed**（52.16s，exit 0） |
| 本包新增套件 | 4 个文件（6 unit + 8 integration） | **14 passed**（15.05s，exit 0） |
| 最终起始回归 | 旧 4 套件 + 本包新增（`--collect-only` 96） | **96 passed**（exit 0；见 `verification.md` §8） |
| 受影响旧套件 | pending summary/contract、copilot api/conversation、reuse data stamp、term write gate、governance route auth | **122 passed**（73.98s，exit 0） |
| 前端既有节点 | Vitest 2 文件 | **37 passed**（exit 0） |
| 前端构建 | `npm run build` | **built in 4.07s**（exit 0） |
| 静态检查 | `ruff check`（本包 5 文件）/ `git diff --check` | All checks passed / 无输出 |

环境：专用 PG `localhost:5434/qa_metadata_test_v14ont06`；Neo4j `7688`；Milvus 死端口 `127.0.0.1:19531`（未使用真实 Milvus）；全 pytest 经 `/tmp/qa_pytest_lock.py` 串行。

## 4. 验收矩阵结论（C01–C12 逐行见 `tasks.md` / `verification.md`）

- **PASS（可执行部分）**：C01、C08、C09；
- **FAIL / 缺口登记（不标通过）**：C03、C04、C07（部分）、C10；
- **阻塞**：C02、C05、C06、C11、C12。
> 不把旧写入场景 E06/E07/E08 记为通过；仅记录 E06R–E08R 只读检查。

## 5. 交付物（归档 `Harness/changes/2026-12-20-v14-ont06/`）

- 六件套：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`；
- 专项：`fixture-load-cleanup.md`、`demo-script.md`、`order-clause-reconciliation.md`、`e-c-mapping.csv`、零写入证明（`evidence/`）、`gap-ticket.md`、`recovery-record.md`、`p1-10-handoff.md`、`p1-09-failed-samples.jsonl`、`fixtures/`（脱敏 PDF/Excel + 定位登记）、`tools/build_ont06_fixtures.py`、`README.md`；
- 证据：`evidence/` 下 9 个文件（fixture-truth / reconciliation / binding-gaps / identity-matrix / scope-switch-cache / cache-staleness / revocation-gap / zero-write-proof / timeout-proof）。

## 6. CI 基线

⚠️ **需重算 CI 基线**：新增 **3 个 integration 测试文件** ⇒ integration 分片按 `sort` 后下标 mod 4 切分 ⇒ 其后文件归属轮转。合并本批后由 B03/P0-06 **统一重算一次**（禁止分批）：
- `backend/app/tests/integration/test_v14_ont06_fixture_scope.py`
- `backend/app/tests/integration/test_v14_ont06_readonly.py`
- `backend/app/tests/integration/test_v14_ont06_cache_revocation.py`

（新增 unit 文件 `test_v14_ont06_fixture_truth.py` 走路径哈希分片，不需重算。）

## 7. 安全审查（自查）

- 触面：权限/目录/数据查询/只读证明；**未改生产安全边界/未放宽权限**；
- 行谓词仅用绑定值字面量（既有 `_parseRowPredicate` 白名单），未新增自由 SQL；
- 测试源库仅专用测试库 `thbi` schema，只读事务执行；未连生产/共享库；
- 无凭据/敏感正文入库；脱敏素材不含真实组织/供应商/订单；
- 探针证明零写服务/工作流/队列/外发；正常会话/审计增量已单列；
- **未解决风险（必须登记）**：撤权后 Copilot 历史旧答案仍可见（C07 缺口）——在修复前不得将受影响交付路径作为已修复/可启用依据。

## 8. 三项判定

| 项 | 判定 | 依据 |
|---|---|---|
| **能否交接** | ✅ **能** | 六件套 + 专项交付 + 证据 + 测试命令/退出码齐全；缺口/阻塞逐条登记，未伪造 |
| **能否验收** | ⚠️ **部分可提交（不可宣称全过）** | C01/C08/C09 可执行部分 PASS；C03/C04/C07/C10 缺口；C02/C05/C06/C11/C12 阻塞；G1/G2 未签署 |
| **是否可启用** | ❌ **不可启用生产** | P1-08/P1-09/G1/G2 前置未就绪；3 类缺口未修；本包未部署/未触碰生产；生产数字 unknown |

## 9. 提交

- `f6ab8fbe` `test(ont06): T01 采购固定真值 D1-D7 与三种身份访问范围`
- `d8e6546a` `test(ont06): T06 只读负例零写入 + T04/T05 缓存与撤权复验`
- `b87bd390` `refactor(ont06): 拆分共享夹具为 fixture/support 两模块（单文件 <= 800 行）`
- （本归档提交）六件套 + 专项交付 + 证据 + 脱敏素材
> 约定：代码先提交，档案后写；均在 `feat/v14-ont-06`，**未 push / 未开 PR / 未合并**。

## 10. 缺口修复线更新（2026-12-20，`../2026-12-20-v14-ont06-fix/`）

- **已复现缺口 1/2/3（C03/C04 口径、C10 缓存新鲜度、C07 撤权历史重验）已在
  `fix/v14-ont06-gaps` 修复**：提交 `fa2c88df`（query+cache）、`6c2a24ef`（C07）、`53202650`（SQL 构形拆分）；
  详情/验证/回退见 `../2026-12-20-v14-ont06-fix/{design,verification,rollback,tasks,summary}.md`。
- ONT-06 本包原有缺口登记按真值同步更新（详见修复线 `summary.md` §「ONT-06 变更」）：
  - `test_v14_ont06_fixture_scope.py`（A=2 行 60 / A+B=3 行 140 / D4 单列 / D7 排除）；
  - `test_v14_ont06_cache_revocation.py`（同日补收不清缓存可见；撤权历史隔离/拒绝，
    新增完全失权 403 用例；该文件用例由 3 增至 4）；
  - `test_v14_ont06_fixture_truth.py`（剩余缺口仅 `UNIT_GROUPING`）；
  - `_v14_ont06_fixture.py` 绑定列新增 `ORG_CODE`/`SOURCE_SYSTEM`/`ORDER_STATUS`/`RCV_DATE`；
  - `evidence/` 中 6 个证据文件重新生成（新值）；`timeout-proof.json` /
    `zero-write-proof.json` 保持原样未改。
- 本包原「是否可启用生产：❌」结论仍成立（P1-08/P1-09/G1/G2 未就绪；生产数字 `unknown`），
  但「3 类缺口未修」已被修复线关闭；C11 术语阻塞（`gap-ticket.md`）不受本线影响。

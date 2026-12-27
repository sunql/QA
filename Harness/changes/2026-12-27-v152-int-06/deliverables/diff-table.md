# INT-06 · 差异表（T01 交付物 · V1.5.2 增量）

**日期**：2026-12-27　**基线**：`a625768c`　**代码提交**：`adb7fff4`　**迁移 head**：`0233`（单头）
**口径**：逐项登记「已满足（复用）/ 缺证据（本轮补测）/ 缺能力（本轮最小修复）/ 外部阻塞」，并给出冻结样本与比较基线（沿用 V1.5.1 `2026-12-23-v15-int06/` 的 D-01～D-20 证据，仅列本轮增量与受影响项）。

## 0. 冻结样本与比较基线（与 B1 对齐）

| 项 | 值 |
|---|---|
| 快照 | `backend/app/tests/int06/snapshot.py`（方言中立数据只有一份；订单 18 行 / 收货 9 行 / 影子各 1 行） |
| 固定业务日 / 时区 / 单位 | `2026-12-14` / `Asia/Shanghai`（快照时刻固定 `+08:00`）/ 件（与 B1 `query-contract.json` 一致） |
| 场景 | 15 个（SQL 全由 `object_instance_query` 生产 builder 生成，含方言分叉） |
| 比较基线 | `deliverables/pg-reference-digests.json`（15 项 PG 实测摘要；本轮与 V1.5.1 逐项相等） |
| 记录表 | `deliverables/dialect-execution-record.csv`（3 方言 × 15 场景 = 45 行；新增 `runId` / `executionEnvironment` / `bindingType` 列） |
| 运行号 | PG `int06-v152-pg-20261227-01`；Oracle `int06-v152-oracle-pending-20261227`；MySQL `int06-v152-mysql-pending-20261227` |

## 1. 本轮增量差异（Δ 实测发现与修复）

| 编号 | 对照项 | 入口 / 调用链 | 已有证据（V1.5.1） | 本轮动作 | 状态 |
|---|---|---|---|---|---|
| V152-D-01 | `--dry-run` 文档化但未注册；env 配置未读取；MySQL/Oracle DSN 误传；MySQL DDL/DML 不提交 | `backend/scripts/int06_crossdb_drill.py`、`app/tests/int06/loader.py` | 无（旧脚本未实跑过 MySQL/Oracle 连接） | **需修改（已修 `adb7fff4`）**：注册 `--dry-run`；`INT06_DIALECT`/`INT06_DSN` 回落；`_parseDsn` 按驱动解析；MySQL `autocommit=True` + 非查询提交；错误退出码 2 | ✅ 已修（unit ×7 + 真实 MySQL 8.0.46 探测） |
| V152-D-02 | 装载无行数核对（「故意漏装一行」无前置闸） | `int06/loader.py::loadSnapshot` | V1.5.1 归档声称有核对、实现无 | **需修改（已补）**：`snapshotRowCounts` / `verifyLoadedSnapshot`；`loadSnapshot(verify=True)`；C01 漏行用例 | ✅ 已补（PG 实测） |
| V152-D-03 | C02 缺「月末」「午夜」样本 | `int06/snapshot.py` + 用例 | V1.5.1 仅有精度/日期边界/时区/空日期/空分母 | **仅补测**：E1 `ORDER_DATE=2026-11-30`（月末、摘要不变）；D2 午夜 `00:00+08` ⇒ UTC 前日 `16:00Z` | ✅ 已补（PG 实测） |
| V152-D-04 | T04/T05 超时/取消/池归还/行数上限无真实库证据 | `business_db_pool._SqlaAdapter.execute_read_only` | V1.5.1 全部 ⛔ 待验（仅 mock / KPI 单测） | **仅补测**：3 个真实 PG 集成节点 + 原始记录（执行前/拒绝时/恢复后） | ✅ PG 已实测；Oracle/MySQL 阻塞 |
| V152-D-05 | Oracle 实例不可达的实际响应 | `scripts/int06_crossdb_drill.py --dialect oracle` | 无（旧归档仅静态说明） | **登记**：实测 `DPY-6005 Connection refused`，exit 1，无 CSV 产出 | ⛔ 待验（实例阻塞） |
| V152-D-06 | MySQL 仅 `wms_demo` 只读演示源，无获准隔离夹具实例 | `qa-mysql-demo`（8.0.46） | 无 | **登记**：修复后 DSN 可连（`SELECT VERSION()`=8.0.46；可见库仅 `wms_demo`/`information_schema`/`performance_schema`；`harness_user` 仅 `wms_demo` 权限）；**未执行 `--load`** | ⛔ 待验（实例阻塞） |

## 2. 旧证据复用与受影响项（D-01～D-20 结论继承）

| 编号 | 事项 | 本轮结论 |
|---|---|---|
| D-01 | Oracle 12c 分页子句顺序（`OFFSET` 在 `FETCH FIRST` 前） | **沿用已修**（#296 `f9adb80d`，编译级断言已重跑） |
| D-02 | 三方言受控 SQL 结构等价 | **沿用通过**（编译级 25 用例含原 14 项，全部通过） |
| D-03 | 列类型映射 / DDL 列集一致 | **沿用通过**（编译级） |
| D-04 | 同一脱敏快照装载与回查 | PG ✅ 实测（本轮 CLI + 15 测例）；Oracle/MySQL ⛔ 阻塞 |
| D-05～D-15 | 真值锚点 / 空值 / 日期边界 / 时区 / 精度 / 冲销 / 聚合 / 分页 / 同名异 owner / 空分母 / 受限身份 | **沿用 PG 实测并重跑**；本轮加月末/午夜/漏行阻断后摘要仍逐项相等 |
| D-16 | 绑定参数类型推断 | ⛔ 待验（本轮对照的仍是 `literal-inline` 内联字面量；需实例 + 适配器层绑定轮次） |
| D-17 | 超时/取消/池归还/行数上限 | **PG 本轮已实测（C05 部分通过）**；Oracle/MySQL ⛔ 待验 |
| D-18 | 恢复（禁用不兼容方言入口 / 保留其他只读服务） | ✅ 本包零新增开关；回退面 = 既有逐入口开关（INT-01）；`rollback.md` |
| D-19 | 生产达成率口径（110/150 = 73.33%） | ⛔ 待生产负责人核定；不实现、不固化成断言 |
| D-20 | 标准语义识别 ≥95%（C06） | ⛔ 待验：缺 Oracle/MySQL 实例 + 未提供确认语义集；分母/识别率/错误题 `unknown`；**缺库不能算通过** |

## 3. 本轮实际改动（无生产代码改动）

| 类别 | 文件 | 说明 |
|---|---|---|
| 演练脚本（工具） | `backend/scripts/int06_crossdb_drill.py` | Δ-01/03 修复（`--dry-run`、env、DSN 解析、退出码） |
| 测试夹具 | `backend/app/tests/int06/loader.py` | 行数核对 + MySQL 执行器提交 |
| 测试夹具 | `backend/app/tests/int06/snapshot.py` | E1 月末 ORDER_DATE（摘要不变）+ 午夜锚点 |
| 测试 | `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` | 14 → 25 节点 |
| 测试 | `backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | 9 → 15 节点 |
| 归档/证据 | `Harness/changes/2026-12-27-v152-int-06/**` | 六件套 + deliverables（本表、CSV、resource-release、handover、raw） |
| **生产代码 / 迁移 / 开关** | — | **零改动** |

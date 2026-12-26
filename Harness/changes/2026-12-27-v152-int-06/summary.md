# B3 · INT-06 三库真实等价与资源释放 · Summary（V1.5.2 第 2 批）

- **日期**：2026-12-27
- **分支 / 提交**：`feat/v152-b3` @ `adb7fff4`（代码/测试，基线 `a625768c`）；归档随 `docs(int06)` 提交；**未 push、未开 PR、未合并、未动生产**
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/B_数据与语义/B3_INT-06_三库真实等价与资源释放.md`
- **沿用旧归档**：`Harness/changes/2026-12-23-v15-int06/`（V1.5.1 · PR #296 `f9adb80d`）——只引用与重跑，不改写旧证据
- **迁移 / 开关 / 生产代码**：**无 / 无 / 无**（head `0233` 单头）

## 1. 结论（分离判断）

| 判断 | 结论 | 说明 |
|---|---|---|
| **可合并** | 是（本地分支，待负责人推送/评审） | 零生产代码改动、零迁移、零开关；修改 5 个测试/工具文件；定向 40 passed + 邻接 149 passed；ruff / diff --check 通过 |
| **可联调** | 是（隔离契约已冻结） | `deliverables/handover-int06.md`（协议 `v152-int06-three-db-v1`）+ `dialect-execution-record.csv` + `pg-reference-digests.json` 已可交 B1 / A5 / 发布负责人；**回执待收** |
| **可验收** | **部分** | C01/C02/C03/C07/C08 本包侧通过；C04/C05/C09 **PG 真实通过、Oracle/MySQL 待验**；C06 阻塞待验（缺实例 + 确认语义集） |
| **可启用（生产）** | 否 | 未部署、未连生产、未签署；**缺 Oracle/MySQL 不得签三库等价或 G3 通过** |

## 2. 已复用（不改写已有功能）

- V1.5.1 INT-06 底座：方言中立快照、15 场景（SQL 全部由 `object_instance_query` 生产 builder 生成）、三驱动装载、`pg-reference-digests.json`、Oracle 12c 分页顺序修复（#296 已合入）。
- 真实 PG 真值世界（D1–D7 + PO06；2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件）与 `business_db_pool.execute_read_only`（只读事务 + SQL Guard + 数据访问守卫 + 超时/行数上限，未改）。
- INT-01（V1.5.2 第 1 批）契约与权限/依赖/逐入口回退证据：`test_v15_int_01_unified_semantic_query.py`（引用 B1 已合并重跑）；B1 `query-contract.json` / `boundary-diff.csv` 的同一业务日/时区/单位/D1–D7。
- P0-01 资产归属/异 owner 拒绝既有证据（未受影响，引用）。

## 3. 实际修改（`adb7fff4`）

1. **演练 CLI** `backend/scripts/int06_crossdb_drill.py`：注册文档化 `--dry-run`（Δ-01）；`INT06_DIALECT`/`INT06_DSN` 环境变量回落到配置（Δ-02，之前 45 行复跑命令全部不可执行）；`_parseDsn` 把 MySQL/Oracle URL 解析为驱动关键字参数（Δ-03，旧实现把 URL 当参数传）；配置错误退出码 2 且不回显密码；`--load` 自动行数核对；`--help` 列 env 与 DSN 形状。
2. **装载核对** `backend/app/tests/int06/loader.py`：`snapshotRowCounts` / `verifyLoadedSnapshot`（Δ-05）；MySQL 执行器 `autocommit` + 非查询提交（Δ-04）。
3. **快照补测** `backend/app/tests/int06/snapshot.py`：E1 `ORDER_DATE=2026-11-30`（月末，摘要列不含该列 ⇒ 15 摘要逐项不变）；D2 午夜锚点 `2026-12-13T16:00:00.000Z`（Δ-06）。
4. **测试**（无新增文件）：unit 14 → **25** 节点（+11）；integration 9 → **15** 节点（+6：漏行阻断、月末午夜、缺身份 fail-closed、超时复用、取消复用、行数上限+截断提示）。
5. **交付物**：`deliverables/dialect-execution-record.csv`（45 行，新增 `runId` / `executionEnvironment` / `bindingType`；PG 15 行 `PASS（PG 腿；缺 Oracle/MySQL 不签三库等价）`，两库 30 行 `待验`）、`deliverables/resource-release.md` + `resource-release-raw.txt`、`deliverables/diff-table.md`、`deliverables/handover-int06.md`、`deliverables/pg-reference-digests.json`、`pg-drill-run.{txt,csv}`、`dry-run-{oracle,mysql,postgresql}.txt`、`drill-help.txt`、`oracle-connect-failure.txt`、`mysql-demo-probe.txt`。

## 4. 验收结论（C01–C09 一行版；详见 `tasks.md` / `verification.md`）

- **C01 通过（PG）/ 待验（两库）**：漏装一行 ⇒ 行数核对抛错 + 摘要差异 + `_compare` 非零。
- **C02 通过（PG）/ 待验（两库）**：月末 E1、午夜 D2、空日期 D4、零分母、精度 10.50、日期边界、时区归一。
- **C03 通过（PG）/ 待验（两库）**：D1–D7 真值、冲销、关闭排除、同号跨组织、并列值分页无重漏。
- **C04 部分通过**：PG 缺身份 fail-closed + 影子异 owner 不串库；MySQL 仅演示源只读拒绝；Oracle 仅编译。
- **C05 部分通过**：PG 真实超时/中途取消后复用、无失控后台查询、池归还、`maxRows` + KPI `truncated` 提示；两库待验。
- **C06 待验（阻塞）**：无确认语义集 + 缺实例 ⇒ 分母/识别率/错误题 `unknown`；缺库不算通过。
- **C07 通过（本包侧 + PG）**：权限 403 / 依赖 `UNAVAILABLE`（引用 B1 已合并重跑）；缺 scope fail-closed；未知方言/缺 DSN exit 2；Oracle 不可达 exit 1 不伪造成功。
- **C08 通过（本包侧）**：零新增开关/零生产改动；INT-01 逐入口回退（引用 B1 已合并重跑）；`rollback.md`。
- **C09 部分通过（PG）/ 待验（两库）**：同一跨日/显式窗样本与空分母样本；缺实例只记待验。

## 5. 剩余阻塞 / 待验与复跑条件

| # | 事项 | 责任方 | 复跑 / 关闭条件 |
|---|---|---|---|
| 1 | Oracle 隔离实例 + 只读账号 + `INT06`/`INT06_OTHER` owner | 业务负责人 + DBA/运维 | 实例到位后 `INT06_DIALECT=oracle INT06_DSN=... python scripts/int06_crossdb_drill.py --load --emit-csv ... --compare .../pg-reference-digests.json`，15 场景摘要须与参照**逐项相等**；再按 `resource-release.md` §7 补超时/取消/行数/拒绝 |
| 2 | MySQL 隔离实例 + 只读/装载账号 + `int06`/`int06_other` 库 | 业务负责人 + DBA/运维 | 同上 `mysql://...`；**不得**使用只读演示源 `wms_demo` 代替装配 |
| 3 | 绑定参数类型推断（D-16） | 本包 + 适配器负责人 | 实例到位后在适配器层补一轮带绑定参数的对照（当前仅 `literal-inline`） |
| 4 | 标准语义识别 ≥95%（C06） | A 线 + 本包 | 提供确认语义集 + 三库实例后按题逐条对照；列出分母/错误题/识别率/与 95% 差距；**缺库不能算通过** |
| 5 | 生产达成率口径（110/150 = 73.33%） | 生产负责人 | 核定超产/零计划/返工/单位/时区规则后另开；本包不实现、不代签 |
| 6 | Oracle 11g 不适用 | 发布负责人 | 当前仅 12c+ `OFFSET/FETCH`；11g 需另开 `ROWNUM` 方言分支 |
| 7 | 跨包回执（B1 / A5 / 发布负责人） | 接收方 | 收到反馈成功/拒绝回执后回填 `summary.md` §6 |
| 8 | 既有 integration 文件节点数变化后的 CI 汇总计数 | B5（INT-08） | 冻结候选时按实际重算（9 → 15）；本包不调分片/不降覆盖率 |
| 9 | G1–G5 签署 / 生产启用 | 各关口责任人 | 本包不触碰生产、不代签；**不得**据本包签三库等价或 G3 通过 |

**缺件单列（不降级验收标准）**：①缺实例：Oracle、MySQL 获准隔离实例；②缺身份：获准只读业务账号（Oracle / MySQL 均无；PG 本轮用隔离测试库夹具 owner `qa_user`，非生产只读角色）；③缺批准记录：业务负责人/DBA 对隔离实例、夹具装载与只读账号的授权批准（本包未获授权，未在生产运行装载脚本）。

## 6. 下游接收人与回执

| 接收方 | 交付物 | 回执状态 |
|---|---|---|
| **B1（INT-01）** | `dialect-execution-record.csv`、`pg-reference-digests.json`、`handover-int06.md`（同固定业务日 `2026-12-14` / `Asia/Shanghai` / 件 / D1–D7） | 已交，**待回执** |
| **A5（INT-03）** | `dialect-execution-record.csv`、`resource-release.md`、`handover-int06.md` | 已交，**待回执** |
| **发布负责人（G3）** | 同上 + `diff-table.md`；G3 结论仅部分证据（PG 腿 + 编译级；Oracle/MySQL 待验） | 已交，**待回执** |
| **B5（INT-08）** | 新增测试节点汇总（`tasks.md` §3；未新增文件，既有 integration 9 → 15） | 已登记，**待重算** |

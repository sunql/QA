# INT-06 · 逐库对照运行手册 + 记录表（待实例到位后执行）

> ⚠️ **当前状态**：**本机无 Oracle / MySQL 获准隔离实例** ⇒ 下面两库只到
> **「编译通过、运行待验」**。**不得**用 PG 结果顶替三库对照，也**不得**据此
> 宣布 C06（标准语义识别 ≥95%）通过。

## 0. 前置条件（三库都必须满足）

| 项 | 要求 | 责任人 | 当前状态 |
|---|---|---|---|
| 隔离实例 | Oracle 12c+ / MySQL 8.0 / PostgreSQL 14+，**与生产隔离** | 业务负责人 + 运维 | **缺**（阻塞） |
| 只读账号 | 只读业务账号 + 建表权限（**仅**在隔离 schema） | 运维 | **缺**（阻塞） |
| Oracle owner | `INT06` / `INT06_OTHER` 两个 owner 已建 | DBA | **缺**（阻塞） |
| 快照基线 | `backend/app/tests/int06/{snapshot,ddl,scenarios}.py` 与本档记录表同一版 | 本包（已交付） | ✅ |

**安全红线**

- 演练脚本会 **DROP 同名表** ⇒ **只许在隔离实例跑**；严禁对生产库执行；
- 采购只读：**不催交、不审批、不建任务、不发消息、不写 ERP/SRM**；
- 日志 / 记录表**不得**含连接串、密码、真实业务数据（本快照为脱敏合成数据）。

## 1. 装载 + 对照（三库同一套命令）

```bash
cd backend
# ① 先看该方言将要执行的语句（不连库）
python scripts/int06_crossdb_drill.py --dialect oracle | less

# ② 装载快照并跑全部场景（⚠️ 会 DROP 同名表 ⇒ 仅隔离实例）
INT06_DIALECT=oracle \
INT06_DSN=oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc> \
python scripts/int06_crossdb_drill.py --load \
  --emit-csv /tmp/int06_oracle.csv \
  --compare ../Harness/changes/2026-12-23-v15-int06/deliverables/pg-reference-digests.json

# MySQL / PostgreSQL 同理，只换 INT06_DIALECT 与 INT06_DSN
```

**退出码**：0 = 全部场景摘要与 PG 参照一致；1 = 存在不一致（逐条看 CSV 的
`status=match|mismatch`）；2 = 参数缺失。

## 2. 逐场景判据（记录表 = `deliverables/dialect-execution-record.csv`）

| 场景 | 判据 | 覆盖 |
|---|---|---|
| `summary_A` | 1 行；`UNIT=件`；`OPEN_LINES=4`；`OPEN_QTY=120.00`；`OVERDUE_LINES=2`；`OVERDUE_QTY=60.00`；`MISSING_DATE_LINES=1`；`EXCLUDED_ROWS=1` | C01/C03 |
| `count_A` | `TOTAL_ROWS=4` | C03 |
| `lines_A_overdue` | 行键 `A:PO01:10, A:PO04:10`；未交 30+30；D6 净收 50.00（冲销 −10） | C03/C09 |
| `lines_JIA_overdue` | 行键 `A:PO01:10`；未交 30.00 | C03 |
| `lines_AB_overdue` | 行键 `B:PO01:10, A:PO01:10, A:PO04:10`；未交 140.00 | C03/C04 |
| `summary_EMPTY` / `count_EMPTY` | 0 行 / `TOTAL_ROWS=0`（**空 ≠ 0%**） | C09 |
| `summary_Z_default` | `OPEN_LINES=8`；`OPEN_QTY=181.15` | C02 |
| `summary_Z_window` | `OPEN_LINES=7`；`OPEN_QTY=174.15` | C02 |
| `lines_Z_page1..4` | 4 页**无重复无漏行**，合计 8 个行键；并列值组 `Z:PO12:10 / PO13:10 / PO14:10` **跨页** | C03 |
| `instants` | `PO17` 的 `PROMISE_TS` 归一为 `2026-12-13T23:00:00.000Z`（本地 12-14 07:00+08 ⇒ **UTC 日期差一天**） | C02 |
| `shadow_rows` | `SHADOW_ROWS=1`（同名异 owner 已装载），且 `summary_A` 仍为 120.00 ⇒ **不串库** | C04 |

**跨库相等性判据**：每个场景的 `digest` 必须与
`deliverables/pg-reference-digests.json` **逐项相等**；任一不等即归因到该库/方言，
**不得**改期望值迁就实现（期望值由业务真值锚点 `snapshot.TRUTH_ANCHORS` 决定）。

## 3. 逐库记录表模板（每跑完一库追加一份）

```
库：<oracle|mysql|postgresql>            实例：<host:port/service>（脱敏）
执行人：            执行时间：            快照版本：<git sha>
命令：<完整命令（凭据以 <pwd> 占位）>    退出码：<0|1>
场景数：15   与参照一致：<n>   不一致：<n>
差异条目（场景 / 期望 / 实测 / 归因 / 下一步）：
  - <scenario>：期望 <...>；实测 <...>；归因 <方言|数据|权限|连接>；下一步 <...>
结论：PASS | FAIL | 待验
```

## 4. 恢复记录模板（每次演练后必填）

```
恢复人：            恢复时间：
① 清理演练对象：<DROP 的 schema/表清单>          结果：<ok|failed>
② 恢复原状校验：<业务查询/对象数与演练前对比>      结果：<一致|差异>
③ 权限与审计：<演练账号授权是否回撤>              结果：<已回撤|保留（原因）>
④ 副作用登记：<是否有业务写入/消息/任务>          结果：<无|有（明细）>
⑤ 快照一致性：<再跑一次 PG 参照摘要是否仍相等>    结果：<相等|不等>
```

> ⚠️ 演练**不写业务库**（只建 / 删自己的对照表）⇒ 业务侧副作用应为「无」；
> 若出现副作用 ⇒ 立即停止并登记（对应 C07「不把未知状态当作成功」）。

## 5. 已知限制（必须随结论一起交付）

| 限制 | 影响 | 复跑条件 |
|---|---|---|
| 无 Oracle / MySQL 实例 | 两库结论只能「编译通过、运行待验」 | 拿到获准实例后按 §1 跑 |
| **绑定参数类型推断**未对照 | 本包对照的是**字面量内联**的受控 SQL（生产 builder 口径）；驱动层绑定参数的类型推断未验 | 实例到位后在适配器层补一轮 |
| **小数中点舍入**未覆盖 | 夹具避开中点（10.554 / 0.054）；`10.555` 这类中点在三库可能不同 | 实例到位后补中点样本 |
| Oracle **11g** 不支持 `OFFSET/FETCH` | 本包按 **12c+** 生成（`OFFSET m ROWS FETCH FIRST n ROWS ONLY`）；11g 需 `ROWNUM` 改写 | 若目标是 11g ⇒ 需另开一条方言分支 |
| **生产达成率口径**未实现 | 任务书 §4 的 110/150 = 73.33% 明确是「演练假设，正式采用前由生产负责人核定」⇒ 本包**不实现**、不固化断言 | 生产负责人核定后另开 |
| **≥95% 语义识别率**未评估 | 运行时评估依赖实例与确认语义集 | 实例到位 + 确认题集到位后另跑 |

# INT-06 · Oracle、MySQL、PostgreSQL 三库执行对照 · 总结

```
工作包  INT-06（V1.5.1 · B_数据与语义 · 第 2 批 · P0）
基线    origin/main 8d4cd0bd
分支    feat/v15-int06（工作区 .worktrees/v152-e；**未 push、未开 PR、未合并**）
性质    **等价夹具 + 编译级对照 + 逐库运行手册**（真实三库实测**缺实例**）
结论    **可交接 / 部分可验收**；**不可**宣布「三库执行对照通过」或 G3 通过
```

## 1. 一句话结论

同一份脱敏快照与同一份**生产 SQL 构形**已就位：**PostgreSQL 腿真实实测通过**
（15 场景、9 个集成用例、逐条对齐 D1～D7 真值）；**Oracle / MySQL 腿只到
「编译通过、运行待验」**（**无获准实例** ⇒ 不用 PG 结果顶替）。

## 2. 三个关键发现

| # | 发现 | 处置 |
|---|---|---|
| 1 | **Oracle 12c 分页子句顺序非法**：既有实现产出 `FETCH FIRST n ROWS ONLY OFFSET m` ⇒ **ORA-00907**（Oracle 12c 的 `row_limiting_clause` 固定为 `[offset_clause] [fetch_clause]`）⇒ **任何带 offset 的分页查询在 Oracle 上必炸** | ✅ **已修**（先写失败测试再最小修复）：`OFFSET m ROWS FETCH FIRST n ROWS ONLY`。影响面仅「oracle + offset>0」分支（修复前该分支必炸 ⇒ 严格改进） |
| 2 | **三库方言的「同一份 SQL」此前无任何等价性断言** ⇒ 结构漂移不可见 | ✅ **仅补测**：方言碎片归一后，三库的 summary / count / lines SQL **逐字相同** |
| 3 | **无「同一快照可装载到三库」的底座** ⇒ 三库对照此前无法起步 | ✅ **新建**：方言中立快照 + 列类型映射 + 三驱动装载/回查 + 摘要参照（PG 腿实测） |

## 3. 交付物

| 类别 | 路径 | 说明 |
|---|---|---|
| 夹具 | `backend/app/tests/int06/snapshot.py` | 方言中立数据 + 真值锚点 + 归一化/摘要 |
| 夹具 | `backend/app/tests/int06/ddl.py` | 列类型映射 + 三库 DDL/DML 生成 |
| 夹具 | `backend/app/tests/int06/scenarios.py` | 15 个对照场景（SQL **全部**由生产 builder 生成） |
| 夹具 | `backend/app/tests/int06/loader.py` | asyncpg / aiomysql / oracledb 三驱动适配 |
| 单测 | `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` | **14 用例**（编译级，无库） |
| 集成 | `backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | **9 用例**（真实 PG） |
| CLI | `backend/scripts/int06_crossdb_drill.py` | 逐库演练（`--dry-run` / `--load` / `--emit-csv` / `--compare`） |
| 归档 | `Harness/changes/2026-12-23-v15-int06/**` | 六件套 + 5 份交付物 |

**交付物（deliverables）**

- `crossdb-runbook.md` —— 逐库对照运行手册 + 记录表 + 恢复记录模板 + 已知限制
- `dialect-execution-record.csv` —— **45 行**（3 方言 × 15 场景）；PG 行 `PASS`，
  Oracle / MySQL 行 `待验（编译通过、运行待验）` + 未执行原因 + 复跑命令
- `column-type-mapping.md` —— 列类型映射 + 三个跨库语义陷阱
- `diff-table.md` —— 差异表 D-01 ～ D-20（已有证据 / 仅补测 / 需修改 / 外部阻塞）
- `pg-reference-digests.json` —— PG 腿实测摘要（15 项）⇒ 两库腿的比对基准

## 4. 测试结果

| 套件 | 结果 | 退出码 |
|---|---|---|
| 本包 unit（编译级对照） | **14 passed** | 0 |
| 本包 integration（真实 PG） | **9 passed** | 0 |
| 方言相关回归（6 个文件） | **114 passed** | 0 |
| INT-01 API 链路回归 | **9 passed** | 0 |
| `ruff check` / `git diff --check` | 通过 / 无输出 | 0 |

**未跑**：全量套件（配额 + 执行体纪律）；Oracle / MySQL 实例测试（**无实例**）。

## 5. 提交

见本档生成时的 `git log`（本地提交，conventional commits，中文；**未 push**）。

## 6. 阻塞（责任人 / 复跑条件）

| 编号 | 阻塞 | 责任人 | 复跑条件 |
|---|---|---|---|
| B-01 | Oracle 隔离实例 + 只读账号 + `INT06`/`INT06_OTHER` owner | 业务负责人 + 运维 | 到位后 `--dialect oracle`，摘要须与 PG 参照**逐项相等** |
| B-02 | MySQL 隔离实例 + 只读账号 | 业务负责人 + 运维 | 同上 `--dialect mysql` |
| B-03 | 绑定参数类型推断对照 | 本包 + 适配器负责人 | 实例到位后在适配器层补一轮 |
| B-04 | 超时 / 取消 / 连接释放 / 行数上限（C05） | 本包 + 适配器负责人 | 实例 + 慢查询样本 |
| B-05 | 标准语义识别 ≥95%（C06） | A 线 + 本包 | 实例 + 确认语义集；**缺库不算通过** |
| B-06 | 生产达成率口径核定（110/150 = 73.33% 明确是「演练假设」） | 生产负责人 | 核定后另开工作包（**本包不代签**） |

## 7. 交接与自评

| 对象 | 交付 | 状态 |
|---|---|---|
| **A 线** | 快照 + 逐库记录表（接 G3 失败题） | 已交，**回执待收** |
| **D 线** | 逐库报告（记录表 + 手册 + 摘要参照） | 已交，**回执待收** |
| **INT-08** | 新增 1 个 integration 文件 ⇒ **需重算 CI 基线**（文件清单见 verification.md §5） | 已登记 |

**纪律自评**：零迁移 · 零新增开关 · 零生产触碰 · 零 G1–G5 代签 · 三库实测结论
一律标「待验」· 未知数字写 `unknown` / 不写零 · 测试未跑与跳过项单列（§4）。

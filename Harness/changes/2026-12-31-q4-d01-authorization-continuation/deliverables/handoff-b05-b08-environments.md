# 交接 · Q4-B05（三库语义集与只读环境准备）与 Q4-B08（四组性能资源与恢复预检）

来源：Q4-D01｜日期 2026-12-31｜候选 `d9d1ffcd`
本包只做**只读环境核对**，不连生产业务库、不执行写动作、不猜口令。原始输出见 `evidence/03-datasource-probe.log`。

---

## 1　B05：三库只读环境现状（2026-12-31 实测）

### 1.1 已登记的数据源（`data_source` 8 条，只读导出，不含任何口令字段）

| id | 名称 | 类型 | 地址 | 库 | 登记账号 | 启用 | 默认 | 版本 |
|---|---|---|---|---|---|---|---|---|
| 1 | THBI Oracle | oracle | 192.168.205.70:1521 | X3V71ORA | `THBI` | 是 | **是** | 19c |
| 2 | localmysql | mysql | host.docker.internal:3306 | srm | `root` | 否 | 否 | — |
| 3 | smoke | postgresql | h:5432 | d | `u` | 否 | 否 | — |
| 4 | recall-probe | postgresql | localhost:5432 | qa_metadata | `qa_user` | 否 | 否 | — |
| 5 | phase13_realdata_pg | postgresql | localhost:5433 | **qa_business** | `qa_user` | 是 | 否 | — |
| 9 | asset-demo-mysql | mysql | host.docker.internal:3306 | asset_demo | `root` | 是 | 否 | 8.0.46 |
| 10 | SRM-TH-01 | mysql | 10.10.101.55:3306 | srm_company_taihong | `mdm_sync` | 是 | 否 | 8.0.34 |
| 11 | LQ-Supply | oracle | 10.179.1.81:1522 | ORCLPDB | `lc019999` | 是 | 否 | 12c+ |

### 1.2 端口可达性（`nc -z -G 3`，只做 TCP 可达，不做认证）

| 地址 | 结果 |
|---|---|
| 127.0.0.1:3306（本地 demo MySQL） | **OPEN** |
| 127.0.0.1:1521（R19 预期本地 Oracle 实例） | **CLOSED** |
| 192.168.205.70:1521（THBI Oracle） | **OPEN** |
| 10.10.101.55:3306（SRM-TH-01 MySQL） | **OPEN** |
| 10.179.1.81:1522（LQ-Supply Oracle） | **CLOSED / 不可达** |
| 127.0.0.1:19530（Milvus）/ 9000（MinIO）/ 5433 / 5434 | 均 OPEN |

### 1.3 逐库结论（对应 R19 的 45 例 = 每库 15 例）

| 库 | R19 记录状态 | 本轮事实 | 结论 |
|---|---|---|---|
| **PostgreSQL** | 15 行 `executed=yes / ok`（`dialect-execution-record.csv`） | 5433 上的 `qa_business` 有 `business` 模式 3 张表：`PORDER` 19 行 / `PORDERQ` 14 行 / `BPSUPPLIER` 5 行（本包只读 SELECT 复核） | PG 参照**可用**；是否可作本轮**正式**参照源仍需业务 + 发布负责人书面确认（`B4/B05-PG`，待补） |
| **Oracle** | 15 行 `not_executed` | 本机 1521 关闭；两个已登记 Oracle 源一个端口通但**不是 R19 获准实例**、一个不可达；登记账号 `THBI` / `lc019999` **不是最小权限只读** | **硬阻断**（`B4/B05-ORA`）：需 DBA 提供获准隔离实例 + 只读/装载账号，发布负责人裁 Oracle 11g 适用性 |
| **MySQL** | 15 行 `not_executed` | SRM-TH-01 端口通但登记账号 `mdm_sync` 非只读；本地 demo `wms_demo` 的 `qa_readonly` 口令**未随包交付**——本包**不猜口令、不试口令**，故只读账号连通性**待验** | **硬阻断**（`B4/B05-MYSQL`）：需 DBA 开只读最小权限账号并经环境变量注入 |

> 补充事实（D01 隔离库遗留）：`qa_metadata_test_d01` 已不存在；本地 MySQL demo 的 `d01_mysql_demo_ro` 数据源登记与 `qa_readonly` 账号口令属于该隔离环境，**不可直接复用于正式验收**。

### 1.4 300 题侧（B06 同源）

`Harness/changes/2026-12-27-v152-r19/semantic-accuracy.csv` 的 9 行 summary 全部为 `unknown`：分母、识别数、正确数、准确率、达标差**全为 unknown**。
⇒ **不是 0，也不是通过**；300 题批准语义集未提供（A-07，审批项 `B4/B05-300`）。

---

## 2　B08：四组性能资源与恢复窗口现状

| 项 | 本轮实测 | 结论 |
|---|---|---|
| 独立实例配额 | 本包未分配任何独立实例；本包专用库 `qa_metadata_test_q4d01`（5434，187 张表）只覆盖 **1 套**；主机另有 5433（共享，只读）、19530（Milvus）、9000（MinIO） | **硬阻断**（`B5/B08-QUOTA`）：需环境方按 resource-plan 分配 4 套独立端口/库/开关指纹 |
| 恢复窗口 / 快照 / 回滚授权 | 本轮未取得任何授权登记；`Harness/changes/2026-12-27-v152-r18/恢复对账.md` 仍为计划态 | **硬阻断**（`B5/B08-RESTORE`）：需发布负责人 + 运维授权独立恢复窗口 |
| 12 键唯一性与顺序 | 未复核（资源未到位，键依赖实例分配） | **待补**（`B5/B08-KEYS`） |

**不批的后果**：B07 的 12 份性能记录会共用同一套资源 ⇒ 记录互相污染，性能与恢复结论不可用，G1/G5 阻断。

---

## 3　B05 / B08 现在就能做的（不依赖批准）

- 用 `--help` 与只读探针核对脚本与参数；对**已获准**的小样本做最小预检。
- PG 参照侧：仅读 `business` 模式 3 表做夹具口径核对（不写夹具，除非获准）。
- 端口可达性登记（如上表），把「不可达」与「未授权」区分开写。

## 4　B05 / B08 不能做的

- 连生产业务库做写动作或装载夹具（不属本批授权）。
- 把「端口通」写成「获准可用」；把 demo 库当 R19 实例。
- 用一次短预检替代 12 份正式性能记录或恢复演练。

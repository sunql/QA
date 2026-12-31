# 交接 · Q4-B03（授权快照、真实角色与检索分母对账）

来源：Q4-D01｜日期 2026-12-31｜候选 `d9d1ffcd`｜共享库只读 SELECT（`qa_metadata@localhost:5433`，head 0235）
本交接只提供**授权矩阵与失败清单的原始事实**，B03 的最终判断（应见已见 / 应见未见 / 不应见却可见）由 B03 出。

---

## 1　「真实角色」是什么（5433 现状）

| 项 | 实测值 | 来源 |
|---|---|---|
| `roles` 行数 | **2**（`admin` id=1、`user` id=36） | `artifacts/real-roles.csv` |
| `users` 行数 | 15（全部 enabled）；其中 4 个**无任何角色**：`nouser`、`smoke_p4`、`test_onboard`、`wf_submitter` | `artifacts/authz-snapshot.json` |
| `user_roles` | 11 行 | 同上 |
| `user_organizations` | 12 行（`adminuser` 有 4 个组织） | 同上 |
| `l3_acl` | **0 行** | 同上 |
| `users.restricted_access=true` | **0 人** | 同上 |
| `agent_schedule` | **0 行**（历史坑「发版后须补 `agent_schedule.user_id`」在当前库**无对象可补**，该坑本轮不成立） | `evidence/03-datasource-probe.log` |
| `permission_grant` | 96 行（主体为 USER/ROLE/ORGANIZATION 的菜单授权） | `artifacts/authz-snapshot.json` |
| `data_permission_grant` | 54 行，3 个主体（见下） | `artifacts/authz-table-grants.csv` |

**数据表授权主体（同一数据源 id=1）**

| 主体 | 授权表数 | 建模 scope 20 张中被授权 | 未被授权的 scope 表 |
|---|---:|---:|---|
| `ROLE admin`（table_name IS NULL ⇒ **全表**） | 全表 | 20/20 | — |
| `ROLE user`（普通用户） | 36 | **14/20** | `DIM_DATE`、`DWD_ARRIVAL_NOTICE_LINE`、`DWD_CARRIER`、`DWD_COST_REDUCE_INV_DTL`、`DWD_COST_REDUCE_RCV_DTL`、`DWD_CUSTOMER` |
| `USER CG004`（采购CG004） | 17 | 6/20 | 其余 14 张 |

**与 D01 隔离快照的差异（这是 B03 要消解的核心口径差）**

- D01（2026-12-29）快照口径：6 个**合成身份**（`d01_admin_a`/`d01_admin_b`/`d01_buyer_proc`/`d01_legal_proc`/`d01_user_plain`/`d01_reviewer_b`）＋ 4 个**自定义角色码**（`d01_buyer_proc`/`d01_legal_proc`/`d01_user_plain`/`d01_reviewer`），组织 `d01_org_*`，只在隔离库 `qa_metadata_test_d01` 内存在。
- 真实库口径：**没有任何 d01_* 身份或角色码**；业务签核所需的五类角色（采购业务 / 法务合同 / 安全权限 / 数据口径 / 会话产品）**在平台上不存在可登录身份**。
- ⇒ **D01 快照不能当真实授权用**。B03 应以 5433 快照为「真实」，把 D01 快照降级为「历史隔离参考」。

**给 B03 的口径建议（待 B03 裁决后生效）**：正式评测身份只有两个候选——`admin`（全表 + 全密级）与 `user`（14/20 表 + 仅 L0/L1）。二者对同一份候选的可见集合**不同**，分母因此不同，必须先定身份再算分母。

---

## 2　候选可见性（同粒度、同域，可直接判读）

建模运行 `modeling_run#1`（`created_by=admin`，`prompt_version=ont08-modeling-v2`，`model_version=deepseek-chat`，2026-12-26）有 16 条候选，其 `source_refs` 覆盖 10 张授权快照内的表：

| 候选引用表 | 在建模 scope 内 | 授权主体 |
|---|---|---|
| ADS_COST_REDUCE_MONTHLY / DWD_ARRIVAL_NOTICE / DWD_GOODS_RECEIPT | 是 | admin + user |
| DIM_FACILITY / DIM_IMATERIAL / DIM_SUPPLIER / DWD_COST_REDUCE_DTL | 是 | admin + user + CG004 |
| **DIM_DATE / DWD_ARRIVAL_NOTICE_LINE / DWD_COST_REDUCE_INV_DTL** | 是 | **仅 admin** |

⇒ 以 `user` 身份评测时，10 张候选表里有 3 张**不可见** ⇒ 候选覆盖率随身份漂移。这是 B03「检索分母」的第一个可核对差异项，**不得**用 admin 身份跑完再声称普通身份覆盖（对应审批项 `B3/B03-CAND-VIS`）。

---

## 3　O-14 对账（按 D01-R 口径：分维度比对，禁止跨粒度相减）

`artifacts/o14-granularity.json` / `artifacts/o14-truth-vs-snapshot.csv`。本包**不重复** B02 的「11 vs 868 ⇒ 未对齐」结论句式，改为按维度拆开：

| 维度 | 真值侧 | 授权快照侧 | 判定 |
|---|---|---|---|
| **数据域** | 采购三表夹具域 `T_PO` / `T_PO_ITEM` / `T_SUPPLIER` | DW 域 `source_id=1` 快照 #7 ∩ run#1 的 20 表 | **表级重叠 = 0** ⇒ 两个宇宙，不可相减 |
| **表级** | 3 张目标表 | 20 张 | 3 张**均不在**授权快照内（`inAuthorizedSnapshot=NO`） |
| **列级** | 6 条 PROPERTY → (类→真值表, 列令牌) | 848 列 | 4 条**仅列名碰撞**（PO_NO / SUPPLIER_CODE / ITEM_CODE 出现在 DW 表上，但**不是**真值那张表）→ 记 `NOT_COVERED_NAME_COLLISION` 并**排除**；2 条（ORDER_DATE / QUANTITY）在快照中**不存在** → `NOT_PRESENT` |
| **外键** | 0 条 RELATION 条目 | 0 条外键（快照文件 FK 为 0） | 两侧同为 0 ⇒ **外键不是本次缺口**（可核对） |
| **角色** | 真值条目**无**角色维度 | 快照**无**角色维度 | **不可核对**（两侧都无该维度） |
| **版本** | `proc-truth-v1` | 快照 `schema_hash=08d8c881…`、captured 2026-12-25；run `ont08-modeling-v2` / `deepseek-chat` | 各侧可追溯，但**不在同一版本轴** ⇒ 不可跨版相减 |
| **候选 vs 授权快照**（同粒度同域，唯一可作覆盖率的比较） | 16 候选 / 10 表 / 9 列 | 20 表 / 848 列 | 覆盖 **10/20 表、9/848 列**；未覆盖 10 表 / 839 列 |

**因此 O-14 的准确表述是**：*建模漏报分母目前只能对着 11 条采购夹具真值计算，而该真值集与授权快照属**不同数据域且表级零重叠**；因此无法把「真值口径的漏报」表述为「授权快照口径的漏报」。*
**不是**「868 项里漏了 839 列」——那是跨粒度相减，本包明确拒绝。
**解除条件**：业务建模人员 + C4 交付一份**版本化真值名册**（覆盖授权快照的表/列/外键/规则/指标，并写明纳入/排除依据），注入 `modeling_baseline.buildBaseline(truth=...)` 后重算（对应 `B3/B03-O14`）。

---

## 4　B03 可以直接复用的产物

- `artifacts/authz-snapshot.json`（角色、用户、授权、应用、规则、发布、模型、文档目录一览，均不含凭据字段）
- `artifacts/authz-table-grants.csv`（逐表授权 + 是否在建模 scope 内）
- `artifacts/real-roles.csv`（角色 → 绑定用户）
- `artifacts/o14-granularity.json` / `artifacts/o14-truth-vs-snapshot.csv`
- 复跑命令（只读，口令走环境变量）：
  ```
  cd backend
  DATABASE_URL="postgresql+asyncpg://$USER:$PW@localhost:5434/qa_metadata_test_q4d01" \
  D01_SHARED_PG_URL="postgresql+asyncpg://$USER:$PW@localhost:5433/qa_metadata" \
  .venv/bin/python ../Harness/changes/2026-12-31-q4-d01-authorization-continuation/tools/q4d01_reconcile.py \
    --out-dir ../Harness/changes/2026-12-31-q4-d01-authorization-continuation/artifacts
  ```
  工具内置护栏：连接目标必须是回环 `5433/qa_metadata`，否则拒绝执行。

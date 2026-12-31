# Q4-D03 · verification ｜ L2 真实建模与规则联验准备

**候选**：`84167252` ｜ **分支**：`feat/q4-d03-l2-modeling-prep` ｜ **日期**：2026-12-31
**性质**：**准备与核对**。本文件记录**核对动作与读数**，**不含业务 PASS**。

---

## 1　环境与分支核对（05 表「实际 SHA 与镜像」栏）

| 命令 | 输出 | 退出码 |
|---|---|---:|
| `git status --short` | （空） | 0 |
| `git rev-parse HEAD` | `84167252972da724d04ee12684adc4aa5e906a82` | 0 |
| `git log -1 --oneline` | `84167252 docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）` | 0 |
| `git branch --show-current` | `feat/q4-d03-l2-modeling-prep` | 0 |

**镜像**：无。本包**不构建镜像**（不改产品、不部署）。

## 2　数据库只读核对（5433 共享库 / 5434 本包隔离库）

### 2.1 命令

```bash
# 探针（只读 SELECT；口令走环境变量，不落盘）
cd backend
Q4D03_DB_PASSWORD=<不落盘> \
  ../Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/tools/q4d03_probe.py
# → stdout 重定向到 artifacts/db-facts-probe.json
```

退出码 **0**；`artifacts/db-facts-probe.json` 中 **无 `errors` 键**（即所有查询均成功，无被吞掉的异常）。
日志：`evidence/02-db-facts-probe.log`。

**可复现性复核**（第二次独立执行）：

```
$ cd backend && Q4D03_DB_PASSWORD=<不落盘> .venv/bin/python \
    ../Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/tools/q4d03_probe.py
EXIT=0
$ diff <(第二次输出) <(artifacts/db-facts-probe.json)
REPRODUCIBLE: identical
```

⇒ 两次独立执行读数**逐字一致**（两个目标库全字段）。

### 2.2 读数摘要（全部可在 JSON 中按键复核）

| 键 | 5434（本包隔离库） | 5433（共享库，dev/prod 同库） |
|---|---|---|
| `alembic_version` | **0235** | **0235** |
| `public_table_count` | 187 | **193** |
| `business_rule_set_rows` | **0** | **0** |
| `semantic_release` | 0 行 | **9 行**（3 ACTIVE / 2 DRAFT / 1 VALIDATED / 3 ARCHIVED） |
| `semantic_release_columns` | 同上 | **13 列，无 `approved_by` / `published_by` / `approved_at`** |
| `business_rule_set_columns` | 19 列 | **19 列，含 `approved_by` / `published_by` / `approved_at` / `approved_digest` / `effective_from` / `effective_to`** |
| `approval_task_count` | 0 | **24** |
| `approval_task_subject_types` | 空 | **`workflow_instance` × 24**（1 种）⇒ 不是业务规则审批 |
| `roles` | 2 行 | **2 行**：`admin`(1) / `user`(36) |
| `user_roles` | — | **admin × 6**（admin / adminuser / smoke4a_admin / smoke4a_reviewer / smoke_v12 / sunql）＋ **user × 5**（CG004 / demo_data / demo_finance / demo_procurement / demo_quality） |
| `l3_acl_rows` | **0** | **0** |
| `restricted_access_users` | 空 | **空**（15 个账号全 false） |
| `modeling_run` | 空 | **1 行**：id=1、SUCCEEDED、admin、2026-12-26、model=`deepseek-chat`、**prompt=`ont08-modeling-v2`**、source_ids=[1]、scope **20 表** |
| `modeling_candidate_status` | 空 | **`PROPOSED` × 16** |
| `modeling_candidates` | 空 | 16 条（#16 = `rule:UNIT_MISMATCH_CHECK`，**payload 有 definition**；其余 15 条 RULE 以外） |
| `metadata_snapshot_7` | — | id=7、source_id=1、schema_hash=`08d8c881…`、captured 2026-12-25 |
| `scope_grants` | — | scope 20 表中 **14 张**授权给 role=user；**6 张**无授权：DIM_DATE / DWD_ARRIVAL_NOTICE_LINE / DWD_CARRIER / DWD_COST_REDUCE_INV_DTL / DWD_COST_REDUCE_RCV_DTL / DWD_CUSTOMER |
| `business_object` | 0 行 | **10 行**，`published_release_id` **全 NULL** |
| `business_object_release_publication_rows` | 0 | **0** ⇒ 10 个对象 `publishStatus` 全部「未知」 |
| `document_catalog_levels` | 空 | **L1=49 / L2=15 / L3=11**（75 行） |
| `document_catalog_l2_l3` | 空 | id=288 博远机械采购合同 **L2** / id=289 华信实业采购合同 **L3**（均 ACTIVE） |
| `knowledge_draft_change_rows` | 0 | **0** ⇒ 无任何真实草稿键 |
| `ai_application` | 0 行 | **7 行**（app_key 001~007），`active_version_id` **全 NULL** |
| `ai_application_grant_rows` | 0 | **0** ⇒ 无可绑定的隔离应用 |

### 2.3 写操作核查

本包对 5433 **只执行 SELECT**；探针内无 INSERT / UPDATE / DELETE / DDL。
5434 隔离库**未写入任何行**（上表左列全为初始空库读数）。

## 3　R18 原台账结构核对（**用原校验器**）

```bash
python3 Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py \
    --archive Harness/changes/2026-12-27-v152-r18
```

输出：`R18 台账校验通过：…/Harness/changes/2026-12-27-v152-r18`　**EXIT=0**
日志：`evidence/01-r18-ledger-validator.log`

⇒ **原台账结构有效**；本包**未修改**原台账任何一行（17 行 `result` 全部保持「待验」）。

## 4　代码契约核对（**只读源码**）

| # | 契约 | 出处 | 本包核对结果 |
|---|---|---|---|
| C1 | 规则**读**登录即可；**写 + 审阅追踪 + 获准清单**要 admin | `backend/app/api/v1/business_rules.py:5-15` | ✔ 与 L2 第 4/6/12 行的 admin / 普通用户分档一致 |
| C2 | `POST /from-candidate/{id}` → **201**，**只生成 DRAFT**（不审批 / 不发布） | `business_rules.py:92-108` | ✔ |
| C3 | `GET /approved` → **只含 PUBLISHED** + 溯源 + 命中原因 | `business_rules.py:80-89` | ✔ ⇒ 现在返空数组 |
| C4 | 审批**四眼**：`created_by == actor` → 409「审批人不得与创建人相同」 | `rule_catalog_service.py:296-300` | ✔ **四眼技术可满足**（admin 账号 6 个） |
| C5 | 发布闸门：`status != APPROVED` → 409；`approved_digest != digest` → 409「旧批准失效」 | `rule_catalog_service.py:338-348` | ✔ |
| C6 | 发布区间**不得重叠**（同 code，左闭右开） | `rule_catalog_service.py:391-434` | ✔ |
| C7 | 有效期写 `effective_from` / `effective_to`（**date**，无时分秒） | `rule_catalog_service.py:368-369` | ✔ ⇒ 时间戳精度口径需书面确认 |
| C8 | 只有 PUBLISHED 可被 `_currentPublished` 取到 | `rule_catalog_service.py:513` | ✔ |
| C9 | 缺定义 → `RULE_REVIEW_DEFINITION_MISSING` | `rule_review.py:64` | ✔ |
| C10 | **RULE 候选不走普通接受 / 修改** → 409，提示引导「转业务规则草稿」 | `modeling_review.py:458-466` | ✔ ⇒ L2 第 6 行 409 契约成立 |
| C11 | 建模 / 候选写面全挂 `requireAdmin` | `ontology_modeling.py:73/100/125/138/161/174/202/227/253/279/304/325` | ✔ ⇒ L2 第 2 行普通用户 403 契约成立 |
| C12 | clearance 三档：admin / `compliance_officer` / `l3_acl` → 全密级；`restricted_access` / `restricted_viewer` → **[L0/L1/L2]**；默认 → **[L0/L1]** | `document_clearance.py:7-11`、`:70-72`、`:83-86` | ✔ ⇒ 普通用户 **L2 打不开**；**`restricted_access=true` 是免新增角色码的 L2 路径** |
| C13 | 语义发布草稿 / 校验 / 激活 / 归档 / 回滚路由齐备 | `semantic_releases.py:184/207/222/237/252` | ✔ |

## 5　合同事实题原文复核（**读原件**）

| # | 核对项 | 方法 | 结果 |
|---|---|---|---|
| F1 | `contract_001.pdf` 第六条 6.1 逾期扣款比例 | 读 D01 抽取日志 + 与题库对账 | 「按合同总金额的 **0.3%**」⇒ 比例 **0.003** |
| F2 | `contract_001.pdf` 第三条 预付款比例 | 同上 | 「支付合同总金额的 **30%** 作为预付款」⇒ 比例 **0.3** |
| F3 | 题库 FUSION-013 / FUSION-014 期望值 | `backend/scripts/eval/fixtures/fusion/cases.jsonl` 第 13/14 行 | 两题 `value=0.3`、`unit=比例` ⇒ **同值异义** |
| F4 | `contract_002.pdf` 条款结构 | 同 F1 | **共 7 条**；**无「总监」「3000」**；**无第九 / 十一条** |
| F5 | FUSION-015~020 锚点 | `Harness/changes/2026-12-27-v152-r17/anchors.csv` | 6 题锚点全为 `#clause-N`；`golden.json` 全文**无 `clause-`** ⇒ 不可双向定位 |
| F6 | 013/014/015~020 签核状态 | `pending-signatures.csv` / `disputes.csv` | `reviewer_ref` **全空**；Q9 **未裁定**（affected 8 / blocked 8） |
| F7 | 数值判定的现行口径 | `backend/scripts/eval/fusion/v15_runner_judge.py:104-108` | **已改**为按期望行 `tolerance`（默认 0）；旧写死 0.5 属历史 ⇒ FUSION-013 判**失败**是应有读数 |

> **F1~F4 与 D01 的抽取日志一致**（D01 `evidence/01-corpus-pdf-facts.log`）⇒ 本包复核**无差异**。

## 6　产物自检

| 检查 | 命令 / 方法 | 结果 |
|---|---|---|
| CSV 结构（用例集） | `csv.reader` 列数一致性 | **15 列 × 17 行，0 处不匹配** |
| CSV 结构（规则链） | `csv.reader` 列数一致性 | **11 列 × 7 行，0 处不匹配**（由 `tools/gen_rule_chain_gap.py` 生成，避免手工漂移） |
| CSV 结构（身份清单） | `csv.reader` 列数一致性 | **11 列 × 7 行，0 处不匹配** |
| 文档路径无越界 | `find` 本包目录 | 产物全在本包目录内 |
| 空白/冲突标记 | `git diff --check` | **通过**（见 §7） |
| 密钥脱敏 | 人工核查全部产物 | **无口令、无 token**；探针口令仅经环境变量 |
| 未改原台账 | `git status` | R18 目录**零改动** |
| 未改生产代码 | `git diff --stat` | 仅本包产物目录 |

## 7　提交前检查

```
$ git diff --check
（无输出 = 无空白错误 / 无冲突标记）  EXIT=0

$ git status --short
（本包产物目录新增/修改文件，无其它路径）
```

提交范围**仅** `Harness/changes/2026-12-31-q4-d03-l2-modeling-prep/`（**不用 `git add -A`**）。
**不 push、不开 PR、不合并。**

## 8　本包**未做**的验证（**明确记为待验**）

| # | 未验证项 | 原因 | 补验条件 |
|---|---|---|---|
| V1 | 任何业务执行（建模 / 审批 / 发布 / 投影 / 激活 / 回滚） | 本包无执行授权 | D05（W4）获授权后 |
| V2 | 任何 HTTP 链路实测 | 本包为只读核对，未启动服务 | D05 在获准隔离部署后 |
| V3 | 真实模型调用与计量 | 无获准端点登记（A-11 / D03-MODEL） | 环境方出具获准登记后 |
| V4 | 40×4 / 300 题 / 500 题任何评分 | 业务批准 0/40；12 项争议 0/12 | A04 出冻结名册 + A05 |
| V5 | 三库 45 例 / 12 组性能 | 不属本包范围 | B06 / B07 |
| V6 | 5433 上 `publishStatus` 的**修复后**读数 | 0235 关系表 0 行 ⇒ 全部「未知」；修复**要等下一次发布激活**才可观测 | 下一次发布激活后复测（B02 已留此结论） |
| V7 | L2 用例的**真机浏览器**取证（Playwright） | 本包未启动前端 | D05 在获准隔离部署后 |

> **本包所有结论均为「现状核对」，不含任何「通过」判定。**
> 17 行 R18 台账 `result` 保持「待验」；05 文档的 result 枚举（通过 / 失败 / 待验 / 经批准不适用）本包**只用「待验」**。

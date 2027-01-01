# Q4-D05 · verification ｜ 命令、读数、退出码与证据

**任务**：Q4-D05 ｜ **日期**：2027-01-01 ｜ **候选**：`e09012c1` ｜ **隔离库**：`5434/qa_metadata_test_q4d05`

> 日志约定：`logs/requests.jsonl` = 全部 239 次 HTTP 请求/响应（超长请求/响应已截断为 1500–4000 字符，
> 完整结构化结果见 `evidence/*.json`）；`logs/run_*.log` = 各脚本 stderr 与失败现场（SQLAlchemy SQL echo
> 已滤除/压缩）；每条语句与断言的真实返回值均落在 `evidence/*.json`。见 `logs/README.md`。

## 1　环境准备（命令 + 退出码）

| # | 命令（摘要） | 退出码 / 关键读数 | 证据 |
|---|---|---|---|
| 1 | `git rev-parse HEAD` / `git branch --show-current` / `git status --short` | `e09012c14048a9bbfe25d94cfcead0b177c1243f` / `feat/q4-d05-l2-modeling-rule-publish` / 仅新目录未跟踪 | 本文件 §1 |
| 2 | `pg_dump -h localhost -p 5433 -U qa_user -d qa_metadata --no-owner --no-privileges -Fc -f /tmp/q4d05/qa_metadata_5433_clone_20270101.dump`（只读） | 0；19MB | baseline.md |
| 3 | `psql -p 5434 ... -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"` + `pg_restore ... --exit-on-error` | 0；193 表 / users 23 / candidates 16 / modeling_run 1 / document 75 / business_object 10 / semantic_release 9 / ai_application 7 | baseline.md §1 |
| 4 | `psql -p 5434 ... -c "UPDATE users SET must_change_password=false WHERE username='platuser';"` | UPDATE 1（隔离库身份准备） | baseline.md §1 |
| 5 | `llm_config` 解密核验（不打印密钥） | id1 deepseek-chat keylen=35；id3/#12 len=5；id9 len=125 | logs-未落盘（命令输出见 baseline §1） |

## 2　实测执行（每条脚本 = 一条命令；全部从 `backend/` 运行）

统一命令形态：`backend/.venv/bin/python ../Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/tools/<script>`
（输出重定向到 `logs/<script>.log`）。

| 脚本 | 退出码 | 关键读数（已核） | 证据 |
|---|---|---|---|
| `run_l2_01_modeling.py` | 0 | 普通用户 403/403/403/403；失败 run#2 FAILED；run#3 FAILED（120s） | `l2_01_modeling.json` |
| 内联重试命令（run#4 deepseek）/ run#5（采购 6 表） | 0 / 0 | run#4 SUCCEEDED（ont08-modeling-v4，12157/2928，cost 0.025218，13 候选全有 sourceRefs）；run#5 SUCCEEDED（8276/7223，cost 0.031811，26 候选含 RULE #55） | `l2_01_modeling_retry.json`、`l2_01_modeling_run2.json`、`logs/requests.jsonl` |
| `run_l2_02_rule_chain.py` | 0 | #6 409×4+403×3 且零写入 before==after；#5 `from-candidate/16` 422 `RULE_REVIEW_DEFINITION_INVALID`；#4 `from-candidate/55` 201 `draftRef=rule:PO_TOTAL_QTY_CHECK@1`；重复 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING`；#12 DRAFT/APPROVED evaluate 404、未审批发布 409、自批 409、他批 200、发布 200、边界求值 D1 OVERDUE/D2 DUE_TODAY/D3 SETTLED/D4 MISSING_DATE/D7 CLOSED_EXCLUDED | `l2_02_and_12_rule.json` |
| `run_l2_02_candidates.py` | 0 | class accept 200 / reject 200 / merge 200 / term 200；#25/#22/#26→422 `UNKNOWN_CLASS`（目标类已 tombstone） | `l2_02_candidates.json` |
| `run_l2_02_candidates_b.py` | 0 | 关系 accept 200 / 属性 modify 200 / 属性+关系 reject 200 / 重复 accept 409 `ONT08_CANDIDATE_NOT_PENDING`；drafts 3 组 sourceType=AI_MODELING；生效表不变 | `l2_02_candidates_b.json` |
| `run_l2_03_canvas_drafts.py` | 0 | 画布 4 视图+节点 200；validate 200 ok；非法 409；draft `ont08-canvas-d05-1` 201，sourceType/sourceRef=null；普通用户 403；preflight STALE_REVISION / CROSS_DOMAIN_REFERENCE / DUPLICATE_CODE；JOIN apply 409 `ONT09_JOIN_NOT_DRAFTABLE`；revoke 200/200 REVOKED；生效不变 | `l2_03_canvas_drafts.json` |
| `run_l2_03_templates.py` | 0 | preview 200（classes+2 relation+1, base 25）；apply 201 3 项；source=TEMPLATE_IMPORT+previewDigest；repeat 200 idempotent；换 key 409 `CROSS_DOMAIN_REFERENCE`；独立样本 201；partial deletion.policy=none/wouldDelete=0；publish 200 release#26；投影 OK/OK/PENDING/PENDING；drafts?releaseId=26 反查 | `l2_03_templates.json` |
| 内联重预览/重提交（原模板） | 0 | classes unchanged=2 / relations unchanged=1；apply 200 NO_CHANGES | `l2_03_templates_roundtrip_after_publish.json` |
| `run_l2_04_publish_11.py` | 0（接口 422） | draft `ont08-34` approve 200 后 publish **422**：manifest objectType 'ENTITY' 不合法（缺陷） | `l2_04_publish_draft.json` |
| `run_l2_04_publish_11b.py` | 0 | 候选 #35 modify→200（Transaction）；approve 200（digest 355328e4…）；publish 200 release#25 hash 528be5ce…；四投影分列；四视图均含 `class:PurchaseOrderLine`；类行 id=250 validFrom/validTo；active=25 | `l2_04_publish_draft_b.json` |
| `run_l2_04_app_binding_12.py` | 0 | catalog 仅 PUBLISHED×2；两应用 validate valid=true/publish 200；规则应用 60/2、D1 OVERDUE、D2 DUE_TODAY、D3/D4/D7 对照；无规则应用 60/2 无规则字段 | `l2_04_app_binding.json` |
| `run_l2_05_restore_14.py` | 0 | 回滚 #25/#1 均 409（schema v1≠v2）；终点 l2_reader PDF/Excel blocks 200（比较器口径修正见下一行） | `l2_05_restore_and_recheck.json` |
| `run_l2_05_restore_14b.py` | **1（真实失败）** | `POST /semantic/releases` 编译 500 `ValueError: 本体数据异常：header_class_id=None 不存在于 ontology_class`（克隆库存量 business_object `PR` 无 header 类）——保留失败现场 | `logs/run_l2_05_restore_14b.log` |
| `run_l2_05_restore_14c.py` | 0 | activate#23 200；#27/#28 发布 200（v2, baseD=27）；跨批回滚#23 → 409 `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`；回滚#27 → 200 副本 #29 hash==#27；#28 ARCHIVED；历史 14 行保留；重放两次 attempts 1→2 OK；类 B 软删 | `l2_05_restore_14c.json` |
| `run_rule_rollback_lock.py` | 0 | PO_TOTAL_QTY_CHECK v1 retire→v2 publish→rollback→v1 PUBLISHED（v2 ARCHIVED，默认求值 v1）；`sharedUnchanged=true`；正式规则 digest `d51192c9…` | `rule_rollback_and_lock.json` |
| `run_l2_05_13_recheck.py` | 0 | PDF/Excel locators 与 versions 起终一致（true/true/true/true）；DWD_BOM baseDigest 同；ordinary 403；恢复版#29==#27 hash；重复三元组 0；active=29 | `l2_05_13_final.json` |
| `gen_deliverables.py` | 0 | 17 行实测表（通过 13 / 待验 4：L2.02#5 + L2.06×3） | `deliverables/l2-d05-actual-table.csv` |
| 前端 `npx vitest run src/tests/ontologyModelingRule.test.tsx` | 0 | 13 passed（含缺定义/非法定义禁用与重新建模提示、RULE 转换 UI） | `logs/vitest_ontologyModelingRule.log` |

## 3　自检

| 检查 | 命令 | 结果 |
|---|---|---|
| 语法 | `backend/.venv/bin/python -m py_compile tools/*.py` | ok（exit 0） |
| Lint（仅本包 tools/） | `backend/.venv/bin/ruff check tools/` | `All checks passed!`（exit 0） |
| 空白/冲突 | `git diff --check` | 待提交前复核（见 commit 前输出） |
| 未改产品代码 | `git diff --stat HEAD`（已跟踪文件） | 空（仅新增 Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/） |
| 5433 零写入 | `rule_rollback_and_lock.json` `preShared5433 == postShared5433` | `sharedUnchanged=true` |

## 4　重要读数复核（可直接核对）

- **规则**：`PROCUREMENT_LINE_JUDGEMENT` v1 `PUBLISHED` digest `d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`（5433 id=1；隔离库 id=1）——与 `2027-01-01-q4-rule01-first-approval` 一致；
- **真实建模**：run#4/#5 `promptVersion=ont08-modeling-v4`；prompt 来自代码 `PROMPT_VERSION="ont08-modeling-v4"`；
- **L2.04 #11**：release#25 `v2027-d05-11` manifestHash `528be5ce44ba596f3f0a7b0f4e36b887a4610daa848ca24fc5940568d33ccf75`；
- **L2.05 #14**：副本 #29 `v2027-d05-rb-14` hash `f769cfe084860f898f5fbd4279497c2f58899bf89e9d19ce4ebcac32d4a1a5fb` == #27；
- **缺陷**：`ont08-34` publish 422 原文（`evidence/l2_04_publish_draft.json` → `publish.body.error`）。

## 5　未验证 / 待验

- L2.02 #5 缺 definition（`RULE_REVIEW_DEFINITION_MISSING`）真实候选素材缺失（`deliverables/l2-02-missing-definition-gap.md`）；
- L2.05 #14 `GRAPH`/`VECTOR` 真实投影重放未做（共享 Neo4j/Milvus 可达，隔离红线；重放只针对关系类投影）；
- R3 有效期统一裁决未签 ⇒ 历史有效期断言待验；
- 真实浏览器截图/页面交互（C5）未做；UI 证据为源码 + 组件单测；
- 隔离库 `business_object PR.header_class_id=NULL` 致 `POST /semantic/releases` 编译 500（存量数据/健壮性缺口，另登记 concern）。

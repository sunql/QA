# 跨批次遗留债台账（D 层）

> 数据表权限批次的特性内 follow-up 在
> `Harness/changes/2026-12-09-data-table-permission/backlog.md`（C 层）；本文件收**特性之外**
> 的历史批次挂账与结构性欠账。**权威细节在各批次的 changes 目录与链接的 record/summary 里**，
> 本文件只做汇总与分组，防散失；逐项动手前先读链接源。

## 一、测试基线债（「本地全绿」的三项欠账，均非近期批次引入）

来源：`qa-system-local-green-gate-blockers`（2026-11-19 M1-1.3 批归因）。

| # | 项 | 内容 | 处置建议 |
|---|---|---|---|
| 1 | B-1 环境债 | 本地 embedding/LLM 服务不在线（Ollama 11434 / oMLX 507 不通）⇒ 向量化用例报 Connection error，召回降级 ⇒ 断言连锁失败（`test_chat_agent_run.py`、`test_ontology_*`） | 本地把 11434/507 拉起来即消；或 CI 上保证服务在场 |
| 2 | B-2 结构性错配 | `test_knowledge_compiler_reconcile.py` 假定 `ontology_class` 为空，测试库 seed 了 5 类 ERP 类（0153）⇒ 期望 0/2/1 实得 5/7/6 | **改相对断言**（记基线行数比差值），不是清库 |
| 3 | B-3 Milvus 残留 | `test_ontology_reconcile_sync.py` 同源：向量残留 ⇒ 期望 2 实得 7 | 同上 / 用例内先清本用例命名空间的向量 |

附带归因判据：全量失败先跑 `git diff HEAD --stat -- <失败用例文件 + 被测模块>`，输出为空
= 结构上不可能由本批引入（别搭基线 worktree）。

## 二、批 3a（版本化向量底座）— 3c 前挂账

来源：`Harness/changes/`（批 3a summary）+ memory。**切 v2 发布前必须清**：

1. **产品签核三项**：REINDEX 主路径仍 FULL（UI 采纳 REINDEX_INDEX 或改批 2a 断言；换版后旧版本
   REINDEX_INDEX 公开 API 不可达）；回填 ≠ 发布（切 v2 前须显式重发布）；v1 集合下线时机。
2. I-2 保留窗口按版本+缺省回退可跨版本（签核：接受则不改码）。
3. Milvus delete 对未 sealed segment 会重现 ⇒ 清理后**延迟复查**。
4. 行数超限：`document_index_publish_service.py`(577) / `document_service.py`(661)。
5. `retrieval_eval_run` 表缺 corpusOnly 列（0192 补）。

## 三、批 2b-iii-b（Excel 作业指导书）— 终审挂账四条

来源：`Harness/changes/2026-12-01-workinstruction-association/record.md`。

1. 模板选择不持久化 ⇒ reassign 后 GET 重识别仍显示 UNKNOWN（数据已重生成，横幅不一致）。
2. 换版接口不收 `parseProfile` ⇒ 改版文件不会自动关联（仅首传）。
3. OCR/`convert-xls` 对全部 Excel 生效（非仅 WORK_INSTRUCTION）——逐媒体顺序有墙钟成本。
4. `document_worker` 905 行（+12 调用点，超 893 基线，显式豁免——拆分时收）。

## 四、批 6（工作台）— MY_ORDERS 行过滤未覆盖面

来源：`Harness/changes/2026-12-07-home-dashboard/summary.md`（2026-12-08 追加批）。

- 到货跟踪卡的 MY_ORDERS 范围（`BUYER_CODE = UPPER(username)`）已生效，但**采购 Copilot 工具
  （agent 编排）与 pending-delivery 端点未加同款过滤**——与数据表权限批次不冲突：那是
  表级 ACL（L1），这是行级归属过滤（非本特性范围），两者互补。

## 五、运维/环境已知问题（非代码债）

| # | 项 | 说明 |
|---|---|---|
| 1 | mysql-demo 长期 Exit 1 | 卷内残留文件导致 re-initialize 失败——冒烟时忽略；要根治须清卷重建 |
| 2 | `qa-parse-engine:latest` 可能是旧构建 | 缺 `/convert-xls`、`/ocr-image` ⇒ 404、BIFF8 静默 0 证据；验收用 `:2biii` 或 `docker cp` 比对 main.py |
| 3 | 本地 amd64 sidecar 起不来 | OCI index 只含 arm64 manifest；绕过：`docker run` 不带 `--platform` |
| 4 | 存量 `session_message` user_id NULL ≈ 920 行公共区 | 所有用户「近期提问」都会看到；**发版说明必写**（批 6 遗留，随数据老化自然消失） |

## 六、规范债（防假绿家族）

- CI 失败集合对差有噪声（main push 无 gate 裁决；分片轮转会假造净新增 ⇒ 回基线实跑定性）。
- 本体驱动知识 NL2SQL 批两次同型假绿的教训：**夹具命名形态 ≠ 生产**（大小写 / 中文别名词表）——
  新批写夹具时按生产形态造数。
- 守卫空集假通过 / 状态码假绿 / 两个 verified——写守卫时按
  `Harness/wiki/` 对应规范（AST 守卫、非 regex）。

---

维护约定：新批次产生的跨批挂账进本文件对应分组（或自起分组）；**每项动手前以链接源的
record/summary 为准**；清账后删除条目并在该批次目录留痕。

# A5：检索评估基准（golden set）—— 设计

## 背景

文档/RAG 检索**没有任何质量度量**：换解析引擎、换切分参数、换嵌入模型全是盲改。
设计稿 §7 要求「比较迁移前后的召回结果」，但没有定义怎么比 —— 没有基准集，「比较」是空话
（`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md` §A5，优先级 ★★★，
**是所有检索优化的前提**）。

批 2a 已落地 `document_block`（含 `locator.page`），块结构就绪 ⇒ 页级标注成为可能。
本批按 A5 设想建立：合成语料 + golden 集 + 可重复评测 + 门槛 + 只读结果页。

## 目标

1. 确定性合成语料 30-50 篇（合同/制度/Excel 三类，含刻意难点与干扰项）
2. `golden.json`：问题 → 期望文档（业务编号）+ 期望页 + 类型 + 负例标记，提交入仓作 SSOT
3. `run_eval.py`：seed-corpus（幂等上传）/ run（真实检索 → 四项指标 → 写表 + 存档 → 门槛退出码）/ compare
4. 轻表 `retrieval_eval_run` + 两个只读 API + 前端「检索评估」页（列表/详情/对比）
5. 门槛文件首跑后回填；低于门槛退出码 1（可接 CI）

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 基准语料 | **合成语料**（30-50 篇，程序生成，含跨页条款/表格/近似干扰合同/不同密级；可控、可入库、不涉密、可提交） |
| 评估粒度 | **文档 + 页级**（期望文档 + 期望页）；块级精确标注不做（切分一变标注全废） |
| 运行形态 | **CLI + 轻表 + 只读页**（脚本跑评测，结果入表，前端只读列表/详情/对比） |
| 指标与门槛 | **四项指标 + 负例拒绝率 + 基线门槛**（首跑出基线数值后写 `thresholds.json`，低于即红/退出码 1） |

## 组成（三个单元 + 一张轻表）

```
backend/scripts/eval/
  build_corpus.py      # 确定性合成语料 + golden 集生成（seed 固定）
  corpus/              # 30-50 篇合成文档，业务编号 DOC-EVAL-###
  golden.json          # 问题 → 期望文档/页/类型/负例标记（SSOT，提交入仓）
  thresholds.json      # 四项指标门槛（首跑 --write-baseline 生成初版）
  run_eval.py          # 主脚本：--seed-corpus / --run / --compare / --write-baseline
  results/             # 每次运行指标 JSON 存档（提交作基线）
```

| 单元 | 职责 | 依赖 |
|---|---|---|
| `build_corpus` | 生成语料与标注（确定 seed ⇒ 产物字节稳定） | 无 |
| `run_eval` | 幂等上传 → 真实检索 → 指标 → 写表 + 存档 → 门槛判定（退出码） | 真实 PG + Milvus + 嵌入（`MILVUS_DB_NAME` 控隔离库） |
| 只读页 | 历史运行列表 + 详情 + 两次对比 | `retrieval_eval_run` + 只读 API |

## 语料设计（build_corpus.py）

- **总量**：40 篇（合同 14 / 制度 14 / Excel 说明 12），业务编号 `DOC-EVAL-###` 连续分配
- **确定性**：固定 `--seed`（默认 42）驱动所有随机（公司名/金额/日期的选取），同参数两跑产物
  内容 hash 一致；语料文件与 golden.json 一次性生成后**提交入仓**（不在评测时现场生成）
- **刻意难点**（每类都要有）：
  - 合同：跨页条款（一条款跨两页）、含金额/日期/交付期表格、两篇**近似干扰合同**（同供应商名、
    条款措辞 80% 相似，只有关键数字不同）、不同密级（L1/L2/L3 各有）
  - 制度：多级标题、附录引用、同一概念在不同制度中措辞不同
  - Excel 说明：以 docx 形式承载的表格说明（批 2b 前不做真 Excel 解析），含表头+行级语义
- **落库方式**：`--seed-corpus` 调既有 `POST /documents/upload`（或批 0 的 upload-async），
  按 `DOC-EVAL-` 前缀检测已存在则跳过（幂等）

## golden.json 格式（文档级 + 页级）

```json
{
  "version": 1,
  "seed": 42,
  "cases": [
    {"id": "c-001", "type": "contract",
     "question": "某供应商逾期交货怎么扣款？",
     "expectedDocuments": ["DOC-EVAL-003"],
     "expectedPages": [3],
     "negative": false},
    {"id": "n-001", "type": "negative",
     "question": "公司食堂的菜谱是什么？",
     "expectedDocuments": [], "expectedPages": [],
     "negative": true}
  ]
}
```

- 语料按**业务编号**引用（`DOC-EVAL-003`），运行时经 `document_catalog.document_id` 解析为内部 id
  ⇒ **换库/换环境 golden 集不变**
- 用例总量 60 条（合同 22 / 制度 20 / Excel 14 / 负例 4），首期即可满足 50-100 目标

## 指标定义（run_eval.py，纯函数便于单测）

| 指标 | 定义 |
|---|---|
| `hit@3` / `hit@5` | 期望文档出现在前 3/5 条命中中（同一文档多个块只计一次，按最佳排名） |
| `MRR` | 1/（期望文档的最佳排名），未命中记 0；样本内平均 |
| `pageHitRate` | 分母 = **期望文档已被命中**的正例用例；其中返回块有 `locator.page ∈ expectedPages` 的占比（批 2a 页定位支撑；文档未命中的用例不计入本指标，避免与 hit@k 重复惩罚） |
| `negativeRejectRate` | 负例问题 top1 `score < REJECT_SCORE`（默认 0.5）的负例占比 |

- 检索调用：`RagService.searchDocuments(query, top_k=10, user=admin)`（真实嵌入 + Milvus），
  `--security-level` 可选做单级评测（默认 admin 全密级）
- **门槛判定**：`thresholds.json` 形如
  `{"hitAt3": 0.75, "hitAt5": 0.85, "mrr": 0.6, "pageHitRate": 0.7, "negativeRejectRate": 0.75}`；
  任一指标低于门槛 ⇒ `passed=false` + 退出码 1。首跑用 `--write-baseline` 把实测值（略降 5% 留余量）
  写入 thresholds.json

## 轻表与只读页（迁移 `0178`）

`retrieval_eval_run`：

| 字段 | 说明 |
|---|---|
| `id` / `run_at` | BigIntPk / DateTime |
| `golden_version` / `git_sha` | 基准版本 + 被测代码版本（**可比性关键**） |
| `case_count` / `corpus_doc_count` | 规模（语料缺文档时能看出评测不完整） |
| `metrics` JSONB | 五项指标实测值 |
| `passed` / `failures` JSONB | 门槛红绿 + 未达门槛的指标明细 |
| `duration_ms` | 耗时 |

API（新路由 `retrieval_eval.py`，双注册 main.py + _testapp.py）：
`GET /retrieval-evals`（列表，倒序）、`GET /retrieval-evals/{id}`（详情）、
`GET /retrieval-evals/compare?a=&b=`（两次运行差异，逐指标 delta）。全部登录可读（评测结果不含文档内容）。

前端：菜单项「检索评估」（seed，启动链播种）→ 表格（时间/git_sha/五项指标/红绿标签）+ 详情抽屉
（失败指标高亮）+ 勾选两行「对比」（delta 表）。

## 隔离与安全

- 评测语料统一 `DOC-EVAL-` 前缀，`--purge-corpus` 可选择性清理（默认不动）
- 向量与嵌入环境由 `MILVUS_DB_NAME` 控制：本地/CI 用隔离库跑；**生产只读页只展示历史结果，
  不在生产库跑评测**（脚本在 `APP_ENV=production` 且未显式 `--allow-prod` 时拒绝运行）
- 评调用 admin 身份（全密级覆盖），密级隔离评测走 `--security-level L1|L2|L3`
- 结果表只读 API 不含块文本（只有指标与文档编号），无泄密面

## 错误处理

| 场景 | 行为 |
|---|---|
| 语料未入库 / 缺文档 | 评测前校验：`DOC-EVAL-` 文档数 < golden 引用数 ⇒ 打印缺失清单 + 退出码 2（不写表） |
| 嵌入服务不可用 | 单用例失败重试 1 次；仍失败 ⇒ 中止 + 退出码 3（不写半份结果） |
| Milvus 库未就绪 | 启动即探活，失败退出 3 |
| 门槛文件缺失 | 用内置默认门槛 + 警告（首跑场景）；`--write-baseline` 显式写 |
| 生产环境 | 拒绝运行（除非 `--allow-prod`） |
| 两次运行 git_sha 相同 | compare 照常输出（可能是对比不同 MILVUS 库/参数） |

## 测试要点

- `build_corpus`：同 seed 两次运行产物内容 hash 一致；语料篇数/编号连续；每类难点覆盖断言
- 指标纯函数：构造固定命中列表 → 断言 hit@3/hit@5/MRR/pageHitRate/negativeRejectRate 数值
- 门槛判定：高/低于门槛的退出码
- 评测管线集成：`searchFn` 注入桩（无 Milvus）跑 10 条小集 → 指标与写表正确；真实 Milvus
  隔离库冒烟 1 次（手工验收，非 CI）
- API：列表/详情/compare、404、空表
- 前端：列表渲染、详情失败项高亮、两行对比 delta、空态；5 用例

## 影响面与部署

- 迁移 `0178`（一张新表，零回填）；新增 `backend/scripts/eval/`（含语料与基准 SQL JSON，提交入仓）
- 新路由 + 双注册 + 菜单 seed；前端一页
- 无新容器、无新依赖（脚本复用现有 uv 环境）
- 部署顺序：迁移先于新镜像（仓库惯例）；生产**不跑**评测脚本

## 非目标（后续）

混合检索 BM25+向量（A1）、cross-encoder 重排（A2）、Contextual Retrieval（A3）、
假设问题向量（A4）、chunk_profile A/B（B1，本基准是其评测工具）、答案级评估（LLM 答案质量）、
golden 集的 DB 管理与在线编辑（JSON 即 SSOT）、CI 默认门禁（先手动/可选 job）。

## 关联

- 盲区分析：`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md` §A5（+ B1 依赖本基准）
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §7（「比较迁移前后的召回结果」）
- 批 2a（页定位支撑）：`docs/superpowers/specs/2026-11-29-document-parse-batch2a-design.md`
- 对比范式参考：`scripts/answer_parity_runtime.py`

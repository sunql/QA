# INT-03 · V1.5.2 A5 回退与恢复（融合评测与退化裁决 · 第 3 批）

> 本包**只改评测层**（`backend/scripts/eval/fusion/**` + 三个**既有**测试文件）
> ⇒ 回退面小、影响面可控。**未触碰生产、未触碰题库、未签任何关口。**

## 1. 回退项一览

| # | 回退项 | 影响面 | 回退方式 | 是否需要 |
|---|---|---|---|---|
| R-1 | 新增模块 `fusion/contract_fixture.py` / `fusion/v152_contract_samples.py` / `fusion/v152_roster.py` / `fusion/v152_mode_results.py` / `fusion/v15_runner_docs.py` / `fusion/v15_runner_judge.py` | **无**（仅被新代码引用；`v15_runner_docs` / `v15_runner_judge` 为 `v15_runner.py` 的行数治理拆分 + re-export） | 删文件（并同步回退 `v15_runner.py`） | ❌ 保留（纯新增，不影响旧路径） |
| R-2 | `fusion/v15_samples.py`：`METRIC_LABELS` +8 标签；`sql` 可空；新增 4 个字段 | 旧样本**行为不变**（新字段都有默认值；`sql` 仍必填于旧构造） | `git checkout <base> -- backend/scripts/eval/fusion/v15_samples.py` | ❌ 保留 |
| R-3 | `fusion/v15_runner.py`：`--sample-set` / 按样本装替身 / 拒答期望 / 无命中⇒拒答 / +6 可追溯字段 | 旧 `v15` 样本集的**开关与产出逐字不变**（默认 `--sample-set v15`） | 同上 | ❌ 保留 |
| R-4 | `fusion/generation.py`：`sourceKind` + `EVAL_OUTPUT_FORMAT_DOC`；引用解析（占位 / 含中文过滤）；`promptVersionOf` | ⚠️ **数据题的 system prompt 逐字不变**（`EVAL_OUTPUT_FORMAT` 未改一字）；**引用解析行为有变**（修正假红） | 同上 | ⚠️ 若线上出现「引用被丢弃」的投诉，可只回退 `parseCitations` 的两条过滤（见 §3） |
| R-5 | `fusion/revocation.py`：泄露标识可按原件给出 | 默认值 = 原口径（`POLICY_DOCUMENT_ID` / `POLICY_LEAK_MARKER`） | `git checkout <base> -- …/revocation.py` | ❌ 保留 |
| R-6 | `fusion/v15_record.py`：+6 字段（全部有默认值） | 旧 jsonl 仍可解析 | 同上 | ❌ 保留 |
| R-7 | `fusion/v15_commands.py` / `scripts/eval/run_fusion_v15.py`：两个新子命令 + 新参数 | **纯新增**（旧子命令参数不变） | 同上 | ❌ 保留 |
| R-8 | 三个**既有**测试文件的新增用例 | 无运行时影响 | `git checkout <base> -- <三个测试文件>` | ❌ 保留 |
| R-9 | `Harness/changes/2026-12-27-v152-int-03/**`（归档与交接件） | 无 | 删目录 | ❌ 保留（审计要求） |

**总回退**：单条命令即可把**全部代码改动**回到基线（不动归档）：

```bash
cd <worktree>
git checkout e3729816 -- backend/scripts/eval/fusion backend/scripts/eval/run_fusion_v15.py \
  backend/app/tests/unit/test_v15_int03_generation.py \
  backend/app/tests/unit/test_v15_int03_roster.py \
  backend/app/tests/integration/test_v15_int03_fusion.py
```

⚠️ 回退后**本包的证据仍然有效**（归档在 `Harness/` 下，不受影响）。

## 2. 运行期状态的恢复

| 状态 | 恢复方式 | 本包实测 |
|---|---|---|
| **增强开关**（`CHAT_DOC_CONTEXT` / `_SQL` / `_UNIFIED`） | **只写进程环境**，`runGenerate` / `runRevoke` 的 `finally` 里 `_restoreFlags()` 复原 ⇒ 不影响其他进程 | ✅ 复原（`baseline.md` §2 已登记） |
| **制度原件**（`POLICY-PROC-001`） | `restorePolicyDocument()` ⇒ `ai_context_enabled = true` | ✅ 自动恢复（撤权探针结束即恢复） |
| **合同原件**（`DOC-EVAL-001`） | `restoreContractDocument()` ⇒ `ai_context_enabled = true` | ✅ 自动恢复 |
| **检索替身** | `installSearchStub()` 返回的还原函数；本包**按样本**安装 / 还原（`finally`） | ✅ 逐样本还原 |
| **采购夹具**（`v14a05_proc`） | 测试库内的夹具表；**只读**链路不写业务表 | ✅ 只读 |
| **测试库** | `qa_metadata_test_v152_a5` / `qa_metadata_test_v152_a5_ont08` 均**专用可销毁** | ✅ 可整体 DROP |
| **模型配置** | 建模真跑脚本会**停用**库内其它 `LlmConfig` 行 ⇒ **必须**跑在专用副库；恢复 = 重建该行 | ⚠️ 见 §4 |
| **业务写入** | 本包**零业务写入**（业务查询只读 SELECT；夹具只写 `document_catalog` 与测试库夹具表） | ✅ 无新增业务副作用 |
| **越权 / 泄露** | 一旦发现立即停止受影响路径；**保留审计，不回滚撤权**（任务书 §T08） | 本轮未发生 |

## 3. 分级回退（若必须最小化影响面）

| 症状 | 最小回退 | 影响 |
|---|---|---|
| 引用解析把某个**合法**引用丢了（含中文的标题型引用会被丢） | 只回退 `_CITATION_SECTION_RE` 的「段尾」规则或 `_CJK_RE` 过滤（保留占位过滤） | 假红回归（占位被当引用），**安全侧不变** |
| `metricLabelsFor` 对新标签有异议 | 回退 `METRIC_LABELS` 的 +8 行 | 8 道条款题恒判「缺指标」 |
| 拒答期望把某个**本该作答**的题判成拒答 | 回退 `v15_runner_judge.denyProblems` 与 `sample.isDenyMode` 的接线 | 文档事实题在增强关闭时判 FAIL |
| 模式对照把文档事实题判成 DIFF | 回退 `v15_commands._baselineHasNoValue` 分支 | 4 条假「数值被改写」 |

## 4. 已知副作用与恢复

| 副作用 | 范围 | 恢复 |
|---|---|---|
| 建模真跑在**副库**停用了其它 `LlmConfig` 行 | `qa_metadata_test_v152_a5_ont08` | 该库可整体 DROP；主库 `qa_metadata_test_v152_a5` 的模型行**未受影响**（脚本在副库跑） |
| 两个测试库在本机留存量 | `qa_metadata_test_v152_a5`、`qa_metadata_test_v152_a5_ont08` | `DROP DATABASE`（**只在这两个库**；**绝不碰 5433 的 `qa_metadata`**） |
| 本地 `.env` 被复制进 worktree（`.gitignore` 已忽略 `.env`） | worktree `backend/.env` | 删除该文件即可；**不进仓库** |
| 本机 `curl`/pytest 产生的临时文件 | `/tmp/v152-*` | 可删 |

## 5. 回退演练的判据

回退后必须**重跑关键正反例**并保持一致：

| 用例 | 期望 |
|---|---|
| `app/tests/unit/test_v15_int03_generation.py` | 39 passed |
| `app/tests/unit/test_v15_int03_roster.py` | 36 passed |
| `app/tests/integration/test_v15_int03_fusion.py` | 18 passed, 1 skipped（既有 15 + 新增 4；skipped=真实模型档未配环境变量；真实 PG） |
| `scripts/eval/run_fusion_v15 generate --sample-set v15` | 与回退前**逐字一致**（旧样本集行为不变） |
| `git diff --check` | 退出码 0（无行尾空白） |

## 6. **不**回退的东西（按任务书 T08）

- ❌ 不回滚**撤权**（一旦发现越权/泄露 ⇒ 保留审计，**不回滚撤权**）；
- ❌ 不**补造**题目来凑 G2 的 160 条（审批不足不补造）；
- ❌ 不**降级**验收标准（阈值、断言、门槛一律不动）；
- ❌ 不**删除**失败与批准记录（`runs.jsonl` 只增不改；`generate` 默认拒绝覆盖既有目录）。

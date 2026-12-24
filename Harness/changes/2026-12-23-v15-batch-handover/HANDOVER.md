# V1.5 / V1.5.1 批次交接（2026-12-23）

> 用途：会话中断或换人时，从本文件即可续上。**所有成果均已 commit在各分支**。

## 1. 总体

- **18 个任务包全部有成果**（V1.5 的 18 个 + 额外修复）。
- **已合并 16 包**；剩余 **CHAT-02 / ONT-08 / GOV-01 / OPS-01** 四个包在 PR 或待推阶段。
- 计划文档：`docs/1220/QA_Development_Plan_V1.5.1.md` + `docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`（均已入库）。
- **生产未部署**（用户决定延后）；**G1～G5 均未签署**。

## 2. 在途 PR 与合并序列（硬约束：迁移链）

| 顺序 | PR | 包 | 迁移 | 状态 |
|---|---|---|---|---|
| ① | **#302** | C · ONT-08 | **0230**（down=0229） | CI 进行中；gate 需裁决（exit 6 预期） |
| ② | **#303** | B · GOV-01 | **0231**（down=0230） | CI 进行中；**裁决评论已写好**（PR #303） |
| ③ | 待推 | D · OPS-01 | **0232**（当前 down=0229 ⇒ **必须改成 0231** 并 rebase 到最新 main） | 成果已固化 `a83e8767`（分支 `feat/v15-ops01`） |
| ④ | **#301** | A · CHAT-02 | 零迁移 | CI 剩 1 个慢作业 |

⚠ **合并顺序不可换**：0230→0231→0232 必须链式；否则 main 出现悬空 revision。
⚠ 「中途插入的迁移会被已升级环境**静默跳过**」⇒ 合并后 main 的库需重跑完整链（见记忆第 2 条）。

## 3. 各分支 commit

| 分支 | 最新 commit | 内容 |
|---|---|---|
| `feat/v15-chat02` | `1ff9f790` | CHAT-02（+ 修 ONT-06 脆弱断言） |
| `feat/v15-ont08` | `5f0eed08` | ONT-08（+ 动态 head 断言 + 修 HomeDashboard 时序） |
| `feat/v15-gov01` | `46640ab5` | GOV-01（+ 动态 head 断言 + 分页模板改造） |
| `feat/v15-ops01` | `a83e8767` | OPS-01（待改号后推） |

## 4. 合并后必做

1. **第 11 次 CI 基线重算**（本批新增 6+ 个 integration 文件 ⇒ 分片归属全变）：
   ```bash
   cd backend && <venv>/bin/python -m pytest --collect-only -q $(python3 -c "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))") > /tmp/core_collect_11.txt
   cd .. && python3 Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py . Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv /tmp/core_collect_11.txt
   ```
   ⇒ 并在 `Harness/changes/2026-12-17-v14-d07-ledger/README.md` 追加「第十一次重算」条目。
2. **清理** dev PG 实例上的临时测试库（`qa_metadata_test_v153e` 等）。
3. 推 `feat/v15-ops01`（改号 + rebase 后）。

## 5. 已知技术债 / 待办

| 项 | 说明 | 责任人 |
|---|---|---|
| **CI 分片 600s 超时** | Milvus 大例（`test_wiki_batch_delete_api` 163s 逐页删、`test_reconcile_milvus_id_mapping` 4×16s）吃光分片预算 ⇒ 后续用例 setup 被杀 | 需**拆分大例**（不可在测试里开 `WIKI_BATCH_VECTOR_DELETE_ENABLED`，会改变被测路径） |
| ONT-08 关系类草稿缺口 | INT-02 草稿类型只覆盖类/属性 ⇒ 语义关系连线无法落草稿（ONT-07 同款 `ONT07_EDIT_NOT_DRAFTABLE`） | 主控裁决是否扩展 INT-02 |
| OPS-01 降级判定口径 | 现用 `semantic_release_id IS NULL` 作代理，**会高估** | A 线接口需求（逐执行降级标记列） |
| OPS-01 导出端点 | 未实现（避免扩大攻击面）；导出须复用 `OpsScope.forUser` | 本包下一轮 |
| 外部阻塞 | 三库实例、四组性能环境、CI 权限、业务批准题（0/40）、真实授权环境 | 逐包已登记 |

## 6. 环境纪律（详见记忆 `qa-system-v15-batch-lessons.md`）

- 测试跑 **5434**（`qa-pg-a1`，`docker start qa-pg-a1`）；**5433 承载 prod 库** ⇒ 误用须复核 prod 未污染。
- 测试库**按分支隔离**（库名带包标识）。
- pytest 串行：`python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly ...`（锁脚本在 `/tmp`，会被清理 ⇒ 可放 `~/.qa-tools/`）。
- push 绕过失效代理：`git -c http.proxy= -c https.proxy= push`（+ 重试）。
- ⚠ `ci.yml` 有 `cancel-in-progress: true` ⇒ **推新 commit 会取消在跑的 CI** ⇒ 一次推完再等。

## 7. 状态快照（2026-12-23 22:xx 更新）

- **main = `56c12f89`**（17/18 包已合并）：#284–#302 + #301（CHAT-02）全部入 main；**迁移链 0227→0228→0229→0230 单 head**。
- **#303（GOV-01，迁移 0231）**：已 rebase 到含 0230 的 main（冲突已解：ONT-08 文件取 main、路由守卫双方条目都保留、
  迁移探针取 GOV-01 版），已 force-push（`e927bcff`）；**CI 重跑中**（1 pass / 8 pending）⇒ 落定即合并。
  ⚠ 它的 gate 预期为 **exit 5**（净丢失 `test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`
  —— 真实 Milvus 环境性 flaky，已在 PR #301/#302/#303 三处**独立交叉印证**为基线自身偶发；PR 均未改该文件）。
- **#301（CHAT-02）已合并** `56c12f89`（CI 首轮曾因分片预算 600s 超时 ⇒ 重跑后 9/9 全绿）。
- **OPS-01（迁移 0232）**：成果已固化 `a83e8767`，并已把 `down_revision` 0229 → **0231**（commit `580fdfbc`）；
  **待 #303 合入后** rebase 到最新 main ⇒ 推 ⇒ 合（链 0232→0231→0230）。
- **清理已完成**：worktree 20→4；远端分支 40+→7；本地已合并分支删 16 个；dev PG 临时测试库清空。
  远端剩余 5 个**更早期未合并工作**分支（`feat/a4-0-approval-subject-key` 33 commits、
  `feat/p009-joint-ci` 21、`feat/p103-t04-metric-version` 6、`docs/v13-handover` 2、`sunql-patch-1` 1）⇒ **未擅自处理**。
- **第 11 次基线重算**：待 #303 + OPS-01 合并后一次做完（命令见 §4）。

# V1.3 专项补齐 —— 交接记录（2026-12-16）

> 用途：**换模型 / 换会话后从这里接续**。所有在跑的线、工作区、库、PR、判据、
> 已知的坑都写在这里；未完成项一律写明「当前状态 + 接续动作」。

计划：`docs/1211/1214/QA_Development_Plan_V1.3.md`（已入库）
任务书：`docs/1211/1214/QA_Harness_Special_Batch3_V1.3/`（16 份 + 总控派单，**已入库**）

## 1. 主干与已合并

- `origin/main` = **`12699c55`**（PR #215/#216/#217/#218/#219/#221 已合）
- 已合并内容：ONT-02 工作台增量、闸门裁决留档 + P0-06 收口、菜单基线（现状 83 行固化）、
  类卡片视图（§3.1 主体 + 用户实测三个修复）、类详情抽屉 + 深链、
  旧链路事件基线 + 执行号切片一/二 + 同 SHA 三轮记录 + 守望脚本修复。

## 2. 开着的 PR（**CI 跑完即可合；闸门若 exit 6/5 需人工裁决留痕**）

| PR | 分支 | 内容 | CI 状态（截至 2026-12-16 22:30） |
|---|---|---|---|
| **#222** | `feat/p101-chat-event-baseline` | 执行号进 Agent 直调/API 入口 + 同一执行上下文取号；备份恢复对账；V1.3 计划入库 | pass=8 pending=1 |
| **#223** | `feat/v13-d01-p0-01` | D01 · P0-01 授权范围与调度身份复核（生产代码零改动） | fail=1（unit shard 3）pending=6 |
| **#224** | `feat/v13-a01-p1-02` | A01 · P1-02 统一知识检索接入（含代码审查整改） | pending=9 |
| **#225** | `feat/v13-b01-p0-02` | B01 · P0-02 真实向量发布与恢复取证（生产代码零改动） | pending=9 |
| **#226** | `feat/v13-d03-ont-02` | D03 · ONT-02 类详情与工作台回归（前端修复 + 测试） | pending=9 |
| **#227** | `feat/v13-c01-p0-03` | C01 · P0-03 PDF 表格恢复与混排验证 | pending=9 |

合并方式：闸门 pass ⇒ 直接 admin squash；exit 6/5 ⇒ 先写 PR 评论逐条说明依据再 admin squash
（PR #215/#217/#218/#220/#221 已有先例）。

## 3. 四条执行线（每线独立工作区 + 独立测试库 + 独立 Milvus 库）

| 线 | 包 | 工作区 / 分支 | 测试库 | Milvus 库 | 状态 |
|---|---|---|---|---|---|
| A | A01 · P1-02 统一知识检索接入 | `.worktrees/v13-a01` / `feat/v13-a01-p1-02` | `qa_metadata_test_v13a01` | — | ✅ 已完成 + 代码审查整改（2 HIGH + 5 MEDIUM + 3 LOW 全修）⇒ **PR #224** |
| B | B01 · P0-02 真实向量发布与恢复 | `.worktrees/v13-b01` / `feat/v13-b01-p0-02` | `qa_metadata_test_v13b01` | `qa_v13b01` | ✅ 已完成（38 passed；生产代码零改动）⇒ **PR #225** |
| C | C01 · P0-03 PDF 表格恢复与混排 | `.worktrees/v13-c01` / `feat/v13-c01-p0-03` | `qa_metadata_test_v13c01` | `qa_v13c01` | ✅ 已完成（154+13 passed；合成件口径 0.9997，真业务未取证）⇒ **PR #227** |
| D | D03 · ONT-02 类详情与工作台回归 | `.worktrees/v13-d03` / `feat/v13-d03-ont-02` | `qa_metadata_test_v13d03` | `qa_v13d03` | ✅ 已完成（前端 68 + 后端 51 passed）⇒ **PR #226** |
| D | D01 · P0-01 授权范围与调度身份复核 | `.worktrees/v13-d01` / `feat/v13-d01-p0-01` | `qa_metadata_test_v13d01` | — | ✅ 已完成（生产代码零改动）⇒ **PR #223** |

### 接续动作（2026-12-16 22:30 更新）

**五条线全部完成并已开 PR（#223 #224 #225 #226 #227）；#222 尚在跑**。

1. 等 6 个 PR 的 CI 落定 ⇒ 按「闸门 pass 直接合 / exit 6 先写依据再 admin squash」合并；
   ⚠️ **#223 的 `Backend / unit shard 3` 已红**（run 49810990145，日志待 run 完成后取）
   ⇒ 先看日志定性：是 flake（如 pytest-timeout 600s Milvus flush 级联）还是真失败。
2. 各线仍未取证（不阻塞合并、影响后续验收/启用）：
   - **A01**：真实向量召回（等 B01 语料）、C07/V13-02 中途撤权（归 D05/D07）；
   - **B01**：真实语义模型（bge-m3）召回、生产 Milvus `default` 库口径；
   - **C01**：真实/脱敏业务集质量（无授权来源）；批 2 的 86.95% 仍属未达标基线；
   - **D03**：未登录 real 401/403、语义搜索运行时用例、非 admin 真机深链显示名、真机联验；
   - **D01**：Oracle 1521 未监听 ⇒ D01.02 的 Oracle 真实执行 `not_executed`；生产调度身份数未知。
3. 合并后按总控顺序推 **D02（业务对象目录授权）**、**B02（Excel 模板图片换版）**、
   **D04 / D06 / D05**、**A02 / A03 / A04 / A05**、**B03**、**D07**。
4. **新候选版三轮**（旧版三轮不能代替新候选验收）：本轮 PR 合完 ⇒ 冻结主干 SHA ⇒
   `scripts/three_round_regression.sh <run-id> <out-dir> 3`。

## 4. 隔离纪律（每个执行会话都必须遵守）

- 只连**自己那一个**测试库；绝不连/清 `qa_metadata`（本地开发库）与别人的 `qa_metadata_test_*`。
- Milvus 共享 ⇒ 必须设 `MILVUS_DB_NAME=qa_v13<线>`；**绝不 drop `default` 库的集合**
  （本地开发库在用；仓内 `guardIsolatedDatabase` 本来也会在默认库上拒绝破坏性清理）。
- Neo4j 只用 `bolt://localhost:7688`（容器 `qa-neo4j-test`），**不碰 7687 生产实例**。
- Oracle 业务源只读；不部署生产、不外发业务内容、不代签验收。
- **同机同一时间只允许一条线跑 pytest**（曾出现两条 pytest 争用同一测试库 TRUNCATE 互锁 ⇒ exit=3）。
- 脚本/工作区只在各自 worktree 内改；**不要 push**（合并由负责人做）。

## 5. 已知的坑（换会话后别再踩）

1. **squash 合并后下游分支必须 rebase** —— 否则 GitHub 判 `CONFLICTING` 并**静默不派发 CI**（无报错）。
2. **没有 open PR ⇒ 推分支不触发 CI**（工作流触发在 `pull_request`）⇒ 推完要开 PR 才会跑。
3. **替身对象形状必须等于生产形状** —— A01 的白名单用例用 `SimpleNamespace(username=…)`，
   而真实 `CurrentUser` 只有 `userId` ⇒ 白名单恒不匹配（灰度到人实际是全量或全无）。
   已写进记忆 `qa-system-fake-green-wrong-object-shape`。
4. **PR 判决要看真实状态** —— 任务书里的「#219/#221 待合并」可能已过时（本记录写时均已合）。
5. **merge-gate 的 exit 6 是预防性假拦**（CI 相关面变化）—— 逐条写清依据后 admin squash 即可。
6. **Milvus 本地实例曾损坏**（`collection.load()` 永久挂住 + `Timestamp lag too large`）——
   复位流程与向量重建见记忆 `qa-system-milvus-local-reset-procedure`。

## 6. 本地栈现况

- 已按 `12699c55` 重发：后端 `sha256:cb03f`、前端 `index-1ubZFVh7.js`、迁移 `0216 (head)`。
- 本体类读开放、写受 owner ACL；用户的「维护部门/责任人」保存已生效（库里 3 个类已填，待维护 66→63）。
- 受控数据源下用 `deepseek-chat` 需在 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`
  （本地已加 `deepseek-chat`）；生产写入仍等统一发版窗口。

## 7. 下一步顺序（总控 §2）

1. #222 / #223 CI 落定 ⇒ 合并；
2. A01 复审 ⇒ push + PR；B01 完成 ⇒ 复审 ⇒ push + PR；C01 / D03 回报 ⇒ 同样处理；
3. 之后按派单顺序推 **D02（业务对象目录授权）**、**B02（Excel 模板图片换版）**、**C01 剩余**、
   **D04 / D06 / D05**；
4. **新候选版三轮**（V1.3 明确「旧版三轮不能代替新候选验收」）：#222/#223/各线 PR 合完 ⇒
   冻结主干 SHA ⇒ `scripts/three_round_regression.sh <run-id> <out-dir> 3`；
5. **G1 汇总**（D07）：跨线 J01–J08 + 同版三轮 + 迁移恢复 + 独立门禁裁决 + 生产条件证据。

## 8. 硬约束（生产）

生产侧验证**一律等统一发版窗口**：不做生产迁移、回填、授权或流量切换；
生产数字未知**写「未知」不写零**；不改生产 `.env` 的 `SECRET_KEY`。

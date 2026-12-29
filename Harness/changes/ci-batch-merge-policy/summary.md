# 变更：CI 并行合并执行策略

- **日期**：2026-12-29
- **作者**：Claude
- **Phase**：N/A 政策类变更（无代码、无迁移）
- **状态**：done
- **关联变更**：无
- **迁移版本**：N/A
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-ci-batch-merge-policy.md`

---

## 1. 需求

**背景**：仓库的 CI（`ci.yml`）每个 PR 一轮 **9 个 job**（前端 1 + 后端 unit 4 + integration 4），且 concurrency 按 ref 分组 —— PR 之间互不互斥。**并行 PR 一多，runner 队列被线性拖长**：2026-12-29 实测单 job 从 ~20 分钟被拖到 30~90 分钟，多个 PR 撞满 1h30m 超时被判 `cancelled` ⇒ 门禁判「不可用 job」⇒ 必须复跑，越排越久。

**当天的实际教训**：
- 5 个整改包（#375–#379）各自排队 → 经所有者决定合成 **#380**（一轮 CI）。
- 5 个 PR（#381–#385）各自排队 → 合成 **#386**（一轮 CI）。
- 两次都**零冲突**（改动文件两两无交集）、合并后本地核验通过。

**验收标准**：
- 新增一条 Harness 规则：**并行 CI > 2** 且满足「可合并运行」条件的 PR，**自动**合成一条分支 + 一个 PR 只跑一轮 CI。
- 规则写清触发条件、执行步骤、排除条件、与既有权衡（门禁失败集合对差、不能取消 main push 基线）的接口、反模式。
- **运行进度门槛（2026-12-29 补）**：并入批前逐个检查在跑 CI 的进度（已完成 job 数 ÷ 该 run 总 job 数）；**进度 ≥ 1/3 的不并入**（让它跑完，不取消），**只把 < 1/3 的**（含 queued/刚起跑 0%）合并并统一从 0 跑一轮——避免把快跑完的 CI 又从头来一遍。
- 在 `Harness/agents/owner.md` 索引 + `开发流程规范.md` 交叉引用。

## 2. 设计评审

| 方案 | 描述 | 取舍 |
|---|---|---|
| **A. Harness 规则文档 + 控制器自动执行** | 新增 `Harness/rules/CI并行合并执行策略.md`，把触发/步骤/排除/反模式写清；控制器照规则自动合 | ✅ 选用 —— 与仓库既有治理风格一致（Harness=SSOT，review 时可查） |
| B. GitHub Actions 里自动合并 PR 的 bot | 用 workflow 自动建集成分支 | ❌ 不选 —— 改 `.github/workflows/**` 属 CI 相关面，会触发门禁 `CI_SURFACE_CHANGED`；且合并语义需要人工判断（哪些「必须独立」） |
| C. 仅改 workflow concurrency 限流 | 用 concurrency 串行化 PR CI | ❌ 不选 —— 只串行不减 job 总量，等待更久；且改 workflow 同样触发 CI 面 |

**最终决定**：方案 A（规则文档 + 自动执行），不新增代码与 workflow 改动（**本变更不触碰 CI 相关面**）。

## 3. 数据模型变更

无（无表、无迁移）。

## 4. 接口契约变更

无（无 API / DTO / 状态机）。

## 5. 实现要点

- 新增 `Harness/rules/CI并行合并执行策略.md`：触发条件（并行 CI > 2 + 同基点 / 无文件交集 / 无依赖 / 就绪 / 可复核 + **运行进度门槛 < 1/3 才并入**）、执行步骤（列候选 → 判定 → 建合并分支 → 本地快验 → 推送开合并 PR → 关闭原 PR + 留指向评论 + 取消其排队 run → 门禁裁决 → 台账改指）、排除条件（hotfix / 明确独立 / 有交集 / 基点落后 / 有依赖 / Draft）、与门禁的接口、反模式、实战记录。
- 更新 `Harness/agents/owner.md` 的规则索引加一行。
- 更新 `Harness/rules/开发流程规范.md`：在「CI 合并判据（失败集合对差）」节末加「并行 CI 合并（当轮 CI 超 2 个）」小节指向新规则。
- 不触碰 `.github/workflows/**`、`backend/app/utils/ci_*.py`、`frontend/**` ⇒ 不进入 CI 相关面。

## 6. 测试

政策类变更（纯文档）：无代码测试。
验证：`git diff --check` 无新增报错；链接路径相对正确（规则 ↔ owner ↔ 开发流程规范 ↔ changes）。

## 7. 安全审查

不触发（无认证 / 密钥 / SQL / 用户输入 / 外部 API 代码变更）。规则本身含约束：不得取消 main push run（门禁基线）、不得为变绿而删断言/降覆盖。

## 8. 部署验证

不涉及部署（纯文档）。CI 对文档 PR 照常跑（该 PR 本身不触碰 CI 相关面）。

## 9. 关联

- 规则：`Harness/rules/CI并行合并执行策略.md`
- 索引：`Harness/agents/owner.md`
- 交叉引用：`Harness/rules/开发流程规范.md`（§CI 合并判据 → 并行 CI 合并）
- 实战：#380（#375–#379 五合一）、#386（#381–#385 五合一）
- Memory：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-ci-batch-merge-policy.md`

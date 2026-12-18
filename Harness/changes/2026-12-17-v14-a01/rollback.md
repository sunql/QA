# A01 · V1.4 统一检索与业务域隔离 —— 回退验证

- **日期**：2026-12-18
- **代码 commit**：`bce8d644` + `0a683231`
- **回退口径**：任务书 §6「按入口关闭统一检索，复验旧路由相同授权。**不可证明时暂停该入口**」

## 1. 回退机制（**不发版**）

统一检索是**入口级旁路** ⇒ 回退 = **逐入口把开关置 0**，**不需要回滚代码**：

| 入口 | 回退开关 | 关闭后 | 代码 |
|---|---|---|---|
| Chat | `CHAT_DOC_CONTEXT_UNIFIED=0` | 回到 `searchProcurementDocuments`（调用形态逐字不变） | `entry_adapter.py:275-285`（`_legacyEvidence`） |
| Agent | `AGENT_PROCUREMENT_UNIFIED=0` | 同上 | 同上 |
| API | `PROCUREMENT_DOCUMENTS_UNIFIED=0` | 同上 | 同上 |

⚠️ **禁止全局打开**：`ENABLE_KNOWLEDGE_FACADE` 本包**未动**（仍默认关）
⇒ 统一编排只可能在入口级开关打开时生效。

⚠️ **回退的副作用（本包新增）**：关闭旁路 ⇒ 走旧路径 ⇒ `EntryRetrieval.outcome = LEGACY`
⇒ **不再有状态语义**（旧路径本来就没有）⇒
- Chat：注入块**不再有**「可能不完整」标记（恢复 V1.3 的逐字不变）；
- Agent：工具输出的 `retrievalStatus` 变成 `OK` / `NOT_VISIBLE`（按有无证据判）；
- API：响应头 `X-Retrieval-Status` 同样退化。

⇒ **回退 = 恢复 V1.3 的对外形态**（这是期望的：回退就是回到旧行为）。

## 2. 回退演练实测（**旧路由相同授权**）

证据：`Harness/changes/2026-12-17-v14-a01/route-diff.csv`（**54 行** =
9 用例 × 3 入口 × 2 路径）⇒ **每行都成对给出 legacy / unified**。

### 2.1 授权结果必须一致（回退 ≠ 放权）

| 用例 | 条件 | legacy | unified | 判定 |
|---|---|---|---|---|
| `C03-CROSS-ORG` | 点名了不可见对象 | 命中 **0** | 命中 **0**（`EMPTY`） | ✅ **授权一致** |
| `X02-EMPTY-AUTH` | 空授权 | 命中 **0** | 命中 **0**（`EMPTY`） | ✅ **授权一致** |
| `C02-OLD-VERSION` | 旧版 / 过期文档 | 命中 `DOC-2`（过期项被目录闸拦下） | 命中 `DOC-2` | ✅ **授权一致** |
| `CONTRACT-TYPE` | 合同类型限制 | 命中 `DOC-2` | 命中 `DOC-2` | ✅ **授权一致** |

⇒ **回退不改变授权面**：两条路径用的是**同一批闸**（密级 / 目录状态 / P0-02 指针）。

### 2.2 允许的差异（**只多不少，且不越权**）

| 用例 | legacy | unified | 差异 | 判定 |
|---|---|---|---|---|
| `C01-ONLY-4TH` | 命中 **0**（旧路径 `topK=3` 写死 ⇒ 第 4 条**根本取不到**） | 命中 **`DOC-4`**（扩召窗口 3→15 ⇒ 取到） | unified **多**召回相关文档 | ✅ 预期（扩召**只改取多少**，不改能看什么） |
| `RB-TIMEOUT-PARTIAL` | 命中 3 | 命中 3 + `TIMEOUT` + `incomplete=1` | unified **多**了「不完整」标记 | ✅ 预期 |
| `RB-DOMAIN-INVISIBLE` | 命中 1 | 命中 1 + `DEGRADED` | unified **多**了「域可见性不可判定」的降级标记 | ✅ 预期 |

⚠️ **反向差异（unified 少召回）**：**无** ⇒ 统一路径**没有**把旧路径能看到的
内容变成看不到（扩召只增不减）。

## 3. 不可证明时的处置（本轮**未触发**）

| 情形 | 处置 |
|---|---|
| 某入口**无法证明**旧路由与新路由的**授权等价** | **暂停该入口**（开关保持 0）⇒ 本轮**未触发**：三个入口的授权结果在 2.1 的四个用例上**逐项一致** |
| 权限口径不可解析（`KnowledgeScopeError`） | **fail-closed**（空 + 降级）⇒ **不回落旧路径**（回落 = 跳过域级授权 = fail-open）⇒ 与「回退」是**两件事**（回退是**运维主动关开关**，fail-closed 是**系统自己拒绝降级**） |

## 4. 回退复跑命令

```bash
cd backend
# 逐入口关开关 ⇒ 旧路径（`path=legacy`，`outcome=LEGACY`）
CHAT_DOC_CONTEXT_UNIFIED=0 AGENT_PROCUREMENT_UNIFIED=0 PROCUREMENT_DOCUMENTS_UNIFIED=0 \
  ./run_a01_tests.sh -q app/tests/unit/test_v13_a01_entry_cases.py

# 或用对照脚本同时产出两条路径的对照行
.venv/bin/python -m scripts.v14_a01_route_diff \
  --cases app/tests/fixtures/v14_a01_entry_cases.json \
  --out-dir ../Harness/changes/2026-12-17-v14-a01 --commit "$(git rev-parse HEAD)"
```

## 5. 代码级回退（若需**撤销**本包改动）

| 改动 | 回退方式 |
|---|---|
| 三入口的消费度改造 | `git revert bce8d644`（或逐入口把状态载体摘掉）⇒ 默认态本就逐字不变 |
| V21 的实体打分两档 | `git revert 0a683231` ⇒ 中文名命中回到恒 0.6（**注意**：前端若按 `matchScore` 做过阈值判断，见 `d10-sync.md` §1.1） |
| 新增文件（`entry_retrieval_port.py` / 两个测试 / 脚本 / 夹具） | 直接删除（**零引用**：A02 未接入前不影响任何生产路径） |

⚠️ **本包**零迁移** ⇒ 回退**不需要** `alembic downgrade`。

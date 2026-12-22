# INT-03 · V1.5 回退与恢复（真实模型融合与评测收口）

## 1. 本包引入的**可回退项**

| 项 | 性质 | 回退方式 |
|---|---|---|
| 增强开关（`CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` / `CHAT_DOC_CONTEXT_UNIFIED`） | **进程内**环境变量 | 运行器在 `finally` 中 `os.environ.pop` 复原 ⇒ 进程退出即失效；**不写任何配置文件**、不碰 `.env` |
| 制度原件撤权位（`document_catalog.ai_context_enabled`） | **专用测试库**的元数据行 | `revokePolicyDocument` 的对偶 `restorePolicyDocument`；本包每次探针**自动恢复**（`finally`） |
| 采购夹具行（`v14a05_proc.proc_order_line`） | **专用测试库**的独立 schema | `dropProcurementFixture`；或直接销毁测试库 |
| 本轮结果目录 | `Harness/changes/2026-12-22-v15-int03/artifacts/` | **只增不改**：重跑写新目录；`generate` 默认**拒绝覆盖**既有结果（须 `--resume`） |
| 题库 / 名册 / 四模式计划 | **未改动** | 无需回退（sha256 与 A04/A05 归档一致） |
| 迁移 | **无 DDL**（head 仍为 0225） | 无需 downgrade |
| CI 基线 `baseline.csv` | **未改** | 无需回退 |

⇒ **本包不引入任何需要「回滚生产」的动作**：没有部署、没有配置变更、没有迁移、
没有流量开关的持久化写入。

## 2. 恢复步骤（异常时的标准动作）

```bash
# ① 确认增强开关未泄漏到任何持久化位置
grep -rn "CHAT_DOC_CONTEXT" backend/.env backend/docker 2>/dev/null || echo "无持久化写入（预期）"

# ② 恢复制度原件的可检索状态（若上一次运行在探针中途被杀）
cd backend
.venv/bin/python - <<'PY'
import asyncio, sys
sys.path.insert(0, ".")
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from scripts.eval.fusion.policy_fixture import restorePolicyDocument

async def main():
    url = "postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15a"
    eng = create_async_engine(url)
    async with AsyncSession(eng) as s:
        await restorePolicyDocument(s)
    await eng.dispose()
    print("制度原件已恢复")

asyncio.run(main())
PY

# ③ 销毁本轮夹具（可选；专用库整体可销毁）
.venv/bin/python -c "import asyncio,sys; sys.path.insert(0,'.'); \
from scripts.eval.fusion.procurement_db_fixture import dropProcurementFixture; \
asyncio.run(dropProcurementFixture('postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15a'))"

# ④ 隔离本轮结果（保留失败与批准记录，不删除）
mv Harness/changes/2026-12-22-v15-int03/artifacts \
   Harness/changes/2026-12-22-v15-int03/artifacts-$(date +%Y%m%dT%H%M%SZ)
```

## 3. 异常形态与处置

| 异常 | 处置 | 责任人 |
|---|---|---|
| 模型不可用 / 端点不可达 | 运行器返回退出码 **4**（`BLOCKED`），**只计预跑**，不产出正式分 | 执行环境 / 模型管理员 |
| 受控数据名单闸拒绝 | 抛 `ModelNotAllowedError` ⇒ **fail-closed**，不调用模型 | 安全 / 模型管理员 |
| 制度原件撤权后仍进 prompt | 撤权探针判 `unknown` ⇒ **不判通过**（生产闸门未生效） | A 线（查目录闸） |
| 答案泄露已撤权原文 | 判 `leaked` ⇒ **立即停止受影响路径**，隔离本轮结果 | A 线 + D 线（权限） |
| 三类退化未被阻断 | `degrade` 退出码非 0 ⇒ **阻止发布** | A 线（评分器口径） |
| 候选题混入正式集 | 正式集排除，原因码 `not_approved` ⇒ **不扩充分母** | 业务负责人（正式批准） |
| 迁移头漂移 | 本包无 DDL ⇒ 与本包无关 | D02 / D03 |

## 4. 回退前后对照（须核对项）

| 核对项 | 回退前 | 回退后（预期） | 核对方式 |
|---|---|---|---|
| 增强开关 | 运行器进程内 `0/1` | **未设置**（进程退出） | `env \| grep CHAT_DOC_CONTEXT` ⇒ 空 |
| 制度原件 `ai_context_enabled` | `false`（探针中） | `true` | `SELECT ai_context_enabled FROM document_catalog WHERE document_id='POLICY-PROC-001'` |
| 题库 / 名册 / 计划 sha256 | 见 `baseline.md` §6 | **不变** | `git diff --stat` 为空 |
| 迁移 head | 0225 | **0225** | `alembic heads` |
| 业务数据 | 只读 | **无写入** | 夹具 schema 独立；`evidence` 行由生产只读链路自动落（测试库） |
| 审计 | Token 计量落 `session_token_usage`（测试库） | 保留（**不删除失败与批准记录**） | 查询测试库 |

## 5. 不可回退 / 不可承诺的事项

| 事项 | 说明 |
|---|---|
| 已交付到用户本地的副本 | **不承诺远程撤回**（与 CHAT-02 的口径一致） |
| 已生成的答案正文 | 回退开关**不会**删除已产出的答案；历史隔离靠 `history_visibility` 的读取时判定 |
| 业务签核 | 本包**不代签** ⇒ 回退不改变「批准 = 0」的事实 |
| 口径争议 | 本包**不裁定** ⇒ 回退不改变 12 项争议的未决状态 |

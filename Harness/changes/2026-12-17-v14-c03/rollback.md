# C03 · V1.4 回退方案（研究任务租约与实例恢复）

2026-12-19　｜　基线 `85d10606`　｜　本包改动 = 2 个新文件 + 4 个改动文件 + 2 个测试文件

## 1. 回退目标（任务书 §6）

> **回退验证**　恢复单实例调度并停止新增领取，保留台账，按持有者核对后再恢复。

⇒ 回退**不是**「把代码改回去」，而是**先止血、再核对台账、最后才谈恢复**：
回退到旧的「启动即全孤儿」语义 = 把多副本安全性退回去 ⇒ 在多副本部署下**会误杀**。

## 2. 三级回退（按侵入性从小到大）

### L1 · 只停周期回收守护（**首选止血**，秒级、可逆）

周期回收是「自动释放崩溃会话执行权」的执行者；停掉它 ⇒ 崩溃会话会**等租约到期**
（租约 300s）后由**下一次进程重启**的启动期回收收走。

```bash
# 方式一（推荐，零代码）：把回收周期调大到「等于租约」，实质停用自动回收
#   在 compose 的 backend 环境变量里加：
#   RESEARCH_TASK_REAP_INTERVAL_SECONDS=86400
docker compose -f docker/docker-compose.yml -f docker/docker-compose.centos.yml \
  up -d --no-build backend
```

⚠️ 注意：**停掉周期回收后，崩溃会话的解锁时间从「≤6 分钟」变成「≤ 租约 + 一次重启」**
⇒ 运维须知会变（见 §5 通知口径）。

### L2 · 代码回退到基线（**保留台账**，需停机窗口）

```bash
cd <repo>
git checkout 85d10606 -- \
  backend/app/services/research_task_service.py \
  backend/app/services/research_session_service.py \
  backend/app/api/v1/research.py \
  backend/app/main.py
# ⚠️ 新文件 research_task_lease.py 可留可删（基线不引用它 ⇒ 留着不生效；
#    但**必须**同时删掉 unit/test_v14_c03_lease_contract.py，否则该守卫会红）
rm -f backend/app/tests/unit/test_v14_c03_lease_contract.py
# 重启后端（按 ops runbook 的方式）
docker compose ... up -d --no-build backend
```

回退后**语义变化**（必须知会）：
- 启动回收恢复为「标**全部** leased 为 orphaned」⇒ 多副本下会误杀别的副本的活跃任务
  ⇒ **回退只在单副本部署下安全**；
- `research_task` 表**保留**（**不删表、不删列**）⇒ 台账历史可查；
- `worker_id` / `lease_until` 列保留但**不再被消费**（回到「只记录」）。

### L3 · 数据回退（**不建议，通常不需要**）

台账是**只增不改**的历史记录；无需回退数据。
若确需清理**测试/演练**遗留：

```sql
-- ⚠️ 只读核对先行（生产执行须由发布负责人确认）
SELECT status, count(*), min(created_at), max(created_at)
FROM research_task GROUP BY status;
```

## 3. 回退后的**台账核对**（任务书要求「按持有者核对后再恢复」）

```sql
-- 1) 各状态台账量（判断是否有大量 orphaned / interrupted 需要解释）
SELECT status, count(*) FROM research_task GROUP BY status;

-- 2) 仍在租约内、但持有者进程已不在的台账（回退到旧语义后会被启动回收误杀 ⇒ 需先处理）
SELECT id, session_id, worker_id, lease_until, updated_at
FROM research_task
WHERE status = 'leased'
ORDER BY lease_until;

-- 3) 被中断但未处置的 pending 台账（用户需自行 abort / 重答检查点）
SELECT id, session_id, turn_id, created_at
FROM research_task
WHERE status = 'pending' AND created_at < now() - interval '10 minutes';
```

核对结论**必须写进**回退记录：哪些台账是「确实死了」、哪些是「别的副本正在跑」。

## 4. 生产只读核对命令（**部署前**，不写库）

```bash
# 当前副本数（应为 1；>1 ⇒ 必须用本包的租约语义，不能回退到旧语义）
docker compose -f docker/docker-compose.yml -f docker-compose.centos.yml ps backend
docker inspect qa-backend --format '{{.Config.Cmd}}'     # 期望：无 --workers

# 研究台账现状（只读）
docker exec qa-backend python -c "
import asyncio
from sqlalchemy import text
from app.infrastructure.database import getSessionFactory
async def main():
    async with getSessionFactory()() as s:
        rows = (await s.execute(text(
            \"SELECT status, count(*) FROM research_task GROUP BY status\"))).all()
        print(rows)
asyncio.run(main())
"
```

## 5. 回退时的**通知口径**

| 项 | 旧语义（回退后） | 新语义（本包） |
|---|---|---|
| 崩溃会话解锁 | 立即（下次重启）/ 永久（不重启） | ≤ 租约(300s) + 回收周期(60s) ≈ **6 分钟** |
| 另一副本启动 | **会**误杀活跃任务 | **不会**（租约有效即不动） |
| 长任务 | 无续租（原来也不消费租约） | 续租心跳（租约/3） |
| pending 台账 | 永不处置（需人工 abort） | 落 `interrupted`（独立记录，不动会话） |

## 6. 恢复（重新启用本包语义）

```bash
git checkout <本包提交> -- backend/app/services/research_task_service.py \
  backend/app/services/research_task_lease.py \
  backend/app/services/research_session_service.py \
  backend/app/api/v1/research.py backend/app/main.py
git checkout <本包提交> -- backend/app/tests/unit/test_v14_c03_lease_contract.py
python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_c03_lease_contract.py \
  app/tests/integration/research/test_v14_c03_research_task_lease.py
```

恢复判据：上述两个文件全绿（26 条）+ 启动日志出现
`研究任务回收守护启动（间隔 60s）`。

## 7. 回退**不可逆**的部分（须提前知会）

| 项 | 说明 |
|---|---|
| `research_task.status` 新增 `interrupted` | 回退到旧代码后该值**不被识别**（旧代码只认 pending/leased/done/failed/orphaned）⇒ 旧代码**不会**动它 ⇒ 安全（只是台账里多一类终态） |
| `worker_id` 值的形状变化 | 新：`{host}:{pid}:{nonce}`；旧：`{host}:{pid}` ⇒ 回退后新旧行的形状**不一致**（仅影响人工排查的可读性，不影响逻辑） |
| 收尾写带持有者守卫 | 回退后失主拒写**消失**（回到 `status='leased'` 判据）⇒ 这是**已知弱化**，回退即接受该风险 |

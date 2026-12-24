# GOV-01 数据 / 本体 / 知识质量联查 · 回退与恢复

## 1. 本包**没有**上线（默认不可用）

| 项 | 状态 |
|---|---|
| 生产部署 | **未部署**（不触碰生产） |
| 生产开关 | `ENABLE_GOV_QUALITY_SCAN`（**默认关**）⇒ `POST /api/v1/governance/quality/scan` 对外 **404** |
| 读端点 | `GET /rules` / `/issues` / `/issues/{id}` / `/issues/{id}/events` / `/summary` / `/trend` **始终注册**（登录即可，但只返回可见集合）⇒ **回退不影响读** |
| 数据 | **三张新表**（`gov_quality_scan_batch` / `gov_quality_issue` / `gov_quality_issue_event`）⇒ 生产为空表（迁移本身零数据写入） |
| 业务表 | **零改写**（扫描只写 `gov_quality_*`）⇒ 回退**不产生**业务数据副作用 |
| G1–G5 签署 | **不代签** |

⇒ **回退门槛：代码未上线 ⇒ 无生产回退动作**；下面是「若已部署」的完整步骤。

## 2. 回退步骤（若已部署）

### 2.1 业务层回退（**一级开关，秒级，无数据副作用**）

1. **暂停新增扫描**：`ENABLE_GOV_QUALITY_SCAN=false`（重启或热加载）
   ⇒ `POST /api/v1/governance/quality/scan` 返回 **404**；
2. **验证原页面仍在**：
   - `GET /api/v1/governance/quality/issues` ⇒ 200（**历史台账照常**）；
   - `GET /api/v1/governance/quality/summary` ⇒ 200（逐类状态与可见计数照常）；
   - `GET /api/v1/governance/quality/trend` ⇒ 200（趋势照常）；
   - `GET /api/v1/governance/quality/rules` ⇒ 200（规则清单照常）；
   - 前端「数据质量」页其余 tab（规则 / 评分 / 报告 / 向导）**一字不变**；
3. **必要时摘掉整组路由**：`git revert` 本包提交（见 §2.2）。

> ⛔ **回退不删任何数据**：`gov_quality_*` 三表的历史批次、问题台账、事件流水
> **原样保留**；已关单 / 已重开的历史**不动**。
> ⛔ **回退不动业务表**：本包**从不**批量改业务数据 ⇒ 无「需要回滚的数据写入」。

### 2.2 代码层回退

| 变更 | 回退影响 |
|---|---|
| 新增 `app/domain/gov_quality_models.py` / `gov_quality_schemas.py` | 删除即可，无外部引用（仅本包路由与服务引用） |
| 新增 `app/services/gov_quality/`（7 个模块） | 删除即可 |
| 新增 `app/api/v1/gov_quality.py` + `main.py` / `_testapp.py` 接线 | 删除即可（**摘掉路由** ⇒ 整组 404） |
| `app/domain/models.py` 注册三张新表 | 删除即可（表还在，只是不再被 ORM 映射） |
| `app/config.py` 新增 `enableGovQualityScan` | 删除即可（⚠️ `test_开关清单与config一致` 要求两态表同步登记 ⇒ **两处一起删**） |
| `app/tests/unit/test_feature_flags_two_state.py` 登记一行 | 与上一行同步删 |
| `backend/alembic/versions/0231_*.py` | ⚠️ 见 §3（**有数据时 downgrade 会响亮失败**） |
| 前端 `pages/quality/GovernanceQualityPanel.tsx` 等 5 个文件 + DataQualityPage 一处接线 | 删除即可 |

### 2.3 前端回退

前端**不依赖**后端开关即可用（读端点始终在）⇒ 只想摘掉扫描按钮时，
回退 `DataQualityPage` 的第 5 个 tab 接线即可（其余 tab 不受影响）。

## 3. 数据库回退（⚠️ **有数据时 downgrade 会响亮失败**）

```bash
# ⚠️ alembic 读 .env 的 DATABASE_URL ⇒ 必须显式导出，否则会打到别的库
export DATABASE_URL="postgresql+asyncpg://<user>:<pwd>@<host>:5434/<db>"
cd backend
alembic downgrade 0230
```

- **表为空** ⇒ 正常降级（删三张表），退出码 **0**；
- **表里有行** ⇒ **拒绝降级**，退出码 **1**，报文形如
  `RuntimeError: 拒绝降级：gov_quality_issue 里还有 N 行 —— 先导出并人工确认（不静默删数据）`
  ⇒ **不静默删数据**（这是刻意的：台账里有「谁在什么批次发现了什么问题」的审计流水）。

**处置顺序**：先导出（`\copy` 三张表到 CSV 归档）⇒ 再 `DELETE` ⇒ 再 downgrade。

## 4. 迁移号编排的硬约束

`0231` 的 `down_revision = "0230"`，`0230` 来自 **ONT-08**。

⇒ **合并顺序必须 ONT-08 → GOV-01**；否则 main 上缺 0230 ⇒ 0231 **悬空**
（`alembic upgrade head` 失败）。
⇒ 同理，**回退**也是逆序：先退 GOV-01（0231→0230），再退 ONT-08（0230→0229）。

## 5. 复跑条件

| 场景 | 复跑命令 |
|---|---|
| 合并顺序搞反（0230 缺失） | 先合 ONT-08，再 `alembic upgrade head` ⇒ 应停在 `0231 (head)` |
| 开关打开后行为异常 | `ENABLE_GOV_QUALITY_SCAN=false` ⇒ `POST /scan` 404，读端点照常 |
| downgrade 被拒（有数据） | 导出 → 清空 → 再 downgrade（**不**用 `--force` 绕过守卫） |
| 合并后回归 | 见 `verification.md` §1 的命令（专用库 `qa_metadata_test_v153c`） |

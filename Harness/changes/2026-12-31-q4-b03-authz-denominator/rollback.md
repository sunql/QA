# Q4-B03 · 回退

任务：Q4-B03 授权快照、真实角色与检索分母对账 ｜ 2026-12-31 ｜ 候选 `84167252`

## 1　本包改动了什么（回退面）

| # | 改动 | 性质 | 回退动作 |
|---|---|---|---|
| C1 | 新增目录 `Harness/changes/2026-12-31-q4-b03-authz-denominator/`（六件套 + artifacts + evidence + tools） | **纯新增** | `git rm -r <该目录>` 或 `git revert <commit>` |
| C2 | 新增 `tools/q4b03_reconcile.py`、`tools/q4b03_verify_against_live.py` | **纯新增**（不在 `backend/app/`，不进运行时） | 同 C1 |

**未改动**（回退无涉及）：
- `backend/app/**`（生产代码）
- `backend/alembic/**`（迁移）
- `frontend/**`
- `.github/workflows/**`、CI 基线文件
- `docker/.env`、`backend/.env`
- 共享库 `5433/qa_metadata`（**全程只读 SELECT，零写入**）
- 专用库 `5434/qa_metadata_test_q4b03`（**零写入**）
- Milvus（只读 query，零写入）
- 任何 IAM / 授权行 / 角色 / 密级 / 数据

## 2　回退方法

### 2.1　回退本包提交（最常见）

```bash
cd <worktree>
git revert --no-edit <B03-commit-sha>     # 生成反向提交，保留历史
# 或（若尚未推送且允许改写历史）
git reset --hard 84167252                 # 回到基点
```

⚠️ 本包**不推 main、不开 PR**，回退通常只需在 worktree 内 `git reset` 或 revert。

### 2.2　只删产物、保留工具

```bash
rm -rf Harness/changes/2026-12-31-q4-b03-authz-denominator/{baseline,design,tasks,verification,rollback,summary}.md \
       Harness/changes/2026-12-31-q4-b03-authz-denominator/{artifacts,evidence}
```

### 2.3　工具的运行副作用

| 工具 | 副作用 | 回退 |
|---|---|---|
| `q4b03_reconcile.py` | 仅写 `--out-dir` 指定的 artifacts 目录 | 删该目录；**无 DB 副作用** |
| `q4b03_verify_against_live.py` | 仅写 `--out` 指定的 JSON | 删该文件；**无 DB 副作用** |

两者的护栏都会在连接目标不是「回环 5433 / `qa_metadata`」时 `SystemExit` ⇒
误配目标时**在连库前就中止**，不会碰到别的库。

## 3　「恢复隔离授权及缓存配置」（任务书 §5）

本包**未改动任何授权或缓存配置**，因此**无需**恢复。以下是本包读取到的
**当前配置状态**（供下游判断是否需要调整）：

| 项 | 当前值 | 本包是否改动 | 备注 |
|---|---|---|---|
| `data_permission_grant`（ds=1） | 54 行 / 3 主体 | ❌ 未改 | 撤权需**写**授权行 ⇒ 本包无权限 |
| `data_source.table_acl_enabled` | ds=1 = true，其余 7 个 = false | ❌ 未改 | 见缺陷 D-B03-06 |
| `data_source.table_acl_asset_mode` | 全部 `legacy` | ❌ 未改 | 见 `baseline.md` N4 |
| `data_source.visible_roles` | 全部 NULL | ❌ 未改 | 见缺陷 D-B03-05 |
| `permission_policy_version` | 1 行，`version = 0` | ❌ 未改 | 见缺陷 D-B03-04 |
| 进程内授权缓存 TTL | `DEFAULT_CACHE_TTL_SECONDS = 2.0`（`data_permission_service.py:48`） | ❌ 未改（代码） | 版本绑定 ⇒ 版本变即失效 |
| Milvus v2 集合 | class / property / metric（+ v1 三件） | ❌ 未改（只读 query） | metric 维度全空 ⇒ 恒空 |

## 4　回退后仍需保留的东西（任务书 §5：保留脱敏差异和审计）

即使回退本包提交，下列内容**必须保留**（它们是下游 A02 / A03 / D06 的输入）：

| 保留项 | 位置 | 理由 |
|---|---|---|
| 授权矩阵 726 格 | `artifacts/authorization-matrix.csv` | D06 授权矩阵 |
| 密级矩阵 80 格 | `artifacts/clearance-matrix.csv` | D06、A04/D05 |
| 三套分母口径 | `artifacts/retrieval-denominator.json` | A02、A03 的核心交付 |
| 生产函数复核结果 | `artifacts/live-verification.json` | D09 验收依据 |
| 读侧策略摘要 | `evidence/02-read-side-policy-paths.md` | D06 策略摘要 |
| L 口径辨析 | `evidence/03-l-axis-ambiguity.md` | 避免下游误读 |
| 恒空实例 | `evidence/01-milvus-v2-governance-dimension-probe.log` | D-B03-03 的实测依据 |
| 失败清单与缺陷登记 | `summary.md` §失败清单 / `verification.md` §4 | 不回退 |

⇒ **回退只回退「本包的提交动作」，不回退「本包产出的事实」。**
若产物需要清理，请**先与 D06 确认**下游已消费。

## 5　若下游要求「把矩阵恢复成某个旧口径」

本包的矩阵**没有「旧口径」可恢复**——它是**首次**产出（D01 交的是散点事实，不是矩阵）。
可回退的只有**口径选择**本身，见 `evidence/03-l-axis-ambiguity.md`：

| 若下游认为该用别的口径 | 动作 |
|---|---|
| 该用 R18 验收链分层（L1/L2/L3） | 那是**验收链台账**，不是授权矩阵；矩阵**不改**，两者分开读 |
| 该用密级口径当授权层 | 用 `clearance-matrix.csv`，`authorization-matrix.csv` **不改** |
| 该把 L2 层拆成「域」与「业务对象」两张表 | 已按 `scopeType` 列分好，直接 `grep` 过滤即可，无需重算 |

## 6　回退验证

```bash
cd <worktree>
git status --short                          # 期望：干净（或仅剩刻意保留的产物）
git diff 84167252 --stat -- backend/ frontend/ .github/   # 期望：无输出（生产代码零改动）
psql -h localhost -p 5433 -U qa_user -d qa_metadata -Atc \
  "select count(*) from data_permission_grant"             # 期望：54（本包未动）
```

# V1.2 批次 1｜生产侧待办执行单 · 汇总

> 2026-12-15 · 本文件按 `prod-todo-runbook.md` §6 填写：**逐项写「命令 / 退出码 / 真实计数 / 结论 / 证据路径」**。
> ⚠️ **没有真实输出的项一律记「未核对」，不得写 0。**

> **⏳ 排期决定（2026-12-16，负责人）**：生产侧验证**不在本轮单独发版**，
> 改为**后期统一发版**时一并执行 ⇒ 本单的三项只读核对 + 0215 迁移 + 凭据轮换决策
> **全部顺延到统一发版窗口**，在此之前**不得**对生产做任何写操作（迁移 / 回填 / 授权）。
> 统一发版窗口的前置：① 本批（V1.2 批次 1+2）全部 PR 合并 main；② 出 amd64 镜像与发版方案；
> ③ 按 `thdeploy` 流程走备份 → 迁移 → 切换 → 验收探针。

## 0. 本次交付的内容

| 文件 | 作用 |
|---|---|
| `prod-todo-runbook.md` | 4 项生产侧待办的**只读**命令 + 判据 + 停下条件 |
| `credential-rotation-decision.md` | 凭据轮换决策材料（4 个待决项 D1–D4） |
| `gray-observation.md` | 部署后观测项（5 条硬红线 + 6 组只读 SQL） |

## 1. 逐项状态

| # | 项 | 命令 | 退出码 | 真实计数 | 结论 | 证据路径 |
|---|---|---|---|---|---|---|
| 1 | 存量调度执行身份核对（P0-01.T02） | `python -m scripts.p0_01_schedule_identity_audit audit\|plan` | **未执行（生产侧）** | **未核对** | **未核对** | — |
| 2 | 资产键歧义盘点（P0-01.T01） | `python -m scripts.p0_01_asset_key_backfill dry-run\|shadow` | **未执行（生产侧）** | **未核对** | **未核对** | — |
| 3 | 真实 Milvus 可见性复验（P0-02） | `python -m scripts.eval.run_eval --purge-corpus → --seed-corpus → --run --corpus-only → --compare` | **未执行（生产侧）** | **未核对** | **未核对** | — |
| 4 | 凭据轮换决策（D1–D4） | — | — | — | **待拍板**（D1 provider 侧吊销旧 key = 建议做；D2 `SECRET_KEY` 轮换 = 建议**不做**） | `credential-rotation-decision.md` |
| 5 | 灰度观测 | 部署后执行 | **未执行（生产未发版）** | — | **待统一发版后** | `gray-observation.md` |

> 以上 5 项**统一在后期发版窗口执行**（见文首排期决定）。

> 本地侧已完成并有实测记录的：**本地发版 + 端点冒烟 + 10 个新增验收套件定向复跑**
> ⇒ `Harness/changes/2026-12-15-v12-batch1-handover/local-verification.md`。

## 2. 放行门槛（汇总）

生产侧 1–3 项全部拿到**真实零值证据**之前，**不放行**：

1. 启用调度 `pending = 0`（`null_identity` + `invalid_user`），且 `source_conflict` 逐条有结论；
2. 现役调度依赖的表**不出现在** `zero_match` / `multi_match` 的未处置清单里；
3. A5 在 `purge → seed → run --corpus-only` 口径下 v2 逐项 = 基线。

## 3. 尚未发生的生产动作（本批**未做**）

- ❌ 未执行任何生产迁移 / 回填 / 数据写入；
- ❌ 未推送生产分支、未发版、未改生产 `.env`（含 `SECRET_KEY`）；
- ❌ 未吊销任何 provider 侧凭据（需用户在 provider 后台操作）；
- ❌ 未对 V1.2 批次 1 生成生产发版方案（镜像 amd64 构建 + 传输 + 部署）—— 需要时按 `thdeploy` 技能单独出方案。

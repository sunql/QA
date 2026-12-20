# ONT-06 · 回退与恢复（rollback / recovery）

## 1. 可回退面（本包零生产代码改动）

| 面 | 是否改动 | 回退动作 |
|---|---|---|
| 生产代码 `backend/app`（非测试路径） | **否** | 无需回退（无新增授权例外 / 角色 / 权限放宽 / 迁移 / DDL） |
| 前端 `frontend/src` | **否** | 无需回退 |
| 新增测试 / 支撑 | 是 | `git revert <ont06 测试提交>`（或删除下列新文件） |
| 归档 `Harness/changes/2026-12-20-v14-ont06/` | 是 | `git revert <ont06 归档提交>` |
| 隔离源库 schema `thbi`（仅专用测试库） | 是 | 用例 teardown `DROP SCHEMA IF EXISTS thbi CASCADE`；手工 `DROP SCHEMA IF EXISTS thbi CASCADE` |
| 脱敏演示素材 `fixtures/*.pdf|xlsx` | 是（静态文件） | 删除或重跑 `tools/build_ont06_fixtures.py` |
| 生产库 / 生产权限 / 生产语义版本 / 流量 | **未触碰** | 不适用（**不得**用本包做生产变更） |

新增文件清单（回退删除）：

```
backend/app/tests/integration/_v14_ont06_support.py
backend/app/tests/integration/test_v14_ont06_fixture_scope.py
backend/app/tests/integration/test_v14_ont06_readonly.py
backend/app/tests/integration/test_v14_ont06_cache_revocation.py
backend/app/tests/unit/test_v14_ont06_fixture_truth.py
```

## 2. 回退/恢复步骤（隔离环境）

```bash
# ① 回退代码与归档（本包提交；不触碰生产）
cd <worktree>
git revert --no-edit <ont06-commits...>

# ② 清理隔离源库（仅专用测试库 qa_metadata_test_v14ont06）
psql "postgresql://qa_user:<pw>@localhost:5434/qa_metadata_test_v14ont06" \
  -c 'DROP SCHEMA IF EXISTS thbi CASCADE;'

# ③ 重跑无本包时的基线（确认原只读入口未受影响）
cd backend
TEST_DATABASE_URL=... TEST_NEO4J_URI=boltl://localhost:7688 \
  python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_procurement_copilot_service.py \
  app/tests/integration/test_pending_delivery_summary_api.py
```

## 3. 语义/入口恢复口径（任务书 §6 / T08 E09）

- **新入口**：P1-08 采购只读应用**未交付** ⇒ 当前无新入口可关闭；既有
  `POST /procurement/copilot/messages` 受 `ENABLE_AGENT_ORCHESTRATION` 控制，
  `GET /procurement/pending-delivery/*` 始终只读。正式 E09 演练待 P1-08 与
  已签语义版本到位后执行。
- **恢复原应用与语义版本**：复用既有发布路径（文案/语义用「副本式回滚产生新
  发布标识、历史行保持归档」；见 `2026-12-17-v14-ont03/deliverables/release-audit.csv`）；
  本包不创建新发布、不切流。
- **按范围失效缓存**：若有入口/权限变更，走既有
  `commitGrantWrite`（`bumpPolicyVersion` + `clearCache`）与
  `clearPendingResultCache()`（权限版本监控已注册）；本包未新增缓存。
- **保留最新授权与审计**：不删除授权/审计行；只清理本包测试数据（`thbi` schema
  与每用例 TRUNCATE 的测试库 public 表）。
- **若历史/导出仍泄露，保持受影响交付路径关闭**：已复现的两个缺口（同日结果
  缓存陈旧、Copilot 历史未重验）如实登记；在责任人修复前**不得**把受影响路径
  作为演示"已修复"结论。
- **异常分类 / 责任包 / 复测节点**（T08 要求）：

| 异常 | 分类 | 责任包 | 复测节点 |
|---|---|---|---|
| D1–D7 组织/关闭/无日期/单位口径偏差 | 绑定/查询缺口（非本包修改） | 采购查询 / 绑定线（P1-08 依赖） | 绑定补齐后重跑 `test_v14_ont06_fixture_scope.py` 与 `reconciliation.csv` |
| 同日补收命中旧缓存 | 缓存新鲜度缺口（T04/C10） | 采购查询 / P1-08 | 接入数据戳/失效后用 `test_v14_ont06_cache_revocation.py` 复测 |
| 撤 B 后 Copilot 历史仍含旧答案 | 历史重验缺口（T05/C07） | Copilot / D05-D06 历史可见性线 | 接入当前权限重算/拒绝后复测 |
| 语义发布/回退与文档换版联验未做 | 外部前置未交付 | P1-08 / 文档线 / ONT-03 | G1/G2 签署后按 `demo-script.md` 复跑 |
| 术语缺口无法走候选确认 | 治理流程缺口（T07/C11） | P1-09 / 术语治理 | 授权人确认发布后重放原题 + 相邻负例 |

## 4. 回退后对账（本包）

- 生产：**未部署、未连生产、未改生产任何行**（无生产变更可对账；生产数字 unknown）。
- 隔离库：`thbi` schema 用例结束即删；专用库 `qa_metadata_test_v14ont06` 元数据由
  每用例 `TRUNCATE public.*` 重置（不触碰其它库）。
- 原只读入口回归：见 `verification.md`（起始回归 82 passed + 本包新增套件）。

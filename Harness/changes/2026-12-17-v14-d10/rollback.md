# D10 · 回退方案（rollback）

## 1. 本包改了什么（可回退的粒度）

| 提交 | 性质 | 影响面 | 可否单独回退 |
|---|---|---|---|
| `e536d733` `test(d10)` | **新增** 5 个 unit 文件（121 例） | 只新增文件，**不改任何既有文件** | ✅ 直接删文件即可 |
| `5c2540d9` `docs(d10)` | **纯说明**：9 个 wiki 文件 + 2 个代码 docstring | 无行为改动 | ✅ 可单独 revert |
| `ee82d5c4` `test(d10)` | ruff 修复（只动本包新增文件） | 无 | ✅ |
| 本归档提交 | 新增 `Harness/changes/2026-12-17-v14-d10/` | 无 | ✅ |

> ⚠️ **两个代码文件里混着 docstring**（`backend/scripts/seed_menu_config.py`、
> `backend/app/services/schema_introspection_service.py`）：**只改了 docstring**，
> 没有任何语句改动 ⇒ revert 该提交不会改变任何运行时行为。

## 2. 回退步骤（按粒度）

### 2.1 只回退「说明」（推荐：保留守卫，恢复旧文案）

```bash
cd <worktree>/v14-d10
git revert --no-edit 5c2540d9        # 说明回退
# 守卫用例会转红（它守的就是「文档 == 程序定义」）⇒ 这是预期信号，
# 不是新回归；若确实要保留旧文案，须同时决定是否放宽/撤掉对应守卫用例。
```

### 2.2 只回退「守卫用例」（保留已校正的文档）

```bash
git revert --no-edit e536d733 ee82d5c4
# 结果：文档已校正、无守卫守护（后续漂移不再被拦）
```

### 2.3 整包回退

```bash
git revert --no-edit e536d733 5c2540d9 ee82d5c4 <本归档提交>
```

### 2.4 单条差异的定点回退

| 目标 | 命令 |
|---|---|
| 只回退 V27 docstring | `git checkout 8b443fae -- backend/scripts/seed_menu_config.py`（**注意**：会把整文件回到基线，含后续他人的改动 ⇒ 优先用 `git revert`） |
| 只回退 V35 docstring | `git revert 5c2540d9` 后手工保留其余条目，或用 `git checkout -p` |

## 3. 回退验证

回退后必跑：

```bash
cd backend && source /tmp/d10env.sh
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly --timeout=180 \
  app/tests/unit/test_v14_d10_*.py \
  app/tests/integration/test_seed_menu_config.py app/tests/unit/test_schema_introspection_service.py
```

- 若**保留说明 + 保留守卫** ⇒ 全绿（121 + 相关既有套件）。
- 若**回退说明但保留守卫** ⇒ 守卫**应当转红**（它守的就是被回退掉的事实）——
  这是设计意图，不是新回归。
- 若**回退守卫但保留说明** ⇒ 无测试可跑（新增文件已删），文档仍是校正后的状态。

## 4. 生产侧影响

- **无**。本包不涉及迁移、不涉及部署、不改任何运行时行为；
  未连生产库 / 生产 Milvus / 生产 MinIO；未 push、未开 PR。
- 生产部署不受本包影响 ⇒ **回退不需要任何生产动作**。

## 5. 与其它包的回退冲突面

| 其它包 | 与本包的重叠 | 冲突判定 |
|---|---|---|
| D08（`2026-12-17-v14-d08`） | V29 / V33 的权威口径 | 本包只**引用**其 `d10-sync.md`，未改其文件 ⇒ 无冲突 |
| B01（`2026-12-17-v14-b01`） | V31 存储模型 | 同上（只引用） |
| A01 / C01 | V30 / V32 / V34 的交接件 | 只引用，未改 ⇒ 无冲突 |
| D03（未交付） | V27 / V35 | 本包已自证；若 D03 后续补做，以**程序定义**为准，不会互相冲突 |
| A 线 / C 线作者 | D-01 / D-02 两条差异 | 本包**未改**他们的文件 ⇒ 不会与之抢改 |

# D03 → D10 同步件（V27 / V35）

> **接收方**：D10（V1.4 FIX-07 · 差异清单 D-03）。
> D10 的 `diff-list.md` §D-03 原文：「V27 / V35 的同步件未交付 …… D10 未收到任何 V27/V35 的
> d10-sync 交接件」；处置写的是「已由 D10 补齐（登记备查）」，并请 D03「只需复核两处**事实**：
> ① `seed_menu_config` 数字是否为 13/68/81；② `schema_introspection` 版本指纹是否仍为 sha256。
> 不一致以**程序定义**为准」。
>
> **本文件 = D03 补交的那份同步件 + 对 D10 结论的复核。**

---

## 1. V27 —— 菜单类目 / 叶子 / 总数

### 1.1 实际行为（**程序定义**，不是注释）

| 项 | 数字 | 源码定位 |
|---|---|---|
| 菜单**类目**（一级 section） | **13** | `backend/scripts/seed_menu_config.py:48` `SECTIONS: list[dict[str, Any]] = [`（列表字面量长度 13） |
| 菜单**叶子**（item） | **68** | `backend/scripts/seed_menu_config.py:65` `ITEMS: list[dict[str, Any]] = [`（列表字面量长度 68） |
| **`seed_menu_config` 返回的总行数** | **81** | `backend/scripts/seed_menu_config.py:212` `return len(SECTIONS) + len(ITEMS)` |
| 另：编排灰度脚本的 2 条 | 2 | `backend/scripts/seed_agent_orchestration_menu.py:44` `ITEMS` |
| **基线并集** | **83** | 与 `seed_menu_config.py:15` 的「两个脚本合起来 = 现状基线的全部 83 行」自洽 |

### 1.2 「类目」的判据（**结构性的两分**，没有 `kind` 字段）

- `menu_config` 表**没有** `kind` 列（`backend/alembic/versions/0033_menu_config.py` / `backend/app/models/menu_config.py`）。
- **类目判据 = `parent_id IS NULL`** ⇒ 运行期权威实现：
  `backend/app/services/menu_config_service.py:77` `if row.parent_id is None: section_rows.append(row)`；
  且 `path IS NULL` 才合法（`:84` 抛 `MenuConfigStructureError`）。
- **叶子判据 = `path IS NOT NULL`** ⇒ `menu_config_service.py:151/158` 的 `leaf_codes`。
- seed 层同构：`SECTIONS` 每项**无** `parent` 键（`parent_id=None` / `path=None`），
  `ITEMS` 每项**有** `parent` 键（挂到某个 section 下）。

### 1.3 复算命令 + 实际输出

```bash
cd backend
.venv/bin/python -c "
import sys; sys.path.insert(0,'.')
from scripts.seed_menu_config import SECTIONS, ITEMS
from scripts.seed_agent_orchestration_menu import ITEMS as ORCH_ITEMS
print('SECTIONS (类目) =', len(SECTIONS))
print('ITEMS   (叶子) =', len(ITEMS))
print('TOTAL   (seed_menu_config) =', len(SECTIONS)+len(ITEMS))
print('orchestration items =', len(ORCH_ITEMS))
print('baseline union total =', len(SECTIONS)+len(ITEMS)+len(ORCH_ITEMS))
print('SECTIONS with parent key =', sum(1 for s in SECTIONS if 'parent' in s))
print('ITEMS with parent key    =', sum(1 for i in ITEMS if 'parent' in i))
print('ITEMS parents not in SECTIONS =', sorted({i['parent'] for i in ITEMS} - {s['code'] for s in SECTIONS}))
"
```

**实际输出**（本包实测，基线 `8b443fae`）：

```
SECTIONS (类目) = 13
ITEMS   (叶子) = 68
TOTAL   (seed_menu_config) = 81
orchestration items = 2
baseline union total = 83
SECTIONS with parent key = 0
ITEMS with parent key    = 68
ITEMS parents not in SECTIONS = []
```

### 1.4 回归结果与守卫

| 项 | 结果 |
|---|---|
| 是否有守卫钉住这三个数字 | **没有**（刻意）——`backend/app/tests/integration/test_seed_menu_config.py:47` 用**推导式** `assert count == len(SECTIONS) + len(ITEMS)`；`test_menu_baseline_snapshot.py:12-13` 明写「不锁死条目数量 —— 数量随功能增长，写死会持续失修」 |
| **D10 已在 main `40adbc3d` 修掉**过时 docstring | ✅ `git show origin/main:backend/scripts/seed_menu_config.py` 的第 153 行已是「幂等 upsert **13** 个一级类 + **68** 个叶子项。返回总行数（**81**）。」；并新增守卫 `backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py` |
| 本包是否重复修 | **否**（不越界、不制造冲突） |

### 1.5 复核结论

> **V27 确认：D10 的口径（13 类 / 68 叶 / 81）与程序定义完全一致，无差异。**

## 2. V35 —— `schema_introspection` 的版本指纹

### 2.1 实际行为

```python
# backend/app/services/schema_introspection_service.py:776-779
def _schemaVersion(schemaData: list[dict]) -> str:
    """对 schema 数据做规范化 JSON 序列化后取 sha256，用于判断是否变化（64 位十六进制，恰容于 VARCHAR(64)）。"""
    canonical = json.dumps(schemaData, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

| 维度 | 事实 |
|---|---|
| 算法 | **SHA-256**（`hashlib.sha256`）—— **不是** md5、不是 sha1 |
| 输入 | `schemaData` 经 `json.dumps(..., sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 规范化后的 UTF-8 字节 |
| 截断 | **无截断** ⇒ `.hexdigest()` 全量 **64** 位十六进制小写 |
| 列宽 | `schema_cache.schema_version VARCHAR(64)`（`backend/app/domain/models.py:1513` / 迁移 `0005_schema_cache.py:34`）⇒ 64 位恰容 |
| 调用点 | `schema_introspection_service.py:654` / `:740`（批量路径）⇒ `_persistSchemaCache`（`:660-712`）；`:676` 版本未变则复用缓存行 |
| MD5 调用 | **零**（`git grep 'hashlib.md5' -- backend/app/services backend/app/api` 只命中 `metric_promotion_service.py:64`，与 introspection 无关） |

### 2.2 复算命令 + 实际输出

```bash
cd backend
.venv/bin/python -c "
import sys, json, hashlib; sys.path.insert(0,'.')
from app.services.schema_introspection_service import _schemaVersion
data=[{'table_name':'A','owner':'ZJTH','columns':[]}]
v=_schemaVersion(data)
canonical=json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',',':'))
print('canonical =', canonical)
print('version   =', v)
print('len(version) =', len(v))
print('version == sha256 ?', v == hashlib.sha256(canonical.encode('utf-8')).hexdigest())
print('version == md5    ?', v == hashlib.md5(canonical.encode('utf-8')).hexdigest())
"
```

**实际输出**：

```
canonical = [{"columns":[],"owner":"ZJTH","table_name":"A"}]
version   = 2172ad865bcffed2666a5254536b4777115005744e99034c342cb2f278907ca3
len(version) = 64
version == sha256 ? True
version == md5    ? False
```

### 2.3 回归结果与守卫

| 项 | 结果 |
|---|---|
| 既有守卫 | `backend/app/tests/unit/test_schema_introspection_service.py::TestSchemaVersion`（`:271-279`）断言**稳定性与敏感性**，**不断言算法名/长度**；`backend/app/tests/integration/test_schema_introspection_cache.py:78/125` 是**自洽式**断言（`cache.schema_version == _schemaVersion(cache.schema_data)`）⇒ **算法漂回 md5 不会被既有测试抓红** |
| **D10 已在 main `40adbc3d` 补强** | ✅ 新增守卫 `backend/app/tests/unit/test_v14_d10_schema_version_and_metrics_bucket.py`（AST/实测钉住 sha256），并修掉 `schema_introspection_service.py:9` 的「MD5 版本」注释 |
| 本包是否重复修 | **否** |

### 2.4 附带发现（**归 A 线，不越界**）

V35 的另一半「**L3 残留**」与 introspection **无关**：

- `backend/app/services/routing_metrics_service.py:15` `_ROUTING_LAYERS = ("L1", "L1C", "L2", "L3", "L4")`
  ⇒ 生产**从不**写 `routing_layer="L3"`（D10 的 AST 守卫实测生产写集合 = {L1, L1C, L1B, L2, L4}）
  ⇒ **恒空桶**；
- 前端 `frontend/src/types/routingMetrics.ts:18` 的联合类型**已删** L3（2026-09-27）
  ⇒ 前后端词表不一致（后端 5 桶 / 前端 4 桶）。

⇒ **归属 A 线**（D10 差异清单 D-01：「阻塞在作者裁决」：① 删桶 + 同步 5 处测试断言；
或 ② 保留桶并在代码注释里写明「L3 为历史兼容桶，生产不写」）。
⇒ **本包不动**（会改变 A 线的指标口径与既有单测断言）。

### 2.5 复核结论

> **V35 确认：D10 的口径（指纹实为 sha256，全量 64 位、无截断）与程序定义完全一致，无差异。**
> ⚠️ 附带：L3 恒空桶**归 A 线**（D-01），本包只登记不裁决。

## 3. 汇总（回复 D10 的 D-03）

| 编号 | 项 | D10 的口径 | D03 复核 | 差异 |
|---|---|---|---|---|
| D-03 ① | V27 菜单数字 | 13 / 68 / 81 | **13 / 68 / 81**（+ 编排 2 ⇒ 基线并集 83） | **无差异** ✅ |
| D-03 ② | V35 指纹算法 | sha256 | **sha256，64 位无截断** | **无差异** ✅ |
| 附带 | V35 的 L3 残留 | 归 A 线 | 确认在 `routing_metrics_service.py:15`，生产**从不写 L3** | 归口不变（D-01） |

⇒ **D-03 关闭**：D10 缺的两个同步件由本文件补交，结论与 D10 **完全一致**，**无冲突**。

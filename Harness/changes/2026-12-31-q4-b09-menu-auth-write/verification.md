# Q4-B09 · verification

> 环境：隔离后端 `127.0.0.1:8019` + 隔离 PG `qa_metadata_test_q4b09`（alembic 0235）；5433 只读。
> 证据：`evidence/menu_auth_write_q4b09.json`（43 条）、`evidence/fixture_snapshot_before.json`、
> `tools/test-results/q4b09-menu-admin-ui.json`（未登录版）、`tools/test-results/q4b09-menu-admin-ui-authed.json`（登录版）。

## 1　API 层写路径：**43 / 43 全部通过**

### 1.1 环境与导航（B09-ENV-01/02）

| 断言 | 期望 | 实测 |
|---|---|---|
| 隔离后端可达且七中心导航开启 | 200 且 `centers=7` | `status=200 centers=7` |
| 导航告警全为契约预期 `OUTSIDE_CENTER` | 全部 OUTSIDE_CENTER | **13 条，reason 集合 = `['OUTSIDE_CENTER']`** |

### 1.2 菜单 CRUD（B09-MENU-01…08）

创建分组 `group.q4b09probe`（201，id 44968，parentCode `center.ops`）→ 读回一致 → **跨中心移动**到
`center.qa`（200）→ 刷新读回一致 → 管理树 `/tree` 读回含新分组且父级正确 → 删除后读回复原。

### 1.3 非法变更拒绝 + 拒绝后状态未变（B09-NEG-01…10）

**判定口径**：拒绝必须 HTTP 4xx **且**三类摘要哈希前后一致
（`tree` / `grants` / `favorites`）。

| 用例 | 结果 |
|---|---|
| 成环构造（分组挂分组） | **422** `目录节点不能嵌套到第 3 层（仅允许 中心→分组→页面）`；摘要不变 |
| 层级越界（叶子挂叶子，深度 4） | **422**；摘要不变 |
| 非法 path / 非法 code / 非法 sortOrder 等 | 全部 4xx；摘要不变 |
| 撤权后读回不含 | 通过 |

⚠️ **两条纵深防御的实测归因**（不伪造不可构造的场景）：

| 期望规则 | 实际生效的规则 | 结论 |
|---|---|---|
| `CYCLE`（成环） | `DIRECTORY_DEPTH`（目录节点不能嵌套到第 3 层） | 分组只能挂中心 ⇒ **真成环在契约形状下不可构造**；`CYCLE` 是纵深防御 |
| `MAX_MENU_DEPTH`（TOO_DEEP） | 「父级必须是目录节点」前置拦截 | `TOO_DEEP` 是纵深防御，API 路径走不到 |

### 1.4 并发写（B09-NEG-11/12）

| 用例 | 实测 | 判定 |
|---|---|---|
| 同节点并发写两个合法父级 | `statuses=[200, 200]`，`finalParent=group.q4b09raceb`，`cycle=False maxDepth=3 orphans=[]` | ✅ 最终态唯一、树合法 |
| 并发「移入分组」与「删除该分组」 | `outcomes={'delete': 409, 'move': 200}`，`cycle=False maxDepth=3 orphans=[]` | ✅ 恰好一个被拒、**无部分写入** |

⚠️ **错误码口径**：菜单写路径**无乐观锁版本号** ⇒ 「旧版本」不是独立错误码，而是「基于最新状态重算后非法即 422」。
并发删除/移动的拒绝码取决于提交顺序（分组先删 ⇒ 404；页面先移入 ⇒ 409 含子项）。

### 1.5 授权写路径（B09-AUTH-01…18）

角色 / 用户 / 组织三层授权的写入与读回一致；**无隐式级联扩权**：
改角色授权后，用户的**直接**授权（`directGrants` / `organizationGrants`）不变
（实测 `directSame=True orgEqual=True`）；用户的**有效**权限（`menuCodes`）随角色授权变化 —— 这是**预期的合集语义**。

### 1.6 ⚠️ 一条真发现（B09-AUTH-14）

**存量组织授权原样回写被拒**：期望 422 且三类摘要不变 ⇒ 实测 **HTTP 422**，
`detail=未知菜单 code: ontologycon`，`grants` 摘要 `6cbd5d3b6fb8820d` → `6cbd5d3b6fb8820d`（未变）。

⇒ **任何对存量组织的 set-replace 都会丢掉旧根码授权（`ontologycon`），且无法用 API 回滚。**
（根因：`menu_config` 里旧根码与新码表并存，写路径的合法 code 集不含旧根码。）

## 2　恢复对账（B09-RESTORE-01/02）

探针节点删除后菜单行集合恢复到基线（125 行）。

## 3　存量口径核对（只读 5433）

见 `baseline.md` §2。核心：**存量可见叶 51**（基线口径非 51）、额外隐藏 **14** 码、
`item.procurementBindings` **反向差异 1** 码。

## 4　UI 层真实登录 E2E

### 4.1 首版 spec **7/7 全挂 —— 是装置缺陷，不是产品缺陷**

`tools/test-results/q4b09-menu-admin-ui.json`：`stats = {expected: 0, unexpected: 7, skipped: 0}`，
7 条全部 `expect(locator).toBeVisible() failed`。
⇒ 根因：**该 spec 从未登录** ⇒ 页面跳登录页 ⇒ 所有断言落空。
**不是**产品缺陷，**不是**七中心导航问题（API 层已证 7 中心可达）。

### 4.2 补带登录的加法式 spec 后：**5 passed / 2 skipped / 1 failed**

`tools/test-results/q4b09-menu-admin-ui-authed.json`：
`stats = {expected: 5, skipped: 2, unexpected: 1, duration: 30010.2}`

| 用例 | 结果 | 内容 |
|---|---|---|
| U1 | ✅ passed | 真实登录后默认树形视图：7 个产品中心 + 存量预览摘要 |
| U2 | ✅ passed | 列表视图渲染管理列并显示父级归属 |
| U3 | ✅ passed | UI 新建分组（挂中心）→ 树出现 → 刷新回读仍在 + 服务端读回一致 |
| U4 | ✅ passed | UI 新建页面（挂分组 + 合法 path）→ 刷新回读仍在 + 服务端读回一致 |
| U5 | ✅ passed | UI 跨中心移动（编辑弹窗改父级）→ 服务端读回一致 → 刷新回读一致 |
| **U6** | ❌ **failed** | 非法 path 被前端同口径拦截：无 POST 发出 + 拒绝后服务端状态未变 |
| U7 | ⏸ skipped | 用户授权弹窗 set-replace：勾选 → 读回含；取消 → 读回不含 |
| U8 | ⏸ skipped | 清理探针节点 → 菜单行集合恢复（预览摘要回到 125 节点） |

⚠️ **U6 未定位** —— 只知 `expect(locator).toBeVisible() failed`，**未判定**是前端未拦截、
拦截提示不可见、还是服务端状态对比失败。⇒ **待验，不臆断**。
⚠️ **U7/U8 skipped** —— 未跑，不记为通过。

## 5　未验证项（**本包不代签**）

- ❌ U6 的具体失败原因（前端拦截 / 提示可见性 / 状态对比）
- ❌ U7、U8（skipped）
- ❌ 存量口径 17（C07）vs 20（本包）差异 —— 待 D09 对齐
- ❌ `docs/nav/tools/verify_nav_baseline.py` 的 exit 1 缺陷（DEF-Q4D02-01）—— 只出建议
- ❌ 真实成环构造在当前契约形状下**不可构造**（非未做，是不可做）

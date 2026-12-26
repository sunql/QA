# INT-07 · V1.5.2 —— 设计与交接契约（T02 首日交身份）

## 1. 本包定位

**增量验收与契约交付包**（非新功能开发包）：

1. **首日交身份**：交付 `permission-matrix.csv`（A / A+B / 只读 / 管理员 / 撤权 × 各权限面）、
   拒绝样例（`artifacts/matrix-*.json`）与协议版本号；
2. **J04 复验与裁决单**：消费 #287 的 J04 样本，分开钉住「整条隔离」与「经授权重算」两条路径，
   交付 `J04-decision.md`（业务 + 安全裁决，**不代签**）；
3. **G1 复验材料**：`G1.md`（11 项逐条、C01–C09 逐条、B5 三轮阻塞登记、生产待查另表）；
4. **增量补测**：新增 3 条 J04 用例（既有文件）+ 1 个真实 Bearer 权限矩阵文件（4 条），
   其余**复用既有证据同版复跑**（不重写既有功能）。

**生产代码改动 = 0**；**迁移 = 0**；**公共配置改动 = 0**。

## 2. 交接协议（下游消费口径）

| 字段 | 值 |
|---|---|
| 协议版本 | `v152-int07-matrix-v1`（权限矩阵）/ `v152-j04-decision-v1`（J04 裁决材料） |
| 基线 SHA | `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023` |
| 矩阵文件 | `Harness/changes/2026-12-27-v152-int-07/permission-matrix.csv` |
| 拒绝样例 | `artifacts/matrix-ontology-acl.json`、`artifacts/matrix-document.json`、`artifacts/matrix-datasource.json`、`artifacts/matrix-data-scope.json` |
| 裁决单 | `J04-decision.md` |
| G1 材料 | `G1.md`（+ `prod-pending.md`） |
| 测试库 | `qa_metadata_test_v152_d1@localhost:5434`（可销毁隔离库；**不连生产**） |

### 2.1 身份定义（矩阵口径）

| 身份 | 真实载体 | 认证方式 | 数据范围 | 治理写权 |
|---|---|---|---|---|
| **A** | 真实 DB 用户 + 组织 A 资产授权（ONT-06 的 `ont06-a` / 采购样本 `role=purchaser;org=A`） | 真实 Bearer 或 ONT-06 夹具头 | 仅组织 A（2 行 60 件；D5 不可见） | 无（403） |
| **A+B** | 同一用户追加组织 B 授权（`ont06-ab` / `org=A+B`） | 同上 | A+B（3 行 140 件） | 无（403） |
| **只读** | 真实 DB 用户 `role=user`（非 admin，数据经授权可读） | 真实 Bearer | 仅自身获授权资产 | 治理写面 403（文档删除 / 本体 joins / table-acl）；相邻写面现状见矩阵 |
| **管理员** | 真实 DB 用户 `role=admin` | 真实 Bearer | 全密级 + admin 旁路 | 允许（文档删除 / 本体写面 / table-acl / CRUD） |
| **撤权** | 同一 Bearer 会话，DB 角色被移除 / 资产授权被删 | 真实 Bearer（会话仍有效） | 失权后 403 / 隔离 | 403；立即生效（每请求解析 DB 角色） |
| **无有效身份** | 无效 Bearer（`Bearer not-a-jwt`） | — | 401 `AUTH_INVALID` | 401/403 |
| **无身份服务调用** | `DocumentService.deleteDocument(actor=None / roles=(user,))` | 服务层直调 | — | `PermissionDeniedError`，状态零变化 |

### 2.2 拒绝样例（真实请求与响应摘要）

| 场景 | 请求 | 实际响应 |
|---|---|---|
| 只读写本体 joins | `POST /api/v1/ontology/joins` + `Authorization: Bearer <readonly>` | `403` `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}` |
| 撤权 admin 写本体 joins | 同一路径 + 撤权后 Bearer | `403` 同上 |
| 无效 Bearer 写本体 joins | 同一路径 + `Bearer not-a-jwt` | `401` `{"detail":{"code":"AUTH_INVALID","message":"登录已失效，请重新登录"}}` |
| 只读改 table-acl | `PATCH /api/v1/datasources/{id}/table-acl` | `403` |
| 只读删文档 | `DELETE /api/v1/documents/{id}` | `403` `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}`（行仍在，无审计 DELETE 行） |
| 撤权 admin 删文档 | 同上 | `403` 同上（行仍在） |
| 只读读 L3 文档 | `GET /api/v1/documents/{id}`（L3） | `403` |
| A/B 完全撤权读历史 | `GET /api/v1/sessions/{id}/messages` | `403` + `details.code=TABLE_ACCESS_DENIED` |
| 只读维护数据源（**现状 sentinel**） | `POST/PUT/DELETE /api/v1/datasources` | `201/200/204`（**待产品裁定，不是批准**） |
| 只读更新文档（**现状 sentinel**） | `PUT /api/v1/documents/{id}` | `200`（**D-B6-04 待裁定**） |

### 2.3 当前可用范围（下游须知）

- **可用**：以真实 Bearer 构建 A/A+B/只读/admin/撤权身份（测试夹具内）；矩阵全部行为断言在隔离库通过；
  拒绝样例可直接复用为下游（A1/A2/A3/C2/C3/C4/D2/D4）判权/拒绝路径的输入。
- **待外部条件**：
  - J04 策略裁决（业务+安全）→ `J04-decision.md`；
  - A5/C1 联调回执与正式名册批准（T07 记「独立侧完成、等回执」）；
  - B5 同版三轮 + CI 基线重算（本包新增下文 §4 文件）；
  - 生产环境只读复核（不试删、不写业务库）。
- **不可达/保持待决**：INT-05 外部客户端成功路径（需 INT-04 交付应用 + 授权委托）；治理角色
  「经授权治理人员」不存在（仍为 admin + 审计）；存量无依赖历史口径 D-03/D-04；Wiki 审计/角色门 D-05/D-06；
  流式单帧后撤权策略 D-07。

## 3. 设计判断

1. **复用优先**：已有 11 项矩阵、#286/#290 同版证据、ONT-06 A/A+B 撤权样本、D05 屏障、D06 恢复证据、
   D08 工具停用、租约等全部**同版复跑引用**，不重写。
2. **两条 J04 路径分开**：存量引用历史（整条隔离）与生成/续问面（保留授权事实 + 当前授权下重算）
   在同一次复验中分别断言，**不把它们认定等价**。
3. **现状 sentinel ≠ 批准**：数据源 CRUD / 文档 PUT 等相邻写面按批准策略判定：
   尚无「收紧为 admin-only」的批准记录（#286 / INT-02 明示待产品确认）⇒ 本包**不加守卫**，
   只用 sentinel 用例准确记录现状；未来策略收紧时断言会红，逼迫同步归档与矩阵。
4. **不叠加守卫**：`semantic/releases/{id}/activate` 已由 `main.py` include 层 `requireAdmin` 保护
   （`test_semantic_release_route_auth.py` 已验 9 路由全 admin）⇒ **未加任何新守卫**。
5. **隔离环境**：所有写操作只在 `qa_metadata_test_v152_d1` 内；生产**不试删**、不外发、不代签。

## 4. 本包改动面与回退

| 类别 | 文件 | 说明 |
|---|---|---|
| 生产代码 | **无** | `git diff` 对 `backend/app` 非 `tests/` 路径为空 |
| 迁移 | **无** | head 仍 `0232`（唯一） |
| 公共配置/开关 | **无** | 仅测试进程内既有开关 |
| 测试（既有文件追加） | `backend/app/tests/integration/test_p0_09_v13_d07_doc.py` | +3 条 J04 V1.5.2 用例 |
| 测试（新增文件） | `backend/app/tests/integration/test_v15_int_07_permission_matrix.py` | +4 条真实 Bearer 权限矩阵用例（**交 B5 重算 CI 基线**） |
| 归档 | `Harness/changes/2026-12-27-v152-int-07/` | 本目录（六件套 + 矩阵/裁决/G1/生产待查 + artifacts） |

## 5. 与其它线的边界

| 线 | 本包交付 | 需求方 |
|---|---|---|
| A（A1/A2/A3/A5） | 身份矩阵 + 拒绝样例；J04 裁决请求 | A5 取 J04 结论与同 snapshot 样本 |
| B（B1/B5） | 新测试文件/节点清单（交 B5 重算基线）；同版复跑证据 | B5 三轮/基线 |
| C（C1/C2/C3/C4） | 身份与判权拒绝样例；J04 裁决请求 | C1/C2 联调时复用 |
| D（D2/D3/D4） | 拒绝样例与矩阵；生产待查表 | D2 委托拒绝路径、D3 反馈权限、D4 监控 |
| 发布负责人 | `G1.md` 材料（**不代签**） | 联合验收签署 |

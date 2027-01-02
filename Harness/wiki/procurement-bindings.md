---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/procurement_bindings.py
  - backend/app/services/procurement_binding_service.py
  - backend/app/services/procurement_binding_validation.py
  - backend/app/services/procurement_binding_candidates.py
  - backend/app/domain/procurement_binding_models.py
  - backend/app/main.py
  - backend/scripts/seed_procurement_bindings.py
  - backend/scripts/seed_menu_config.py
  - frontend/src/pages/ProcurementBindingsPage.tsx
  - frontend/src/api/procurementBindings.ts
  - Harness/changes/2026-11-18-m1-procurement-binding-tables/summary.md
  - Harness/changes/2026-11-18-m1-procurement-binding-service/summary.md
tags: [业务域, 采购]
---

# 采购源绑定（M1-1.1 结构层与行为层）

> 采购域「本体类 → 物理表」「本体属性 → 物理列」的**治理面**：候选 → 确认 → 软失效的流转，
> 过滤白名单 / 变换表达式 / 复合键连续性三道闸门，以及**分两档**的读视图。
> 边界：**这是治理元数据**，不是业务数据；候选 ≠ 结论，未确认的候选**不得**被任何读路径消费。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/procurement/bindings`（菜单 `item.procurementBindings` sort 2720，⚠️ **默认 `visible: False`**） | `GET /api/v1/procurement-bindings` | `procurement_source_binding` | 全量列表（**含候选与已失效**）——**admin** |
| 同上 | `GET /api/v1/procurement-bindings/{id}` | 同上 + `procurement_property_binding` | 详情（绑定 + 属性绑定列表）——**admin** |
| 同上 | `POST /api/v1/procurement-bindings` | `procurement_source_binding` | 新增**候选**源绑定——admin（201） |
| 同上 | `POST /procurement-bindings/{id}/properties` | `procurement_property_binding` | 新增**候选**属性绑定——admin（201） |
| 同上 | `POST /procurement-bindings/{id}/confirm` | 同上 | 源绑定确认（= **版本冻结点**）——admin |
| 同上 | `POST /procurement-bindings/{id}/expire` | 同上 | 源绑定软失效（级联子）——admin |
| 同上 | `POST /procurement-bindings/{id}/properties/{pid}/confirm` | `procurement_property_binding` | 属性绑定确认——admin |
| 同上 | `POST /procurement-bindings/{id}/properties/{pid}/expire` | 同上 | 属性绑定软失效——admin |
| （读路径，非本页） | `GET /api/v1/procurement-bindings/effective` | 同上 | **生效**源绑定——**登录即可** |
| （读路径，非本页） | `GET /api/v1/procurement-bindings/effective/properties` | `procurement_property_binding` | **生效**属性映射——**登录即可**（读路径唯一入口） |

**装配**：`backend/app/main.py:657-662`（router 前缀 `/api/v1/procurement-bindings`）。
**播种**：`main.py:452-465` 的 `seed_procurement_bindings` 启动链 —— 失败时**明确告警但不阻塞启动**
（相关场景不可用，其余 Agent 不受影响），运维按日志手动 `python -m scripts.seed_procurement_bindings` 后重启。

## 业务逻辑

### 1. 两张表与它们回答的问题

| 表 | 回答 | 关键列 |
|---|---|---|
| `procurement_source_binding` | 一个本体类落到**哪个数据源的哪张物理表** | `class_id` / `datasource_id` / `schema_name` / `source_table` / `binding_role` / `filter_expression` / `filter_allowlist` / `is_candidate` / `confirmed_by` / `confirmed_time` / `valid_from` / `valid_to` |
| `procurement_property_binding` | 类属性落到该表的**哪一列**，以及复合主键的**列与序号** | `source_binding_id` / `property_id` / `source_column` / `key_ordinal` / `transform_expression` + 同款状态列 |

（`procurement_binding_models.py:71-171`、`:187-278`；迁移 `0154_procurement_bindings`。）

⚠️ **源绑定的唯一键必须含 `class_id`**：实测 `DWD_SUPPLIER_PRICE_LIST` 与
`DWD_SUPPLIER_PRICE_LIST_DEL` **指向同一张表**（同表双类）⇒ 按表名定位类在这一例上必错
（`procurement_binding_models.py:7-10`）。

⚠️ **FK 方向不同**：指向 `ontology_class` / `ontology_property` / `data_source` 的一律 **`RESTRICT`**
（治理证据不悬空）；**唯一例外**是属性绑定 → 源绑定用 **`CASCADE`**
（属性绑定的生命周期**从属于**源绑定）（`procurement_binding_models.py:18-23`）。

⚠️ **有效期是软版本化的唯一机制**：`valid_to IS NULL` = 当前生效；**同一键位只允许一条生效绑定**
⇒ 用**部分唯一索引**（`postgresql_where="valid_to IS NULL"`），不是全表唯一
（`procurement_binding_models.py:92-101, 208-221`）。

### 2. 状态机：**确认 = 版本冻结点**

```
候选态（父未确认）──▶ 确认态（父已确认，子集合冻结）──▶ 失效态（只读）
  可增删子、可确认子       只能整体失效（级联子）           不可再写
```

（`procurement_binding_service.py:15-26`）

⚠️ **为什么确认后要冻结子集合**：否则可以在**父已确认之后**追加并确认子绑定 ⇒
复合键序号连续性闸门（**只在父确认那一刻跑一次**）被绕过 ⇒ 生效映射出现缺位键 `[1, 3]`
⇒ 下游把「第 2 键」当「第 1 键」用。要改绑必须走「失效现役行 → 建新候选 → 重新确认」。

⚠️ **冻结的实现 = 409，不是 422**：`_assertParentEditable` —— 父**已失效** ⇒ 422（只能读）；
父**已确认** ⇒ **409**（子集合冻结；提示先失效再建新版本）
（`procurement_binding_service.py:763-775`）。

### 3. 确认源绑定的**五个前置条件**

（`procurement_binding_service.py:346-372`）

1. 未失效（否则 422）；
2. 尚未确认（否则 **409**「已是确认态，不能重复确认」）；
3. 至少一条**未失效**的属性绑定 —— ⚠️ **`FILTER` 角色例外**（过滤源本来就不承载列映射）；
4. **所有未失效的属性绑定都已确认** —— 否则生效视图会出现「父已确认、子还是候选」的**空壳映射**；
5. 复合键序号从 1 起连续（**按未失效的绑定算** —— 已失效的序号不占位）。

⚠️ **第 4 条是「所有属性确认后才准确认父」的顺序约束**：属性确认**可以先于**父确认
（属性确认只要求父**仍是候选态**）⇒ 所以存在「子已确认、父还是候选」的中间态 ⇒
此时整组映射**还不是结论** ⇒ 不进生效视图。

⚠️ **确认动作不接受请求体**：确认人取 `CurrentUser.userId`（不接受客户端传入 ⇒ 防伪造审计）。
DTO 层的 `SourceBindingConfirm` 因无路由使用**已删除**（避免死代码误导）
（`2026-11-18-m1-procurement-binding-service/summary.md` §4）。

### 4. 过滤表达式闸门：**三张互不重叠的清单**

| 清单 | 授权什么 | 谁来填 |
|---|---|---|
| **绑定白名单** `filter_allowlist` | **列**（数据）—— 行级过滤能引用哪些列 | **写入方自报** |
| `SAFE_SCALAR_FUNCTIONS` | **函数**（代码）—— 表达式能调用哪些函数（21 个） | **系统内置，不可自报** |
| 保留字禁表 `EXPRESSION_RESERVED_WORDS` | **结构词** —— 表达式里不许出现的 SQL 结构 | 系统内置 |

（`procurement_binding_validation.py:18-30, 149-174, 186-240`）

⚠️ **函数必须走独立清单**：绑定白名单是「**这一列**」的授权清单，让它兼任函数清单 ⇒
一个函数名进了白名单就等于**永久授权** ⇒ `pg_sleep` / `UTL_HTTP` 这类能阻塞 / 能外联的函数
随时可能被启用。**函数是代码，列是数据 ⇒ 授权面分开。**

⚠️ **不给白名单 = 拒绝，不是放行**：有表达式 ⇒ 白名单必须非空（否则 422）
⇒ 「默认放行」与「不给白名单」是同一类越权（`procurement_binding_validation.py:572-579`）。

⚠️ **恒真谓词闸门是语法级不变量**（本模块最关键的设计）：
过滤表达式**必须至少含一处「裸列 ↔ 常量」的直接比较**；顶层只允许 `AND` / `NOT`（`OR` 已禁）
⇒ 整个合取式**必然依赖行** ⇒ 证不出恒真。
这不是「枚举禁法」（会被下一种写法绕过），而是**语法级不变量**
（`procurement_binding_validation.py:514-547`）。

被它挡掉的恒真写法（全部引用**合法白名单内**的列 ⇒ 白名单闸门看不出问题）：

| 恒真写法 | 为什么恒真 |
|---|---|
| `1 = 1` | 常量与常量（零标识符 ⇒ 已被「必须引用白名单内的列」挡掉） |
| `A = A` | 列与列（两侧都不是常量） |
| `ABS(A) >= 0` | 函数值恒非负 |
| `CASE ... ELSE 1 END = 1` | `ELSE` 分支恒为 1（NULL 也走 ELSE） |
| `UPPER(A) = 'X'` | 只有函数比较 ⇒ 与行无关（不是恒真，是「不可用」） |

⚠️ **刻意取舍**：只有函数比较的过滤表达式**不被接受**（422）⇒ 需要函数时**另配一处裸列比较**：
`STATUS = '有效' AND UPPER(NAME) = 'X'`。

⚠️ **`CASE` 单独一条禁词、只对过滤表达式生效**：`CASE` 是 SQL 关键字 ⇒ 不会被标识符闸门看见
⇒ 走**原文文本**匹配的 `_assertNoFilterOnlyWords`；变换表达式里 `CASE` 只是常量投影 ⇒ 不禁
（`procurement_binding_validation.py:242-247, 386-402`）。

### 5. `EXISTS` 与 `TABLE`：**一个曾是死代码，一个曾漏网**

⚠️ 这两条是「守得住的结论本身可能是假的」的典型样本：

| 词 | 原问题 | 后果 | 现状 |
|---|---|---|---|
| `EXISTS` | 原本在 `_SQL_KEYWORDS` 里 ⇒ 被 `extractIdentifiers` **提前滤掉** ⇒ `_assertNoReservedWords` **永远看不见它** ⇒ 那条禁令**形同虚设**（只有加引号的 `"EXISTS"` 才命中） | 子查询跨表读的禁令是**死代码** | 已**移出**关键字表（它是结构词，必须能被看见）⇒ 禁令**活了** |
| `TABLE` / `LATERAL` | 结构词禁表**漏了**它 | PostgreSQL 的 `TABLE relation` **等价于** `SELECT * FROM relation` ⇒ `EXISTS (TABLE other_tbl)` **不出现 SELECT / FROM** 也能跨表读 ⇒ 上一轮的禁表挡不住它 | 已**进** `EXPRESSION_RESERVED_WORDS` ⇒ 禁令**活了** |

（`procurement_binding_validation.py:60-64`（`EXISTS` 的注释）、`:186-240`（禁表）、`:299-305`（剥字面量与引号标识符））

⇒ **元教训**：库里放一个词之前先问「**它会被谁提前吃掉**」——
一个禁词如果会先被别的过滤器滤掉，那条禁令就是死代码，而它的测试**仍然是绿的**。

### 6. 标识符抽取的两处加固

⚠️ **抽取认 `$`，列名正则不认 `$`**（两张正则必须分开）：
Oracle / PostgreSQL 的未加引号标识符**允许** `$`（只能出现在首字符之后）⇒ 若抽取时不认 `$`，
`status$1` 会被切成 `status` ⇒ 白名单里的 `STATUS` 就把它放行 ⇒ 而 `status$1` 这一列
**永远无法被合法列入白名单**（白名单模式不允许 `$`）⇒ 稳定的**白名单外列绕过通道**
（`procurement_binding_validation.py:93-103`）。

⚠️ **双引号标识符整体抽取**：`"SALARY NET"` 是一个**带空格的列名** ⇒ 按词切分会把它拆成
`SALARY` / `NET` 并逐词放行 ⇒ 现在整段抽成一个 token；且**引号内的关键字仍是标识符**
（`"IN"` 是被引号包住的保留字 ⇒ 关键字豁免只对未加引号的部分生效）
（`procurement_binding_validation.py:89-92, 289-324`）。

⚠️ **中文字面量**：共享的 DQ 表达式校验器（`validate_expression`）**只认 ASCII** ⇒
中文字面量（`STATUS = '有效'`）一律被拒 ⇒ 而本项目业务数据是中文 ⇒ **业务上不可用**。
⇒ 送检前把**字面量内部**的非 ASCII 字符掩码成占位符；因为标识符抽取 / 关键字匹配 / 函数抽取
本来就整段剥掉字面量 ⇒ **判定结果不变**；引号**之外**的非 ASCII 仍被拒
（`procurement_binding_validation.py:255-286`）。

⚠️ **白名单条目的形状本身也是闸门**：PG 对 `ARRAY(String(100))` 的**元素超长是静默截断**（不报错）
⇒ 只在 DTO 层卡 ⇒ 任何**不经 HTTP** 的写入方（导入作业 / 脚本 / 内部服务）都能写进超长白名单
⇒ 「写时校验的白名单」与「落库的白名单」**不是同一个对象** ⇒ 长度闸门必须住在**纯校验层**
（共享常量 `MAX_ALLOWLIST_ITEM_LENGTH = 100`，DTO 与校验层共用）
（`procurement_binding_validation.py:110-115, 636-657`）。
白名单项还**不许是 SQL 保留字**（会被拼进 `SELECT <列清单>`，一个叫 `SELECT` 的「列名」会让 SQL 变成另一条语句）。

### 7. 变换表达式闸门：与过滤表达式**同级**

`transform_expression`（列级表达式：TRUNC / UPPER / 单位换算）将来会被拼进读路径的**投影列表**
⇒ 与过滤表达式是**同一级别的闸门**：禁 DML / UNION / 注释 / 分号、禁 `OR`、
函数 ⊆ `SAFE_SCALAR_FUNCTIONS`、**列标识符只允许本属性自己的 `source_column`**
（跨列引用本期**不做**）、禁结构词
（`procurement_binding_validation.py:660-690`）。

⚠️ 这是第三轮评审的 **HIGH-1**：`transform_expression` 原本**完全没有校验** ⇒
它会被拼进读路径投影 ⇒ 等价于**任意 SQL 注入面**。

### 8. 复合键连续性：库层只保证「不重复」，不保证「1..n 连续」

⚠️ **库层的部分唯一索引只挡重复** ⇒ 可以先建序号 3 再建序号 1 ⇒ 中间缺 2 ⇒
这个源绑定**永远无法被确认**（确认那一刻的连续性闸门必然拒）⇒ 用户在「建绑定」时得不到任何提示，
要等到「确认」才撞墙。
⇒ **建的时候就把前缀查清楚**（`_assertKeyOrdinalFree`）⇒ 错在当场
（`procurement_binding_service.py:623-650`）。

⚠️ **连续性一律「按未失效的绑定算」**：已失效的序号**不占位**
⇒ 「已失效序号 1 + 生效序号 2」被**拒**（否则会误判成连续）
（`procurement_binding_service.py:552-561`；`procurement_binding_validation.py:600-615`）。

⚠️ **属性确认路径也要重跑闸门**：连续性闸门原本只在父确认那一刻跑 ⇒ 父确认后追加并确认子绑定可绕过
⇒ `confirmPropertyBinding` 重跑 `validateKeyOrdinals`
（`procurement_binding_service.py:420-421`）。

### 9. 软失效与级联

⚠️ **失效时刻必须比生效时刻晚 1 秒**：`now()` 是 PostgreSQL 的**事务开始时刻**，与同事务新建行的
`valid_from` **完全相同** ⇒ 直接写 `valid_to = now()` 会撞 `valid_to > valid_from` 的 CHECK
⇒ `_expireAt` 取 `max(now, valid_from + 1s)`
（`procurement_binding_service.py:64-67, 778-783`）。

⚠️ **级联失效要写审计**：父失效 ⇒ 子一并失效 ⇒ **每个被改的子行都写 `UPDATE` 审计**
（改了行就要留痕）（`procurement_binding_service.py:563-599`）。

⚠️ **父子有效期必须嵌套**（子不能比父活得久）：子行可能比父晚创建 ⇒ 它的最早合法失效时刻
（`valid_from + 1s`）可能晚于父的失效时刻 ⇒ 此时把**父的失效时刻一起后移**
⇒ 父的 `valid_to = max(父原失效时刻, 所有生效子行的最早合法失效时刻)`
（`procurement_binding_service.py:563-599`）。

### 10. 读视图分两档：**候选 ≠ 结论**在 HTTP 面的落法

候选（`is_candidate = TRUE`）是**未经确认的治理草案** ⇒ 普通用户看到会把它当结论 ⇒
**全量视图限 admin**；只有「已确认且当前生效」的行对所有登录用户可见
（`procurement_bindings.py:17-21`；`2026-11-18-m1-procurement-binding-service/summary.md` §2.4）。

| 视图 | 过滤条件 | 鉴权 |
|---|---|---|
| `GET /procurement-bindings` | 全量（含候选、含已失效） | **admin** |
| `GET /procurement-bindings/{id}` | 单条详情（含候选） | **admin** |
| `GET /procurement-bindings/effective` | `is_candidate = FALSE AND valid_to IS NULL` | 登录即可 |
| `GET /procurement-bindings/effective/properties` | 自身已确认且生效 **且父已确认且生效** | 登录即可 |

⚠️ **侧面泄漏**：`/effective` 返回的 `propertyCount` **必须**用生效口径
（`onlyEffective=True`）⇒ 否则**候选 / 已失效**的行会通过「条数」这个侧面泄漏给普通用户
（`procurement_bindings.py:98-119`；`procurement_binding_service.py:226-254`）。
可观测场景：`FILTER` 角色的父不需要属性就能确认 ⇒ 可以先建再失效 ⇒
父生效但名下属性全是失效行 ⇒ **条数必须为 0**。

⚠️ **两条父状态谓词的可观测性不同**（变异反证实测）：

| 谓词 | 可观测性 | 依据 |
|---|---|---|
| 父**必须已确认** | ✅ **可观测** | 子可以先于父被确认 ⇒ 父未确认时子不得进生效视图 |
| 父**必须未失效** | ⚪ **冗余防御**，结构上不可观测 | 父失效时子由**级联失效**一并作废 ⇒ 删掉该谓词行为不变（变异 M9 **预期漏网**，不是假绿） |

（`procurement_binding_service.py:148-175`）

⚠️ **路由顺序**：`/effective` 与 `/effective/properties` 必须声明在 `/{id}` **之前**，
否则会被 `/{id}` 吃掉并因 `id: int` 解析失败返回 **422**
（`2026-11-18-m1-procurement-binding-service/summary.md` §4）。

### 11. 并发：**锁序固定为 父 → 子**

⚠️ **确认 / 失效是「读-判-写」**：没有行锁时，两个并发请求在 READ COMMITTED 下会**同时**读到
`is_candidate = TRUE` ⇒ 双双通过「不能重复确认」的判定 ⇒ **后写者覆盖先写者的确认人**
（审计两条都在，行上只剩一个）。
⇒ 所有写路径**先 `SELECT ... FOR UPDATE` 锁父源绑定，再锁子属性绑定**（固定顺序 ⇒ 不会死锁），
并用 `populate_existing=True` 强制用库里的最新值覆盖 identity map 里的陈旧对象
（`procurement_binding_service.py:514-550`）。

### 12. 错误码与 DB 异常翻译

⚠️ **不能一律当 409**：库层 CHECK（候选 ⇔ 无确认人、有效期方向等）触发时，用户改数据就能解决
⇒ 报 409 会让客户端以为「等一会儿再试」。
⇒ `_classifyIntegrityError` 按**约束类型**分流：**唯一约束**（`uq_*` / SQLSTATE `23505`）⇒ **409**；
**CHECK**（`ck_*` / `23514`）、**外键**（`23503`）、**非空**（`23502`）⇒ **422**
（`procurement_binding_service.py:690-717`）。

⚠️ **裸 `session.commit()` 会漏成 500**：延迟约束（外键、部分唯一索引、CHECK）在 flush 时可能还不触发，
而是拖到 commit ⇒ 裸 commit 抛出的 `IntegrityError` 会一路冒到 FastAPI 兜底 ⇒ 用户看到 **500**。
⇒ `_commitOrTranslate` 把 commit 也包起来（`procurement_binding_service.py:671-687`）。

⚠️ **冲突后必须 rollback**：否则 session 处于「事务已中止」状态，后续任何查询都会抛
`PendingRollbackError`（`procurement_binding_service.py:652-669`）。

⚠️ **约束名不发给用户**（那会泄漏库表结构）⇒ 只进服务端日志；用户只看到归一化提示
（「唯一约束冲突」「数据不满足库层约束」「关联对象不存在」「字段长度超限」…）
（`procurement_binding_service.py:720-736`）。

⚠️ **actor 超长 ⇒ 不是 `IntegrityError`**：PG 抛 `StringDataRightTruncationError`
⇒ 未处理就是 500 ⇒ 必须在边界上先拒（422）
（`procurement_binding_service.py:69-72, 751-760`）。

### 13. 候选债的活库汇总

`summarizeCandidateBindings` 只算**仍然开放**的候选（`valid_to IS NULL`）
⇒ 已失效的候选是历史，不是待办债；源绑定候选与属性绑定候选**都算**
⇒ 「涉及类名」必须**同时**覆盖两类（否则出现「总数含属性绑定、类名只有源绑定」的口径错位）
⇒ 属性绑定没有 `class_id`（身份是「哪条源绑定的哪个属性」）⇒ 必须 join 回源绑定才能定位类
（`procurement_binding_candidates.py:53-74, 105-130`）。

⚠️ **作用域收窄**支持按**类名集合**（发布快照切片里的类）⇒ 一次采购域发布不把别的域的候选债算进
自己的报告 ⇒ 报告与快照**同一宇宙**。类名 `IN` 列表上限 5000（`procurement_binding_candidates.py:40-42, 77-82`）。

## 架构与数据流

```
管理台（ProcurementBindingsPage）
  │  确认 = 版本冻结点 ⇒ 所有 confirm 入口 Popconfirm 警示
  ├─ 列表 GET /procurement-bindings（admin）
  ├─ 新建 POST /procurement-bindings            → 一律落候选
  │      └─ validateBindingRole / validateAllowlistItems / validateFilterExpression
  ├─ 属性 POST /{id}/properties → 一律落候选
  │      └─ validateColumnName / validateTransformExpression / 跨类断言 / 键序号前缀
  ├─ 确认 POST /{id}/confirm
  │      └─ FOR UPDATE 锁父 → 五前置条件 → validateKeyOrdinals → 写审计(UPDATE)
  └─ 失效 POST /{id}/expire
         └─ FOR UPDATE 锁父 → 级联子（各写审计）+ 父子有效期嵌套

读路径（唯一允许被消费的视图）
  ├─ GET /procurement-bindings/effective             （登录）
  │    └─ is_candidate=FALSE AND valid_to IS NULL；propertyCount 走 onlyEffective
  └─ GET /procurement-bindings/effective/properties  （登录）
       └─ 自身已确认且生效 AND 父已确认且生效
```

**落点**：元数据库（治理元数据）。**不写业务库**。
**审计**：CREATE / UPDATE 走 `AuditService`（候选 → 确认复用 `UPDATE`，before/after 双端快照 ⇒
**不需要为「确认」新增审计动作，也不需要新迁移**）。

## 接口契约

| 情形 | 状态码 |
|---|---|
| 非 admin 调写入口 / 调全量读视图 | **403** |
| 类 / 数据源 / 属性不存在、属性跨类、过滤白名单不合法、**变换表达式不合法**、键序号不连续、**确认时属性未全部确认**、**父已失效时改子绑定**、**actor 超长**、**键序号越 SMALLINT** | **422** |
| 同键位重复、重复确认、重复失效、**父已确认时追加 / 确认 / 失效子绑定（冻结）**、键序号已被占用 | **409** |
| 绑定 id 不存在、**路径父 id 与属性绑定归属不符** | **404** |

- **幂等**：本域没有幂等键；重复确认 / 重复失效由状态机 + 库层约束挡（409）。
- **请求体**：确认动作**不接受请求体**（确认人取 `CurrentUser.userId`）。
- **JSON 命名**：camelCase（`classId` / `sourceTable` / `filterAllowlist` / `keyOrdinal` …），
  ORM 层 `snake_case`。

### 装配守卫（钉住「生产装配漏挂 requireAdmin」）

新增路由必须进 `app/tests/integration/test_governance_write_route_auth.py`：
7 条写路由进 `_WRITE_ROUTES`；`GET /effective` 与 `GET /effective/properties` 进 `_READ_ROUTES`
（**不得**带 admin）；`GET ""` 与 `GET /{id}` 进**新增**的 `_ADMIN_ONLY_READ_ROUTES`（**必须**带 admin）。
⇒ 该守卫直接构建**生产 app** 检查依赖链，能抓到「生产装配漏挂 requireAdmin」而测试 app 照样全绿的结构性盲区。

## 规则与约束

| 约束 | 落法 |
|---|---|
| 候选 ≠ 结论（D-3） | `is_candidate` 是**库级**状态；CHECK 把「候选 ↔ 无确认人」钉死，不靠文档措辞 |
| 确认 = 版本冻结点 | 父已确认 ⇒ 子集合冻结（409） |
| 锁序 父 → 子 | `FOR UPDATE` + `populate_existing` |
| 有效期 = 软版本化 | `valid_to IS NULL` = 生效；同键位只允许一条生效（部分唯一索引） |
| 证据不悬空 | FK 一律 `RESTRICT`，唯属性绑定 → 源绑定 `CASCADE` |
| 每次写入留痕 | `AuditService`，候选→确认复用 `UPDATE` |
| 过滤：不给白名单 = 拒绝 | 表达式必须有白名单，且每个列标识符都在白名单内（大小写不敏感） |
| 过滤：恒真谓词禁 | 语法级不变量（必须含一处「裸列 ↔ 常量」比较 + 顶层只 AND/NOT） |
| 变换：与过滤同级 | 列 ⊆ {本属性 source_column}；函数 ⊆ `SAFE_SCALAR_FUNCTIONS` |
| 白名单项形状也是闸门 | 必须标识符、≤100 字符、非保留字 |
| 库层不变量 vs 服务层可用性 | 唯一约束冲突 ⇒ 409；业务规则不满足 ⇒ 422 |
| 菜单 | `item.procurementBindings` sort 2720，⚠️ **默认 `visible: False`**（`seed_menu_config.py:94`） |

### 已知缺口（登记，不在原批修）

| # | 缺口 |
|---|---|
| 1 | **D-3「未确认候选不得被生产读路径消费」目前只在 HTTP 层落地** ⇒ NL2SQL 读路径若直接查库会看到候选（**M1-1.2 的活**） |
| 2 | **唯一索引不允许「已有生效绑定时再提候选变更」** ⇒ 候选也占槽位 ⇒ 改需**新迁移**（读路径未上线 ⇒ 无实际风险窗口） |
| 3 | **白名单不锚定到真实数据源列** ⇒ 只校验「形状合法」，不校验「这一列在该数据源里真的存在」（M1-1.2 落地时一起做） |
| 4 | **列表接口无分页 / 无企业隔离** ⇒ 本表尚无 `enterprise_id` 维度 |
| 5 | **并发确认 / 失效无专门的并发测试** ⇒ 行锁的 TOCTOU 保护只有代码层保证，无用例 |
| 6 | **第四轮 `security-reviewer` 未产出**（配额未恢复）⇒ 第三轮加固**未经安全复审**，不能当作「已评审通过」 |
| 7 | stub 鉴权下匿名即 admin（平台级问题；生产由 `validateProduction()` 硬闸兜住） |
| 8 | `procurement_binding_validation.py` 已接近 800 行上限 ⇒ 下轮应把「SQL 表达式闸门」拆成独立纯函数模块 |

## 生产组织键缺口与修复脚本（2027-01-02）

生产开启七中心后「待到货/逾期未到」报 `422 BINDING_MISSING_ORG_KEY`（收货行绑定缺少同口径组织键属性）。

只读核对（生产 5433）：

| 类 | BASE 绑定 | 生效属性绑定 | 解析到的组织键 |
|---|---|---|---|
| `DWD_PURCHASE_ORDER_DTL` | 已确认 | 含 `COM_CODE` | **COM_CODE** |
| `DWD_GOODS_RECEIPT_DTL` | 已确认 | **仅 5 条**（`PO_NO`/`PO_LINE_NO`/`RCV_DATE`/`RCV_QTY_STU`/`ITEM_DESC`） | **空** |

- 判定口径：`backend/app/services/procurement_query_utils.py::resolveQueryBindingCapabilities`
  —— 两侧必须解析出**同一个**组织键属性名（候选顺序 `ORG_CODE` → `COM_CODE` →
  `COMPANY_CODE` → `ORGANIZATION_CODE` → `PUR_ORG_CODE`），否则 fail-closed；
- 本地 5433 收货行有 41 条生效绑定（含 `COM_CODE`）⇒ 两侧同为 `COM_CODE` ⇒ 不报
  ⇒ 属**生产绑定数据不完整**（不是回归）。

### 修复脚本（运维入口）

`backend/scripts/repair_procurement_binding_org_key.py`：

- 默认**只读报告**；`--apply` 才写库；写正式库需 `--allow-prod-write`（只读不需要）；
- 走既有 `ProcurementBindingService`：**父已确认 ⇒ 子集合冻结** ⇒ 必须
  「失效旧源绑定 → 建候选 → 补属性绑定 → 逐条确认 → 确认源绑定」；
- **只补组织键**：收货侧单位属性不补（可选；补了可能触发 `BINDING_UNIT_KEY_MISMATCH`）；
  订单侧行状态键不补（源表无该列 ⇒ 属数据治理）；
- 幂等（已对齐即返回；中断留下的候选绑定会续做）+ 可回滚（快照 JSON 精确还原）；
- 修复后仍缺的缺口**如实列出**（当前预期还有 `BINDING_MISSING_STATUS` / `BINDING_MISSING_UNIT`）。

> ⚠️ **不要**用「调整候选名单顺序 / 加候选名」绕过；**不要**重跑
> `seed_procurement_bindings`（终态校验同口径 ⇒ 必然失败）。

## 相关条目

- [[data-model]] — 采购源绑定两张表在平台数据模型里的位置与库层约束
- [[value-domain-modeling]] — 指标 / KPI 口径的类与属性定义，是源绑定的「被绑定方」
- [[ontology-discovery]] — 本体类与属性的发现与差异引擎，绑定表指向它
- [[nl2sql-engine]] — 绑定生效后的读路径消费方（M1-1.2 的活）
- [[semantic-release]] — 候选债汇总进发布校验报告（`SOURCE_BINDING_CANDIDATE` 校验项）
- [[data-permission]] — 表级数据权限面；绑定表的读面分档与它同源（admin vs 登录）
- [[procurement-chase-delivery]] — 兄弟条目：催货单与待交付分析（依赖本体绑定解析）
- [[procurement-knowledge]] — 兄弟条目：采购知识（文档 / 实体 / 图谱 / 检索）
- [变更 SSOT：M1-1.1 结构层（迁移 0154）](../changes/2026-11-18-m1-procurement-binding-tables/summary.md)
- [变更 SSOT：M1-1.1 行为层（service / API / 读视图）](../changes/2026-11-18-m1-procurement-binding-service/summary.md)
